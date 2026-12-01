"""Admin commands.

    python -m tooltracker.server.admin --db server.db add-unit truck-1
"""
from __future__ import annotations

import argparse
from pathlib import Path

from tooltracker.server import db


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="tooltracker-admin")
    ap.add_argument("--db", type=Path, default=Path("server.db"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add-unit", help="register a Pi unit and print its token")
    add.add_argument("unit_id")
    args = ap.parse_args(argv)
    conn = db.connect(args.db)
    if args.cmd == "add-unit":
        print(db.add_unit(conn, args.unit_id))


if __name__ == "__main__":
    main()
