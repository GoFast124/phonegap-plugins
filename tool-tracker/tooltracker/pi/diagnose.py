"""Range-tuning tool: prints how often each tag is read and its mean signal.

    python -m tooltracker.pi.diagnose --config /etc/tooltracker.toml --seconds 30
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from pathlib import Path

from tooltracker.core.config import load_config
from tooltracker.core.models import Sighting


@dataclass(frozen=True)
class TagStats:
    reads: int
    mean_rssi: float | None


def summarize(rounds: list[list[Sighting]]) -> dict[str, TagStats]:
    reads: dict[str, int] = {}
    rssi: dict[str, list[float]] = {}
    for rnd in rounds:
        for sg in rnd:
            reads[sg.tag_id] = reads.get(sg.tag_id, 0) + 1
            if sg.rssi is not None:
                rssi.setdefault(sg.tag_id, []).append(sg.rssi)
    return {t: TagStats(n, sum(rssi[t]) / len(rssi[t]) if t in rssi else None)
            for t, n in reads.items()}


def main() -> None:
    from tooltracker.pi.reader import SerialUhfReader
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path)
    ap.add_argument("--seconds", type=float, default=30)
    args = ap.parse_args()
    c = load_config(args.config)
    reader = SerialUhfReader(c.reader_port, int(c.reader_power_dbm), c.band_mhz,
                             c.antenna_gain_dbi, c.cable_loss_db)
    rounds, end = [], time.monotonic() + args.seconds
    while time.monotonic() < end:
        rounds.append(reader.read_round())
    total = len(rounds)
    for tag, st in sorted(summarize(rounds).items()):
        rssi = f"{st.mean_rssi:.1f}" if st.mean_rssi is not None else "-"
        print(f"{tag}  read in {st.reads}/{total} rounds  mean RSSI {rssi}")


if __name__ == "__main__":
    main()
