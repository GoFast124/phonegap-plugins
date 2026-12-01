"""Manager pages: today's left-behind tools, the tool list, and adding tools."""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from tooltracker.server import db
from tooltracker.server.auth import verify_password
from tooltracker.server.locator import check_list, locate, open_incidents

ENROL_WINDOW = timedelta(minutes=10)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _session_secret(conn: sqlite3.Connection) -> str:
    secret = db.get_setting(conn, "session_secret")
    if secret is None:
        secret = secrets.token_urlsafe(32)
        db.set_setting(conn, "session_secret", secret)
    return secret


def add_web_routes(app: FastAPI, conn: sqlite3.Connection, tz: ZoneInfo,
                   clock: Callable[[], datetime]) -> None:
    app.add_middleware(SessionMiddleware, secret_key=_session_secret(conn),
                       same_site="strict", max_age=30 * 24 * 3600)

    def fmt(d: datetime | None) -> str:
        return d.astimezone(tz).strftime("%d %b %H:%M") if d else ""

    def render(request: Request, name: str, status: int = 200, **ctx) -> HTMLResponse:
        return templates.TemplateResponse(request, name, {"fmt": fmt, **ctx}, status_code=status)

    def logged_in(request: Request) -> bool:
        return request.session.get("user") == "manager"

    def to_login() -> Response:
        return RedirectResponse("/login", status_code=303)

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request):
        return render(request, "login.html")

    @app.post("/login")
    def login(request: Request, password: str = Form("")):
        stored = db.get_setting(conn, "manager_password")
        if stored is None or not verify_password(password, stored):
            return render(request, "login.html", status=401, error="Wrong password")
        request.session["user"] = "manager"
        return RedirectResponse("/", status_code=303)

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return to_login()

    @app.get("/", response_class=HTMLResponse)
    def today(request: Request):
        if not logged_in(request):
            return to_login()
        names = db.registry(conn)
        return render(request, "today.html", names=names, incidents=open_incidents(conn),
                      checks=check_list(conn, clock()))

    @app.get("/tools", response_class=HTMLResponse)
    def tools(request: Request):
        if not logged_in(request):
            return to_login()
        rows = sorted(((name, tag, locate(conn, tag)) for tag, name in db.registry(conn).items()),
                      key=lambda r: r[0].lower())
        return render(request, "tools.html", rows=rows)

    def unregistered_recent() -> list[tuple[str, str]]:
        since = (clock() - ENROL_WINDOW).isoformat()
        rows = conn.execute(
            """SELECT tag_id, MAX(at) AS last FROM events
               WHERE at >= ? AND tag_id NOT IN (SELECT tag_id FROM tools)
               GROUP BY tag_id ORDER BY last DESC""", (since,))
        return [(r["tag_id"], r["last"]) for r in rows]

    @app.get("/tools/add", response_class=HTMLResponse)
    def add_form(request: Request):
        if not logged_in(request):
            return to_login()
        tags = [(t, datetime.fromisoformat(last)) for t, last in unregistered_recent()]
        return render(request, "add.html", tags=tags)

    @app.post("/tools/add")
    def add_tool(request: Request, tag_id: str = Form(...), name: str = Form("")):
        if not logged_in(request):
            return to_login()
        name, tag_id = name.strip(), tag_id.strip()
        if not name or not tag_id:
            tags = [(t, datetime.fromisoformat(last)) for t, last in unregistered_recent()]
            return render(request, "add.html", status=400, tags=tags,
                          error="Give the tool a name")
        db.add_tool(conn, tag_id, name[:60])
        return RedirectResponse("/tools", status_code=303)
