from __future__ import annotations

import csv
import io
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .db import Base, SessionLocal, engine, get_db, immediate_transaction
from .domain import (
    ACTIVE_BOOKING_STATUSES,
    LAYOUT_MAP,
    LAYOUTS,
    RELEASES_LOCKS,
    STAFF_TRANSITIONS,
    format_slot,
    generate_booking_code,
    load_demo_day,
    record_audit,
    seed_base_data,
    suggest_alternatives,
)
from .models import (
    AuditEvent,
    Booking,
    ExtensionRequest,
    FieldIncident,
    FloodlightBank,
    PitchUnit,
    StaffUser,
    StandbyEntry,
    StandbyOffer,
    ZoneLock,
)
from .schemas import (
    BookingCreateIn,
    ExtensionRequestIn,
    ExtensionResolveIn,
    FloodlightUpdateIn,
    IncidentCreateIn,
    IncidentUpdateIn,
    LoginIn,
    RainModeIn,
    StaffUserCreateIn,
    StandbyClaimIn,
    StandbyJoinIn,
    TransitionIn,
    UnitUpdateIn,
)
from .security import (
    clear_session,
    client_ip,
    create_session,
    get_current_staff,
    hash_password,
    hash_token,
    new_opaque_token,
    rate_limiter,
    require_manager,
    require_staff,
    verify_password,
)
from .ws import live_hub


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    u = _ensure_utc(dt)
    return u.isoformat() if u else None


def _today_str() -> str:
    return date.today().isoformat()


def _validate_date_param(d: str | None) -> str:
    if not d:
        return _today_str()
    try:
        date.fromisoformat(d)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD.") from exc
    return d


def _expire_stale_offers(db: Session, target_date: str) -> None:
    now = _utcnow()
    offers = db.scalars(
        select(StandbyOffer).where(
            StandbyOffer.booking_date == target_date,
            StandbyOffer.status == "open",
        )
    ).all()
    changed = False
    for offer in offers:
        exp = _ensure_utc(offer.expires_at)
        if exp and exp <= now:
            offer.status = "expired"
            changed = True
    if changed:
        db.commit()


def _serialize_unit(unit: PitchUnit) -> dict[str, Any]:
    return {
        "code": unit.code,
        "label": unit.label,
        "group_name": unit.group_name,
        "floodlight_bank": unit.floodlight_bank,
        "status": unit.status,
        "status_note": unit.status_note,
        "net_reset_done": unit.net_reset_done,
        "updated_at": _iso(unit.updated_at),
    }


def _serialize_floodlight(bank: FloodlightBank) -> dict[str, Any]:
    live_minutes = bank.total_minutes_today
    if bank.is_on and bank.turned_on_at:
        elapsed = int((_utcnow() - _ensure_utc(bank.turned_on_at)).total_seconds() // 60)
        live_minutes += max(elapsed, 0)
    return {
        "code": bank.code,
        "label": bank.label,
        "is_on": bank.is_on,
        "total_minutes_today": live_minutes,
        "turned_on_at": _iso(bank.turned_on_at),
    }


def _serialize_layout(layout) -> dict[str, Any]:
    return {
        "code": layout.code,
        "label": layout.label,
        "short_label": layout.short_label,
        "format_label": layout.format_label,
        "units": list(layout.units),
        "price_amount": layout.price_amount,
        "capacity_players": layout.capacity_players,
        "group_name": layout.group_name,
    }


def _serialize_booking_public(booking: Booking, unit_statuses: dict[str, str], floodlights: dict[str, FloodlightBank]) -> dict[str, Any]:
    layout = LAYOUT_MAP[booking.layout_code]
    unit_issues = [u for u in layout.units if unit_statuses.get(u, "open") != "open"]
    bank_codes = sorted({
        "covered" if u.startswith("K") else ("north" if u in {"A", "B"} else "south")
        for u in layout.units
    })
    lights_on = any(floodlights[b].is_on for b in bank_codes if b in floodlights)
    return {
        "id": booking.id,
        "code": booking.code,
        "booking_date": booking.booking_date,
        "slot_hour": booking.slot_hour,
        "slot_label": format_slot(booking.slot_hour),
        "layout_code": booking.layout_code,
        "layout_label": layout.label,
        "format_label": booking.format_label,
        "units": list(layout.units),
        "team_name": booking.team_name,
        "captain_name": booking.captain_name,
        "price_amount": booking.price_amount,
        "status": booking.status,
        "source": booking.source,
        "unit_issues": unit_issues,
        "lights_on": lights_on,
        "checked_in_at": _iso(booking.checked_in_at),
        "started_at": _iso(booking.started_at),
        "completed_at": _iso(booking.completed_at),
        "released_at": _iso(booking.released_at),
        "created_at": _iso(booking.created_at),
    }


def _serialize_booking_staff(booking: Booking, unit_statuses: dict[str, str], floodlights: dict[str, FloodlightBank]) -> dict[str, Any]:
    data = _serialize_booking_public(booking, unit_statuses, floodlights)
    data["captain_phone"] = booking.captain_phone
    data["notes"] = booking.notes
    return data


def _serialize_offer(offer: StandbyOffer) -> dict[str, Any]:
    layout = LAYOUT_MAP[offer.layout_code]
    return {
        "id": offer.id,
        "booking_date": offer.booking_date,
        "slot_hour": offer.slot_hour,
        "slot_label": format_slot(offer.slot_hour),
        "layout_code": offer.layout_code,
        "layout_label": layout.label,
        "format_label": layout.format_label,
        "price_amount": layout.price_amount,
        "status": offer.status,
        "expires_at": _iso(offer.expires_at),
        "created_at": _iso(offer.created_at),
    }


def _serialize_incident(inc: FieldIncident) -> dict[str, Any]:
    return {
        "id": inc.id,
        "unit_code": inc.unit_code,
        "category": inc.category,
        "note": inc.note,
        "resolved": inc.resolved,
        "created_at": _iso(inc.created_at),
    }


def _serialize_extension(req: ExtensionRequest) -> dict[str, Any]:
    layout = LAYOUT_MAP[req.booking.layout_code]
    return {
        "id": req.id,
        "booking_id": req.booking_id,
        "booking_code": req.booking.code,
        "team_name": req.booking.team_name,
        "layout_code": req.booking.layout_code,
        "layout_label": layout.label,
        "current_slot_hour": req.booking.slot_hour,
        "requested_slot_hour": req.requested_slot_hour,
        "requested_slot_label": format_slot(req.requested_slot_hour),
        "status": req.status,
        "reason": req.reason,
        "resolved_at": _iso(req.resolved_at),
        "created_at": _iso(req.created_at),
    }


def _serialize_user(user: StaffUser) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "is_active": user.is_active,
    }


def _create_booking_atomic(
    db: Session,
    *,
    booking_date: str,
    slot_hour: int,
    layout_code: str,
    team_name: str,
    captain_name: str,
    captain_phone: str,
    notes: str,
    source: str,
    actor_role: str,
    actor_label: str,
) -> tuple[Booking, list[str]]:
    """Atomically claim all unit locks for a booking. Must be called inside immediate_transaction."""
    layout = LAYOUT_MAP[layout_code]
    units = db.scalars(select(PitchUnit).where(PitchUnit.code.in_(layout.units))).all()
    unit_map = {u.code: u for u in units}
    blocked_units = [unit_map[c] for c in layout.units if unit_map.get(c) and unit_map[c].status != "open"]
    if blocked_units:
        labels = ", ".join(f"{u.code} ({u.status})" for u in blocked_units)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": f"Cannot book {layout.short_label} right now — closed: {labels}.",
                "reason": "unit_closed",
                "blocked_units": [u.code for u in blocked_units],
                "suggestions": _build_suggestions(db, booking_date, slot_hour, layout_code),
            },
        )

    existing_locks = db.scalars(
        select(ZoneLock).where(
            ZoneLock.booking_date == booking_date,
            ZoneLock.slot_hour == slot_hour,
            ZoneLock.unit_code.in_(layout.units),
        )
    ).all()
    if existing_locks:
        conflicts = sorted({lock.unit_code for lock in existing_locks})
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": f"{layout.short_label} overlaps an active booking on pitch {', '.join(conflicts)}.",
                "reason": "overlap",
                "conflicting_units": conflicts,
                "suggestions": _build_suggestions(db, booking_date, slot_hour, layout_code),
            },
        )

    booking = Booking(
        code=generate_booking_code(db),
        booking_date=booking_date,
        slot_hour=slot_hour,
        layout_code=layout.code,
        format_label=layout.format_label,
        team_name=team_name,
        captain_name=captain_name,
        captain_phone=captain_phone,
        price_amount=layout.price_amount,
        status="confirmed",
        source=source,
        notes=notes,
    )
    db.add(booking)
    db.flush()

    for unit_code in layout.units:
        db.add(
            ZoneLock(
                booking_date=booking_date,
                slot_hour=slot_hour,
                unit_code=unit_code,
                booking_id=booking.id,
            )
        )
    db.flush()

    record_audit(
        db,
        booking_date,
        "booking_created",
        actor_role,
        actor_label,
        f"{team_name} booked {layout.short_label} ({format_slot(slot_hour)}) · {booking.code}.",
    )
    return booking, list(layout.units)


def _build_suggestions(db: Session, booking_date: str, slot_hour: int, preferred_layout_code: str) -> list[dict]:
    occupied = set(
        db.scalars(
            select(ZoneLock.unit_code).where(
                ZoneLock.booking_date == booking_date,
                ZoneLock.slot_hour == slot_hour,
            )
        ).all()
    )
    unit_statuses = {u.code: u.status for u in db.scalars(select(PitchUnit)).all()}
    return suggest_alternatives(occupied, unit_statuses, preferred_layout_code)


def _build_board_payload(db: Session, target_date: str, include_staff: bool) -> dict[str, Any]:
    _expire_stale_offers(db, target_date)
    units = db.scalars(select(PitchUnit).order_by(PitchUnit.group_name.desc(), PitchUnit.code)).all()
    unit_statuses = {u.code: u.status for u in units}
    floodlights_list = db.scalars(select(FloodlightBank).order_by(FloodlightBank.code)).all()
    floodlights_map = {f.code: f for f in floodlights_list}

    bookings = db.scalars(
        select(Booking)
        .where(Booking.booking_date == target_date)
        .order_by(Booking.slot_hour, Booking.created_at)
    ).all()

    locks = db.scalars(select(ZoneLock).where(ZoneLock.booking_date == target_date)).all()
    locks_by_hour: dict[str, dict[str, str]] = {}
    booking_code_by_id = {b.id: b.code for b in bookings}
    for lock in locks:
        hkey = str(lock.slot_hour)
        locks_by_hour.setdefault(hkey, {})[lock.unit_code] = booking_code_by_id.get(lock.booking_id, "")

    offers = db.scalars(
        select(StandbyOffer)
        .where(StandbyOffer.booking_date == target_date, StandbyOffer.status == "open")
        .order_by(StandbyOffer.created_at.desc())
    ).all()

    standby_entries = db.scalars(
        select(StandbyEntry).where(
            StandbyEntry.booking_date == target_date,
            StandbyEntry.status == "waiting",
        )
    ).all()
    standby_counts: dict[str, int] = {}
    for entry in standby_entries:
        key = f"{entry.slot_hour}:{entry.layout_code}"
        standby_counts[key] = standby_counts.get(key, 0) + 1

    # Public board exposes ONLY active bookings (no team phones/notes)
    if include_staff:
        serialized_bookings = [_serialize_booking_staff(b, unit_statuses, floodlights_map) for b in bookings]
    else:
        serialized_bookings = [
            {
                "code": b.code,
                "slot_hour": b.slot_hour,
                "layout_code": b.layout_code,
                "format_label": b.format_label,
                "team_name": b.team_name,
                "status": b.status,
                "units": list(LAYOUT_MAP[b.layout_code].units),
            }
            for b in bookings
            if b.status in ACTIVE_BOOKING_STATUSES
        ]

    payload: dict[str, Any] = {
        "venue_name": settings.venue_name,
        "currency_symbol": settings.currency_symbol,
        "date": target_date,
        "open_hour": settings.open_hour,
        "close_hour": settings.close_hour,
        "demo_mode": settings.demo_mode,
        "units": [_serialize_unit(u) for u in units],
        "floodlights": [_serialize_floodlight(f) for f in floodlights_list],
        "layouts": [_serialize_layout(layout) for layout in LAYOUTS],
        "locks_by_hour": locks_by_hour,
        "bookings": serialized_bookings,
        "standby_offers": [_serialize_offer(o) for o in offers],
        "standby_counts": standby_counts,
        "outdoor_closed": all(u.status == "wet" for u in units if u.group_name == "turf"),
    }

    if include_staff:
        extensions = db.scalars(
            select(ExtensionRequest)
            .join(Booking)
            .where(Booking.booking_date == target_date)
            .order_by(ExtensionRequest.created_at.desc())
        ).all()
        incidents = db.scalars(select(FieldIncident).order_by(FieldIncident.resolved, FieldIncident.created_at.desc())).all()
        audit = db.scalars(
            select(AuditEvent)
            .where(AuditEvent.booking_date == target_date)
            .order_by(AuditEvent.created_at.desc())
            .limit(40)
        ).all()
        payload["extension_requests"] = [_serialize_extension(r) for r in extensions]
        payload["incidents"] = [_serialize_incident(i) for i in incidents]
        payload["standby_entries"] = [
            {
                "id": e.id,
                "slot_hour": e.slot_hour,
                "slot_label": format_slot(e.slot_hour),
                "layout_code": e.layout_code,
                "team_name": e.team_name,
                "captain_name": e.captain_name,
                "captain_phone": e.captain_phone,
                "status": e.status,
                "created_at": _iso(e.created_at),
            }
            for e in standby_entries
        ]
        payload["audit_events"] = [
            {
                "id": a.id,
                "event_type": a.event_type,
                "actor_role": a.actor_role,
                "actor_label": a.actor_label,
                "summary": a.summary,
                "created_at": _iso(a.created_at),
            }
            for a in audit
        ]
    return payload


def _compute_summary(db: Session, target_date: str) -> dict[str, Any]:
    bookings = db.scalars(select(Booking).where(Booking.booking_date == target_date)).all()
    floodlights = db.scalars(select(FloodlightBank)).all()
    units = db.scalars(select(PitchUnit)).all()
    offers = db.scalars(select(StandbyOffer).where(StandbyOffer.booking_date == target_date)).all()
    incidents = db.scalars(select(FieldIncident)).all()

    billable_statuses = {"confirmed", "checked_in", "playing", "completed"}
    total_hours = max(settings.close_hour - settings.open_hour, 1)
    total_unit_hours_available = total_hours * len(units)

    revenue_total = 0
    unit_hours_booked = 0
    by_format: dict[str, dict[str, Any]] = {
        fmt: {"format_label": fmt, "bookings": 0, "revenue": 0, "unit_hours": 0, "revenue_per_unit_hour": 0}
        for fmt in ("5v5", "7v7", "11v11", "Court")
    }
    hourly_usage: dict[int, int] = {h: 0 for h in range(settings.open_hour, settings.close_hour)}
    status_counts = {
        "confirmed": 0,
        "checked_in": 0,
        "playing": 0,
        "completed": 0,
        "no_show": 0,
        "released": 0,
        "cancelled": 0,
    }

    for b in bookings:
        status_counts[b.status] = status_counts.get(b.status, 0) + 1
        if b.status in billable_statuses:
            layout = LAYOUT_MAP[b.layout_code]
            u_count = len(layout.units)
            revenue_total += b.price_amount
            unit_hours_booked += u_count
            fmt_row = by_format[b.format_label]
            fmt_row["bookings"] += 1
            fmt_row["revenue"] += b.price_amount
            fmt_row["unit_hours"] += u_count
            hourly_usage[b.slot_hour] = hourly_usage.get(b.slot_hour, 0) + u_count

    best_split = None
    best_rate = -1
    for fmt_row in by_format.values():
        if fmt_row["unit_hours"] > 0:
            fmt_row["revenue_per_unit_hour"] = round(fmt_row["revenue"] / fmt_row["unit_hours"])
            if fmt_row["format_label"] != "Court" and fmt_row["revenue_per_unit_hour"] > best_rate:
                best_rate = fmt_row["revenue_per_unit_hour"]
                best_split = fmt_row["format_label"]

    peak_hours = [
        {"slot_hour": h, "label": f"{h:02d}:00", "units_booked": count, "capacity": len(units)}
        for h, count in sorted(hourly_usage.items())
    ]
    peak_entry = max(peak_hours, key=lambda x: x["units_booked"], default=None)

    total_offers = len(offers)
    claimed_offers = sum(1 for o in offers if o.status == "claimed")
    standby_recovery_pct = round((claimed_offers / total_offers) * 100) if total_offers else 0

    floodlight_minutes = sum(_serialize_floodlight(f)["total_minutes_today"] for f in floodlights)
    closed_units = [u.code for u in units if u.status != "open"]
    open_incidents = sum(1 for i in incidents if not i.resolved)

    return {
        "date": target_date,
        "currency_symbol": settings.currency_symbol,
        "total_bookings": len(bookings),
        "active_or_completed": sum(status_counts[s] for s in billable_statuses),
        "revenue_total": revenue_total,
        "utilization_pct": round((unit_hours_booked / total_unit_hours_available) * 100, 1),
        "unit_hours_booked": unit_hours_booked,
        "unit_hours_available": total_unit_hours_available,
        "status_counts": status_counts,
        "by_format": list(by_format.values()),
        "best_split_format": best_split,
        "peak_hour": peak_entry if peak_entry and peak_entry["units_booked"] > 0 else None,
        "hourly_usage": peak_hours,
        "standby_offers_total": total_offers,
        "standby_offers_claimed": claimed_offers,
        "standby_recovery_pct": standby_recovery_pct,
        "floodlight_hours": round(floodlight_minutes / 60, 2),
        "closed_units_now": closed_units,
        "open_incidents": open_incidents,
    }


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_base_data(db)
    yield


app = FastAPI(title="TurfSplit API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Requested-With"],
)


@app.middleware("http")
async def security_headers_and_limit(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        try:
            rate_limiter.check(f"api:{client_ip(request)}", settings.api_rate_limit)
        except HTTPException as exc:
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


# ─── Public Routes ────────────────────────────────────────────────────────────

@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "venue": settings.venue_name}


@app.get("/api/board")
def get_public_board(date_param: str | None = Query(default=None, alias="date"), db: Session = Depends(get_db)):
    target_date = _validate_date_param(date_param)
    return _build_board_payload(db, target_date, include_staff=False)


@app.post("/api/bookings", status_code=status.HTTP_201_CREATED)
async def create_captain_booking(body: BookingCreateIn, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(f"pubwrite:{client_ip(request)}", settings.public_write_rate_limit)
    try:
        with immediate_transaction(db):
            booking, locked_units = _create_booking_atomic(
                db,
                booking_date=body.booking_date,
                slot_hour=body.slot_hour,
                layout_code=body.layout_code,
                team_name=body.team_name,
                captain_name=body.captain_name,
                captain_phone=body.captain_phone,
                notes=body.notes,
                source="captain",
                actor_role="captain",
                actor_label=body.captain_name,
            )
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Another team claimed this pitch at the exact same moment.",
                "reason": "overlap",
                "suggestions": _build_suggestions(db, body.booking_date, body.slot_hour, body.layout_code),
            },
        ) from exc

    unit_statuses = {u.code: u.status for u in db.scalars(select(PitchUnit)).all()}
    floodlights = {f.code: f for f in db.scalars(select(FloodlightBank)).all()}
    data = _serialize_booking_public(booking, unit_statuses, floodlights)
    await live_hub.broadcast(
        body.booking_date,
        "booking_created",
        {"code": booking.code, "layout_code": booking.layout_code, "slot_hour": booking.slot_hour, "units": locked_units},
    )
    return data


@app.get("/api/bookings/{code}")
def get_booking_pass(code: str, db: Session = Depends(get_db)):
    clean_code = code.strip().upper()
    booking = db.scalar(select(Booking).where(Booking.code == clean_code))
    if not booking:
        raise HTTPException(status_code=404, detail="Booking code not found.")
    unit_statuses = {u.code: u.status for u in db.scalars(select(PitchUnit)).all()}
    floodlights = {f.code: f for f in db.scalars(select(FloodlightBank)).all()}
    data = _serialize_booking_public(booking, unit_statuses, floodlights)
    extensions = db.scalars(
        select(ExtensionRequest)
        .where(ExtensionRequest.booking_id == booking.id)
        .order_by(ExtensionRequest.created_at.desc())
    ).all()
    data["extensions"] = [
        {
            "id": e.id,
            "requested_slot_hour": e.requested_slot_hour,
            "requested_slot_label": format_slot(e.requested_slot_hour),
            "status": e.status,
            "reason": e.reason,
        }
        for e in extensions
    ]
    data["can_request_extension"] = (
        booking.status in {"checked_in", "playing"}
        and booking.slot_hour + 1 < settings.close_hour
        and not any(e.status == "pending" for e in extensions)
    )
    return data


@app.post("/api/bookings/{code}/check-in")
async def captain_check_in(code: str, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(f"pubwrite:{client_ip(request)}", settings.public_write_rate_limit)
    clean_code = code.strip().upper()
    with immediate_transaction(db):
        booking = db.scalar(select(Booking).where(Booking.code == clean_code))
        if not booking:
            raise HTTPException(status_code=404, detail="Booking code not found.")
        if booking.status != "confirmed":
            raise HTTPException(status_code=409, detail=f"Cannot check in a booking that is already '{booking.status}'.")
        booking.status = "checked_in"
        booking.checked_in_at = _utcnow()
        record_audit(
            db,
            booking.booking_date,
            "booking_checked_in",
            "captain",
            booking.captain_name,
            f"{booking.team_name} checked in at the gate ({booking.code}).",
        )
    await live_hub.broadcast(booking.booking_date, "booking_updated", {"code": booking.code, "status": booking.status})
    return get_booking_pass(clean_code, db)


@app.post("/api/bookings/{code}/cancel")
async def captain_cancel(code: str, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(f"pubwrite:{client_ip(request)}", settings.public_write_rate_limit)
    clean_code = code.strip().upper()
    with immediate_transaction(db):
        booking = db.scalar(select(Booking).where(Booking.code == clean_code))
        if not booking:
            raise HTTPException(status_code=404, detail="Booking code not found.")
        if booking.status not in {"confirmed", "checked_in"}:
            raise HTTPException(status_code=409, detail=f"Cannot cancel a booking in status '{booking.status}'.")
        booking.status = "cancelled"
        booking.released_at = _utcnow()
        for lock in list(booking.locks):
            db.delete(lock)
        record_audit(
            db,
            booking.booking_date,
            "booking_cancelled",
            "captain",
            booking.captain_name,
            f"{booking.team_name} cancelled {LAYOUT_MAP[booking.layout_code].short_label} ({format_slot(booking.slot_hour)}).",
        )
    await live_hub.broadcast(
        booking.booking_date,
        "booking_updated",
        {"code": booking.code, "status": "cancelled", "layout_code": booking.layout_code, "slot_hour": booking.slot_hour},
    )
    return get_booking_pass(clean_code, db)


@app.post("/api/bookings/{code}/extension", status_code=status.HTTP_201_CREATED)
async def request_extension(code: str, body: ExtensionRequestIn, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(f"pubwrite:{client_ip(request)}", settings.public_write_rate_limit)
    clean_code = code.strip().upper()
    with immediate_transaction(db):
        booking = db.scalar(select(Booking).where(Booking.code == clean_code))
        if not booking:
            raise HTTPException(status_code=404, detail="Booking code not found.")
        if booking.status not in {"checked_in", "playing"}:
            raise HTTPException(status_code=409, detail="Extensions can only be requested once checked in or playing.")
        next_hour = booking.slot_hour + 1
        if next_hour >= settings.close_hour:
            raise HTTPException(status_code=409, detail="No later slot available — venue closes after this hour.")
        existing_pending = db.scalar(
            select(ExtensionRequest.id).where(
                ExtensionRequest.booking_id == booking.id,
                ExtensionRequest.status == "pending",
            )
        )
        if existing_pending:
            raise HTTPException(status_code=409, detail="An extension request is already pending for this booking.")
        req = ExtensionRequest(
            booking_id=booking.id,
            requested_slot_hour=next_hour,
            status="pending",
            reason=body.reason,
        )
        db.add(req)
        db.flush()
        record_audit(
            db,
            booking.booking_date,
            "extension_requested",
            "captain",
            booking.captain_name,
            f"{booking.team_name} requested {format_slot(next_hour)} on {LAYOUT_MAP[booking.layout_code].short_label}.",
        )
    await live_hub.broadcast(booking.booking_date, "extension_requested", {"booking_code": booking.code, "slot_hour": next_hour})
    return {"id": req.id, "status": req.status, "requested_slot_hour": next_hour}


@app.get("/api/standby")
def list_standby(date_param: str | None = Query(default=None, alias="date"), db: Session = Depends(get_db)):
    target_date = _validate_date_param(date_param)
    _expire_stale_offers(db, target_date)
    offers = db.scalars(
        select(StandbyOffer)
        .where(StandbyOffer.booking_date == target_date, StandbyOffer.status == "open")
        .order_by(StandbyOffer.created_at.desc())
    ).all()
    entries = db.scalars(
        select(StandbyEntry)
        .where(StandbyEntry.booking_date == target_date, StandbyEntry.status == "waiting")
        .order_by(StandbyEntry.created_at)
    ).all()
    return {
        "date": target_date,
        "offers": [_serialize_offer(o) for o in offers],
        "waiting": [
            {
                "id": e.id,
                "slot_hour": e.slot_hour,
                "slot_label": format_slot(e.slot_hour),
                "layout_code": e.layout_code,
                "layout_label": LAYOUT_MAP[e.layout_code].short_label,
                "team_name": e.team_name,
                "position": idx + 1,
                "created_at": _iso(e.created_at),
            }
            for idx, e in enumerate(entries)
        ],
    }


@app.post("/api/standby", status_code=status.HTTP_201_CREATED)
async def join_standby(body: StandbyJoinIn, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(f"pubwrite:{client_ip(request)}", settings.public_write_rate_limit)
    claim_token = new_opaque_token()
    with immediate_transaction(db):
        entry = StandbyEntry(
            token_hash=hash_token(claim_token),
            booking_date=body.booking_date,
            slot_hour=body.slot_hour,
            layout_code=body.layout_code,
            team_name=body.team_name,
            captain_name=body.captain_name,
            captain_phone=body.captain_phone,
            status="waiting",
        )
        db.add(entry)
        db.flush()
        position = len(
            db.scalars(
                select(StandbyEntry.id).where(
                    StandbyEntry.booking_date == body.booking_date,
                    StandbyEntry.slot_hour == body.slot_hour,
                    StandbyEntry.status == "waiting",
                )
            ).all()
        )
        record_audit(
            db,
            body.booking_date,
            "standby_joined",
            "captain",
            body.captain_name,
            f"{body.team_name} joined standby for {LAYOUT_MAP[body.layout_code].short_label} ({format_slot(body.slot_hour)}).",
        )
    await live_hub.broadcast(body.booking_date, "standby_updated", {"slot_hour": body.slot_hour, "layout_code": body.layout_code})
    return {
        "id": entry.id,
        "position": position,
        "claim_token": claim_token,
        "slot_hour": entry.slot_hour,
        "layout_code": entry.layout_code,
        "team_name": entry.team_name,
    }


@app.post("/api/standby/offers/{offer_id}/claim", status_code=status.HTTP_201_CREATED)
async def claim_standby_offer(offer_id: int, body: StandbyClaimIn, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(f"pubwrite:{client_ip(request)}", settings.public_write_rate_limit)
    now = _utcnow()
    try:
        with immediate_transaction(db):
            offer = db.get(StandbyOffer, offer_id)
            if not offer:
                raise HTTPException(status_code=404, detail="Standby offer not found.")
            if offer.status != "open":
                raise HTTPException(status_code=409, detail="This released slot has already been claimed.")
            exp = _ensure_utc(offer.expires_at)
            if exp and exp <= now:
                offer.status = "expired"
                raise HTTPException(status_code=409, detail="This standby offer has expired.")

            entry: StandbyEntry | None = None
            if body.claim_token:
                entry = db.scalar(
                    select(StandbyEntry).where(
                        StandbyEntry.token_hash == hash_token(body.claim_token),
                        StandbyEntry.status == "waiting",
                    )
                )
                if not entry:
                    raise HTTPException(status_code=404, detail="Waiting standby pass not found or already used.")
                team_name = entry.team_name
                captain_name = entry.captain_name
                captain_phone = entry.captain_phone
            else:
                if not body.team_name or not body.captain_name:
                    raise HTTPException(status_code=422, detail="Provide either your standby pass token or team & captain name.")
                team_name = " ".join(body.team_name.strip().split())
                captain_name = " ".join(body.captain_name.strip().split())
                captain_phone = " ".join(body.captain_phone.strip().split())

            booking, locked_units = _create_booking_atomic(
                db,
                booking_date=offer.booking_date,
                slot_hour=offer.slot_hour,
                layout_code=offer.layout_code,
                team_name=team_name,
                captain_name=captain_name,
                captain_phone=captain_phone,
                notes="Claimed from live standby release",
                source="standby",
                actor_role="captain",
                actor_label=captain_name,
            )

            # Atomic conditional state flip guarantees exactly one winner even across Postgres workers
            result = db.execute(
                update(StandbyOffer)
                .where(StandbyOffer.id == offer.id, StandbyOffer.status == "open")
                .values(status="claimed", claimed_by_booking_id=booking.id)
            )
            if result.rowcount != 1:
                raise HTTPException(status_code=409, detail="Another group claimed this slot just ahead of you.")

            if entry:
                entry.status = "claimed"
                entry.claimed_booking_id = booking.id

            record_audit(
                db,
                offer.booking_date,
                "standby_claimed",
                "captain",
                captain_name,
                f"{team_name} snagged released {LAYOUT_MAP[offer.layout_code].short_label} ({format_slot(offer.slot_hour)}) · {booking.code}.",
            )
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Another group claimed this slot at the exact same moment.") from exc

    unit_statuses = {u.code: u.status for u in db.scalars(select(PitchUnit)).all()}
    floodlights = {f.code: f for f in db.scalars(select(FloodlightBank)).all()}
    await live_hub.broadcast(
        offer.booking_date,
        "standby_claimed",
        {"offer_id": offer_id, "booking_code": booking.code, "units": locked_units},
    )
    return _serialize_booking_public(booking, unit_statuses, floodlights)


# ─── Auth Routes ──────────────────────────────────────────────────────────────

@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    rate_limiter.check(f"login:{client_ip(request)}:{email}", settings.login_rate_limit)
    rate_limiter.check(f"login_ip:{client_ip(request)}", settings.login_rate_limit * 3)
    user = db.scalar(select(StaffUser).where(StaffUser.email == email))
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    create_session(db, user, response)
    return {"user": _serialize_user(user)}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    clear_session(db, request, response)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: StaffUser = Depends(get_current_staff)):
    return {
        "user": _serialize_user(user),
        "demo_mode": settings.demo_mode,
    }


# ─── Staff Routes (Groundsman & Manager) ──────────────────────────────────────

@app.get("/api/staff/board")
def get_staff_board(
    date_param: str | None = Query(default=None, alias="date"),
    _user: StaffUser = Depends(require_staff),
    db: Session = Depends(get_db),
):
    target_date = _validate_date_param(date_param)
    return _build_board_payload(db, target_date, include_staff=True)


@app.patch("/api/staff/units/{unit_code}")
async def update_unit(
    unit_code: str,
    body: UnitUpdateIn,
    user: StaffUser = Depends(require_staff),
    db: Session = Depends(get_db),
):
    code = unit_code.strip().upper()
    with immediate_transaction(db):
        unit = db.get(PitchUnit, code)
        if not unit:
            raise HTTPException(status_code=404, detail="Pitch unit not found.")
        changes: list[str] = []
        if body.status is not None:
            unit.status = body.status
            changes.append(f"status → {body.status}")
            if body.status == "open" and body.status_note is None:
                unit.status_note = ""
        if body.status_note is not None:
            unit.status_note = body.status_note.strip()
        if body.net_reset_done is not None:
            unit.net_reset_done = body.net_reset_done
            changes.append("net reset done" if body.net_reset_done else "net reset needed")
        unit.updated_by_id = user.id
        record_audit(
            db,
            _today_str(),
            "unit_updated",
            user.role,
            user.name,
            f"Updated {unit.label}: {', '.join(changes) or 'note edited'}.",
        )
    await live_hub.broadcast(None, "zone_status_changed", {"unit_code": code, "status": unit.status})
    return _serialize_unit(unit)


@app.patch("/api/staff/floodlights/{bank_code}")
async def update_floodlight(
    bank_code: str,
    body: FloodlightUpdateIn,
    user: StaffUser = Depends(require_staff),
    db: Session = Depends(get_db),
):
    code = bank_code.strip().lower()
    now = _utcnow()
    with immediate_transaction(db):
        bank = db.get(FloodlightBank, code)
        if not bank:
            raise HTTPException(status_code=404, detail="Floodlight bank not found.")
        if body.is_on and not bank.is_on:
            bank.is_on = True
            bank.turned_on_at = now
        elif not body.is_on and bank.is_on:
            if bank.turned_on_at:
                elapsed = int((now - _ensure_utc(bank.turned_on_at)).total_seconds() // 60)
                bank.total_minutes_today += max(elapsed, 0)
            bank.is_on = False
            bank.turned_on_at = None
        bank.updated_by_id = user.id
        record_audit(
            db,
            _today_str(),
            "lights_changed",
            user.role,
            user.name,
            f"Switched {bank.label} {'ON' if bank.is_on else 'OFF'}.",
        )
    await live_hub.broadcast(None, "lights_changed", {"bank_code": code, "is_on": bank.is_on})
    return _serialize_floodlight(bank)


@app.get("/api/staff/incidents")
def list_incidents(_user: StaffUser = Depends(require_staff), db: Session = Depends(get_db)):
    incidents = db.scalars(select(FieldIncident).order_by(FieldIncident.resolved, FieldIncident.created_at.desc())).all()
    return [_serialize_incident(i) for i in incidents]


@app.post("/api/staff/incidents", status_code=status.HTTP_201_CREATED)
async def create_incident(body: IncidentCreateIn, user: StaffUser = Depends(require_staff), db: Session = Depends(get_db)):
    unit_code = body.unit_code.strip().upper() if body.unit_code else None
    if unit_code and not db.get(PitchUnit, unit_code):
        raise HTTPException(status_code=400, detail="Unknown unit code.")
    incident = FieldIncident(
        unit_code=unit_code,
        category=body.category,
        note=body.note.strip(),
        resolved=False,
        created_by_id=user.id,
    )
    db.add(incident)
    record_audit(db, _today_str(), "incident_logged", user.role, user.name, f"Logged {body.category} issue ({unit_code or 'venue'}): {body.note.strip()}")
    db.commit()
    db.refresh(incident)
    await live_hub.broadcast(None, "incident_logged", {"id": incident.id, "unit_code": unit_code})
    return _serialize_incident(incident)


@app.patch("/api/staff/incidents/{incident_id}")
async def resolve_incident(incident_id: int, body: IncidentUpdateIn, user: StaffUser = Depends(require_staff), db: Session = Depends(get_db)):
    inc = db.get(FieldIncident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    inc.resolved = body.resolved
    record_audit(db, _today_str(), "incident_updated", user.role, user.name, f"Marked incident #{inc.id} {'resolved' if body.resolved else 'reopened'}.")
    db.commit()
    db.refresh(inc)
    await live_hub.broadcast(None, "incident_logged", {"id": inc.id, "resolved": inc.resolved})
    return _serialize_incident(inc)


# ─── Manager-Only Routes ──────────────────────────────────────────────────────

@app.post("/api/staff/bookings", status_code=status.HTTP_201_CREATED)
async def create_walkin_booking(body: BookingCreateIn, user: StaffUser = Depends(require_manager), db: Session = Depends(get_db)):
    try:
        with immediate_transaction(db):
            booking, locked_units = _create_booking_atomic(
                db,
                booking_date=body.booking_date,
                slot_hour=body.slot_hour,
                layout_code=body.layout_code,
                team_name=body.team_name,
                captain_name=body.captain_name,
                captain_phone=body.captain_phone,
                notes=body.notes,
                source="walk_in",
                actor_role=user.role,
                actor_label=user.name,
            )
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Overlapping booking created at the same moment.",
                "reason": "overlap",
                "suggestions": _build_suggestions(db, body.booking_date, body.slot_hour, body.layout_code),
            },
        ) from exc

    unit_statuses = {u.code: u.status for u in db.scalars(select(PitchUnit)).all()}
    floodlights = {f.code: f for f in db.scalars(select(FloodlightBank)).all()}
    await live_hub.broadcast(body.booking_date, "booking_created", {"code": booking.code, "units": locked_units})
    return _serialize_booking_staff(booking, unit_statuses, floodlights)


@app.post("/api/staff/bookings/{booking_id}/transition")
async def transition_booking(booking_id: int, body: TransitionIn, user: StaffUser = Depends(require_manager), db: Session = Depends(get_db)):
    offer_created: StandbyOffer | None = None
    with immediate_transaction(db):
        booking = db.get(Booking, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found.")
        allowed = STAFF_TRANSITIONS.get(booking.status, {})
        if body.action not in allowed:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot run '{body.action}' when booking is '{booking.status}'.",
            )
        next_status = allowed[body.action]
        now = _utcnow()
        booking.status = next_status
        if body.note.strip():
            booking.notes = body.note.strip()
        if next_status == "checked_in":
            booking.checked_in_at = now
        elif next_status == "playing":
            if not booking.checked_in_at:
                booking.checked_in_at = now
            booking.started_at = now
        elif next_status == "completed":
            booking.completed_at = now
            for unit in db.scalars(select(PitchUnit).where(PitchUnit.code.in_(LAYOUT_MAP[booking.layout_code].units))).all():
                unit.net_reset_done = False
        elif body.action in RELEASES_LOCKS:
            booking.released_at = now
            for lock in list(booking.locks):
                db.delete(lock)
            if body.action in {"no_show", "release"} and body.open_standby_offer:
                offer_created = StandbyOffer(
                    booking_date=booking.booking_date,
                    slot_hour=booking.slot_hour,
                    layout_code=booking.layout_code,
                    released_from_booking_id=booking.id,
                    status="open",
                    expires_at=now + timedelta(minutes=settings.standby_offer_minutes),
                )
                db.add(offer_created)
                db.flush()

        record_audit(
            db,
            booking.booking_date,
            f"booking_{next_status}",
            user.role,
            user.name,
            f"{booking.code} ({booking.team_name}) → {next_status.replace('_', ' ')}"
            + (" · opened to Standby." if offer_created else "."),
        )

    unit_statuses = {u.code: u.status for u in db.scalars(select(PitchUnit)).all()}
    floodlights = {f.code: f for f in db.scalars(select(FloodlightBank)).all()}
    event_type = "standby_released" if offer_created else "booking_updated"
    await live_hub.broadcast(
        booking.booking_date,
        event_type,
        {"code": booking.code, "status": booking.status, "offer_id": offer_created.id if offer_created else None},
    )
    return _serialize_booking_staff(booking, unit_statuses, floodlights)


@app.post("/api/staff/rain-mode")
async def toggle_rain_mode(body: RainModeIn, user: StaffUser = Depends(require_manager), db: Session = Depends(get_db)):
    target_date = _validate_date_param(body.booking_date)
    with immediate_transaction(db):
        turf_units = db.scalars(select(PitchUnit).where(PitchUnit.group_name == "turf")).all()
        for unit in turf_units:
            unit.status = "wet" if body.enabled else "open"
            unit.status_note = body.note.strip() if body.enabled else ""
            unit.updated_by_id = user.id
        if body.enabled:
            db.add(
                FieldIncident(
                    unit_code=None,
                    category="rain",
                    note=body.note.strip(),
                    resolved=False,
                    created_by_id=user.id,
                )
            )
        record_audit(
            db,
            target_date,
            "rain_mode",
            user.role,
            user.name,
            "Rain Mode ON — outdoor grass turf (A–D) closed; covered courts open."
            if body.enabled
            else "Rain Mode OFF — outdoor grass turf (A–D) reopened.",
        )
    await live_hub.broadcast(None, "zone_status_changed", {"rain_mode": body.enabled})
    return {"rain_mode": body.enabled, "affected_units": ["A", "B", "C", "D"]}


@app.post("/api/staff/extensions/{request_id}/resolve")
async def resolve_extension(
    request_id: int,
    body: ExtensionResolveIn,
    user: StaffUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    try:
        with immediate_transaction(db):
            req = db.get(ExtensionRequest, request_id)
            if not req:
                raise HTTPException(status_code=404, detail="Extension request not found.")
            if req.status != "pending":
                raise HTTPException(status_code=409, detail=f"Request already {req.status}.")
            booking = db.get(Booking, req.booking_id)
            if not booking:
                raise HTTPException(status_code=404, detail="Parent booking not found.")

            new_booking: Booking | None = None
            if body.decision == "approve":
                new_booking, _ = _create_booking_atomic(
                    db,
                    booking_date=booking.booking_date,
                    slot_hour=req.requested_slot_hour,
                    layout_code=booking.layout_code,
                    team_name=booking.team_name,
                    captain_name=booking.captain_name,
                    captain_phone=booking.captain_phone,
                    notes=f"Extension of {booking.code}",
                    source="extension",
                    actor_role=user.role,
                    actor_label=user.name,
                )
                req.status = "approved"
            else:
                req.status = "denied"
                record_audit(
                    db,
                    booking.booking_date,
                    "extension_denied",
                    user.role,
                    user.name,
                    f"Denied extension for {booking.team_name} ({format_slot(req.requested_slot_hour)}).",
                )
            req.resolved_by_id = user.id
            req.resolved_at = _utcnow()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Next slot was just booked by another team.") from exc

    await live_hub.broadcast(booking.booking_date, "extension_resolved", {"request_id": request_id, "decision": req.status})
    return {
        "id": req.id,
        "status": req.status,
        "new_booking_code": new_booking.code if new_booking else None,
    }


@app.get("/api/staff/summary")
def get_summary(
    date_param: str | None = Query(default=None, alias="date"),
    _user: StaffUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    target_date = _validate_date_param(date_param)
    return _compute_summary(db, target_date)


@app.get("/api/staff/summary.csv")
def export_summary_csv(
    date_param: str | None = Query(default=None, alias="date"),
    _user: StaffUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    target_date = _validate_date_param(date_param)
    bookings = db.scalars(
        select(Booking).where(Booking.booking_date == target_date).order_by(Booking.slot_hour, Booking.layout_code)
    ).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Code", "Date", "Slot", "Layout", "Format", "Team", "Captain", "Price", "Status", "Source"])
    for b in bookings:
        writer.writerow([
            b.code,
            b.booking_date,
            format_slot(b.slot_hour),
            LAYOUT_MAP[b.layout_code].short_label,
            b.format_label,
            b.team_name,
            b.captain_name,
            b.price_amount,
            b.status,
            b.source,
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="turfsplit-{target_date}.csv"'},
    )


@app.post("/api/staff/demo/load")
async def trigger_demo_load(
    date_param: str | None = Query(default=None, alias="date"),
    user: StaffUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    if not settings.demo_mode:
        raise HTTPException(status_code=403, detail="Demo data loader is disabled when DEMO_MODE=false.")
    target_date = _validate_date_param(date_param)
    with immediate_transaction(db):
        stats = load_demo_day(db, target_date, user)
    await live_hub.broadcast(target_date, "demo_loaded", stats)
    return {"ok": True, "date": target_date, **stats}


@app.get("/api/staff/users")
def list_staff_users(_user: StaffUser = Depends(require_manager), db: Session = Depends(get_db)):
    users = db.scalars(select(StaffUser).order_by(StaffUser.role, StaffUser.email)).all()
    return [_serialize_user(u) for u in users]


@app.post("/api/staff/users", status_code=status.HTTP_201_CREATED)
def create_staff_user(body: StaffUserCreateIn, _user: StaffUser = Depends(require_manager), db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.scalar(select(StaffUser.id).where(StaffUser.email == email)):
        raise HTTPException(status_code=409, detail="Staff email already exists.")
    new_user = StaffUser(
        email=email,
        name=body.name.strip(),
        role=body.role,
        password_hash=hash_password(body.password),
        is_active=True,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return _serialize_user(new_user)


# ─── Live WebSocket ───────────────────────────────────────────────────────────

@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket, date_param: str | None = Query(default=None, alias="date")):
    await live_hub.connect(websocket, date_param)
    try:
        while True:
            text_msg = await websocket.receive_text()
            if text_msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        await live_hub.disconnect(websocket, date_param)
    except Exception:
        await live_hub.disconnect(websocket, date_param)
