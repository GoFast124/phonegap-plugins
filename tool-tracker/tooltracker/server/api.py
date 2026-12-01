"""Server app: the API the Pi units upload to (the manager pages are added by web.py)."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from tooltracker.core.models import Event, Position
from tooltracker.server import db


def _utc(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    if d.tzinfo is None or d.utcoffset() is None:
        raise ValueError("timestamps must include a UTC offset")
    return d.astimezone(timezone.utc)


def _pos_utc(p: Position | None) -> Position | None:
    return replace(p, fix_at=_utc(p.fix_at)) if p else None


def _to_utc(e: Event) -> Event:
    """All stored times are UTC, so they compare and sort correctly."""
    return replace(e, at=_utc(e.at), departed_at=_utc(e.departed_at),
                   position=_pos_utc(e.position), departed_position=_pos_utc(e.departed_position))


class EventBatch(BaseModel):
    events: list[dict]


def create_app(db_path: Path, tz: str = "Australia/Sydney",
               clock: Callable[[], datetime] | None = None) -> FastAPI:
    app = FastAPI(title="Tool Tracker")
    conn = db.connect(db_path)
    app.state.conn = conn

    def unit(authorization: str | None = Header(default=None)) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "missing token")
        unit_id = db.unit_for_token(conn, authorization.removeprefix("Bearer "))
        if unit_id is None:
            raise HTTPException(401, "invalid token")
        return unit_id

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/api/v1/events")
    def post_events(batch: EventBatch, unit_id: str = Depends(unit)) -> dict:
        try:
            events = [_to_utc(Event.from_json(e)) for e in batch.events]
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(422, f"bad event: {exc}") from exc
        if any(e.unit_id != unit_id for e in events):
            raise HTTPException(403, "events must belong to the uploading unit")
        accepted, duplicates = db.insert_events(conn, events)
        return {"accepted": accepted, "duplicates": duplicates}

    @app.get("/api/v1/registry")
    def get_registry(unit_id: str = Depends(unit)) -> dict:
        return {"tags": db.registry(conn)}

    from tooltracker.server.web import add_web_routes
    add_web_routes(app, conn, ZoneInfo(tz), clock or (lambda: datetime.now(timezone.utc)))
    return app
