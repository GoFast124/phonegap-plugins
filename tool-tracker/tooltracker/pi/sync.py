"""Uploads stored events to the server and pulls the tag-name registry.

Runs whenever the server is reachable (normally only on the workshop Wi-Fi).
A batch is marked sent only after the server accepts it; the server ignores
events it already has, so retries never create duplicates.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from tooltracker.pi.store import Store

log = logging.getLogger(__name__)
TIMEOUT_S = 3


@dataclass(frozen=True)
class SyncResult:
    reachable: bool
    sent: int


class Syncer:
    def __init__(self, store: Store, base_url: str, token: str, session, batch: int = 100,
                 keep_sent: int = 10000):
        self.store, self.base, self.session, self.batch = store, base_url.rstrip("/"), session, batch
        self.keep_sent = keep_sent
        self.headers = {"Authorization": f"Bearer {token}"}

    def run_once(self) -> SyncResult:
        try:
            if self.session.get(f"{self.base}/health", timeout=TIMEOUT_S).status_code != 200:
                return SyncResult(False, 0)
        except Exception:
            return SyncResult(False, 0)
        sent = 0
        try:
            r = self.session.get(f"{self.base}/api/v1/registry", headers=self.headers,
                                 timeout=TIMEOUT_S)
            if r.status_code == 200:
                self.store.save_registry(r.json()["tags"])
            else:
                log.warning("registry refused: %s", r.status_code)
            while batch := self.store.pending(self.batch):
                r = self.session.post(f"{self.base}/api/v1/events",
                                      json={"events": [e.to_json() for e in batch]},
                                      headers=self.headers, timeout=TIMEOUT_S * 5)
                ids = [e.event_id for e in batch]
                if r.status_code in (400, 403, 413, 422):
                    # The server will never accept this batch: set it aside so
                    # later events still upload.
                    log.error("server refused %d events (%s); set aside", len(ids), r.status_code)
                    self.store.mark_failed(ids)
                    continue
                if r.status_code != 200:
                    log.warning("upload refused: %s", r.status_code)
                    break
                self.store.mark_sent(ids)
                sent += len(batch)
            self.store.prune_sent(self.keep_sent)
        except Exception:
            log.exception("sync interrupted")
        return SyncResult(True, sent)


def sync_hook(syncer, interval_s: float = 60) -> Callable[[datetime], None]:
    last: list[datetime | None] = [None]

    def hook(now: datetime) -> None:
        if last[0] is not None and (now - last[0]).total_seconds() < interval_s:
            return
        last[0] = now
        try:
            syncer.run_once()
        except Exception:
            log.exception("sync failed")
    return hook
