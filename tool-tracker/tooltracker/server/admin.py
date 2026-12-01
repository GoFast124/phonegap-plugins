"""Admin commands.

    python -m tooltracker.server.admin --db server.db add-unit truck-1
    python -m tooltracker.server.admin --db server.db set-password
"""
from __future__ import annotations

import argparse
import getpass
from pathlib import Path

from tooltracker.server import db
from tooltracker.server.auth import hash_password


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="tooltracker-admin")
    ap.add_argument("--db", type=Path, default=Path("server.db"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add-unit", help="register a Pi unit and print its token")
    add.add_argument("unit_id")
    pw = sub.add_parser("set-password", help="set the manager login password")
    pw.add_argument("--password", help="omit to be prompted")
    args = ap.parse_args(argv)
    conn = db.connect(args.db)
    if args.cmd == "add-unit":
        print(db.add_unit(conn, args.unit_id))
    elif args.cmd == "set-password":
        password = args.password or getpass.getpass("New manager password: ")
        if len(password) < 8:
            raise SystemExit("password must be at least 8 characters")
        db.set_setting(conn, "manager_password", hash_password(password))


if __name__ == "__main__":
    main()
