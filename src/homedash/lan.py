"""Gemeinsames für die Abfragen im Heimnetz (Proxmox, Docker, OPNsense, UniFi, Pi-hole).

Jede Quelle liefert für sich: fällt eine aus, zeigen die anderen trotzdem an. Abgefragt wird nur
lesend; Zugangsdaten stehen in der .env und verlassen das Backend nicht.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import httpx

log = logging.getLogger("homedash.lan")

# So lange gelten die Werte einer Quelle; die Seiten fragen jede Minute
TTL_S = 30


class SourceError(Exception):
    """Quelle nicht erreichbar oder lehnt ab; Text ist für die Anzeige."""


def client(base_url: str, verify: bool, **kw) -> httpx.AsyncClient:
    # Geräte im Heimnetz haben meist selbst ausgestellte Zertifikate (LAN_VERIFY_TLS)
    return httpx.AsyncClient(base_url=base_url.rstrip("/"), verify=verify, timeout=10, **kw)


async def get_json(c: httpx.AsyncClient, name: str, path: str, **kw):
    try:
        r = await c.get(path, **kw)
    except httpx.HTTPError as exc:
        log.warning("%s nicht erreichbar (%s): %s", name, path, type(exc).__name__)
        raise SourceError(f"{name} nicht erreichbar.") from exc
    if r.status_code in (401, 403):
        raise SourceError(f"{name} lehnt den Zugang ab ({r.status_code}).")
    if r.status_code >= 400:
        log.warning("%s antwortet %s auf %s", name, r.status_code, path)
        raise SourceError(f"{name} antwortet mit Fehler {r.status_code}.")
    try:
        return r.json()
    except ValueError as exc:
        raise SourceError(f"{name} liefert keine gültige Antwort.") from exc


class Cached:
    """Ergebnis einer Quelle für TTL_S merken; gleichzeitige Anfragen laden nur einmal."""

    def __init__(self, load: Callable[[], Awaitable[dict]], ttl: float = TTL_S):
        self._load = load
        self._ttl = ttl
        self._lock = asyncio.Lock()
        self._value: tuple[float, dict] | None = None

    async def get(self) -> dict:
        async with self._lock:
            if self._value and time.monotonic() - self._value[0] < self._ttl:
                return self._value[1]
            try:
                data = await self._load()
            except SourceError as exc:
                data = {"error": str(exc)}
            self._value = (time.monotonic(), data)
            return data

    def clear(self) -> None:
        self._value = None


def missing(*names: str) -> dict:
    """Antwort für eine Quelle ohne Zugangsdaten: die Seite zeigt, was in der .env fehlt."""
    return {"missing": list(names)}


def num(v) -> float | None:
    """Zahl aus Text wie „9.7 ms“, „0.0 %“ oder „1234“; sonst None"""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return float(v)
    head = str(v).strip().split(" ", 1)[0].replace(",", ".")
    try:
        return float(head)
    except ValueError:
        return None
