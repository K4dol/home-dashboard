"""Verbindung zu Home Assistant: eine WebSocket-Sitzung für Zustände und Aktionen, HTTP für
Kamerabilder, Verlauf und Logbuch. Hält einen Zustands-Cache nur der freigegebenen Entitäten,
dazu nur den Zustandswert aller Entitäten (Erreichbarkeit der Shellys, homedash.shelly)."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from typing import Any

import httpx
import websockets

from homedash.policy import Policy

log = logging.getLogger("homedash.ha")

COMMAND_TIMEOUT_S = 15
# Attribute, die der Browser nicht braucht oder nicht sehen soll (Kamera-Token, HA-interne Bild-URLs)
HIDDEN_ATTRIBUTES = {"access_token", "entity_picture"}


class HAError(RuntimeError):
    """Home Assistant hat abgelehnt oder ist nicht erreichbar; Nachricht ist anzeigbar."""


class HAAuthError(HAError):
    pass


# Schaltet an HA vorbei (homedash.shelly): (domain, service, entity_ids, ha_failed) → erledigt?
DirectSwitch = Callable[[str, str, list[str], bool], Awaitable[bool]]


def _has_token(value: Any) -> bool:
    """Bild-URLs mit Kamera-Token (Dreame: Verlauf, Hindernisse, Kartensicherungen)."""
    if isinstance(value, str):
        return "token=" in value
    if isinstance(value, dict):
        return any(isinstance(v, str) and "token=" in v for v in value.values())
    return False


def slim(state: dict) -> dict:
    attrs = {
        k: v
        for k, v in state.get("attributes", {}).items()
        if k not in HIDDEN_ATTRIBUTES and not _has_token(v)
    }
    return {
        "entity_id": state["entity_id"],
        "state": state["state"],
        "attributes": attrs,
        "last_changed": state.get("last_changed"),
        "last_updated": state.get("last_updated"),
    }


class HomeAssistant:
    def __init__(self, url: str, token: str, policy: Policy):
        self.url = url.rstrip("/")
        self.ws_url = self.url.replace("http", "ws", 1) + "/api/websocket"
        self.token = token
        self.policy = policy
        self.states: dict[str, dict] = {}
        # Zustandswert jeder Entität, auch der nicht freigegebenen – bleibt im Backend
        self.raw: dict[str, str] = {}
        # Freigegebene Entitäten, die HA nicht erreicht, die aber direkt antworten: {"on": bool}
        self.direct: dict[str, dict] = {}
        self.direct_switch: DirectSwitch | None = None
        self.connected = False
        self.version: str | None = None
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._ws: Any = None
        self._listeners: set[asyncio.Queue] = set()
        self._http = httpx.AsyncClient(
            base_url=self.url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(15, read=30),
        )

    # ---- Verbindung -------------------------------------------------------------------------

    async def run(self) -> None:
        """Hält die Verbindung; nach Abbruch neu verbinden mit wachsender Pause."""
        delay = 1
        while True:
            try:
                await self._session()
                delay = 1
            except HAAuthError as e:
                log.error("HA lehnt den Token ab: %s", e)
                delay = 60
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 – jede Störung heißt: neu verbinden
                log.warning("HA-Verbindung verloren: %s", e)
            self._set_connected(False)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    async def _session(self) -> None:
        async with websockets.connect(self.ws_url, max_size=32 * 2**20, ping_interval=20) as ws:
            hello = json.loads(await ws.recv())
            if hello.get("type") != "auth_required":
                raise HAError(f"Unerwartete Begrüßung: {hello.get('type')}")
            await ws.send(json.dumps({"type": "auth", "access_token": self.token}))
            reply = json.loads(await ws.recv())
            if reply.get("type") != "auth_ok":
                raise HAAuthError(reply.get("message", "auth_invalid"))
            self.version = reply.get("ha_version")
            self._ws = ws
            reader = asyncio.create_task(self._read(ws))
            try:
                # Erst abonnieren, dann Gesamtstand holen: dazwischen liegende Änderungen sind
                # älter als der Gesamtstand, spätere kommen in Reihenfolge danach.
                await self._command({"type": "subscribe_events", "event_type": "state_changed"})
                states = await self._command({"type": "get_states"})
                self.raw = {s["entity_id"]: s["state"] for s in states}
                self.states = {
                    s["entity_id"]: slim(s)
                    for s in states
                    if self.policy.entity_allowed(s["entity_id"])
                }
                self._set_connected(True)
                log.info("Mit HA %s verbunden, %d Entitäten", self.version, len(self.states))
                await reader
            finally:
                reader.cancel()
                self._ws = None
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(HAError("Verbindung zu Home Assistant unterbrochen."))
                self._pending.clear()

    async def _read(self, ws) -> None:
        async for raw in ws:
            msg = json.loads(raw)
            kind = msg.get("type")
            if kind == "result":
                fut = self._pending.pop(msg.get("id"), None)
                if fut and not fut.done():
                    if msg.get("success"):
                        fut.set_result(msg.get("result"))
                    else:
                        err = msg.get("error") or {}
                        fut.set_exception(HAError(err.get("message") or "Home Assistant lehnt ab."))
            elif kind == "event":
                data = (msg.get("event") or {}).get("data") or {}
                eid = data.get("entity_id")
                new = data.get("new_state")
                if eid:
                    if new is None:
                        self.raw.pop(eid, None)
                    else:
                        self.raw[eid] = new["state"]
                if eid and self.policy.entity_allowed(eid):
                    if new is None:
                        self.states.pop(eid, None)
                        self._publish({"type": "state", "entity_id": eid, "state": None})
                    else:
                        s = slim(new)
                        self.states[eid] = s
                        self._publish({"type": "state", "entity_id": eid, "state": s})

    async def _command(self, payload: dict) -> Any:
        if self._ws is None:
            raise HAError("Home Assistant ist gerade nicht verbunden.")
        msg_id = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        await self._ws.send(json.dumps({"id": msg_id, **payload}))
        try:
            return await asyncio.wait_for(fut, COMMAND_TIMEOUT_S)
        except TimeoutError:
            self._pending.pop(msg_id, None)
            raise HAError("Home Assistant antwortet nicht.") from None

    async def all_entities(self) -> list[dict]:
        """Every entity of Home Assistant with name, unit and class – for the setup editor
        (admins only), never for the state stream."""
        states = await self._command({"type": "get_states"})
        out = []
        for s in states:
            a = s.get("attributes") or {}
            out.append(
                {
                    "id": s["entity_id"],
                    "name": a.get("friendly_name") or "",
                    "state": s["state"],
                    "unit": a.get("unit_of_measurement") or "",
                    "class": a.get("device_class") or "",
                }
            )
        return sorted(out, key=lambda x: x["id"])

    async def refilter(self) -> None:
        """Apply changed access rules: fetch everything again and send a fresh snapshot."""
        if self._ws is None:
            return
        states = await self._command({"type": "get_states"})
        self.states = {
            s["entity_id"]: slim(s) for s in states if self.policy.entity_allowed(s["entity_id"])
        }
        self._publish(self.snapshot())

    # ---- Abonnenten (Browser-WebSockets) ----------------------------------------------------

    def _set_connected(self, value: bool) -> None:
        if self.connected != value:
            self.connected = value
            self._publish(self.snapshot() if value else {"type": "status", "connected": False})

    def snapshot(self) -> dict:
        return {
            "type": "snapshot",
            "connected": self.connected,
            "states": list(self.states.values()),
            "direct": self.direct,
        }

    def set_direct(self, direct: dict[str, dict]) -> None:
        """Direkt gelesene Schaltzustände; der Browser sieht nur freigegebene Entitäten."""
        direct = {k: v for k, v in direct.items() if self.policy.entity_allowed(k)}
        if direct != self.direct:
            self.direct = direct
            self._publish({"type": "direct", "states": direct})

    def _publish(self, msg: dict) -> None:
        for q in list(self._listeners):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                # Zu langsamer Client: rauswerfen, er verbindet neu und bekommt den Gesamtstand
                self._listeners.discard(q)

    async def listen(self) -> AsyncIterator[dict]:
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        self._listeners.add(q)
        try:
            yield self.snapshot()
            while q in self._listeners:
                try:
                    yield await asyncio.wait_for(q.get(), 30)
                except TimeoutError:
                    yield {"type": "ping"}
        finally:
            self._listeners.discard(q)

    @property
    def listener_count(self) -> int:
        return len(self._listeners)

    # ---- Aktionen und Abfragen --------------------------------------------------------------

    async def call_service(
        self, domain: str, service: str, entity_ids: list[str], data: dict | None = None
    ) -> bool:
        """Freigegebene Aktion; True, wenn sie an HA vorbei direkt am Gerät lief (Shelly, den HA
        gerade nicht erreicht oder bei dem HA scheitert)."""
        self.policy.check_call(domain, service, entity_ids, data)
        direct = self.direct_switch
        if direct and await direct(domain, service, entity_ids, False):
            return True
        try:
            await self.run_service(domain, service, entity_ids, data)
        except HAError:
            if direct and await direct(domain, service, entity_ids, True):
                return True
            raise
        return False

    async def run_service(
        self, domain: str, service: str, entity_ids: list[str], data: dict | None = None
    ) -> None:
        """Ohne Freigabe-Prüfung – nur für feste Abläufe aus der Konfiguration, nie mit Zielen
        oder Diensten aus dem Browser."""
        await self._command(
            {
                "type": "call_service",
                "domain": domain,
                "service": service,
                "service_data": data or {},
                "target": {"entity_id": entity_ids},
            }
        )

    async def registry(self) -> tuple[list[dict], list[dict]]:
        """Geräte- und Entitäten-Registry (nur lesen; braucht einen Administrator-Token)."""
        devices = await self._command({"type": "config/device_registry/list"})
        entities = await self._command({"type": "config/entity_registry/list"})
        return devices or [], entities or []

    async def forecast(self, entity_id: str, kind: str) -> list[dict]:
        result = await self._command(
            {
                "type": "call_service",
                "domain": "weather",
                "service": "get_forecasts",
                "service_data": {"type": kind},
                "target": {"entity_id": entity_id},
                "return_response": True,
            }
        )
        return (((result or {}).get("response") or {}).get(entity_id) or {}).get("forecast", [])

    async def statistics(
        self, entity_ids: list[str], start: datetime, end: datetime, period: str, types: list[str]
    ) -> dict:
        return await self._command(
            {
                "type": "recorder/statistics_during_period",
                "start_time": start.isoformat(),
                "end_time": end.isoformat(),
                "statistic_ids": entity_ids,
                "period": period,
                "types": types,
            }
        )

    async def history(
        self, entity_ids: list[str], start: datetime, end: datetime, attributes: bool = False
    ) -> dict:
        """Verlauf je Entität als [{s, t}]; mit attributes auch jede Änderung nur der Attribute
        (Positionen eines Trackers) und die Attribute selbst unter "a"."""
        params = {"filter_entity_id": ",".join(entity_ids), "end_time": end.isoformat()}
        if attributes:
            params["significant_changes_only"] = "0"
        else:
            params.update(minimal_response="", no_attributes="")
        r = await self._get(f"/api/history/period/{start.isoformat()}", params=params)
        out: dict[str, list] = {}
        for series in r.json():
            if series:
                eid = series[0]["entity_id"]
                out[eid] = [
                    {
                        "s": p["state"],
                        "t": (p.get("last_updated") if attributes else None)
                        or p.get("last_changed")
                        or p.get("last_updated"),
                        **({"a": p.get("attributes") or {}} if attributes else {}),
                    }
                    for p in series
                ]
        return out

    async def logbook(self, entity_id: str, start: datetime, end: datetime) -> list[dict]:
        r = await self._get(
            f"/api/logbook/{start.isoformat()}",
            params={"entity": entity_id, "end_time": end.isoformat()},
        )
        keep = ("when", "name", "message", "state", "entity_id")
        return [{k: e.get(k) for k in keep} for e in r.json()]

    async def camera_snapshot(self, entity_id: str) -> tuple[bytes, str]:
        r = await self._get(f"/api/camera_proxy/{entity_id}")
        return r.content, r.headers.get("content-type", "image/jpeg")

    async def camera_stream(self, entity_id: str) -> tuple[AsyncIterator[bytes], str, Any]:
        req = self._http.build_request("GET", f"/api/camera_proxy_stream/{entity_id}")
        r = await self._http.send(req, stream=True)
        if r.status_code != 200:
            await r.aclose()
            raise HAError(f"Kamera-Stream nicht verfügbar ({r.status_code}).")
        return r.aiter_raw(), r.headers.get("content-type", "multipart/x-mixed-replace"), r

    async def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        try:
            r = await self._http.get(path, params=params)
        except httpx.HTTPError as e:
            raise HAError("Home Assistant ist nicht erreichbar.") from e
        if r.status_code != 200:
            raise HAError(f"Home Assistant meldet {r.status_code}.")
        return r

    async def close(self) -> None:
        await self._http.aclose()
