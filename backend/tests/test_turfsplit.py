from __future__ import annotations

import atexit
import os
import tempfile
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Point tests to an isolated temporary SQLite file (file-based so multiple threads share it safely!)
_TMP_DIR = tempfile.TemporaryDirectory()
_TEST_DB_PATH = Path(_TMP_DIR.name) / "test_turfsplit.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH.as_posix()}"
os.environ["DEMO_MODE"] = "true"
os.environ["LOGIN_RATE_LIMIT"] = "5"
os.environ["PUBLIC_WRITE_RATE_LIMIT"] = "100"
os.environ["API_RATE_LIMIT"] = "500"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.domain import seed_base_data  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ZoneLock  # noqa: E402
from app.security import hash_password, rate_limiter, verify_password  # noqa: E402
from sqlalchemy import select  # noqa: E402

atexit.register(engine.dispose)

TEST_DATE = "2026-12-25"


@pytest.fixture(autouse=True)
def reset_db():
    rate_limiter.reset()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_base_data(db)
    yield


def login_client(email: str, password: str) -> TestClient:
    client = TestClient(app)
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return client


def test_password_hashing():
    pw = "SuperSecretTurf!123"
    h1 = hash_password(pw)
    h2 = hash_password(pw)
    assert h1 != h2
    assert h1.startswith("scrypt$")
    assert verify_password(pw, h1) is True
    assert verify_password("wrong", h1) is False


def test_public_board_hides_captain_phone():
    client = TestClient(app)
    created = client.post(
        "/api/bookings",
        json={
            "booking_date": TEST_DATE,
            "slot_hour": 18,
            "layout_code": "A",
            "team_name": "Harbour 5s",
            "captain_name": "Sam",
            "captain_phone": "99999-12345",
            "notes": "Private desk note",
        },
    )
    assert created.status_code == 201
    board = client.get(f"/api/board?date={TEST_DATE}").json()
    assert len(board["bookings"]) == 1
    assert "captain_phone" not in board["bookings"][0]
    assert "notes" not in board["bookings"][0]


def test_hierarchical_overlap_rules():
    client = TestClient(app)
    # Book North 7v7 (A+B) at 19:00
    r1 = client.post(
        "/api/bookings",
        json={
            "booking_date": TEST_DATE,
            "slot_hour": 19,
            "layout_code": "N7",
            "team_name": "North United",
            "captain_name": "Arjun",
        },
    )
    assert r1.status_code == 201

    # Overlapping layouts A, B, and F11 must all be rejected with suggestions
    for blocked_code in ("A", "B", "F11"):
        r = client.post(
            "/api/bookings",
            json={
                "booking_date": TEST_DATE,
                "slot_hour": 19,
                "layout_code": blocked_code,
                "team_name": "Late Squad",
                "captain_name": "Meera",
            },
        )
        assert r.status_code == 409, blocked_code
        assert r.json()["detail"]["reason"] == "overlap"
        assert len(r.json()["detail"]["suggestions"]) >= 1

    # Non-overlapping South 7v7 (C+D) and Covered Court 1 (K1) remain open
    for open_code in ("S7", "K1"):
        r = client.post(
            "/api/bookings",
            json={
                "booking_date": TEST_DATE,
                "slot_hour": 19,
                "layout_code": open_code,
                "team_name": f"Team {open_code}",
                "captain_name": "Kiran",
            },
        )
        assert r.status_code == 201, r.text


def test_concurrent_overlapping_booking_race():
    """Two captains race for Full 11v11 (A-D) and Pitch C (C) at the exact same instant."""
    barrier = threading.Barrier(2)
    results: list[tuple[str, int]] = []
    lock = threading.Lock()

    def race_book(layout_code: str, team: str):
        c = TestClient(app)
        barrier.wait()
        res = c.post(
            "/api/bookings",
            json={
                "booking_date": TEST_DATE,
                "slot_hour": 20,
                "layout_code": layout_code,
                "team_name": team,
                "captain_name": "Racer",
            },
        )
        with lock:
            results.append((layout_code, res.status_code))

    t1 = threading.Thread(target=race_book, args=("F11", "Port Town XI"))
    t2 = threading.Thread(target=race_book, args=("C", "Sunset Five"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    statuses = sorted(code for _, code in results)
    assert statuses == [201, 409], f"Expected [201, 409], got {results}"

    with SessionLocal() as db:
        locks = db.scalars(
            select(ZoneLock).where(ZoneLock.booking_date == TEST_DATE, ZoneLock.slot_hour == 20)
        ).all()
        winner = next(layout for layout, code in results if code == 201)
        expected_units = {"A", "B", "C", "D"} if winner == "F11" else {"C"}
        assert {lk.unit_code for lk in locks} == expected_units


def test_concurrent_standby_offer_claim_race():
    """Manager releases a no-show slot; two walk-in teams tap Claim Now simultaneously."""
    pub = TestClient(app)
    booked = pub.post(
        "/api/bookings",
        json={
            "booking_date": TEST_DATE,
            "slot_hour": 18,
            "layout_code": "C",
            "team_name": "Late FC",
            "captain_name": "Dev",
        },
    ).json()

    manager = login_client("manager@turfsplit.local", "turf-manager-demo")
    rel = manager.post(
        f"/api/staff/bookings/{booked['id']}/transition",
        json={"action": "no_show", "open_standby_offer": True},
    )
    assert rel.status_code == 200

    offers = pub.get(f"/api/standby?date={TEST_DATE}").json()["offers"]
    assert len(offers) == 1
    offer_id = offers[0]["id"]

    # Join standby as team 1
    j1 = pub.post(
        "/api/standby",
        json={
            "booking_date": TEST_DATE,
            "slot_hour": 18,
            "layout_code": "C",
            "team_name": "Walk-In One",
            "captain_name": "Asha",
        },
    ).json()

    barrier = threading.Barrier(2)
    statuses: list[int] = []
    slock = threading.Lock()

    def race_claim(payload: dict):
        c = TestClient(app)
        barrier.wait()
        r = c.post(f"/api/standby/offers/{offer_id}/claim", json=payload)
        with slock:
            statuses.append(r.status_code)

    t1 = threading.Thread(target=race_claim, args=({"claim_token": j1["claim_token"]},))
    t2 = threading.Thread(target=race_claim, args=({"team_name": "Walk-In Two", "captain_name": "Rohit"},))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert sorted(statuses) == [201, 409], f"Expected [201, 409], got {statuses}"
    remaining = pub.get(f"/api/standby?date={TEST_DATE}").json()["offers"]
    assert remaining == []


def test_rain_mode_closes_turf_only_not_covered_courts():
    manager = login_client("manager@turfsplit.local", "turf-manager-demo")
    r = manager.post("/api/staff/rain-mode", json={"booking_date": TEST_DATE, "enabled": True})
    assert r.status_code == 200

    pub = TestClient(app)
    # Outdoor grass blocked
    for code in ("A", "N7", "F11"):
        res = pub.post(
            "/api/bookings",
            json={"booking_date": TEST_DATE, "slot_hour": 17, "layout_code": code, "team_name": "Rain FC", "captain_name": "Rahul"},
        )
        assert res.status_code == 409
        assert res.json()["detail"]["reason"] == "unit_closed"

    # Covered Court 1 still open!
    k1 = pub.post(
        "/api/bookings",
        json={"booking_date": TEST_DATE, "slot_hour": 17, "layout_code": "K1", "team_name": "Dry Futsal", "captain_name": "Rahul"},
    )
    assert k1.status_code == 201


def test_extension_request_and_atomic_conflict():
    pub = TestClient(app)
    b = pub.post(
        "/api/bookings",
        json={"booking_date": TEST_DATE, "slot_hour": 17, "layout_code": "K2", "team_name": "Box Crew", "captain_name": "Karthik"},
    ).json()

    # Cannot request extension before check-in
    assert pub.post(f"/api/bookings/{b['code']}/extension", json={"reason": "more"}).status_code == 409

    # Check in then request next hour
    assert pub.post(f"/api/bookings/{b['code']}/check-in").status_code == 200
    ext = pub.post(f"/api/bookings/{b['code']}/extension", json={"reason": "Tied game"})
    assert ext.status_code == 201
    req_id = ext.json()["id"]

    # Another team books K2 at 18:00 first
    assert pub.post(
        "/api/bookings",
        json={"booking_date": TEST_DATE, "slot_hour": 18, "layout_code": "K2", "team_name": "Next Squad", "captain_name": "Neha"},
    ).status_code == 201

    manager = login_client("manager@turfsplit.local", "turf-manager-demo")
    # Atomic approve MUST fail cleanly with 409
    approve = manager.post(f"/api/staff/extensions/{req_id}/resolve", json={"decision": "approve"})
    assert approve.status_code == 409

    # Deny succeeds
    deny = manager.post(f"/api/staff/extensions/{req_id}/resolve", json={"decision": "deny"})
    assert deny.status_code == 200
    assert deny.json()["status"] == "denied"


def test_auth_cookie_rbac_origin_and_rate_limit():
    anon = TestClient(app)
    assert anon.get(f"/api/staff/board?date={TEST_DATE}").status_code == 401
    assert anon.get(f"/api/staff/summary?date={TEST_DATE}").status_code == 401

    # Login sets HttpOnly cookie
    login_res = anon.post("/api/auth/login", json={"email": "grounds@turfsplit.local", "password": "turf-grounds-demo"})
    assert login_res.status_code == 200
    cookie_header = login_res.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header

    # Groundsman CAN toggle units & lights, CANNOT hit manager-only routes
    assert anon.patch("/api/staff/units/B", json={"status": "maintenance", "status_note": "Trim"}).status_code == 200
    assert anon.patch("/api/staff/floodlights/north", json={"is_on": True}).status_code == 200
    assert anon.get(f"/api/staff/summary?date={TEST_DATE}").status_code == 403
    assert anon.post(f"/api/staff/demo/load?date={TEST_DATE}").status_code == 403
    assert anon.post("/api/staff/rain-mode", json={"booking_date": TEST_DATE, "enabled": True}).status_code == 403

    # Untrusted cross-origin mutation rejected
    bad_origin = anon.patch(
        "/api/staff/units/B",
        json={"status": "open"},
        headers={"Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # Rate limit triggers 429 on repeated failed logins
    rate_limiter.reset()
    rl_client = TestClient(app)
    for _ in range(5):
        r = rl_client.post("/api/auth/login", json={"email": "manager@turfsplit.local", "password": "wrong"})
        assert r.status_code == 401
    blocked = rl_client.post("/api/auth/login", json={"email": "manager@turfsplit.local", "password": "wrong"})
    assert blocked.status_code == 429


def test_input_validation_and_state_machine():
    pub = TestClient(app)
    assert pub.post(
        "/api/bookings",
        json={"booking_date": "bad-date", "slot_hour": 18, "layout_code": "A", "team_name": "AA", "captain_name": "BB"},
    ).status_code == 422
    assert pub.post(
        "/api/bookings",
        json={"booking_date": TEST_DATE, "slot_hour": 23, "layout_code": "A", "team_name": "AA", "captain_name": "BB"},
    ).status_code == 422
    assert pub.post(
        "/api/bookings",
        json={"booking_date": TEST_DATE, "slot_hour": 18, "layout_code": "ZZ", "team_name": "AA", "captain_name": "BB"},
    ).status_code == 422

    b = pub.post(
        "/api/bookings",
        json={"booking_date": TEST_DATE, "slot_hour": 18, "layout_code": "A", "team_name": "Team A", "captain_name": "Cap"},
    ).json()
    manager = login_client("manager@turfsplit.local", "turf-manager-demo")
    # Cannot jump directly from confirmed -> complete
    assert manager.post(f"/api/staff/bookings/{b['id']}/transition", json={"action": "complete"}).status_code == 409
    # Valid chain: check_in -> start -> complete
    assert manager.post(f"/api/staff/bookings/{b['id']}/transition", json={"action": "check_in"}).status_code == 200
    assert manager.post(f"/api/staff/bookings/{b['id']}/transition", json={"action": "start"}).status_code == 200
    assert manager.post(f"/api/staff/bookings/{b['id']}/transition", json={"action": "complete"}).status_code == 200
    # Cannot check in a completed booking
    assert pub.post(f"/api/bookings/{b['code']}/check-in").status_code == 409


def test_demo_load_and_summary_metrics():
    manager = login_client("manager@turfsplit.local", "turf-manager-demo")
    loaded = manager.post(f"/api/staff/demo/load?date={TEST_DATE}")
    assert loaded.status_code == 200
    assert loaded.json()["bookings"] == 14

    summary = manager.get(f"/api/staff/summary?date={TEST_DATE}")
    assert summary.status_code == 200
    data = summary.json()
    assert data["revenue_total"] > 0
    assert data["best_split_format"] == "5v5"  # 1200/quadrant-hr > 1100 (7v7) > 1000 (11v11)
    assert data["standby_offers_total"] == 1
    assert data["floodlight_hours"] > 0

    csv_res = manager.get(f"/api/staff/summary.csv?date={TEST_DATE}")
    assert csv_res.status_code == 200
    assert "TS-F120" in csv_res.text


def test_concurrent_booking_vs_wet_closure():
    """Booking Pitch A while groundsman marks Pitch A wet must never leave invalid state."""
    grounds = login_client("grounds@turfsplit.local", "turf-grounds-demo")
    barrier = threading.Barrier(2)
    outcome: dict[str, int] = {}

    def do_book():
        c = TestClient(app)
        barrier.wait()
        r = c.post(
            "/api/bookings",
            json={
                "booking_date": TEST_DATE,
                "slot_hour": 21,
                "layout_code": "A",
                "team_name": "Storm FC",
                "captain_name": "Tara",
            },
        )
        outcome["book"] = r.status_code

    def do_wet():
        barrier.wait()
        r = grounds.patch("/api/staff/units/A", json={"status": "wet", "status_note": "Sudden rain"})
        outcome["wet"] = r.status_code

    t1 = threading.Thread(target=do_book)
    t2 = threading.Thread(target=do_wet)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert outcome["wet"] == 200
    assert outcome["book"] in (201, 409)
    # After closure, subsequent bookings for Pitch A MUST be rejected!
    pub = TestClient(app)
    after = pub.post(
        "/api/bookings",
        json={
            "booking_date": TEST_DATE,
            "slot_hour": 21,
            "layout_code": "B" if outcome["book"] == 201 else "A",
            "team_name": "After Rain",
            "captain_name": "Vikram",
        },
    )
    if outcome["book"] == 409:
        assert after.status_code == 409

