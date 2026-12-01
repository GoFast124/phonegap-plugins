# Tool Tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Truck-mounted RFID units warn the crew before a truck leaves with tools still out, and a hosted web app shows the manager what was left where.

**Architecture:** One Python package, `tooltracker`. Pure logic (`core/`) is shared by the Pi units (`pi/`) and the server (`server/`). Hardware sits behind small interfaces with fakes, so all logic is tested without hardware. Pis store events in SQLite and upload them to the server over HTTPS when it is reachable.

**Tech Stack:** Python 3.11; Pi: pyserial, gpsd-py3, gpiozero, luma.oled, requests, SQLite, systemd. Server: FastAPI, Jinja2, HTMX, Leaflet/OpenStreetMap, SQLite. Tests: pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-tool-tracker-design.md`

## Global Constraints

- Pi Zero 2 W: 2.4 GHz Wi-Fi only, no real-time clock (time comes from GPS). Reader and GPS use separate serial ports (GPIO UART and a USB-serial adapter).
- Australian UHF band 920-926 MHz; limit 4 W EIRP (36 dBm); reader power must never exceed `36 - antenna_gain_dbi + cable_loss_db`.
- Truck reader range about 1-2 m; workshop door reader long range; tag-to-name map synced to the Pi in the workshop.
- Defaults: grace period 60 s, alert repeat 30 s, workshop zone 75 m, "leaves" = 150 m, departure GPS speed fallback 8 km/h, room antennas re-report a tool at most every 300 s, door pass debounce 10 s.
- Pi stores everything locally (SQLite) and uploads when the server is reachable; uploads are idempotent.
- Hosted server, SQLite, single manager login, reports per truck (no employee accounts).
- All timestamps are timezone-aware UTC.
- Cameras, live alerts and theft attribution are out of scope.

## Review Focus

1. Unloading tools at the workshop must not alert next morning (Task 2).
2. A tool already reported lost must not alert at every later departure (Task 3).
3. No GPS fix at removal or departure must not crash; the last good fix is used and a missing fix is shown as such (Tasks 2, 3).
4. Power cut mid-day: events and which tools are out survive a restart (Tasks 4, 6).
5. A retried or repeated upload must not duplicate events or incidents (Tasks 7, 10).

## File Structure

```
tool-tracker/
  pyproject.toml
  tooltracker/
    core/   models.py config.py geo.py engine.py departure.py door.py
    pi/     store.py reader.py gps.py io.py diagnose.py truck_main.py workshop_main.py sync.py
    server/ db.py api.py locator.py auth.py admin.py web.py templates/
  tests/    (mirrors the package)
  deploy/   backup.sh pi/*.service pi/install.sh server/tooltracker.service
  docs/field-test.md
```

---

### Task 1: Scaffold, models, config, geo

**Files:** Create `tool-tracker/pyproject.toml`, `tooltracker/core/{models,config,geo}.py`, `tests/core/test_models.py`, `tests/core/test_geo.py`

**Interfaces:**
- Produces `core/models.py`: `EventKind(str, Enum)` with `ENTERED, REMOVED, UNLOADED, INCIDENT, DOOR_IN, DOOR_OUT, ROOM_SEEN`; `Position(lat: float, lon: float, fix_at: datetime, speed_kmh: float | None = None)`; `Sighting(tag_id: str, antenna: str, seen_at: datetime, rssi: float | None = None)`; `Event(event_id: str, unit_id: str, kind: EventKind, tag_id: str, at: datetime, position: Position | None = None, departed_at: datetime | None = None, departed_position: Position | None = None, clock_synced: bool = True)` with `to_json() -> dict` and `Event.from_json(d: dict) -> Event`.
- Produces `core/config.py`: `Config` dataclass holding every default in Global Constraints (`grace_s, alert_repeat_s, workshop_radius_m, leave_distance_m, speed_kmh, room_interval_s, door_debounce_s`) plus `workshop_lat, workshop_lon, unit_id, server_url, token, reader_power_dbm, antenna_gain_dbi, cable_loss_db, reader_port, gps_port, band_mhz=(920, 926)`; `load_config(path: Path | None) -> Config` (TOML, missing keys use defaults).
- Produces `core/geo.py`: `distance_m(a: Position, b: Position) -> float` (haversine); `in_zone(p: Position, lat: float, lon: float, radius_m: float) -> bool`.

- [ ] **Step 1: Write failing tests**
```python
def test_event_json_roundtrip_preserves_positions_and_departure():
    assert Event.from_json(ev.to_json()) == ev
def test_load_config_defaults(): assert load_config(None).grace_s == 60 and load_config(None).alert_repeat_s == 30
def test_load_config_overrides(tmp_path): # file with grace_s = 90
    assert load_config(f).grace_s == 90
def test_distance_m_known_pair(): assert 110 < distance_m(P(0,0), P(0.001,0)) < 112
def test_in_zone(): assert in_zone(P(0,0.0001),0,0,75) and not in_zone(P(0,0.001),0,0,75)
```
- [ ] **Step 2:** Run `cd tool-tracker && pytest -q` — Expected: FAIL (modules missing).
- [ ] **Step 3:** Implement the interfaces; `pyproject.toml` declares the package, `pytest`, and optional extras `pi` and `server` for the dependencies in Tech Stack.
- [ ] **Step 4:** Run `pytest -q` — Expected: all pass.
- [ ] **Step 5:** Commit `feat: scaffold, models, config, geo`.

### Task 2: Truck engine (in/out tracking)

**Files:** Create `tooltracker/core/engine.py`, `tests/core/test_engine.py`

**Interfaces:**
- Consumes: `Config`, `Event`, `EventKind`, `Position`, `in_zone`.
- Produces: `TruckEngine(truck_id: str, config: Config)` with `set_registry(tags: set[str]) -> None`; `observe(tags_seen: set[str], now: datetime, position: Position | None) -> list[Event]`; `out_tags() -> set[str]` (excludes lost); `removal_of(tag_id: str) -> tuple[datetime, Position | None] | None`; `mark_lost(tag_ids: set[str]) -> None`; `snapshot() -> EngineState`; `restore(state: EngineState, now: datetime) -> None`. `EngineState` is a JSON-serializable dataclass holding last-seen times, out and lost tags.

- [ ] **Step 1: Write failing tests** (`T0` = a fixed UTC time; `SITE` = position at least 500 m from the workshop; `HOME` = inside the zone)
```python
def test_first_sighting_emits_entered(): assert kinds(eng.observe({"A"}, T0, SITE)) == [ENTERED]
def test_unseen_59s_stays_in_truck(): eng.observe({"A"},T0,SITE); assert eng.observe(set(),T0+59s,SITE)==[] and eng.out_tags()==set()
def test_unseen_61s_emits_removed_with_last_seen_time_and_position():
    # A seen at T0 at P1; at T0+61 at P2 -> REMOVED, at == T0, position == P1, out_tags() == {"A"}
def test_reseen_emits_entered_and_clears_out()
def test_removal_inside_workshop_zone_is_unloaded_not_out():  # last fix HOME
    # kind == UNLOADED and out_tags() == set()
def test_unregistered_tag_is_ignored()
def test_position_none_uses_last_good_fix():  # removal event position == earlier fix
def test_never_any_fix_gives_position_none_without_error()
def test_mark_lost_excludes_from_out_tags_and_reseen_reenters()
def test_restore_keeps_out_tags_and_gives_in_truck_tags_fresh_grace():
    # restore(state, now) then observe(set(), now+30s) emits no REMOVED for tags that were in the truck
```
- [ ] **Step 2:** Run `pytest tests/core/test_engine.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement `TruckEngine`. Keep the last good `Position` and per tag the last-seen time and the position at that time. A tag becomes out when unseen for more than `grace_s`; zone check uses the last good fix at last-seen time.
- [ ] **Step 4:** Run the tests — Expected: PASS.
- [ ] **Step 5:** Commit `feat: truck engine`.

### Task 3: Departure monitor (alerts and incidents)

**Files:** Create `tooltracker/core/departure.py`, `tests/core/test_departure.py`

**Interfaces:**
- Consumes: `TruckEngine` (`out_tags`, `removal_of`, `mark_lost`), `Config`, `Position`, `distance_m`.
- Produces: `DepartureMonitor(engine: TruckEngine, config: Config)`; `update(now: datetime, position: Position | None, ignition: bool | None, acked: bool) -> DepartureStatus`; `DepartureStatus(sound: bool, missing: list[str], incidents: list[Event])` where `missing` are tag ids.
- Trigger: ignition turning on, or if `ignition is None`, `position.speed_kmh >= config.speed_kmh`. Alert while tools are out: `sound` is true at trigger, then every `alert_repeat_s`, until the tools are back, `acked`, or the incident is raised. Incident: truck moves more than `leave_distance_m` from the trigger position with tools out; one `INCIDENT` event per tool (`at`/`position` = removal, `departed_at`/`departed_position` = now); then `engine.mark_lost`.

- [ ] **Step 1: Write failing tests**
```python
def test_ignition_on_with_tool_out_sounds_then_repeats_every_30s():  # t0 True, +29s False, +30s True
def test_ack_silences_buzzer_but_incident_still_raised_when_truck_leaves()
def test_tool_returned_before_leaving_clears_alert_and_no_incident()
def test_moving_over_150m_emits_one_incident_per_tool_with_removal_and_departure_fields()
def test_lost_tool_not_alerted_or_reported_again_at_next_departure():   # Review 2
def test_speed_fallback_when_ignition_none():  # 9 km/h triggers, 7 km/h does not
def test_no_gps_fix_at_departure_still_alerts_and_incident_has_no_departed_position():  # Review 3
def test_nothing_out_means_no_sound_no_incident()
```
- [ ] **Step 2:** Run `pytest tests/core/test_departure.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement `DepartureMonitor`. Without a fix, distance cannot be measured, so the incident is raised when the speed (or ignition) shows the truck is moving for 60 s.
- [ ] **Step 4:** Run the tests — Expected: PASS.
- [ ] **Step 5:** Commit `feat: departure monitor`.

### Task 4: Pi local store

**Files:** Create `tooltracker/pi/store.py`, `tests/pi/test_store.py`

**Interfaces:**
- Consumes: `Event`, `EngineState`.
- Produces: `Store(path: Path)` with `add_events(events: list[Event]) -> None`; `pending(limit: int = 100) -> list[Event]` (oldest first); `mark_sent(event_ids: list[str]) -> None`; `save_state(state: EngineState) -> None`; `load_state() -> EngineState | None`; `save_registry(tags: dict[str, str]) -> None`; `load_registry() -> dict[str, str]`.

- [ ] **Step 1: Write failing tests**
```python
def test_pending_returns_oldest_first_and_respects_limit()
def test_mark_sent_hides_events_from_pending()
def test_events_survive_reopen_without_close():  # Review 4: new Store(path) sees them
def test_state_roundtrip_and_none_when_empty()
def test_registry_roundtrip_replaces_previous()
```
- [ ] **Step 2:** Run `pytest tests/pi/test_store.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement with SQLite in WAL mode and `synchronous=FULL`, committing every write.
- [ ] **Step 4:** Run the tests — Expected: PASS.
- [ ] **Step 5:** Commit `feat: pi local store`.

### Task 5: Hardware adapters and diagnose tool

**Files:** Create `tooltracker/pi/{reader,gps,io,diagnose}.py`, `tests/pi/test_diagnose.py`, `tests/pi/test_fakes.py`

**Interfaces:**
- Produces `reader.py`: `RfidReader` Protocol with `read_round() -> list[Sighting]`; `FakeReader(rounds: list[list[Sighting]])`; `max_power_dbm(antenna_gain_dbi: float, cable_loss_db: float = 0.0, max_eirp_dbm: float = 36.0) -> float`; `SerialUhfReader(port: str, power_dbm: int, band_mhz: tuple[int, int])` raising `ValueError` if `power_dbm` exceeds `max_power_dbm(...)` for the configured antenna.
- Produces `gps.py`: `GpsSource` Protocol with `latest() -> Position | None` and `has_time() -> bool`; `FakeGps`; `GpsdSource` (gpsd-py3).
- Produces `io.py`: `Ignition.is_on() -> bool | None`, `AckButton.pressed() -> bool`, `Alerter.sound(names: list[str]) -> None`, `Alerter.clear() -> None`; fakes `FakeIgnition`, `FakeAckButton`, `FakeAlerter` (records calls); real `GpioIgnition`, `GpioAckButton`, `OledAlerter` (gpiozero buzzer + LED, luma.oled display).
- Produces `diagnose.py`: `summarize(rounds: list[list[Sighting]]) -> dict[str, TagStats]` (`TagStats(reads: int, mean_rssi: float | None)`); `python -m tooltracker.pi.diagnose --port ... --seconds N` prints per-tag reads and mean RSSI for range tuning.

- [ ] **Step 1: Write failing tests**
```python
def test_max_power_dbm_9dbi_antenna_is_27(): assert max_power_dbm(9.0) == 27.0
def test_reader_rejects_power_over_eirp_limit(): # power 30 with a 9 dBi antenna -> ValueError
def test_summarize_counts_reads_and_mean_rssi()
def test_fake_reader_returns_scripted_rounds_then_empty()
def test_fake_alerter_records_sound_and_clear()
```
- [ ] **Step 2:** Run `pytest tests/pi -v` — Expected: FAIL.
- [ ] **Step 3:** Implement the protocols, fakes and `summarize`. Implement `SerialUhfReader.read_round` for the reader model that was bought, using its protocol document, with `power_dbm` setting its output power and `band_mhz` limiting the frequencies (920-926 MHz). Hardware imports are lazy so tests run on any machine.
- [ ] **Step 4:** Run the tests — Expected: PASS. On the bench with the real reader, run `diagnose` and confirm tags are read.
- [ ] **Step 5:** Commit `feat: hardware adapters and diagnose tool`.

### Task 6: Truck main loop

**Files:** Create `tooltracker/pi/truck_main.py`, `tests/pi/test_truck_loop.py`

**Interfaces:**
- Consumes: Tasks 2-5.
- Produces: `run_truck(config: Config, reader: RfidReader, gps: GpsSource, ignition: Ignition, button: AckButton, alerter: Alerter, store: Store, clock: Callable[[], datetime], sleep: Callable[[float], None], max_rounds: int | None = None) -> None`; `main()` builds the real hardware from `Config` and calls it. Each round: read, `observe`, `update`, store events and engine state, drive the alerter (names come from the stored registry). Events get `clock_synced = gps.has_time()`.

- [ ] **Step 1: Write failing tests** (all with fakes and a fake clock)
```python
def test_loop_records_entered_removed_alert_and_incident():  # scenario: tool seen, vanishes 61 s, ignition on, truck moves 200 m
    # store has ENTERED, REMOVED, INCIDENT; alerter.sound called with the tool's name; later alerter.clear
def test_loop_restart_keeps_out_tags():  # Review 4: second run_truck on same store still warns
def test_events_marked_unsynced_until_gps_has_time()
def test_loop_survives_reader_returning_nothing_and_gps_none()
```
- [ ] **Step 2:** Run `pytest tests/pi/test_truck_loop.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement `run_truck` and `main`.
- [ ] **Step 4:** Run the tests — Expected: PASS.
- [ ] **Step 5:** Commit `feat: truck main loop`.

### Task 7: Server database and ingest API

**Files:** Create `tooltracker/server/{db,api,admin}.py`, `tests/server/test_api.py`

**Interfaces:**
- Produces `db.py`: `connect(path: Path) -> sqlite3.Connection` (creates tables `tools(tag_id PK, name)`, `units(unit_id PK, token_hash)`, `events(event_id PK, unit_id, kind, tag_id, at, lat, lon, fix_at, speed, departed_at, dep_lat, dep_lon, dep_fix_at, clock_synced)`).
- Produces `api.py`: `create_app(db_path: Path) -> FastAPI` with `POST /api/v1/events` (Bearer token; body `{"events": [Event JSON]}`; returns `{"accepted": int, "duplicates": int}`), `GET /api/v1/registry` (returns `{"tags": {tag_id: name}}`), `GET /health`.
- Produces `admin.py`: `python -m tooltracker.server.admin add-unit <unit_id>` prints a new token; `set-password` (Task 11).

- [ ] **Step 1: Write failing tests**
```python
def test_post_events_requires_valid_token():  # 401
def test_duplicate_event_ids_are_counted_not_stored_twice():  # Review 5: post twice -> second {"accepted":0,"duplicates":n}; row count unchanged
def test_event_roundtrip_preserves_position_and_departure_fields()
def test_registry_returns_tag_names()
def test_unit_id_in_events_must_match_token_owner():  # else 403
```
- [ ] **Step 2:** Run `pytest tests/server/test_api.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement; store token hashes (SHA-256), insert events with `INSERT OR IGNORE`.
- [ ] **Step 4:** Run the tests — Expected: PASS.
- [ ] **Step 5:** Commit `feat: server database and ingest API`.

### Task 8: Locator, open incidents and check list

**Files:** Create `tooltracker/server/locator.py`, `tests/server/test_locator.py`

**Interfaces:**
- Consumes: Task 7 tables.
- Produces: `Location(kind: str, unit_id: str | None, since: datetime, position: Position | None)` with `kind` in `"workshop" | "truck" | "unknown"`; `locate(conn, tag_id: str) -> Location | None`; `open_incidents(conn) -> list[Event]` (INCIDENT events with no later `ENTERED`, `DOOR_IN` or `ROOM_SEEN` for the same tag after `departed_at`); `check_list(conn, now: datetime) -> list[str]` (tags whose latest event is `DOOR_IN` older than 30 min with no `ROOM_SEEN` since).
- Rules: latest event wins; `ENTERED` is truck, `REMOVED`/`DOOR_OUT`/`INCIDENT` is unknown (position kept), `DOOR_IN`/`ROOM_SEEN`/`UNLOADED` is workshop; events within 120 s of the latest prefer the truck.

- [ ] **Step 1: Write failing tests**
```python
def test_entered_means_truck(); def test_removed_means_unknown_with_last_position()
def test_door_in_workshop_door_out_unknown(); def test_unloaded_means_workshop()
def test_truck_wins_when_room_sees_tool_within_120s_of_truck_entered()
def test_room_seen_121s_after_entered_means_workshop()
def test_open_incidents_clear_on_later_entered_door_in_or_room_seen()
def test_check_list_flags_door_in_without_room_seen_after_30min_only()
```
- [ ] **Step 2:** Run `pytest tests/server/test_locator.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement as SQL queries plus the rules above.
- [ ] **Step 4:** Run the tests — Expected: PASS.
- [ ] **Step 5:** Commit `feat: locator and incidents`.

### Task 9: Workshop unit (door direction and room scan)

**Files:** Create `tooltracker/core/door.py`, `tooltracker/pi/workshop_main.py`, `tests/core/test_door.py`, `tests/pi/test_workshop_loop.py`

**Interfaces:**
- Consumes: `Sighting`, `Event`, `Config`, Task 5 adapters, Task 4 `Store`.
- Produces `core/door.py`: `DoorDirectionDetector(unit_id: str, config: Config, window_s: float = 5)` with `observe(sightings: list[Sighting], now: datetime) -> list[Event]`; antennas named `door_outer` and `door_inner`: outer then inner within the window gives `DOOR_IN`, inner then outer gives `DOOR_OUT`, one event per tag per pass (debounced by `door_debounce_s`). `RoomScanner(unit_id: str, config: Config)` with `observe(sightings, now) -> list[Event]`: `ROOM_SEEN` for antennas starting `room_`, at most once per `room_interval_s` per tag. Neither filters by registry (the server lists unregistered tags for enrolment).
- Produces `workshop_main.py`: `run_workshop(config, reader, store, clock, sleep, max_rounds=None) -> None`; `main()`.

- [ ] **Step 1: Write failing tests**
```python
def test_outer_then_inner_is_door_in(); def test_inner_then_outer_is_door_out()
def test_single_antenna_only_emits_nothing()
def test_two_tags_in_same_pass_each_get_one_event()
def test_repeat_reads_within_debounce_emit_once()
def test_room_scanner_throttles_to_once_per_300s_per_tag()
def test_workshop_loop_stores_events_from_fake_reader()
```
- [ ] **Step 2:** Run `pytest tests/core/test_door.py tests/pi/test_workshop_loop.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement the two classes and the loop.
- [ ] **Step 4:** Run the tests — Expected: PASS.
- [ ] **Step 5:** Commit `feat: workshop unit`.

### Task 10: Pi sync client

**Files:** Create `tooltracker/pi/sync.py`, modify `truck_main.py` and `workshop_main.py`, `tests/pi/test_sync.py`

**Interfaces:**
- Consumes: Task 4 `Store`, Task 7 API (tests use its app through Starlette's `TestClient` as `session`).
- Produces: `Syncer(store: Store, base_url: str, token: str, session, batch: int = 100)`; `run_once() -> SyncResult(reachable: bool, sent: int)`. It checks `GET /health` (3 s timeout), pulls the registry into the store, then pushes pending events in batches, marking a batch sent only after a 200 response. Both mains call `run_once()` every 60 s and give the truck engine the new registry (`engine.set_registry`).

- [ ] **Step 1: Write failing tests**
```python
def test_run_once_uploads_pending_and_marks_sent()
def test_registry_pulled_into_store()
def test_unreachable_server_leaves_events_pending():  # session raises ConnectionError -> reachable False
def test_failure_on_second_batch_keeps_it_pending_and_rerun_creates_no_duplicates():  # Review 5
```
- [ ] **Step 2:** Run `pytest tests/pi/test_sync.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement `Syncer`; wire it into both mains with an interval check.
- [ ] **Step 4:** Run `pytest -q` — Expected: all pass.
- [ ] **Step 5:** Commit `feat: pi sync client`.

### Task 11: Manager web app

**Files:** Create `tooltracker/server/{auth,web}.py`, `tooltracker/server/templates/{base,login,today,tools,add}.html`, `tests/server/test_web.py`; modify `api.py` to mount the web routes and `admin.py` for `set-password`.

**Interfaces:**
- Consumes: Tasks 7-8.
- Produces: `auth.py`: `hash_password(pw: str) -> str` (scrypt, `salt$hash`), `verify_password(pw: str, stored: str) -> bool`. Routes: `POST /login` (session cookie), `GET /` (today: open incidents, then check list, each incident shows tool name, truck, removal time, departure time, a Leaflet pin, and "no GPS fix" when there is none), `GET /tools` (every tool with its location text), `GET /tools/add` (unregistered tags read in the last 10 minutes) and `POST /tools/add` (tag id and name). All except `/login` and `/health` require login.

- [ ] **Step 1: Write failing tests**
```python
def test_pages_redirect_to_login_when_anonymous(); def test_wrong_password_rejected()
def test_today_lists_open_incident_with_name_truck_times_and_pin_coordinates()
def test_today_shows_no_gps_fix_when_position_missing()
def test_tools_page_shows_location_text_per_tool()
def test_add_tool_lists_recent_unregistered_tags_and_post_registers_name()
def test_resolved_incident_not_listed()
```
- [ ] **Step 2:** Run `pytest tests/server/test_web.py -v` — Expected: FAIL.
- [ ] **Step 3:** Implement the routes with server-rendered pages (Jinja and HTMX); load Leaflet from a CDN; the page works on a phone.
- [ ] **Step 4:** Run `pytest -q` — Expected: all pass.
- [ ] **Step 5:** Commit `feat: manager web app`.

### Task 12: Deployment and field test

**Files:** Create `deploy/backup.sh`, `deploy/server/tooltracker.service`, `deploy/pi/{tooltracker-truck,tooltracker-workshop}.service`, `deploy/pi/install.sh`, `docs/field-test.md`, `tests/test_backup.py`

- [ ] **Step 1: Write failing test**
```python
def test_backup_script_makes_openable_copy_and_keeps_14(tmp_path):  # run backup.sh 16 times with a dated name; 14 files remain; copy opens in sqlite3
```
- [ ] **Step 2:** Run `pytest tests/test_backup.py -v` — Expected: FAIL.
- [ ] **Step 3:** Write `backup.sh` (`sqlite3 .backup`, keep the newest 14), systemd units (uvicorn for the server; both Pi services restart on failure and start on boot), `install.sh` (installs the `pi` extra, copies config and units), and `docs/field-test.md` with: truck reader read-range test per tool type on the roof mount, set `grace_s` and reader power from the results (never above the EIRP cap); buy the sample reader, antenna and 5 tags first and bench-test them on real tools; workshop door antennas aimed away from parking, with a truck parked at the nearest spot; 12V power and safe-shutdown wiring; a day-long trial with fake "lost tool" runs before relying on it.
- [ ] **Step 4:** Run `pytest -q` — Expected: all pass.
- [ ] **Step 5:** Commit `feat: deployment and field test guide`.

---

## Self-review notes

- Every spec section maps to a task: truck behaviour (2, 3, 6), workshop door and room (9), upload (4, 10), server and manager app (7, 8, 11), decisions and edge rules (2, 3), deployment and range tuning (5, 12).
- Names checked across tasks: `observe`, `out_tags`, `mark_lost`, `removal_of`, `EngineState`, `DepartureStatus`, `Syncer.run_once`, `locate`, `open_incidents`, `check_list`.
