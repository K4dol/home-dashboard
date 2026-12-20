"""MeshCore: Heltec V3 mit Companion-Firmware im WLAN (TCP, Port 5000).

Das Backend hält die einzige Verbindung zum Heltec: es holt Nachrichten ab, schickt welche,
liest die Funk-Statistik und fragt den eigenen Repeater per Funk ab (Login mit dem Passwort
aus der .env, dann Status und Nachbarn). Nachrichten, Verlauf und die schon gemeldeten Knoten
liegen in data/mesh.json.

Der Companion nimmt nur einen Client an: solange das Dashboard verbunden ist, kommt die
MeshCore-App nicht per WLAN an ihn heran.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import logging
import os
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from hashlib import sha256
from pathlib import Path

from meshcore import EventType, MeshCore

from homedash.config import MeshConfig

log = logging.getLogger("homedash.mesh")

# Knotentypen in Adverts und Kontakten
TYPES = {1: "chat", 2: "repeater", 3: "room", 4: "sensor"}
REPEATER = 2
# Auto-Add (Companion ab v1.12): alle Knotentypen, bei voller Liste den ältesten ersetzen
AUTOADD = 0x1F
# MeshCore schickt höchstens 160 Byte Text; im Kanal steht „Name: “ davor
MAX_TEXT_BYTES = 150
MAX_MESSAGES = 500
LOCAL_EVERY_S = 300
REPEATER_EVERY_S = 900
# So lange gilt eine Anmeldung am Repeater; danach vor dem Status neu anmelden
LOGIN_EVERY_S = 3600
# Zwischen zwei Abfragen von Hand mindestens so lange warten (Sendezeit im Funk)
REFRESH_GAP_S = 120
KEEP_S = 7 * 86400
# Antwort über Funk (Login, Status, Nachbarn) – über mehrere Hops dauert das
RADIO_TIMEOUT_S = 20
RECONNECT_S = (5, 15, 30, 60)
# Ohne das hängt ein Verbindungsversuch bei weg gewesenem WLAN gut zwei Minuten (TCP-Timeout)
CONNECT_TIMEOUT_S = 20
# Trace über den eigenen Repeater zu einem Nachbarn: höchstens so oft
TRACE_GAP_S = 30
TRACE_MAX_S = 60
# Uhr des Heltec nachstellen, wenn sie so weit danebenliegt
CLOCK_DRIFT_S = 30

# Kanalname: 32 Byte im Gerät, eins davon für das Ende
MAX_CHANNEL_NAME_BYTES = 31
CHANNEL_KEY = re.compile(r"^[0-9a-fA-F]{32}$")

Notify = Callable[[str, dict], Awaitable[object]]


class MeshError(Exception):
    """Text ist für die Anzeige."""


def _prefix(key: str, n: int = 12) -> str:
    return key[:n].lower()


def hops(path_len: int | None) -> int | None:
    """Pfadlänge aus dem Protokoll: 255 bzw. -1 = Flood ohne bekannten Weg"""
    return None if path_len is None or path_len < 0 or path_len == 255 else path_len


def channel_key(name: str) -> bytes:
    """Hashtag-Kanäle (#public) haben keinen geheimen Schlüssel: er ergibt sich aus dem Namen"""
    return sha256(name.encode()).digest()[:16]


def split_channel_text(text: str) -> tuple[str | None, str]:
    """Kanalnachrichten tragen den Absender im Text: „Name: Hallo“"""
    name, sep, rest = text.partition(": ")
    if sep and name and len(name) <= 32:
        return name, rest
    return None, text


def rates(samples: list[dict], keys: tuple[str, ...]) -> list[dict]:
    """Zähler-Stände → je Stunde (bzw. Sendezeit-Anteil in %) zwischen zwei Abfragen.
    Nach einem Neustart (Laufzeit kleiner) fehlt der Abschnitt statt negativ zu werden."""
    out = []
    for a, b in itertools.pairwise(samples):
        dt = (b["t"] - a["t"]) / 1000
        if dt <= 0 or (b.get("uptime") or 0) < (a.get("uptime") or 0):
            continue
        row = {"t": b["t"]}
        for k in keys:
            if a.get(k) is None or b.get(k) is None or b[k] < a[k]:
                row[k] = None
            elif k.endswith("air"):
                row[k] = (b[k] - a[k]) / dt * 100
            else:
                row[k] = (b[k] - a[k]) / dt * 3600
        out.append(row)
    return out


class MeshStore:
    """Nachrichten, Verlauf der Zähler, letzter Repeater-Stand und schon gemeldete Knoten."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict = {}
        if path.exists():
            try:
                self.data = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError) as e:
                log.warning("mesh.json nicht lesbar, beginne leer: %s", e)
        for k, empty in (
            ("messages", []),
            ("local", []),
            ("repeater", []),
            ("known", []),
            ("status", None),
            ("traces", {}),
        ):
            self.data.setdefault(k, empty)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, separators=(",", ":")), "utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def add_sample(self, kind: str, sample: dict) -> None:
        cut = sample["t"] - KEEP_S * 1000
        self.data[kind] = [s for s in self.data[kind] if s["t"] >= cut] + [sample]
        self.save()

    def add_message(self, msg: dict) -> None:
        self.data["messages"] = (self.data["messages"] + [msg])[-MAX_MESSAGES:]
        self.save()

    def update_message(self, mid: str, **fields) -> None:
        for m in self.data["messages"]:
            if m["id"] == mid:
                m.update(fields)
                self.save()
                return

    def learn(self, prefixes: list[str]) -> list[str]:
        """Neue Knoten (8-stelliger Schlüssel-Anfang) merken; zurück kommen die neuen"""
        known = set(self.data["known"])
        new = [p for p in dict.fromkeys(prefixes) if p not in known]
        if new:
            self.data["known"] += new
            self.save()
        return new


class Mesh:
    def __init__(
        self,
        cfg: MeshConfig | None,
        password: str,
        store: MeshStore,
        notify: Notify | None = None,
    ):
        self.cfg = cfg
        self.password = password
        self.store = store
        self.notify = notify
        self.mc: MeshCore | None = None
        self.connected = False
        self.error: str | None = None
        self.device: dict = {}
        self.info: dict = {}
        self.stats: dict = {}
        self.channels: list[dict] = []
        # Letzter Stand der Kontakte (bleibt beim Verbindungsabbruch sichtbar)
        self.contacts: dict[str, dict] = {}
        self.repeater_error: str | None = None
        self._lock = asyncio.Lock()
        self._login_t = 0.0
        self._refreshed = 0.0
        # Erwartete Bestätigung (Code) → Nachricht
        self._pending: dict[str, str] = {}
        self._tasks: set[asyncio.Task] = set()
        self._ids = itertools.count(int(time.time() * 1000))
        self._wake = asyncio.Event()
        # Laufende Traces: Kennung → Antwort
        self._traces: dict[int, asyncio.Future] = {}
        self._traced = 0.0

    @property
    def configured(self) -> bool:
        return self.cfg is not None

    @property
    def repeater_key(self) -> str | None:
        return self.cfg.repeater.lower() if self.cfg and self.cfg.repeater else None

    # ---- Verbindung -------------------------------------------------------------------------

    async def run(self) -> None:
        for attempt in itertools.count():
            started = time.monotonic()
            try:
                await self._session()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 – Verbindung neu aufbauen, egal woran es lag
                self.error = (
                    str(e) if isinstance(e, MeshError) else f"Heltec nicht erreichbar ({e})"
                )
                log.warning("MeshCore: %s", self.error)
            finally:
                self.connected = False
                self.mc = None
            # Lief die Verbindung eine Weile, gleich wieder kurz warten
            if time.monotonic() - started > 600:
                attempt = 0
            await asyncio.sleep(RECONNECT_S[min(attempt, len(RECONNECT_S) - 1)])

    async def _session(self) -> None:
        try:
            mc = await asyncio.wait_for(
                MeshCore.create_tcp(
                    self.cfg.host, self.cfg.port, default_timeout=10, only_error=True
                ),
                CONNECT_TIMEOUT_S,
            )
        except TimeoutError:
            raise MeshError("Heltec nimmt keine Verbindung an (Zeitüberschreitung)") from None
        if mc is None:
            raise MeshError("Heltec antwortet nicht (Companion-Firmware mit WLAN?)")
        self.mc = mc
        lost = asyncio.Event()
        self._wake.clear()

        def on_lost(_) -> None:
            lost.set()
            self._wake.set()

        try:
            mc.subscribe(EventType.DISCONNECTED, on_lost)
            mc.subscribe(EventType.CONTACT_MSG_RECV, self._on_direct)
            mc.subscribe(EventType.CHANNEL_MSG_RECV, self._on_channel)
            mc.subscribe(EventType.MESSAGES_WAITING, lambda _: self._spawn(self._fetch()))
            mc.subscribe(EventType.ACK, self._on_ack)
            mc.subscribe(EventType.TRACE_DATA, self._on_trace)
            for t in (EventType.ADVERTISEMENT, EventType.PATH_UPDATE, EventType.NEW_CONTACT):
                mc.subscribe(t, lambda _: self._spawn(self._contacts()))
            await self._setup()
            self.connected = True
            self.error = None
            log.info("MeshCore verbunden: %s", self.info.get("name"))
            await self._fetch()
            await self._poll(lost)
        finally:
            for task in list(self._tasks):
                task.cancel()
            with contextlib.suppress(Exception):
                await mc.disconnect()

    async def _poll(self, lost: asyncio.Event) -> None:
        next_local = 0.0
        next_repeater = time.monotonic() + 30
        failures = 0
        while not lost.is_set():
            now = time.monotonic()
            if now >= next_local:
                next_local = now + LOCAL_EVERY_S
                if await self._local():
                    failures = 0
                else:
                    failures += 1
                    # Heltec neu gestartet oder WLAN weg: die TCP-Verbindung hängt dann oft nur
                    if failures >= 3:
                        raise MeshError("Heltec antwortet nicht mehr")
                    next_local = now + 30
            if lost.is_set():
                break
            if self._wake.is_set() or now >= next_repeater:
                self._wake.clear()
                next_repeater = now + REPEATER_EVERY_S
                await self._repeater()
            wait = min(next_local, next_repeater) - time.monotonic()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), max(1, wait))
        raise MeshError("Verbindung zum Heltec getrennt")

    async def _cmd(self, name: str, *args, **kw):
        """Ein Befehl an den Heltec; Antworten kommen ohne Bezug zurück, also nacheinander"""
        async with self._lock:
            return await getattr(self.mc.commands, name)(*args, **kw)

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _setup(self) -> None:
        mc = self.mc
        self.info = dict(mc.self_info)
        dev = await self._cmd("send_device_query")
        if dev.type == EventType.DEVICE_INFO:
            self.device = dev.payload
        # Uhr stellen: „zuletzt gehört“ und Nachrichten-Zeiten kommen vom Heltec
        now = await self._cmd("get_time")
        if (
            now.type == EventType.CURRENT_TIME
            and abs(now.payload["time"] - time.time()) > CLOCK_DRIFT_S
        ):
            await self._cmd("set_time", int(time.time()))
        # Gehörte Knoten speichern (sonst stünde der Repeater nie in den Kontakten)
        if self.info.get("manual_add_contacts"):
            await self._cmd("set_manual_add_contacts", False)
        auto = await self._cmd("get_autoadd_config")
        if auto.type == EventType.AUTOADD_CONFIG and auto.payload.get("config") != AUTOADD:
            await self._cmd("set_autoadd_config", AUTOADD)
        channels = []
        for idx in range(self._max_channels):
            ch = await self._channel(idx)
            if ch is False:
                break
            if ch:
                channels.append(ch)
        self.channels = channels
        await self._contacts(initial=True)

    # ---- Kanäle -----------------------------------------------------------------------------

    @property
    def _max_channels(self) -> int:
        return min(int(self.device.get("max_channels") or 8), 40)

    async def _channel(self, idx: int) -> dict | None | bool:
        """Kanal im Slot idx; None = Slot frei, False = kein solcher Slot"""
        ch = await self._cmd("get_channel", idx)
        if ch.type != EventType.CHANNEL_INFO:
            return False
        name = ch.payload.get("channel_name")
        if not name:
            return None
        secret = ch.payload.get("channel_secret") or b""
        return {"idx": idx, "name": name, "key": bytes(secret).hex()}

    async def add_channel(self, name: str, key: str | None = None) -> dict:
        """#name: Hashtag-Kanal (Schlüssel aus dem Namen). Sonst privat: Schlüssel aus 32 Hex-Zeichen
        oder neu ausgewürfelt – wer mitlesen soll, braucht Name und Schlüssel."""
        if not self.connected:
            raise MeshError("Keine Verbindung zum Heltec.")
        name = name.strip()
        hashtag = name.startswith("#")
        if hashtag:
            # Die Apps schreiben Hashtag-Kanäle klein; nur so passt der Schlüssel
            name = name.lower()
            if key:
                raise MeshError("Hashtag-Kanäle haben keinen eigenen Schlüssel.")
        if len(name.lstrip("#")) == 0 or ":" in name:
            raise MeshError("Ungültiger Kanalname.")
        if len(name.encode()) > MAX_CHANNEL_NAME_BYTES:
            raise MeshError(f"Kanalname zu lang (höchstens {MAX_CHANNEL_NAME_BYTES} Byte).")
        if key and not CHANNEL_KEY.match(key):
            raise MeshError("Der Schlüssel muss aus 32 Hex-Zeichen bestehen.")
        secret = channel_key(name) if hashtag else bytes.fromhex(key) if key else None
        secret = secret or secrets.token_bytes(16)
        for c in self.channels:
            if c["name"].lower() == name.lower():
                raise MeshError(f"Den Kanal {c['name']} gibt es schon.")
            if c["key"] == secret.hex():
                raise MeshError(f"Dieser Schlüssel gehört schon zu {c['name']}.")
        used = {c["idx"] for c in self.channels}
        idx = next((i for i in range(self._max_channels) if i not in used), None)
        if idx is None:
            raise MeshError("Alle Kanal-Plätze des Heltec sind belegt.")
        r = await self._cmd("set_channel", idx, name, secret)
        ch = await self._channel(idx) if r.type != EventType.ERROR else None
        if not ch:
            raise MeshError("Der Heltec hat den Kanal nicht übernommen.")
        self.channels = sorted([*self.channels, ch], key=lambda c: c["idx"])
        log.info("MeshCore: Kanal %s angelegt (Platz %d)", name, idx)
        return ch

    async def remove_channel(self, idx: int) -> None:
        """Platz leeren; die gespeicherten Nachrichten des Kanals gehen mit, sonst landeten sie im
        nächsten Kanal auf diesem Platz."""
        if not self.connected:
            raise MeshError("Keine Verbindung zum Heltec.")
        ch = next((c for c in self.channels if c["idx"] == idx), None)
        if ch is None:
            raise MeshError("Unbekannter Kanal.")
        r = await self._cmd("set_channel", idx, "", bytes(16))
        if r.type == EventType.ERROR:
            raise MeshError("Der Heltec hat den Kanal nicht entfernt.")
        self.channels = [c for c in self.channels if c["idx"] != idx]
        self.store.data["messages"] = [
            m for m in self.store.data["messages"] if m["conv"] != f"c{idx}"
        ]
        self.store.save()
        log.info("MeshCore: Kanal %s entfernt", ch["name"])

    # ---- Kontakte ---------------------------------------------------------------------------

    async def _contacts(self, initial: bool = False) -> None:
        # Allererster Start: was der Heltec schon kennt, ist nicht neu
        silent = initial and not self.store.data["known"]
        async with self._lock:
            await self.mc.commands.get_contacts()
        if self.repeater_key and self.repeater_key not in self.mc.contacts:
            await self._add_repeater()
        self.contacts = dict(self.mc.contacts)
        fresh = self.store.learn([_prefix(k, 8) for k in self.contacts if not self._is_repeater(k)])
        for p in [] if silent else fresh:
            c = next(c for k, c in self.contacts.items() if k.startswith(p))
            kind = {"repeater": "Repeater", "room": "Raum-Server", "sensor": "Sensor"}.get(
                TYPES.get(c["type"]), "Knoten"
            )
            hop = hops(c.get("out_path_len"))
            await self._notify(
                "mesh_node",
                "Neuer Mesh-Knoten",
                f"{c.get('adv_name') or p} ({kind})"
                + (f" · {hop} Hops" if hop else " · direkt" if hop == 0 else ""),
            )

    def _is_repeater(self, key: str) -> bool:
        return self.repeater_key is not None and key.lower() == self.repeater_key

    async def _add_repeater(self) -> None:
        """Noch nie gehört: als Kontakt mit Flood-Weg anlegen, sonst lehnt der Heltec den
        Login ab. Name und Weg ersetzt das nächste Advert des Repeaters."""
        contact = {
            "public_key": self.repeater_key,
            "type": REPEATER,
            "flags": 0,
            "out_path_len": -1,
            "out_path_hash_mode": -1,
            "out_path": "",
            "adv_name": "Repeater",
            "last_advert": 0,
            "adv_lat": 0.0,
            "adv_lon": 0.0,
        }
        r = await self._cmd("add_contact", contact)
        if r.type == EventType.ERROR:
            log.warning("Repeater nicht als Kontakt angelegt: %s", r.payload)
            return
        self.store.learn([_prefix(self.repeater_key, 8)])
        async with self._lock:
            await self.mc.commands.get_contacts()

    def _contact(self, prefix: str) -> dict | None:
        prefix = prefix.lower()
        return next((c for k, c in self.contacts.items() if k.startswith(prefix)), None)

    def _name(self, prefix: str) -> str | None:
        c = self._contact(prefix)
        return c.get("adv_name") if c else None

    # ---- Zähler -----------------------------------------------------------------------------

    async def _local(self) -> bool:
        core = await self._cmd("get_stats_core")
        radio = await self._cmd("get_stats_radio")
        packets = await self._cmd("get_stats_packets")
        if EventType.ERROR in (core.type, radio.type, packets.type):
            return False
        c, r, p = core.payload, radio.payload, packets.payload
        self.stats = {"t": int(time.time() * 1000), **c, **r, **p}
        self.store.add_sample(
            "local",
            {
                "t": self.stats["t"],
                "uptime": c.get("uptime_secs"),
                "rx": p.get("recv"),
                "tx": p.get("sent"),
                "flood_rx": p.get("flood_rx"),
                "direct_rx": p.get("direct_rx"),
                "tx_air": r.get("tx_air_secs"),
                "rx_air": r.get("rx_air_secs"),
                "noise": r.get("noise_floor"),
            },
        )
        return True

    async def _repeater(self) -> None:
        if not self.repeater_key:
            return
        if not self.password:
            self.repeater_error = "In der Server-.env fehlt MESHCORE_REPEATER_PASSWORD."
            return
        contact = self.contacts.get(self.repeater_key)
        if contact is None:
            self.repeater_error = "Repeater steht nicht in den Kontakten des Heltec."
            return
        if time.time() - self._login_t > LOGIN_EVERY_S:
            ok = await self._cmd(
                "send_login_sync", contact, self.password, min_timeout=RADIO_TIMEOUT_S
            )
            if ok is None:
                self.repeater_error = "Repeater antwortet nicht auf den Login (Funk oder Passwort)."
                return
            self._login_t = time.time()
        status = await self._cmd("req_status_sync", contact, min_timeout=RADIO_TIMEOUT_S)
        if status is None:
            # Anmeldung abgelaufen (Repeater neu gestartet)? Beim nächsten Mal neu anmelden
            self._login_t = 0
            self.repeater_error = "Repeater hat den Status nicht geschickt."
            return
        neighbours = await self._cmd("fetch_all_neighbours", contact, min_timeout=RADIO_TIMEOUT_S)
        t = int(time.time() * 1000)
        self.repeater_error = None
        nb = [
            {"prefix": n["pubkey"], "secs_ago": n["secs_ago"], "snr": n["snr"]}
            for n in (neighbours or {}).get("neighbours", [])
        ]
        last = self.store.data["status"] or {}
        self.store.data["status"] = {
            "t": t,
            "status": status,
            # Ohne Antwort auf die Nachbarn-Abfrage die letzte Liste behalten
            "neighbours": nb if neighbours is not None else last.get("neighbours", []),
            "neighbours_t": t if neighbours is not None else last.get("neighbours_t"),
        }
        self.store.add_sample(
            "repeater",
            {
                "t": t,
                "uptime": status.get("uptime"),
                "rx": status.get("nb_recv"),
                "tx": status.get("nb_sent"),
                "flood_rx": status.get("recv_flood"),
                "direct_rx": status.get("recv_direct"),
                "flood_tx": status.get("sent_flood"),
                "direct_tx": status.get("sent_direct"),
                "dups": (status.get("flood_dups") or 0) + (status.get("direct_dups") or 0),
                "tx_air": status.get("airtime"),
                "rx_air": status.get("rx_airtime"),
                "noise": status.get("noise_floor"),
            },
        )
        for p in self.store.learn([n["prefix"][:8] for n in nb]):
            n = next(x for x in nb if x["prefix"].startswith(p))
            await self._notify(
                "mesh_node",
                "Repeater hört einen neuen Knoten",
                f"{self._name(p) or p} · SNR {n['snr']:.1f} dB".replace(".", ","),
            )

    async def refresh_repeater(self) -> None:
        """Repeater jetzt abfragen (von Hand)"""
        if not self.connected:
            raise MeshError("Keine Verbindung zum Heltec.")
        if not self.repeater_key:
            raise MeshError("Kein Repeater eingerichtet.")
        if time.monotonic() - self._refreshed < REFRESH_GAP_S:
            raise MeshError("Gerade erst abgefragt – bitte zwei Minuten warten.")
        self._refreshed = time.monotonic()
        self._wake.set()

    async def trace(self, prefix: str) -> dict:
        """Testpaket Heltec → eigener Repeater → Nachbar → zurück. Jeder Repeater auf dem Weg
        schreibt dazu, wie gut er es gehört hat; ohne Login, es reicht das erste Schlüssel-Byte
        (das kann zwei Repeater treffen). Kommt nichts zurück, ist eine der Strecken tot."""
        if not self.connected:
            raise MeshError("Keine Verbindung zum Heltec.")
        if not self.repeater_key:
            raise MeshError("Kein Repeater eingerichtet.")
        prefix = prefix.lower()
        st = self.store.data["status"] or {}
        if prefix not in {n["prefix"][:8].lower() for n in st.get("neighbours", [])}:
            raise MeshError("Unbekannter Nachbar.")
        if self._traces or time.monotonic() - self._traced < TRACE_GAP_S:
            raise MeshError("Gerade lief ein Trace – bitte eine halbe Minute warten.")
        self._traced = time.monotonic()
        own, hop = self.repeater_key[:2], prefix[:2]
        tag = secrets.randbits(32) or 1
        answer = asyncio.get_running_loop().create_future()
        self._traces[tag] = answer
        started = time.monotonic()
        try:
            r = await self._cmd("send_trace", tag=tag, path=f"{own},{hop},{own}")
            if r.type == EventType.ERROR:
                raise MeshError("Der Heltec hat den Trace nicht gesendet.")
            wait = (r.payload.get("suggested_timeout") or 0) / 1000 * 2
            try:
                data = await asyncio.wait_for(answer, min(max(wait, RADIO_TIMEOUT_S), TRACE_MAX_S))
            except TimeoutError:
                data = None
        finally:
            self._traces.pop(tag, None)
        result: dict = {"t": int(time.time() * 1000), "ok": data is not None}
        if data is not None:
            # SNR, mit dem jeder Empfänger das Paket gehört hat: Repeater, Nachbar, Repeater, Heltec
            snrs = [n.get("snr") for n in data.get("path") or []]
            result["ms"] = round((time.monotonic() - started) * 1000)
            result["snr"] = snrs if len(snrs) == 4 else None
        self.store.data["traces"][prefix] = result
        self.store.save()
        log.info("MeshCore: Trace zu %s: %s", prefix, result)
        return result

    async def _on_trace(self, ev) -> None:
        answer = self._traces.get(ev.payload.get("tag"))
        if answer is not None and not answer.done():
            answer.set_result(ev.payload)

    # ---- Nachrichten ------------------------------------------------------------------------

    async def _fetch(self) -> None:
        """Wartende Nachrichten abholen; sie kommen als Ereignis an _on_direct/_on_channel"""
        while self.mc is not None:
            r = await self._cmd("get_msg")
            if r.type in (EventType.NO_MORE_MSGS, EventType.ERROR):
                return

    def _message(self, **fields) -> dict:
        return {"id": str(next(self._ids)), "t": int(time.time() * 1000), **fields}

    async def _on_direct(self, ev) -> None:
        p = ev.payload
        # 1 = Antwort auf einen Befehl an einen Repeater (CLI), keine Nachricht;
        # 2 = Nachricht aus einem Raum-Server (mit Unterschrift des Verfassers)
        if p.get("txt_type") == 1:
            return
        prefix = p["pubkey_prefix"]
        name = self._name(prefix) or prefix
        msg = self._message(
            dir="in",
            conv=f"d{prefix}",
            name=name,
            text=p.get("text", ""),
            hops=hops(p.get("path_len")),
            snr=p.get("SNR"),
        )
        self.store.add_message(msg)
        await self._notify("mesh_direct", f"Mesh · {name}", msg["text"], msg["conv"])

    async def _on_channel(self, ev) -> None:
        p = ev.payload
        if p.get("txt_type") not in (0, None):
            return
        idx = p.get("channel_idx", 0)
        name, text = split_channel_text(p.get("text", ""))
        msg = self._message(
            dir="in",
            conv=f"c{idx}",
            name=name,
            text=text,
            hops=hops(p.get("path_len")),
            snr=p.get("SNR"),
        )
        self.store.add_message(msg)
        chan = next((c["name"] for c in self.channels if c["idx"] == idx), f"Kanal {idx}")
        await self._notify(
            "mesh_channel", f"Mesh · {chan}", f"{name}: {text}" if name else text, msg["conv"]
        )

    async def _on_ack(self, ev) -> None:
        mid = self._pending.pop(ev.payload.get("code", ""), None)
        if mid:
            self.store.update_message(mid, status="acked")

    async def send(self, conv: str, text: str) -> dict:
        """conv: „c<Kanal>“ oder „d<Schlüssel-Anfang>“ (12 Hex-Zeichen, aus den Kontakten)"""
        text = text.strip()
        if not text:
            raise MeshError("Leere Nachricht.")
        if not self.connected:
            raise MeshError("Keine Verbindung zum Heltec.")
        me = self.info.get("name") or ""
        if conv.startswith("c"):
            idx = int(conv[1:])
            if idx not in {c["idx"] for c in self.channels}:
                raise MeshError("Unbekannter Kanal.")
            if len(f"{me}: {text}".encode()) > MAX_TEXT_BYTES:
                raise MeshError("Nachricht zu lang.")
            r = await self._cmd("send_chan_msg", idx, text)
            if r.type == EventType.ERROR:
                raise MeshError("Der Heltec hat die Nachricht nicht angenommen.")
            msg = self._message(dir="out", conv=conv, name=me, text=text, status="sent")
            self.store.add_message(msg)
            return msg
        contact = self._contact(conv[1:]) if len(conv) == 13 else None
        if contact is None:
            raise MeshError("Unbekannter Kontakt.")
        if len(text.encode()) > MAX_TEXT_BYTES:
            raise MeshError("Nachricht zu lang.")
        r = await self._cmd("send_msg", contact, text)
        if r.type == EventType.ERROR:
            raise MeshError("Der Heltec hat die Nachricht nicht angenommen.")
        msg = self._message(dir="out", conv=conv, name=me, text=text, status="sent")
        self.store.add_message(msg)
        code = r.payload["expected_ack"].hex()
        self._pending[code] = msg["id"]
        self._spawn(self._expire(code, r.payload.get("suggested_timeout", 10000) / 1000 * 2))
        return msg

    async def _expire(self, code: str, after: float) -> None:
        await asyncio.sleep(max(after, 15))
        mid = self._pending.pop(code, None)
        if mid:
            self.store.update_message(mid, status="unconfirmed")

    async def _notify(self, kind: str, title: str, body: str, conv: str | None = None) -> None:
        if self.notify is None:
            return
        # Gleicher Tag ersetzt die Meldung davor: je Unterhaltung nur die neueste
        tag = f"{kind}-{conv}" if conv else kind
        try:
            await self.notify(kind, {"title": title, "body": body, "tag": tag, "url": "/mesh/"})
        except Exception as e:  # noqa: BLE001 – eine Meldung darf die Verbindung nicht kosten
            log.warning("Mesh-Meldung nicht verschickt: %s", e)

    # ---- Anzeige ----------------------------------------------------------------------------

    def snapshot(self, hours: int = 24, keys: bool = False) -> dict:
        """keys: Kanal-Schlüssel mitgeben (wer sie kennt, liest private Kanäle mit)"""
        if not self.configured:
            return {"configured": False}
        cut = (time.time() - hours * 3600) * 1000
        contacts = []
        for key, c in self.contacts.items():
            contacts.append(
                {
                    "key": key,
                    "prefix": _prefix(key),
                    "name": c.get("adv_name") or _prefix(key, 8),
                    "type": TYPES.get(c.get("type"), "chat"),
                    "hops": hops(c.get("out_path_len")),
                    # lastmod: Uhr des Heltec, als das letzte Advert ankam; ohne Advert (von
                    # Hand angelegt) nie gehört
                    "heard": (c.get("lastmod") or 0) * 1000 if c.get("last_advert") else None,
                    "lat": c.get("adv_lat") or None,
                    "lon": c.get("adv_lon") or None,
                    "own_repeater": self._is_repeater(key),
                }
            )
        contacts.sort(key=lambda c: c["heard"] or 0, reverse=True)
        st = self.store.data["status"]
        repeater = None
        if self.repeater_key:
            contact = next((c for c in contacts if c["own_repeater"]), None)
            repeater = {
                "key": self.repeater_key,
                "name": contact["name"] if contact else "Repeater",
                "error": self.repeater_error,
                "t": st and st["t"],
                "status": st and st["status"],
                "neighbours": [
                    {
                        **n,
                        "name": self._name(n["prefix"]),
                        "heard": st["t"] - n["secs_ago"] * 1000,
                        "trace": self.store.data["traces"].get(n["prefix"][:8].lower()),
                    }
                    for n in (st["neighbours"] if st else [])
                ],
                "traffic": rates(
                    [x for x in self.store.data["repeater"] if x["t"] >= cut],
                    ("rx", "tx", "flood_rx", "direct_rx", "tx_air", "dups"),
                ),
            }
        info, dev = self.info, self.device
        return {
            "configured": True,
            "connected": self.connected,
            "error": self.error,
            "node": {
                "name": info.get("name"),
                "key": info.get("public_key"),
                "model": dev.get("model"),
                "firmware": dev.get("ver"),
                "build": dev.get("fw_build"),
                "freq": info.get("radio_freq"),
                "bw": info.get("radio_bw"),
                "sf": info.get("radio_sf"),
                "cr": info.get("radio_cr"),
                "tx_power": info.get("tx_power"),
                "host": self.cfg.host,
            },
            "stats": {k: v for k, v in self.stats.items() if k != "battery_mv"},
            "traffic": rates(
                [x for x in self.store.data["local"] if x["t"] >= cut], ("rx", "tx", "tx_air")
            ),
            "repeater": repeater,
            "contacts": contacts,
            "channels": [
                {**c, "hashtag": c["name"].startswith("#")}
                if keys
                else {"idx": c["idx"], "name": c["name"], "hashtag": c["name"].startswith("#")}
                for c in self.channels
            ],
            "messages": self.store.data["messages"][-200:],
        }
