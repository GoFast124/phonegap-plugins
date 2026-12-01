# Landscaping Tool Tracker: Design

Date: 2026-12-01
Status: Draft for approval

## Intent and the why

A landscaping business with 3 trucks and about 150 tools keeps losing tools
between job sites, and nobody knows where a missing tool is.

The system has two purposes, in this order:

1. **Primary: remind the crew.** Before a truck leaves a site, warn the crew
   that tools they took out have not been put back.
2. **Secondary: help the manager find the tool.** At the end of the day, show
   which tools did not come back, and the site and time they were last in the
   truck.

## Goals

- Detect automatically, with no scanning by the crew, when a tool leaves or
  returns to a truck.
- Warn the crew on the truck when it is about to leave with tools still out.
- Record where (GPS) and when each removal happened.
- Give the manager an end-of-day list of unresolved tools with a map location.
- Show where every tool is believed to be: Workshop, Truck 1/2/3, or
  Unknown / left at a site.

## Non-goals (version 1)

- Live alerts to the manager while the trucks are out (needs cellular).
- Identifying a thief or telling "stolen" from "left on site".
- Per-employee logins or blame. Reports are per truck.
- Maintenance schedules, purchase records, or non-tool inventory.
- Live GPS tracking of individual tools off the truck.
- Cameras (workshop view, or photos at removal alerts). Possible later; RFID
  comes first and shows which gaps a camera would fill. Needs a separate
  device, since the Pi Zero 2 W is too weak for video.

## Anti-goals (a failure even if it technically works)

- Nuisance alerts. If crews get false alarms they will learn to ignore the
  buzzer or unplug it. Normal work (tool out on site, then back in before
  leaving) must stay silent.
- Anything the crew must remember to do during normal work.
- A manager report so noisy that nobody reads it.

## Constraints

- 3 trucks, about 150 tools, mixed metal tools (shovels, saws, trimmers).
- Truck units: Raspberry Pi Zero 2 W (2.4 GHz Wi-Fi only), UHF RFID reader,
  GPS module. The Pi has one easy hardware serial port, so the reader and
  the GPS use one each: one on the GPIO serial port, the other through a
  USB-serial adapter on the micro-USB OTG port (Pi powered via GPIO 5 V).
- **Australian radio rules:** UHF RFID runs on 920-926 MHz with a limit of 4 W
  EIRP (about 36 dBm), to be confirmed against the current ACMA class licence.
  EIRP is reader output plus antenna gain, so reader power is capped in
  software: for a 9 dBi antenna the cap is about 27 dBm. Readers must let the
  frequency be set to 920-926 MHz. Readers must have adjustable power.
- No internet in the truck. Data is stored on the Pi and uploaded over the
  workshop Wi-Fi when the truck is back.
- Pi Zero 2 W has no real-time clock. Time comes from GPS.
- Trucks are metal boxes with mixed gear: RFID reads will be imperfect.
- **Truck reader range must be short (about 1-2 m, covering the truck bed
  only).** A long-range reader (10-20 m) would keep reading tools lying beside
  the truck, so removals would never be detected. Truck readers need
  adjustable output power or a directional antenna.
- **Truck reader**: short range (about 1-2 m), mounted on the truck roof
  pointing down, to minimise side detection.
- **Workshop door reader**: long range, panel antennas either side of the door
  aimed away from parked trucks. UHF tags need panel antennas; a loop antenna
  is for other RFID bands and would not read them. If a truck reader and the
  workshop reader both see a tool, the truck reader wins.
- Advertised read ranges are optimistic; tags on metal read at a fraction of
  the quoted distance. Test with the real tools.

## Approaches considered

| Approach | Verdict |
|---|---|
| QR labels + phone scanning | Free, but depends on crews remembering to scan. Rejected as the main method. |
| Bluetooth tags (AirTag/Tile style) on every tool | Live location, but about $25 each; too expensive for 150 tools. Possible later for a few high-value items. |
| **UHF RFID with a fixed reader in each truck + GPS** (chosen) | Automatic. Detects removal and return without crew action, and tags are cheap. Needs hardware and field tuning. |
| Handheld RFID sweeps | Cheaper hardware, but cannot warn crews at departure or time-stamp removals. Rejected. |

Hosting: **hosted web app** (my call, not discussed), because the manager wants
to check from a phone. A server in the workshop was the alternative.

## Design

### Parts

1. **Truck unit** (one per truck): Pi Zero 2 W, UHF reader and antenna, GPS,
   buzzer, indicator light and small display, acknowledge button, ignition
   sense input.
2. **Workshop door unit**: a Pi (no GPS) with a long-range UHF reader and two
   panel antennas, one each side of the workshop door, pointed away from where
   trucks park. It records tools passing through the door and their direction
   (in or out). A tool's location is inferred: in the workshop after it last
   came in, out after it last went out, and in a truck whenever a truck reader
   sees it. An unresolved incident clears when the tool next comes through the
   door, is read by the room antennas, or is read in any truck.
   **Room antennas** (a second pair on the same reader, or a separate reader)
   cover the inside of the workshop and give the actual contents: a tool read
   there is in the workshop, and a tool the door reader says came in but the
   room never reads is flagged for a check. The door antennas record
   movements; the room antennas confirm what is actually there. Room antennas
   point into the room, away from the parking area.
3. **Server and web app** (hosted): stores tools, sightings and incidents;
   manager web UI.

### Truck unit behaviour

- Read tags about every 2 seconds. Each tool is `IN_TRUCK` while seen.
- If a tool has not been seen for a grace period (default 60 s, tunable) it
  becomes `OUT`. Record the event with the **last-seen time and GPS position**.
- If a tool is seen again, it becomes `IN_TRUCK` and the removal is closed.
- **Departure trigger:** ignition on (preferred), or GPS speed above a small
  threshold if ignition sense is not wired.
- At departure, if any tool is `OUT`: sound the buzzer, show the tool names
  ("Missing: Stihl saw, Shovel 3") and repeat every 30 s until the tool is
  back in the truck, or the crew presses acknowledge. Everything runs on the
  Pi with no connection.
- If the truck leaves anyway, record an **incident**: tool, removal
  time/position, departure time/position, truck.
- Tag-to-name mapping is stored on the Pi so it can show names. It is synced
  from the server whenever the truck is in the workshop.

### Edge rules (my calls)

- A tool that goes out of view while the truck's last good GPS fix is inside the
  workshop zone (default: 75 m around configured workshop coordinates) counts
  as **unloaded**, not removed. Unloading at day's end never alerts next
  morning.
- "The truck leaves" means it moves more than 150 m from where it was when the
  ignition went on, with tools still out.
- A tool that goes out after the ignition is already on (taken out in the last
  minute, or while the engine idles) is warned about as soon as the truck starts
  moving (over 25 m or above 8 km/h), so idling at a site stays quiet.
- The workshop room reader reports a tool when it arrives, not continuously,
  and a tool moved into another truck clears its "left behind" entry.
- A tool already reported as an incident is not warned about again at later
  departures. It is tracked again once it is read again.
- With no current GPS fix, events use the last good fix. Which tools are out is
  saved to disk, so a restart or power cut does not forget missing tools.
- Events are marked when the Pi's clock has not yet synced from GPS.

### Data upload

- Store-and-forward: sightings, removals, departures and incidents are saved
  to a local SQLite database as they happen, so a power cut loses nothing.
- When the truck joins the workshop Wi-Fi, upload to the server over HTTPS with
  a per-truck token. Uploads are safe to repeat (idempotent).

### Server and manager web app

- **Today screen:** unresolved incidents, each with tool name, truck, last
  seen time and a map pin.
- **Tool list:** every tool with its current location (Workshop / Truck N /
  Unknown), and last seen time.
- **Add a tool:** hold the new tag near the workshop reader, then give it a
  name.
- An incident clears when the tool is next read at the workshop or in any
  truck.
- Single manager login (no employee accounts in version 1).

## Decisions

The user decided:
- Fixed readers in each truck, with GPS recorded at removal.
- Raspberry Pi Zero 2 W in each truck; upload over the workshop internet.
- The truck warns the crew; the manager only learns at end of day.

My calls (please confirm or change):
- Hosted web app rather than a workshop server.
- Alert by buzzer, light and small display listing tool names, with an
  acknowledge button.
- Ignition sense as the departure trigger, GPS speed as the fallback.
- A workshop reader, so the workshop is a tracked location.
- Reports are per truck, not per employee.
- Default thresholds: 60 s grace period, 30 s alert repeat.

## Left to the builder

- Choosing the exact UHF reader module (must have adjustable power), antenna and on-metal tag types.
- Antenna placement in a truck, and a field test that tunes the grace period
  and read reliability before relying on the alerts.
- Power wiring and safe shutdown on the truck's 12V supply.
- Reader-specific integration (depends on the reader model bought).
- Buying: order one single-port reader, one 4-port reader and 5 anti-metal tags
  as samples, and bench-test on real tools before ordering for every truck.
  Orange Pi boards were considered and rejected: little saving, and the Pi
  libraries are written for the Raspberry Pi.

## Tech stack (my calls)

- **Pi (trucks and workshop):** Python 3; `pyserial` or the reader's own
  library; `gpsd` for GPS and clock; `gpiozero` for buzzer, button and ignition
  sense; `luma.oled` for the display; SQLite for local storage; `requests` for
  HTTPS upload; a `systemd` service that starts on boot.
- **Server:** Python with FastAPI; SQLite (switch to Postgres if it outgrows
  it); server-rendered pages with Jinja and HTMX; Leaflet with OpenStreetMap
  for maps; a single manager login; one small hosted app or VPS with daily
  database backups.
- One Python codebase shares models and rules between the Pi and the server.
