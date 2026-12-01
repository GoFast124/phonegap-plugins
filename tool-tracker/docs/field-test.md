# Field test and tuning

Do these in order. Don't rely on the alerts until step 6 passes.

## 1. Buy samples first

Order one single-port reader, one 4-port reader, a suitable antenna for each, and
**5 on-metal tags**. Before ordering, confirm with the seller that the reader can be
set to 920–926 MHz and has adjustable output power.

## 2. Finish the reader code

`tooltracker/pi/reader.py` has two methods left to write for the reader you bought,
using its protocol document:

- `_configure()`: set output power (`self.power_dbm`) and the frequency band (`self.band_mhz`).
- `_inventory_frames()`: run one inventory round and return a `Sighting` per tag
  (tag id, antenna name, time, RSSI).

For the workshop reader, name the antenna ports `door_outer`, `door_inner`, `room_1`, `room_2`.

## 3. Power limit

Australian limit: 4 W EIRP (36 dBm). The software refuses any reader power above
`36 − antenna gain + cable loss`. Read the gain from the antenna's datasheet and put it
in `/etc/tooltracker.toml`. Check the current ACMA LIPD class licence before going live.

## 4. Truck reader range (per truck)

1. Mount the antenna on the roof, pointing down into the tray.
2. Put each tag type on a real tool (shovel, saw, trimmer) in the tray.
3. Run `python -m tooltracker.pi.diagnose --config /etc/tooltracker.toml --seconds 30`.
   Every tool should be read in most rounds.
4. Carry each tool slowly away from the truck. Note the distance at which reads stop.
   Lower `reader_power_dbm` until reads stop within about 1–2 m of the side of the tray.
5. Pile gear on top of a tool. If it goes unread for long stretches, raise `grace_s`
   (the time without reads before a tool counts as removed).

## 5. Workshop door and room

1. Fit the door antennas either side of the door, aimed away from where trucks park.
2. Park a loaded truck at the nearest parking spot. Run `diagnose`: the workshop reader
   must not read tools in the truck. Turn power down or re-aim until it doesn't.
3. Walk a tool in and out of the door 10 times each way. Every pass should give one
   `door_in` or `door_out` event.
4. Check that tools on the shelves are read by the room antennas.

## 6. Power and wiring (truck)

- Feed the 12V→5V converter from a fused supply. Use a converter rated for car voltage
  spikes (wide input range).
- Ignition sense: switched 12 V → optocoupler module → GPIO 17 (pulled low when on).
- Acknowledge button: GPIO 27 to ground. Buzzer: GPIO 22. LED: GPIO 23. OLED on I2C (0x3C).
- The Pi keeps running from constant 12 V. All data is written to disk immediately,
  so a power cut loses nothing, but use a good-quality SD card.

## 7. Day-long trial

Run a normal day with the system on. Include at least three staged "left behind" tests:
take a tool out at a site and drive off. Check that:

- the buzzer sounds when the ignition goes on, and the display names the tool;
- normal work (tool out, back in before leaving) causes no alerts;
- unloading at the workshop at day's end causes no alert next morning;
- the manager's Today page shows each staged tool with the right site on the map.
