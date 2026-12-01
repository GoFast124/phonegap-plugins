#!/usr/bin/env bash
# Install a Tool Tracker unit on Raspberry Pi OS Lite. Run as root from the repo's tool-tracker/ folder.
# Usage: install.sh truck|workshop
set -euo pipefail
kind="${1:?usage: install.sh truck|workshop}"
case "$kind" in truck|workshop) ;; *) echo "kind must be truck or workshop" >&2; exit 1;; esac
apt-get install -y python3-venv gpsd chrony
# The Pi has no clock battery: let chrony set the system clock from GPS via gpsd.
if ! grep -q "refclock SHM 0" /etc/chrony/chrony.conf; then
  echo "refclock SHM 0 refid GPS precision 1e-1 offset 0.1 delay 0.2" >> /etc/chrony/chrony.conf
  echo "makestep 1 -1" >> /etc/chrony/chrony.conf
fi
systemctl restart chrony
python3 -m venv /opt/tooltracker/venv
/opt/tooltracker/venv/bin/pip install '.[pi]'
mkdir -p /var/lib/tooltracker
[ -f /etc/tooltracker.toml ] || install -m 600 deploy/pi/tooltracker.example.toml /etc/tooltracker.toml
install -m 644 "deploy/pi/tooltracker-$kind.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable "tooltracker-$kind"
echo "Edit /etc/tooltracker.toml, point gpsd at the GPS port (/etc/default/gpsd),"
echo "enable the serial port and I2C with raspi-config, then: systemctl start tooltracker-$kind"
