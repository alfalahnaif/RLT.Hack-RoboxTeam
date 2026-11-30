"""Resolve missing search-result names from the official registry without running Supplier 360."""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
from datetime import datetime, timezone

import psycopg
from psycopg import Connection

from app.enrichment.profile_models import Sourced
from app.enrichment.providers import FnsEgrulRegistry, HttpFetcher
from app.shared.config import database_url

log = logging.getLogger(__name__)
REGISTRY_INTERVAL_SECONDS = 20.0
FAILURE_COOLDOWN_SECONDS = 3600.0


def valid_inn(inn: str) -> bool:
    return bool(re.fullmatch(r"(?:[0-9]{10}|[0-9]{12})", inn))


def cached_names(conn: Connection, inns: list[str]) -> dict[str, str]:
    if not inns:
        return {}
    rows = conn.execute("""SELECT inn, legal_name FROM supplier_enrichment_profile
                           WHERE inn = ANY(%s) AND legal_name IS NOT NULL""", (inns,)).fetchall()
    return {inn: name for inn, name in rows if name}


def save_registry_name(conn: Connection, inn: str, name: Sourced) -> None:
    """Store identity only; a later full enrichment can still run and update the profile."""
    conn.execute("""INSERT INTO supplier_enrichment_profile
                    (inn, legal_name, identity_source_url, identity_source_type, identity_checked_at,
                     enrichment_status, pipeline_version)
                    VALUES (%s, %s, %s, %s, %s, 'NOT_ENRICHED', 'name-lookup-v1')
                    ON CONFLICT (inn) DO UPDATE SET
                        legal_name = EXCLUDED.legal_name,
                        identity_source_url = EXCLUDED.identity_source_url,
                        identity_source_type = EXCLUDED.identity_source_type,
                        identity_checked_at = EXCLUDED.identity_checked_at,
                        updated_at = now()
                    WHERE supplier_enrichment_profile.legal_name IS NULL""",
                 (inn, name.value, name.source_url, name.source_type.value, name.checked_at))


class NameResolutionQueue:
    """One polite background worker per API process; completed names survive restarts in Postgres."""

    def __init__(self, start_worker: bool = True) -> None:
        self._jobs: queue.Queue[str] = queue.Queue()
        self._pending: set[str] = set()
        self._failed_until: dict[str, float] = {}
        self._lock = threading.Lock()
        self._last_lookup = 0.0
        self._start_worker = start_worker
        self._worker: threading.Thread | None = None

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)

    def enqueue(self, inns: list[str]) -> bool:
        with self._lock:
            now = time.monotonic()
            for inn in inns:
                if not valid_inn(inn) or inn in self._pending or self._failed_until.get(inn, 0) > now:
                    continue
                self._pending.add(inn)
                self._jobs.put(inn)
            if self._start_worker and self._pending and (self._worker is None or not self._worker.is_alive()):
                self._worker = threading.Thread(target=self._run, name="supplier-name-resolution", daemon=True)
                self._worker.start()
            return any(inn in self._pending for inn in inns)

    def mark_finished(self, inn: str, success: bool) -> None:
        with self._lock:
            self._pending.discard(inn)
            if not success:
                self._failed_until[inn] = time.monotonic() + FAILURE_COOLDOWN_SECONDS

    def _run(self) -> None:
        while True:
            inn = self._jobs.get()
            success = False
            try:
                delay = REGISTRY_INTERVAL_SECONDS - (time.monotonic() - self._last_lookup)
                if delay > 0:
                    time.sleep(delay)
                self._last_lookup = time.monotonic()
                fetcher = HttpFetcher()
                try:
                    identity = FnsEgrulRegistry(fetcher, lambda: datetime.now(timezone.utc), with_extract=False).lookup_by_inn(inn)
                finally:
                    fetcher.close()
                if identity and identity.legal_name:
                    with psycopg.connect(database_url()) as conn:
                        save_registry_name(conn, inn, identity.legal_name)
                    success = True
            except Exception:
                log.exception("Supplier name lookup failed for INN %s", inn)
            finally:
                self.mark_finished(inn, success)
                self._jobs.task_done()


name_resolution_queue = NameResolutionQueue()
