from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import settings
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
from .security import hash_password, hash_token, new_opaque_token

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


@dataclass(frozen=True)
class LayoutSpec:
    code: str
    label: str
    short_label: str
    format_label: str  # 5v5 | 7v7 | 11v11 | Court
    units: tuple[str, ...]
    price_amount: int
    capacity_players: int
    group_name: str  # turf | covered


UNIT_SPECS: tuple[dict[str, str], ...] = (
    {"code": "A", "label": "Pitch A (NW)", "group_name": "turf", "floodlight_bank": "north"},
    {"code": "B", "label": "Pitch B (NE)", "group_name": "turf", "floodlight_bank": "north"},
    {"code": "C", "label": "Pitch C (SW)", "group_name": "turf", "floodlight_bank": "south"},
    {"code": "D", "label": "Pitch D (SE)", "group_name": "turf", "floodlight_bank": "south"},
    {"code": "K1", "label": "Court 1 (Covered)", "group_name": "covered", "floodlight_bank": "covered"},
    {"code": "K2", "label": "Court 2 (Covered)", "group_name": "covered", "floodlight_bank": "covered"},
)

FLOODLIGHT_SPECS: tuple[dict[str, str], ...] = (
    {"code": "north", "label": "North Bank (A+B)"},
    {"code": "south", "label": "South Bank (C+D)"},
    {"code": "covered", "label": "Covered Courts (K1+K2)"},
)

LAYOUTS: tuple[LayoutSpec, ...] = (
    LayoutSpec("A", "Pitch A · 5v5", "Pitch A", "5v5", ("A",), 1200, 10, "turf"),
    LayoutSpec("B", "Pitch B · 5v5", "Pitch B", "5v5", ("B",), 1200, 10, "turf"),
    LayoutSpec("C", "Pitch C · 5v5", "Pitch C", "5v5", ("C",), 1200, 10, "turf"),
    LayoutSpec("D", "Pitch D · 5v5", "Pitch D", "5v5", ("D",), 1200, 10, "turf"),
    LayoutSpec("N7", "North Half · 7v7 (A+B)", "North 7v7", "7v7", ("A", "B"), 2200, 14, "turf"),
    LayoutSpec("S7", "South Half · 7v7 (C+D)", "South 7v7", "7v7", ("C", "D"), 2200, 14, "turf"),
    LayoutSpec("F11", "Full Field · 11v11 (A–D)", "Full 11v11", "11v11", ("A", "B", "C", "D"), 4000, 22, "turf"),
    LayoutSpec("K1", "Court 1 · Covered Futsal", "Court 1", "Court", ("K1",), 900, 10, "covered"),
    LayoutSpec("K2", "Court 2 · Covered Court", "Court 2", "Court", ("K2",), 900, 10, "covered"),
)

LAYOUT_MAP: dict[str, LayoutSpec] = {layout.code: layout for layout in LAYOUTS}

ACTIVE_BOOKING_STATUSES = {"confirmed", "checked_in", "playing"}

# Valid staff transitions from current status -> target action -> next status
STAFF_TRANSITIONS: dict[str, dict[str, str]] = {
    "confirmed": {
        "check_in": "checked_in",
        "start": "playing",
        "no_show": "no_show",
        "release": "released",
        "cancel": "cancelled",
    },
    "checked_in": {
        "start": "playing",
        "release": "released",
        "cancel": "cancelled",
    },
    "playing": {
        "complete": "completed",
        "cancel": "cancelled",
    },
}

RELEASES_LOCKS = {"no_show", "release", "cancel"}


def generate_booking_code(db: Session) -> str:
    for _ in range(25):
        suffix = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
        code = f"TS-{suffix}"
        exists = db.scalar(select(Booking.id).where(Booking.code == code))
        if not exists:
            return code
    return f"TS-{secrets.token_hex(3).upper()}"


def format_slot(hour: int) -> str:
    return f"{hour:02d}:00–{hour:02d}:50"


def suggest_alternatives(
    occupied_units: set[str],
    unit_statuses: dict[str, str],
    preferred_layout_code: str,
) -> list[dict]:
    preferred = LAYOUT_MAP.get(preferred_layout_code)
    suggestions: list[dict] = []
    for layout in LAYOUTS:
        if layout.code == preferred_layout_code:
            continue
        if any(unit in occupied_units for unit in layout.units):
            continue
        if any(unit_statuses.get(unit, "open") != "open" for unit in layout.units):
            continue
        priority = 0 if (preferred and layout.format_label == preferred.format_label) else 1
        suggestions.append({
            "priority": priority,
            "code": layout.code,
            "label": layout.label,
            "format_label": layout.format_label,
            "price_amount": layout.price_amount,
        })
    suggestions.sort(key=lambda item: (item["priority"], item["price_amount"], item["code"]))
    return [
        {k: v for k, v in item.items() if k != "priority"}
        for item in suggestions[:4]
    ]


def record_audit(db: Session, booking_date: str, event_type: str, actor_role: str, actor_label: str, summary: str) -> None:
    db.add(
        AuditEvent(
            booking_date=booking_date,
            event_type=event_type,
            actor_role=actor_role,
            actor_label=actor_label,
            summary=summary,
        )
    )


def seed_base_data(db: Session) -> None:
    for spec in UNIT_SPECS:
        if not db.get(PitchUnit, spec["code"]):
            db.add(PitchUnit(**spec, status="open", status_note="", net_reset_done=True))

    for bank in FLOODLIGHT_SPECS:
        if not db.get(FloodlightBank, bank["code"]):
            db.add(FloodlightBank(**bank, is_on=False, total_minutes_today=0))

    if settings.demo_mode:
        if not db.scalar(select(StaffUser).where(StaffUser.email == settings.seed_manager_email.lower())):
            db.add(
                StaffUser(
                    email=settings.seed_manager_email.lower(),
                    name="Priya Nair",
                    role="manager",
                    password_hash=hash_password(settings.seed_manager_password),
                    is_active=True,
                )
            )
        if not db.scalar(select(StaffUser).where(StaffUser.email == settings.seed_groundsman_email.lower())):
            db.add(
                StaffUser(
                    email=settings.seed_groundsman_email.lower(),
                    name="Rohan Das",
                    role="groundsman",
                    password_hash=hash_password(settings.seed_groundsman_password),
                    is_active=True,
                )
            )
    db.commit()


def load_demo_day(db: Session, target_date: str, actor: StaffUser) -> dict[str, int]:
    """Replace the selected date's operational data with a vivid realistic matchday."""
    # Clear day-scoped records cleanly
    day_booking_ids = db.scalars(select(Booking.id).where(Booking.booking_date == target_date)).all()
    if day_booking_ids:
        db.execute(delete(ExtensionRequest).where(ExtensionRequest.booking_id.in_(day_booking_ids)))
        db.execute(delete(StandbyOffer).where(StandbyOffer.booking_date == target_date))
        db.execute(delete(ZoneLock).where(ZoneLock.booking_date == target_date))
        db.execute(delete(Booking).where(Booking.booking_date == target_date))
    else:
        db.execute(delete(StandbyOffer).where(StandbyOffer.booking_date == target_date))
    db.execute(delete(StandbyEntry).where(StandbyEntry.booking_date == target_date))
    db.execute(delete(AuditEvent).where(AuditEvent.booking_date == target_date))
    db.execute(delete(FieldIncident))

    now = datetime.now(timezone.utc)

    # Reset pitch units — put Pitch D as damp corner warning to showcase live status!
    for spec in UNIT_SPECS:
        unit = db.get(PitchUnit, spec["code"])
        if unit:
            if spec["code"] == "D":
                unit.status = "wet"
                unit.status_note = "Standing water near SE corner drain — squeegee in progress."
                unit.net_reset_done = False
            elif spec["code"] == "C":
                unit.status = "open"
                unit.status_note = ""
                unit.net_reset_done = False
            else:
                unit.status = "open"
                unit.status_note = ""
                unit.net_reset_done = True
            unit.updated_by_id = actor.id

    # Floodlights: North bank on, South off, Covered on
    for code, is_on, mins in (("north", True, 95), ("south", False, 60), ("covered", True, 180)):
        bank = db.get(FloodlightBank, code)
        if bank:
            bank.is_on = is_on
            bank.total_minutes_today = mins
            bank.turned_on_at = now - timedelta(minutes=25) if is_on else None
            bank.updated_by_id = actor.id

    sample_bookings = [
        # Earlier completed sessions
        ("TS-MORN", 8, "N7", "Morning Rovers", "Kiran Rao", "98450-11021", "completed", "captain", ""),
        ("TS-K109", 9, "K1", "Metro Futsal", "Ananya S", "98450-22109", "completed", "captain", ""),
        ("TS-F110", 10, "F11", "Harbour FC", "Daniel Paul", "98450-33041", "completed", "captain", "Full-pitch practice match"),
        ("TS-B160", 16, "B", "Canal Street 5s", "Vikram J", "98450-44012", "completed", "walk_in", ""),
        ("TS-A170", 17, "A", "Eastside Strikers", "Neha Kulkarni", "98450-55018", "playing", "captain", "Requests quick bib pack"),
        ("TS-B170", 17, "B", "Ironworks FC", "Karthik M", "98450-66022", "checked_in", "captain", "Paid at gate"),
        ("TS-K117", 17, "K1", "Redline Six", "Sana Mirza", "98450-77030", "playing", "captain", "Covered futsal"),
        # Current / upcoming prime evening slots
        ("TS-N718", 18, "N7", "Dockyard United", "Arjun V", "98450-88014", "confirmed", "captain", "Midfield divider nets down"),
        ("TS-K218", 18, "K2", "Box Cricket Crew", "Rohit P", "98450-99015", "confirmed", "walk_in", ""),
        ("TS-C190", 19, "C", "Sunset Kickers", "Meera T", "98450-12088", "confirmed", "captain", ""),
        ("TS-F120", 20, "F11", "Port Town XI", "Siddharth G", "98450-45071", "confirmed", "captain", "League friendly — bring whistle"),
        ("TS-K120", 20, "K1", "Night Owls Futsal", "Tara B", "98450-55609", "confirmed", "captain", ""),
        # Released no-show slot to demonstrate live standby claiming!
        ("TS-A18R", 18, "A", "Oldtown Late FC", "Gaurav R", "98450-77800", "no_show", "captain", "Missed 10-min gate check-in"),
        ("TS-C18R", 18, "C", "Bridgeport 5s", "Deepak N", "98450-88901", "released", "captain", "Auto-released after no-show — open on Standby"),
    ]

    created_bookings: dict[str, Booking] = {}
    for code, hour, layout_code, team, captain, phone, status, source, notes in sample_bookings:
        layout = LAYOUT_MAP[layout_code]
        booking = Booking(
            code=code,
            booking_date=target_date,
            slot_hour=hour,
            layout_code=layout.code,
            format_label=layout.format_label,
            team_name=team,
            captain_name=captain,
            captain_phone=phone,
            price_amount=layout.price_amount,
            status=status,
            source=source,
            notes=notes,
            checked_in_at=now - timedelta(minutes=30) if status in {"checked_in", "playing", "completed"} else None,
            started_at=now - timedelta(minutes=22) if status in {"playing", "completed"} else None,
            completed_at=now - timedelta(minutes=5) if status == "completed" else None,
            released_at=now - timedelta(minutes=2) if status in {"no_show", "released"} else None,
        )
        db.add(booking)
        db.flush()
        created_bookings[code] = booking

        if status in ACTIVE_BOOKING_STATUSES:
            for unit_code in layout.units:
                db.add(
                    ZoneLock(
                        booking_date=target_date,
                        slot_hour=hour,
                        unit_code=unit_code,
                        booking_id=booking.id,
                    )
                )

    # Open standby offer for released Pitch C @ 18:00
    released = created_bookings["TS-C18R"]
    db.add(
        StandbyOffer(
            booking_date=target_date,
            slot_hour=18,
            layout_code="C",
            released_from_booking_id=released.id,
            status="open",
            expires_at=now + timedelta(minutes=max(settings.standby_offer_minutes, 10)),
        )
    )

    # Waiting standby walk-in teams
    for hour, layout_code, team, captain, phone in (
        (18, "C", "Greenpark Walk-Ins", "Harish K", "98450-10101"),
        (18, "C", "Station Rd 5s", "Riya M", "98450-20202"),
        (20, "K1", "Late Night Six", "Zoya A", "98450-30303"),
    ):
        db.add(
            StandbyEntry(
                token_hash=hash_token(new_opaque_token()),
                booking_date=target_date,
                slot_hour=hour,
                layout_code=layout_code,
                team_name=team,
                captain_name=captain,
                captain_phone=phone,
                status="waiting",
            )
        )

    # Pending extension request from Covered Court 1 @ 17:00 -> wants 18:00
    db.add(
        ExtensionRequest(
            booking_id=created_bookings["TS-K117"].id,
            requested_slot_hour=18,
            status="pending",
            reason="Match tied 4–4, requesting one more hour on Court 1.",
        )
    )

    # Field incidents
    db.add(
        FieldIncident(
            unit_code="D",
            category="rain",
            note="Corner drain backed up after afternoon shower — marked Wet until brushed dry.",
            resolved=False,
            created_by_id=actor.id,
        )
    )
    db.add(
        FieldIncident(
            unit_code="C",
            category="net",
            note="Pull-out centre divider hook bent during morning 7v7 change — replacement clip on cart.",
            resolved=False,
            created_by_id=actor.id,
        )
    )

    record_audit(
        db,
        target_date,
        "demo_loaded",
        actor.role,
        actor.name,
        "Loaded sample matchday with 14 bookings, 1 wet pitch, 1 standby offer, and 1 extension request.",
    )
    db.commit()
    return {"bookings": len(sample_bookings), "standby_offers": 1, "standby_entries": 3}
