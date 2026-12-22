from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import WebSocket


class LiveHub:
    """In-memory WebSocket broadcaster grouped by booking date."""

    def __init__(self) -> None:
        self._channels: dict[str, set[WebSocket]] = defaultdict(set)
        self._global: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, booking_date: str | None) -> None:
        await ws.accept()
        async with self._lock:
            if booking_date:
                self._channels[booking_date].add(ws)
            else:
                self._global.add(ws)

    async def disconnect(self, ws: WebSocket, booking_date: str | None) -> None:
        async with self._lock:
            if booking_date and booking_date in self._channels:
                self._channels[booking_date].discard(ws)
                if not self._channels[booking_date]:
                    del self._channels[booking_date]
            self._global.discard(ws)

    async def broadcast(self, booking_date: str | None, event_type: str, payload: dict | None = None) -> None:
        message = {
            "type": event_type,
            "date": booking_date,
            "payload": payload or {},
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        async with self._lock:
            targets = set(self._global)
            if booking_date:
                targets.update(self._channels.get(booking_date, set()))
            else:
                for channel in self._channels.values():
                    targets.update(channel)

        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)

        if dead:
            async with self._lock:
                for ws in dead:
                    self._global.discard(ws)
                    for channel in list(self._channels.values()):
                        channel.discard(ws)


live_hub = LiveHub()
