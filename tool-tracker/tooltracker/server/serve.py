"""ASGI entry point:  uvicorn --factory tooltracker.server.serve:app"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI

from tooltracker.server.api import create_app


def app() -> FastAPI:
    return create_app(Path(os.environ.get("TOOLTRACKER_DB", "/var/lib/tooltracker/server.db")),
                      tz=os.environ.get("TOOLTRACKER_TZ", "Australia/Sydney"))
