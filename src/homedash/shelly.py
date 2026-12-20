"""Shellys: Erreichbarkeit überwachen und direkt schalten, wenn Home Assistant sie nicht erreicht.

Welche Shellys es gibt, steht in der HA-Registry (Shelly-Integration): Gerät (MAC am Anfang der
unique_id), Adresse (configuration_url), Kanäle (Gen2+ `switch:N`/`light:N`, Gen1 `relay_N`) und
die Entitäten dazu, auch Lichter aus „Schalter als Licht“ (switch_as_x). Der Stand liegt in
data/shelly.json, damit der Direktweg auch geht, wenn HA selbst weg ist.

Jede Minute fragt das Backend jeden Shelly direkt ab (Gen2+: Shelly.GetStatus, Gen1: /status).
Fehlt ein Gerät in HA länger als `shelly.offline_after_min`, kommt eine Meldung, beim
Wiederkommen die Entwarnung. Direkt geschaltet wird nur Ein/Aus/Umschalten von Entitäten, die
der Aufrufer über HA schalten dürfte – die Freigaben prüft HomeAssistant.call_service vorher.
Batteriegeräte (H&T, Button) schlafen fast immer: kein Abfragen, keine Meldung."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx

from homedash.config import ShellyConfig
from homedash.ha import HAError, HomeAssistant

log = logging.getLogger("homedash.shelly")

KIND = "shelly"
CHECK_S = 60
REGISTRY_S = 600
TIMEOUT_S = 4
SERVICES = {"turn_on": True, "turn_off": False, "toggle": None}
MAC = re.compile(r"^[0-9A-F]{12}$")
# unique_id eines Ausgangs: Gen2+ „98A316729384-switch:0“, Gen1 „3494548FFAF5-relay_0“
CHANNEL = re.compile(r"^([0-9A-F]{12})-(?:(switch|light):(\d+)|relay_(\d+))$")
DOWN = (None, "unavailable")

Notify = Callable[[str, dict], Awaitable[int]]


@dataclass
class Device:
    mac: str
    name: str
    model: str | None = None
    # Adresse mit Port, falls nicht 80 („192.0.2.20“)
    host: str | None = None
    gen: int = 2
    battery: bool = False
    # Entitäten, an denen HA zeigt, ob es das Gerät erreicht (ohne Diagnose/Einstellungen)
    entities: list[str] = field(default_factory=list)
    # Entität → Ausgang („switch:0“, „light:0“, Gen1 „relay:0“)
    channels: dict[str, str] = field(default_factory=dict)


@dataclass
class Probe:
    ok: bool
    # Ausgang → an?; leer, wenn das Gerät nur ohne Anmeldung antwortet
    outputs: dict[str, bool] = field(default_factory=dict)
    at: float = field(default_factory=time.time)


@dataclass
class Watch:
    # Seit wann HA das Gerät nicht erreicht (Unix-Zeit)
    since: float | None = None
    # Ausfall gemeldet, Entwarnung steht aus
    told: bool = False


class ShellyError(RuntimeError):
    pass


def _host(url: str | None) -> str | None:
    if not url:
        return None
    netloc = urlparse(url).netloc
    return netloc.removesuffix(":80") or None


def parse_registry(devices: list[dict], entities: list[dict]) -> tuple[dict[str, Device], dict]:
    """Shellys aus der Registry: MAC → Gerät, dazu „Schalter als Licht“ (Entität → Quelle)."""
    by_id = {d["id"]: d for d in devices}
    main: dict[str, dict] = {}
    for d in devices:
        for domain, ident in d.get("identifiers") or []:
            if domain == "shelly" and MAC.match(str(ident).upper()):
                main[str(ident).upper()] = d

    out: dict[str, Device] = {}
    uids: dict[str, list[str]] = {}
    for e in entities:
        uid = str(e.get("unique_id") or "")
        mac = uid[:12].upper()
        if e.get("platform") != "shelly" or not MAC.match(mac):
            continue
        uids.setdefault(mac, []).append(uid)
        d = main.get(mac) or by_id.get(e.get("device_id")) or {}
        # Unterteile (Pro 2: „Output 0“) hängen am Hauptgerät; dort steht die Adresse
        if not d.get("configuration_url") and d.get("via_device_id") in by_id:
            d = by_id[d["via_device_id"]]
        dev = out.get(mac)
        if dev is None:
            dev = out[mac] = Device(
                mac=mac,
                name=d.get("name_by_user") or d.get("name") or mac,
                model=d.get("model"),
                host=_host(d.get("configuration_url")),
            )
        if e.get("disabled_by"):
            continue
        if e.get("entity_category") is None:
            dev.entities.append(e["entity_id"])
        m = CHANNEL.match(uid)
        if m and e["entity_id"].split(".", 1)[0] in ("switch", "light"):
            dev.channels[e["entity_id"]] = f"{m[2]}:{m[3]}" if m[2] else f"relay:{m[4]}"

    for mac, dev in out.items():
        # Gen1 kennt keine „komponente:n“-Schlüssel
        dev.gen = 2 if any(":" in u[13:] for u in uids[mac]) else 1
        dev.battery = not dev.channels and any("battery" in u for u in uids[mac])

    aliases = {}
    sources = {eid for dev in out.values() for eid in dev.channels}
    for e in entities:
        opt = (e.get("options") or {}).get("switch_as_x") or {}
        if (
            e.get("platform") == "switch_as_x"
            and not e.get("disabled_by")
            and opt.get("entity_id") in sources
            and not opt.get("invert")
        ):
            aliases[e["entity_id"]] = opt["entity_id"]
    return out, aliases


class Shellies:
    def __init__(
        self,
        ha: HomeAssistant,
        cfg: ShellyConfig,
        path: Path,
        password: str = "",
        notify: Notify | None = None,
        http: httpx.AsyncClient | None = None,
    ):
        self.ha = ha
        self.cfg = cfg
        self.path = path
        self.password = password
        self.notify = notify
        self.devices: dict[str, Device] = {}
        self.aliases: dict[str, str] = {}
        self.watch: dict[str, Watch] = {}
        self.probes: dict[str, Probe] = {}
        self.loaded_at: float | None = None
        self.checked_at: float | None = None
        self._fresh = True
        self._http = http or httpx.AsyncClient(timeout=TIMEOUT_S)
        self._load()

    # ---- Stand auf der Platte -----------------------------------------------------------------

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text("utf-8"))
            self.devices = {k: Device(**v) for k, v in raw.get("devices", {}).items()}
            self.aliases = raw.get("aliases", {})
            self.watch = {k: Watch(**v) for k, v in raw.get("watch", {}).items()}
            self.loaded_at = raw.get("loaded_at")
            self._fresh = False
            self._own_hosts()
        except (OSError, ValueError, TypeError) as e:
            log.warning("data/shelly.json nicht gelesen: %s", e)

    def _save(self) -> None:
        body = {
            "loaded_at": self.loaded_at,
            "devices": {k: asdict(v) for k, v in self.devices.items()},
            "aliases": self.aliases,
            "watch": {k: asdict(v) for k, v in self.watch.items()},
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(body, indent=2, ensure_ascii=False), "utf-8")
            os.chmod(tmp, 0o600)
            tmp.replace(self.path)
        except OSError as e:
            log.warning("data/shelly.json nicht geschrieben: %s", e)

    # ---- Ablauf ---------------------------------------------------------------------------

    async def run(self) -> None:
        while True:
            if self.ha.connected and time.time() - (self.loaded_at or 0) >= REGISTRY_S:
                try:
                    await self.refresh()
                except HAError as e:
                    log.warning("Shellys nicht aus der HA-Registry gelesen: %s", e)
            try:
                await self.check()
            except Exception as e:  # noqa: BLE001 – ein Fehler darf die Überwachung nicht beenden
                log.warning("Shellys nicht geprüft: %s", e)
            await asyncio.sleep(CHECK_S)

    async def refresh(self) -> None:
        devices, entities = await self.ha.registry()
        found, aliases = parse_registry(devices, entities)
        if not found:
            return
        self.devices, self.aliases = found, aliases
        self._own_hosts()
        self.loaded_at = time.time()
        self._save()

    def _own_hosts(self) -> None:
        for mac, host in self.cfg.hosts.items():
            if mac.upper() in self.devices:
                self.devices[mac.upper()].host = host

    async def check(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        probed = [d for d in self.devices.values() if d.host and not d.battery]
        results = await asyncio.gather(*(self.probe(d) for d in probed))
        for d, p in zip(probed, results, strict=True):
            self.probes[d.mac] = p
        self.checked_at = now
        self._publish()
        if self.ha.connected:
            await self._judge(now)

    def ha_ok(self, dev: Device) -> bool:
        return any(self.ha.raw.get(e) not in DOWN for e in dev.entities)

    async def _judge(self, now: float) -> None:
        changed = False
        after = self.cfg.offline_after_min * 60
        for dev in self.devices.values():
            if not dev.entities:
                continue
            w = self.watch.setdefault(dev.mac, Watch())
            if self.ha_ok(dev):
                if w.since is not None:
                    if w.told:
                        await self._send_back(dev, now - w.since)
                    self.watch[dev.mac] = Watch()
                    changed = True
                continue
            if w.since is None:
                w.since = now
                # Erster Start: was schon fehlt, ist bekannt und wird nicht gemeldet
                w.told = self._fresh
                changed = True
            if not w.told and now - w.since >= after and not self._quiet(dev):
                w.told = True
                changed = True
                await self._send_down(dev, w.since)
        self._fresh = False
        if changed:
            self._save()

    def _quiet(self, dev: Device) -> bool:
        ignore = {x.casefold() for x in self.cfg.ignore}
        return dev.battery or dev.mac.casefold() in ignore or dev.name.casefold() in ignore

    # ---- Direkt am Gerät ---------------------------------------------------------------------

    def _auth(self, dev: Device) -> httpx.Auth | None:
        if not self.password:
            return None
        if dev.gen == 1:
            return httpx.BasicAuth("admin", self.password)
        return httpx.DigestAuth("admin", self.password)

    async def _get(self, dev: Device, path: str, params: dict | None = None) -> httpx.Response:
        return await self._http.get(f"http://{dev.host}{path}", params=params, auth=self._auth(dev))

    async def probe(self, dev: Device) -> Probe:
        try:
            r = await self._get(dev, "/rpc/Shelly.GetStatus" if dev.gen > 1 else "/status")
            if r.status_code == 401:
                # Passwortschutz ohne (passendes) Passwort: erreichbar, Zustand unbekannt
                r = await self._get(dev, "/shelly")
                return Probe(r.status_code == 200)
            if r.status_code != 200:
                return Probe(False)
            body = r.json()
        except (httpx.HTTPError, ValueError):
            return Probe(False)
        outputs = {}
        if dev.gen > 1:
            for key, v in body.items():
                if key.startswith(("switch:", "light:")) and isinstance(v, dict) and "output" in v:
                    outputs[key] = bool(v["output"])
        else:
            for n, relay in enumerate(body.get("relays") or []):
                if isinstance(relay, dict) and "ison" in relay:
                    outputs[f"relay:{n}"] = bool(relay["ison"])
        return Probe(True, outputs)

    def target(self, entity_id: str) -> tuple[Device, str] | None:
        source = self.aliases.get(entity_id, entity_id)
        for dev in self.devices.values():
            if source in dev.channels and dev.host:
                return dev, dev.channels[source]
        return None

    async def _set(self, dev: Device, channel: str, on: bool | None) -> None:
        kind, _, n = channel.partition(":")
        if dev.gen == 1:
            turn = "toggle" if on is None else "on" if on else "off"
            r = await self._get(dev, f"/relay/{n}", {"turn": turn})
        else:
            method = "Switch" if kind == "switch" else "Light"
            params = {"id": n}
            if on is not None:
                params["on"] = "true" if on else "false"
            r = await self._get(dev, f"/rpc/{method}.{'Toggle' if on is None else 'Set'}", params)
        if r.status_code != 200:
            raise ShellyError(f"{dev.name} antwortet {r.status_code}")

    async def switch(
        self, domain: str, service: str, entity_ids: list[str], ha_failed: bool
    ) -> bool:
        """Für HomeAssistant.direct_switch: schaltet direkt, wenn HA das Gerät nicht erreicht
        (oder gerade gescheitert ist). False = nicht zuständig oder auch direkt gescheitert."""
        if domain not in ("switch", "light") or service not in SERVICES:
            return False
        targets = [self.target(e) for e in entity_ids]
        if not targets or any(t is None for t in targets):
            return False
        if (
            not ha_failed
            and self.ha.connected
            and all(self.ha.raw.get(e) not in DOWN for e in entity_ids)
        ):
            return False
        on = SERVICES[service]
        try:
            for dev, channel in targets:
                await self._set(dev, channel, on)
        except (httpx.HTTPError, ShellyError) as e:
            log.warning("Direkt schalten gescheitert (%s): %s", ", ".join(entity_ids), e)
            return False
        log.info("Direkt geschaltet: %s %s", service, ", ".join(entity_ids))
        # Neuen Zustand gleich zeigen, nicht erst bei der nächsten Runde
        for dev in {d.mac: d for d, _ in targets}.values():
            self.probes[dev.mac] = await self.probe(dev)
        self._publish()
        return True

    def _publish(self) -> None:
        """Schaltzustände, die HA nicht kennt, aber das Gerät direkt meldet, an den Browser."""
        direct = {}
        for dev in self.devices.values():
            p = self.probes.get(dev.mac)
            if not p or not p.ok:
                continue
            for eid, channel in dev.channels.items():
                if channel in p.outputs:
                    direct[eid] = {"on": p.outputs[channel]}
        for alias, source in self.aliases.items():
            if source in direct:
                direct[alias] = direct[source]
        self.ha.set_direct({k: v for k, v in direct.items() if self.ha.raw.get(k) in DOWN})

    # ---- Meldungen -----------------------------------------------------------------------

    @property
    def route(self) -> bool:
        """Kommt das Dashboard überhaupt an die Shellys (Firewall)?"""
        return any(p.ok for p in self.probes.values())

    async def _send(self, payload: dict) -> None:
        if self.notify is None:
            return
        try:
            await self.notify(KIND, payload)
        except Exception as e:  # noqa: BLE001 – die Meldung darf die Prüfung nicht beenden
            log.warning("Shelly-Meldung nicht verschickt: %s", e)

    async def _send_down(self, dev: Device, since: float) -> None:
        p = self.probes.get(dev.mac)
        if p and p.ok:
            how = "direkt erreichbar – Schalten läuft über das Dashboard"
        elif self.route and dev.host:
            how = "auch direkt nicht erreichbar (Strom, WLAN?)"
        else:
            how = ""
        when = datetime.fromtimestamp(since).astimezone()
        body = " · ".join(filter(None, [f"HA erreicht ihn seit {when:%H:%M} Uhr nicht", how]))
        log.info("%s nicht erreichbar (%s)", dev.name, dev.host)
        await self._send(
            {
                "title": f"{dev.name} nicht erreichbar",
                "body": body,
                "tag": f"{KIND}-{dev.mac}",
                "url": "/netzwerk/",
            }
        )

    async def _send_back(self, dev: Device, gone_s: float) -> None:
        log.info("%s wieder erreichbar", dev.name)
        await self._send(
            {
                "title": f"{dev.name} wieder erreichbar",
                "body": f"War {_duration(gone_s)} weg · {datetime.now():%H:%M} Uhr",
                "tag": f"{KIND}-{dev.mac}",
                "url": "/netzwerk/",
            }
        )

    # ---- Anzeige -------------------------------------------------------------------------

    def overview(self) -> dict:
        out = []
        for dev in self.devices.values():
            p = self.probes.get(dev.mac)
            w = self.watch.get(dev.mac) or Watch()
            ha = self.ha_ok(dev) if self.ha.connected and dev.entities else None
            out.append(
                {
                    "mac": dev.mac,
                    "name": dev.name,
                    "model": dev.model,
                    "host": dev.host,
                    "gen": dev.gen,
                    "battery": dev.battery,
                    "ignored": self._quiet(dev) and not dev.battery,
                    "ha": ha,
                    "since": _iso(w.since) if ha is False else None,
                    "direct": None if p is None else p.ok,
                    "outputs": p.outputs if p else {},
                    "channels": sorted(set(dev.channels.values())),
                }
            )
        out.sort(
            key=lambda d: (d["ha"] is not False, d["direct"] is not False, d["name"].casefold())
        )
        return {
            "ha_connected": self.ha.connected,
            "route": self.route if self.probes else None,
            "checked": _iso(self.checked_at),
            "loaded": _iso(self.loaded_at),
            "devices": out,
        }

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            await self._http.aclose()


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds") if ts else None


def _duration(s: float) -> str:
    m = int(s // 60)
    if m < 60:
        return f"{max(m, 1)} min"
    h, m = divmod(m, 60)
    if h < 24:
        return f"{h} h {m} min" if m else f"{h} h"
    d, h = divmod(h, 24)
    return f"{d} {'Tag' if d == 1 else 'Tage'} {h} h"
