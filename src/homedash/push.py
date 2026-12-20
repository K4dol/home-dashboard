"""Meldungen aufs Handy (Web-Push) an die Geräte, die sie in den Einstellungen eingeschaltet
haben (data/push.json): Erkennungen der Kamera mit Standbild (data/events/), Stromausfall,
Müll, Haushaltsgeräte, Blitze – was unter `notify` in config/dashboard.yaml steht.
Der Inhalt jeder Meldung ist für das Gerät verschlüsselt; das Bild holt das Gerät selbst mit
seiner Anmeldung ab."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pydantic import BaseModel, Field
from pywebpush import WebPushException, webpush

from homedash.auth import User, UserStore
from homedash.config import NotifyConfig, NotifyGroup
from homedash.ha import HAError, HomeAssistant

log = logging.getLogger("homedash.push")

# 20261022-143205_person.jpg
EVENT_NAME = re.compile(r"^(\d{8}-\d{6})_([a-z_]+)\.jpg$")
# „{sensor.mullabfuhr_typ} wird morgen abgeholt“, „{sensor.heat_pump_alarm|alarms}“ = Text dazu aus `lookups`
PLACEHOLDER = re.compile(r"\{([a-z_]+\.[a-z0-9_]+)(?:\|([a-z_]+))?\}")
PUSH_TTL_S = 600
# `to: "*"`: jeder neue Wert ist eine Meldung (Zeitpunkt des letzten Blitzes u. Ä.)
ANY = "*"
MAX_DEVICES = 50
# Verlauf der verschickten Meldungen (Einstellungen → Verlauf)
HISTORY_DAYS = 90
HISTORY_MAX = 3000


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class Subscription(BaseModel):
    # Adresse des Push-Dienstes (Google, Apple, Mozilla) für genau dieses Gerät
    endpoint: str = Field(pattern=r"^https://", max_length=1024)
    keys: SubscriptionKeys


class Device(BaseModel):
    user: str
    sub: Subscription
    events: list[str] = []
    created: float = Field(default_factory=time.time)


class PushStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> list[Device]:
        if not self.path.exists():
            return []
        return [Device.model_validate(d) for d in json.loads(self.path.read_text("utf-8"))]

    def save(self, devices: list[Device]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([d.model_dump() for d in devices], indent=2), "utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def find(self, endpoint: str) -> Device | None:
        return next((d for d in self.load() if d.sub.endpoint == endpoint), None)

    def put(self, device: Device) -> None:
        # Gleiches Gerät, neu angemeldet: gehört jetzt dem, der es eingeschaltet hat
        devices = [d for d in self.load() if d.sub.endpoint != device.sub.endpoint]
        self.save([*devices, device][-MAX_DEVICES:])

    def remove(self, endpoint: str) -> None:
        devices = self.load()
        kept = [d for d in devices if d.sub.endpoint != endpoint]
        if len(kept) != len(devices):
            self.save(kept)


def load_vapid(data_dir: Path) -> Vapid:
    """Schlüssel, mit dem sich das Dashboard bei den Push-Diensten ausweist; entsteht beim
    ersten Start. Neuer Schlüssel = alle Geräte müssen Meldungen neu einschalten."""
    path = data_dir / "vapid_private.pem"
    if path.exists():
        return Vapid.from_file(str(path))
    data_dir.mkdir(parents=True, exist_ok=True)
    vapid = Vapid()
    vapid.generate_keys()
    vapid.save_key(str(path))
    os.chmod(path, 0o600)
    return vapid


def public_key(vapid: Vapid) -> str:
    raw = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class EventStore:
    """Standbilder der Erkennungen, eine Datei pro Ereignis."""

    def __init__(self, path: Path, keep_days: int):
        self.path = path
        self.keep_s = keep_days * 86400

    def add(self, kind: str, when: datetime, image: bytes) -> str:
        self.path.mkdir(parents=True, exist_ok=True)
        name = f"{when:%Y%m%d-%H%M%S}_{kind}.jpg"
        (self.path / name).write_bytes(image)
        self.prune()
        return name

    def prune(self) -> None:
        limit = time.time() - self.keep_s
        for f in self.path.glob("*.jpg"):
            if f.stat().st_mtime < limit:
                f.unlink(missing_ok=True)

    def list(self) -> list[dict]:
        if not self.path.is_dir():
            return []
        out = []
        for f in self.path.iterdir():
            m = EVENT_NAME.match(f.name)
            if m:
                when = datetime.strptime(m[1], "%Y%m%d-%H%M%S").astimezone()
                out.append({"name": f.name, "kind": m[2], "time": when.isoformat()})
        return sorted(out, key=lambda e: e["name"], reverse=True)

    def file(self, name: str) -> Path | None:
        if not EVENT_NAME.match(name):
            return None
        f = self.path / name
        return f if f.is_file() else None


class NotifyLog:
    """Jede verschickte Meldung mit Zeitpunkt, auch ohne Gerät, das sie bekommt – damit sich
    zurückverfolgen lässt, was passiert ist. Eine JSON-Zeile pro Meldung, neueste hinten."""

    def __init__(self, path: Path, keep_days: int = HISTORY_DAYS, keep: int = HISTORY_MAX):
        self.path = path
        self.keep_s = keep_days * 86400
        self.keep = keep

    def load(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text("utf-8").splitlines():
            with contextlib.suppress(ValueError):
                out.append(json.loads(line))
        return out

    def add(self, entry: dict) -> None:
        limit = time.time() - self.keep_s
        kept = [e for e in self.load() if e.get("ts", 0) >= limit]
        kept = [*kept, entry][-self.keep :]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in kept), "utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def list(self, kinds: set[str], limit: int, day: date | None = None) -> list[dict]:
        """Neueste zuerst, nur die angegebenen Arten; mit `day` nur dieser Tag (Ortszeit)"""
        prefix = day.isoformat() if day else ""
        return [
            e
            for e in reversed(self.load())
            if e.get("kind") in kinds and e.get("time", "").startswith(prefix)
        ][:limit]


@dataclass(frozen=True)
class Extra:
    """Meldung ohne HA-Entität (Mesh-Nachrichten u. Ä.); nur für Konten mit dieser Seite."""

    title: str
    page: str
    info: str = ""
    # Gruppe in `Notifier.groups` (wie `group:` an einer Meldung)
    group: str | None = None


class Notifier:
    def __init__(
        self,
        ha: HomeAssistant,
        cfg: NotifyConfig,
        devices: PushStore,
        users: UserStore,
        events: EventStore,
        vapid: Vapid,
        subject: str,
        history: NotifyLog | None = None,
    ):
        self.ha = ha
        self.cfg = cfg
        self.devices = devices
        self.users = users
        self.events = events
        self.vapid = vapid
        self.subject = subject
        self.history = history
        self._kinds: dict[str, list[str]] = {}
        for kind, ev in cfg.events.items():
            if ev.at is None:
                self._kinds.setdefault(ev.entity, []).append(kind)
        self._last: dict[str, str] = {}
        self._sent: dict[str, float] = {}
        self._daily: dict[str, date] = {}
        # Wert von `nearer` bei der letzten Meldung
        self._mark: dict[str, float] = {}
        # Letzter Auslöser (Unix-Zeit) der gemeldeten Ereignisse, die nach Ruhe entwarnen
        self._open: dict[str, float] = {}
        self._tasks: set[asyncio.Task] = set()
        # Art → Meldung, die ein anderer Teil des Backends selbst verschickt (send)
        self.extra: dict[str, Extra] = {}
        # Gruppen für diese Meldungen (die aus config/dashboard.yaml stehen in cfg.groups)
        self.extra_groups: dict[str, NotifyGroup] = {}

    async def run(self) -> None:
        tasks = [asyncio.create_task(self._watch())]
        if any(ev.at or ev.remind or self._quiet(ev) for ev in self.cfg.events.values()):
            tasks.append(asyncio.create_task(self._clock()))
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()

    async def _watch(self) -> None:
        while True:
            # Der Zustands-Stream endet, wenn er nicht hinterherkommt – dann neu abonnieren
            async with contextlib.aclosing(self.ha.listen()) as stream:
                async for msg in stream:
                    await self.handle(msg)
            await asyncio.sleep(1)

    async def _clock(self) -> None:
        while True:
            await self.tick(datetime.now().astimezone())
            await asyncio.sleep(20)

    async def tick(self, now: datetime) -> None:
        """Meldungen mit Uhrzeit und Erinnerungen: einmal am Tag, wenn die Entität dann passt.
        Dazu Entwarnungen, wenn sich ein gemeldetes Ereignis lange nicht wiederholt hat."""
        for kind, last in list(self._open.items()):
            if now.timestamp() - last >= self.cfg.events[kind].clear.after_min * 60:
                del self._open[kind]
                await self.cleared(kind)
        for kind, ev in self.cfg.events.items():
            if (ev.at or ev.remind) != f"{now:%H:%M}" or self._daily.get(kind) == now.date():
                continue
            self._daily[kind] = now.date()
            if self._state(ev.entity) == ev.to:
                await self.detected(kind)

    async def handle(self, msg: dict) -> None:
        if msg.get("type") == "snapshot":
            # Gesamtstand (auch nach Neuverbindung) merken, aber nichts melden
            for s in msg.get("states", []):
                if s["entity_id"] in self._kinds:
                    self._remember(s["entity_id"], s["state"])
            return
        if msg.get("type") != "state" or msg.get("entity_id") not in self._kinds:
            return
        eid = msg["entity_id"]
        new = (msg.get("state") or {}).get("state")
        before = self._last.get(eid)
        if not self._remember(eid, new) or before is None or new == before:
            return
        for kind in self._kinds[eid]:
            ev = self.cfg.events[kind]
            if ev.when and self._state(ev.when) != "on":
                continue
            if ev.to in (ANY, new) and new not in ev.skip:
                if kind in self._open:
                    self._open[kind] = time.time()
                if ev.delay_s:
                    task = asyncio.create_task(self._fire(kind, ev.delay_s))
                    self._tasks.add(task)
                    task.add_done_callback(self._tasks.discard)
                else:
                    await self._fire(kind)
            elif ev.clear and ev.clear.to and new == ev.clear.to and before == ev.to:
                await self.cleared(kind)

    async def _fire(self, kind: str, delay: float = 0) -> None:
        if delay:
            await asyncio.sleep(delay)
        ev = self.cfg.events[kind]
        now = time.monotonic()
        cooldown = self.cfg.cooldown_s if ev.cooldown_s is None else ev.cooldown_s
        title = None
        if now - self._sent.get(kind, -1e9) < cooldown:
            # In der Pause nur, wenn es deutlich näher gekommen ist
            if not self._nearer(kind):
                return
            title = ev.nearer.title
        self._sent[kind] = now
        if ev.nearer:
            self._mark[kind] = self._num(ev.nearer.entity)
        if self._quiet(ev):
            self._open[kind] = time.time()
        # Heute schon gemeldet: die Erinnerung kommt erst morgen
        self._daily[kind] = datetime.now().date()
        await self.detected(kind, title)

    def _nearer(self, kind: str) -> bool:
        ev = self.cfg.events[kind]
        if ev.nearer is None:
            return False
        before, now = self._mark.get(kind), self._num(ev.nearer.entity)
        return before is not None and now is not None and now <= before / 2

    @staticmethod
    def _quiet(ev) -> bool:
        return bool(ev.clear and ev.clear.after_min)

    def _remember(self, eid: str, value: str | None) -> bool:
        # Ohne Verbindung zum Gerät zählt der letzte echte Zustand – sonst meldet ein kurzer
        # Aussetzer beim Wiederkommen dasselbe noch einmal
        if value in (None, "unavailable", "unknown"):
            return False
        self._last[eid] = value
        return True

    def _state(self, eid: str) -> str | None:
        return (self.ha.states.get(eid) or {}).get("state")

    def _num(self, eid: str) -> float | None:
        try:
            return float(self._state(eid))
        except (TypeError, ValueError):
            return None

    def _text(self, template: str) -> str:
        def fill(m: re.Match) -> str:
            value = self._state(m[1])
            if m[2] is None:
                return value or "?"
            return self.cfg.tables.get(m[2], {}).get(value or "", "ohne Beschreibung")

        return PLACEHOLDER.sub(fill, template)

    async def detected(self, kind: str, title: str | None = None) -> None:
        ev = self.cfg.events[kind]
        when = datetime.now().astimezone()
        name = None
        camera = ev.camera if isinstance(ev.camera, str) else ev.camera and self.cfg.camera
        if camera:
            try:
                image, _ = await self.ha.camera_snapshot(camera)
                name = await asyncio.to_thread(self.events.add, kind, when, image)
            except (HAError, OSError) as e:
                log.warning("Standbild zur Erkennung fehlt: %s", e)
        body = self._text(ev.body)
        if ev.at is None:
            body = " · ".join(filter(None, [body, f"{when:%H:%M}"]))
        await self.send(
            kind,
            {
                "title": title or self._text(ev.title),
                "body": body,
                "tag": f"meldung-{kind}",
                "url": ev.url,
                "icon": ev.icon,
                "image": f"/api/camera/events/{name}" if name else None,
            },
        )

    async def cleared(self, kind: str) -> None:
        ev = self.cfg.events[kind]
        when = datetime.now().astimezone()
        # Gleicher Tag: die Entwarnung ersetzt die Meldung auf dem Gerät
        await self.send(
            kind,
            {
                "title": ev.clear.title,
                "body": " · ".join(filter(None, [self._text(ev.clear.body), f"{when:%H:%M}"])),
                "tag": f"meldung-{kind}",
                "url": ev.url,
                "icon": ev.icon,
            },
        )

    # ---- Was man einschalten kann ------------------------------------------------------------
    # Eingeschaltet wird je Gruppe (oder je Meldung ohne Gruppe): der „Schlüssel“. Gerechnet wird
    # mit den einzelnen Meldungen, damit Rechte (Kamera, Seite) je Meldung gelten.

    @property
    def groups(self) -> dict[str, NotifyGroup]:
        return {**self.cfg.groups, **self.extra_groups}

    def _kinds_all(self) -> dict:
        return {**self.cfg.events, **self.extra}

    def _key(self, kind: str) -> str:
        """Unter diesem Schlüssel schaltet man die Meldung ein: Gruppe oder sie selbst."""
        item = self._kinds_all().get(kind)
        return item.group if item is not None and item.group else kind

    def _allowed(self, kind: str, perms) -> bool:
        if kind in self.extra:
            return self.extra[kind].page in perms.pages
        return not self.cfg.events[kind].camera or perms.camera

    def _camera(self, key: str) -> bool:
        return any(ev.camera for k, ev in self.cfg.events.items() if k == key or ev.group == key)

    def available(self, user: User) -> list[str]:
        """Was dieses Konto einschalten darf, in Anzeige-Reihenfolge (Gruppen statt ihrer
        Meldungen; eine Gruppe, sobald das Konto eine ihrer Meldungen bekommen darf)."""
        perms = user.perms
        keys = (self._key(k) for k in self._kinds_all() if self._allowed(k, perms))
        return list(dict.fromkeys(keys))

    def visible(self, user: User) -> set[str]:
        """Meldungsarten im Verlauf: was das Konto bekommen darf."""
        return {k for k in self._kinds_all() if self._allowed(k, user.perms)}

    def normalize(self, keys: list[str]) -> list[str]:
        """Abos auf den heutigen Stand: einzelne Meldungen einer Gruppe werden zur Gruppe,
        Unbekanntes fällt weg (alte Abos vor einer Umstellung)."""
        known = set(self._kinds_all()) | set(self.groups)
        return list(dict.fromkeys(self._key(k) for k in keys if k in known))

    def catalog(self, user: User) -> list[dict]:
        """Die Schalter in den Einstellungen, je mit Info, was darunter gemeldet wird"""
        out = []
        groups = self.groups
        for key in self.available(user):
            if key in groups:
                title, info = groups[key].title, groups[key].info
            elif key in self.extra:
                title, info = self.extra[key].title, self.extra[key].info
            else:
                ev = self.cfg.events[key]
                # „Alarm {sensor.…}“ heißt in den Einstellungen nur „Alarm“
                title, info = PLACEHOLDER.sub("", ev.title).strip(), ev.info
            icon = self.cfg.events[key].icon if key in self.cfg.events else None
            out.append(
                {
                    "kind": key,
                    "title": title,
                    "info": info,
                    "icon": icon,
                    "camera": self._camera(key),
                }
            )
        return out

    def recipients(self, kind: str) -> list[Device]:
        key = self._key(kind)
        users = self.users.load()
        out = []
        for d in self.devices.load():
            acc = users.get(d.user)
            # Konto weg oder Recht entzogen (Kamera, Seite): nichts mehr schicken. Ältere Abos
            # (einzelne Meldung einer heutigen Gruppe) gelten für die ganze Gruppe, wie angezeigt
            if (
                acc is not None
                and key in self.normalize(d.events)
                and self._allowed(kind, acc.effective())
            ):
                out.append(d)
        return out

    async def send(self, kind: str, payload: dict, devices: list[Device] | None = None) -> int:
        targets = self.recipients(kind) if devices is None else devices
        # Art fürs Symbol am Handy (Farbe des Bereichs, sw.js)
        payload = {**payload, "kind": kind}
        results = await asyncio.gather(
            *(asyncio.to_thread(self._push, d, payload) for d in targets)
        )
        sent = sum(results)
        # Testmeldungen (an ein bestimmtes Gerät) gehören nicht in den Verlauf
        if devices is None and self.history is not None:
            entry = {
                "ts": time.time(),
                "time": datetime.now().astimezone().isoformat(timespec="seconds"),
                "kind": kind,
                "title": payload.get("title"),
                "body": payload.get("body"),
                "url": payload.get("url"),
                "icon": payload.get("icon"),
                "image": payload.get("image"),
                "devices": len(targets),
                "sent": sent,
            }
            try:
                await asyncio.to_thread(self.history.add, entry)
            except OSError as e:
                log.warning("Meldung nicht in den Verlauf geschrieben: %s", e)
        return sent

    def _push(self, device: Device, payload: dict) -> bool:
        try:
            webpush(
                subscription_info=device.sub.model_dump(),
                data=json.dumps(payload),
                vapid_private_key=self.vapid,
                vapid_claims={"sub": self.subject},
                ttl=PUSH_TTL_S,
                headers={"Urgency": "high"},
                timeout=10,
            )
            return True
        except WebPushException as e:
            status = e.response.status_code if e.response is not None else None
            if status in (404, 410):
                # Gerät hat Meldungen abbestellt oder die App gelöscht
                self.devices.remove(device.sub.endpoint)
                log.info("Push-Gerät von %s entfernt (%s)", device.user, status)
            else:
                log.warning("Push an %s fehlgeschlagen: %s", device.user, e)
        except Exception as e:  # noqa: BLE001 – ein Gerät darf die anderen nicht aufhalten
            log.warning("Push an %s fehlgeschlagen: %s", device.user, e)
        return False
