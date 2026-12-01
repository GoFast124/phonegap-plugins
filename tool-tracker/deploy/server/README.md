# Server setup

1. On a small VPS: `python3 -m venv /opt/tooltracker/venv && /opt/tooltracker/venv/bin/pip install './tool-tracker[server]'`
2. Create a `tooltracker` user and `/var/lib/tooltracker` owned by it.
3. Install `tooltracker.service` into `/etc/systemd/system/`, then `systemctl enable --now tooltracker`.
4. Put an HTTPS reverse proxy (e.g. Caddy) in front of `127.0.0.1:8000`. Units send their token over HTTPS only.
5. Set the manager password: `/opt/tooltracker/venv/bin/python -m tooltracker.server.admin --db /var/lib/tooltracker/server.db set-password`
6. Register each unit and copy its token into that Pi's config:
   `... admin --db /var/lib/tooltracker/server.db add-unit truck-1` (also `truck-2`, `truck-3`, `workshop`)
7. Daily backup (cron): `15 2 * * * /opt/tooltracker/deploy/backup.sh /var/lib/tooltracker/server.db /var/backups/tooltracker`
