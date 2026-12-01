#!/usr/bin/env bash
# Daily backup of the server database; keeps the newest 14 copies.
# Usage: backup.sh <database> <backup-dir> [name]   (name defaults to today's date)
set -euo pipefail
db="$1"; dir="$2"; name="${3:-$(date +%Y-%m-%d)}"
mkdir -p "$dir"
out="$dir/server-$name.db"
# SQLite online backup: safe while the server is running.
python3 -c 'import sqlite3, sys
src = sqlite3.connect(sys.argv[1]); dst = sqlite3.connect(sys.argv[2])
src.backup(dst); dst.close(); src.close()' "$db" "$out"
ls -1 "$dir"/server-*.db | sort | head -n -14 | while read -r old; do rm -f -- "$old"; done
