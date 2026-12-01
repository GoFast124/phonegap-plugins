"""Server app: the API the Pi units upload to (the manager pages are added by web.py)."""
from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from tooltracker.core.models import Event
from tooltracker.server import db


class EventBatch(BaseModel):
    events: list[dict]


def create_app(db_path: Path) -> FastAPI:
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
            events = [Event.from_json(e) for e in batch.events]
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(422, f"bad event: {exc}") from exc
        if any(e.unit_id != unit_id for e in events):
            raise HTTPException(403, "events must belong to the uploading unit")
        accepted, duplicates = db.insert_events(conn, events)
        return {"accepted": accepted, "duplicates": duplicates}

    @app.get("/api/v1/registry")
    def get_registry(unit_id: str = Depends(unit)) -> dict:
        return {"tags": db.registry(conn)}

    return app
