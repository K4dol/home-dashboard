"""Einstellungen: Geheimnisse und Adressen aus .env, Freigaben aus config/dashboard.yaml."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, ClassVar, Literal

import yaml
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # Home Assistant, e.g. http://homeassistant.local:8123
    ha_url: str = "http://homeassistant.local:8123"
    # Langlebiger Zugriffstoken (HA → Profil → Sicherheit)
    ha_token: SecretStr = SecretStr("")
    # TeslaMate-Datenbank (Rolle nur mit SELECT), z. B. postgresql://homedash:…@host:5432/teslamate
    teslamate_db_url: SecretStr = SecretStr("")
    # go2rtc (Live-Bild, Gegensprechen) – lauscht nur lokal, siehe deploy/go2rtc.yaml
    go2rtc_url: str = "http://127.0.0.1:1984"
    # NAS mit den Aufnahmen der Kamera (FTP-Upload), per SMB nur gelesen
    nas_host: str = ""
    nas_share: str = ""
    nas_path: str = ""
    nas_user: str = ""
    nas_password: SecretStr = SecretStr("")
    # Server und Netzwerk (Bereich Netzwerk): Zugänge nur zum Lesen, siehe README → Server und Netzwerk
    proxmox_url: str = ""
    # API-Token „benutzer@pam!name=geheimnis“ mit der Rolle PVEAuditor
    proxmox_token: SecretStr = SecretStr("")
    # Docker-Engine-APIs, „name=http://host:2375, …“
    docker_hosts: str = ""
    opnsense_url: str = ""
    opnsense_key: SecretStr = SecretStr("")
    opnsense_secret: SecretStr = SecretStr("")
    # UniFi OS mit Network-App, API-Schlüssel aus Network → Einstellungen → Integrationen
    unifi_url: str = ""
    unifi_key: SecretStr = SecretStr("")
    unifi_site: str = ""
    pihole_url: str = ""
    # App-Passwort aus Pi-hole → Einstellungen → Web-Oberfläche/API
    pihole_password: SecretStr = SecretStr("")
    # Speedtest Tracker; Token aus /admin/api-tokens mit „Read Results“ und „Run Speedtest“
    # (ohne Token nur das letzte Ergebnis)
    speedtest_url: str = ""
    speedtest_token: SecretStr = SecretStr("")
    # Shellys mit eingeschaltetem Passwortschutz (Benutzer „admin“); leer = ohne Anmeldung
    shelly_password: SecretStr = SecretStr("")
    # Admin- oder Gast-Passwort des eigenen MeshCore-Repeaters (Status und Nachbarn per Funk)
    meshcore_repeater_password: SecretStr = SecretStr("")
    # Hauptnetz für die Geräteliste
    lan_subnet: str = ""
    # Geräte im Heimnetz haben meist selbst ausgestellte Zertifikate
    lan_verify_tls: bool = False
    # Absender für Web-Push (Apple verlangt eine https- oder mailto-Adresse)
    push_subject: str = "https://github.com/K4dol/home-dashboard"
    # Benutzer, Session-Schlüssel – liegen im Daten-Verzeichnis (Volume)
    data_dir: Path = ROOT / "data"
    # true, sobald das Dashboard nur noch per HTTPS (Caddy) erreichbar ist
    cookie_secure: bool = False
    host: str = "0.0.0.0"
    port: int = 8080
    # Configuration (modules, rooms …); empty = dashboard.yaml in the data directory. The setup
    # page in the browser writes this file.
    config_file: Path | None = None
    static_dir: Path = ROOT / "web" / "build"
    # Private extensions (homedash.plugins)
    plugins_dir: Path = ROOT / "plugins"
    # Demo mode: made-up states instead of Home Assistant (homedash.demo)
    demo: bool = False

    @field_validator("config_file", mode="before")
    @classmethod
    def _empty_is_none(cls, value):
        return value or None

    @model_validator(mode="after")
    def _demo_without_services(self):
        """The demo never reaches real systems: tokens and addresses from .env are dropped."""
        if self.demo:
            keep = {*LOCAL_SETTINGS, "demo"}
            for name, info in type(self).model_fields.items():
                if name not in keep:
                    setattr(self, name, info.get_default(call_default_factory=True))
        return self


# Settings that only concern this server (kept in demo mode)
LOCAL_SETTINGS = (
    "push_subject",
    "data_dir",
    "cookie_secure",
    "host",
    "port",
    "config_file",
    "static_dir",
    "plugins_dir",
    "lan_verify_tls",
)


class LiveConfig(BaseModel):
    # go2rtc-Streams zum Ansehen (Name → Beschriftung), mit Kamera-Recht
    streams: dict[str, str] = {}
    # Streams mit Rückkanal zum Sprechen (einer oder eine Liste); brauchen zusätzlich das
    # Schalten-Recht
    talk: list[str] = []

    @field_validator("talk", mode="before")
    @classmethod
    def _one_or_more(cls, value):
        return [value] if isinstance(value, str) else value or []


class NotifyClear(BaseModel):
    # Entwarnung, sobald die Entität nach der Meldung diesen Zustand erreicht …
    to: str | None = None
    # … oder wenn sie sich so viele Minuten nicht mehr geändert hat (Gewitter vorbei)
    after_min: int | None = Field(None, ge=1)
    title: str
    # Text unter dem Titel; {entity_id} wie bei der Meldung
    body: str = ""

    @model_validator(mode="after")
    def _when(self) -> NotifyClear:
        if (self.to is None) == (self.after_min is None):
            raise ValueError("Entwarnung braucht genau eins von `to` und `after_min`.")
        return self


class NotifyNearer(BaseModel):
    # Messwert (Entfernung); halbiert er sich seit der letzten Meldung, gilt die Pause nicht
    entity: str
    title: str


class NotifyEvent(BaseModel):
    entity: str
    title: str
    # Material Design icon name for the notification (e.g. "washing-machine")
    icon: str | None = Field(None, max_length=60)
    # Gemeldet wird der Wechsel in diesen Zustand; "*" = jeder neue Wert (z. B. Zeitpunkt)
    to: str = "on"
    # Stattdessen einmal am Tag um diese Uhrzeit, falls die Entität dann `to` ist
    at: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    # Nach der Meldung täglich um diese Uhrzeit erinnern, solange die Entität `to` bleibt
    remind: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    # Diese Werte melden nie (z. B. Alarmnummer 0 bei `to: "*"`)
    skip: list[str] = []
    # Text unter dem Titel; {entity_id} wird durch den Zustand dieser Entität ersetzt,
    # {entity_id|tabelle} durch den Eintrag dazu aus `lookups` (auch im Titel)
    body: str = ""
    # Mit Standbild der Kamera – und nur für Konten mit Kamera-Recht. true = Kamera aus
    # `notify.camera`, sonst die Kamera-Entität für diese Meldung
    camera: bool | str = False
    # Nur melden, solange diese Entität „on“ ist (z. B. Babykamera eingeschaltet)
    when: str | None = None
    # Gehört zu dieser Gruppe aus `notify.groups`: in den Einstellungen ein Schalter für alle
    group: str | None = None
    # Kurz, was gemeldet wird (Einstellungen, unter dem Schalter; bei Gruppen deren `info`)
    info: str = ""
    # Diese Seite öffnet ein Tippen auf die Meldung
    url: str = Field("/", pattern=r"^/")
    clear: NotifyClear | None = None
    # Eigene Pause statt `cooldown_s` der Meldungen
    cooldown_s: int | None = Field(None, ge=0)
    # So lange warten, bevor der Text entsteht: Werte aus demselben Datenpaket kommen kurz danach
    delay_s: float = Field(0, ge=0, le=60)
    # Innerhalb der Pause trotzdem melden, wenn dieser Wert sich halbiert hat
    nearer: NotifyNearer | None = None


class NotifyGroup(BaseModel):
    title: str
    # Was alles darunter fällt, steht in den Einstellungen unter dem Schalter
    info: str = ""


class NotifyConfig(BaseModel):
    # Standbild zu Meldungen mit `camera: true`
    camera: str | None = None
    # Gleiche Meldung so lange nicht nochmal schicken
    cooldown_s: int = 120
    # So lange bleiben die Standbilder der Erkennungen liegen
    keep_days: int = 7
    events: dict[str, NotifyEvent] = {}
    # Gruppen, die mehrere Meldungen mit einem Schalter in den Einstellungen ein- und ausschalten
    groups: dict[str, NotifyGroup] = {}
    # Tabellen für {entity_id|name}: Name → JSON-Datei neben dashboard.yaml (Wert → Text)
    lookups: dict[str, str] = {}
    # Inhalt dieser Dateien, liest load_config
    tables: dict[str, dict[str, str]] = Field(default_factory=dict, exclude=True)

    @model_validator(mode="after")
    def _known_groups(self) -> NotifyConfig:
        for kind, ev in self.events.items():
            if ev.group is not None and ev.group not in self.groups:
                raise ValueError(f"Meldung {kind}: unbekannte Gruppe {ev.group}")
        clash = set(self.groups) & set(self.events)
        if clash:
            raise ValueError(f"Gruppe heißt wie eine Meldung: {', '.join(sorted(clash))}")
        return self


# Wert einer Einstellung: Option (select), Zahl (number) oder an/aus (switch)
Setting = bool | int | float | str


class VacuumPreset(BaseModel):
    """Quick start of a robot vacuum: rooms and options."""

    key: str = Field(pattern=r"^[a-z0-9_]{1,20}$")
    label: str = Field(max_length=30)
    icon: str = "broom"
    # Line below the label
    sub: str = Field("", max_length=80)
    # Only these segments …
    rooms: list[int] = []
    # … or every room except these
    except_rooms: list[int] = Field([], alias="except")
    # Choice per option group (see `options`)
    options: dict[str, str] = {}


class VacuumConfig(BaseModel):
    entity: str
    name: str = "Vacuum"
    # Floor or area, shown on the switcher when there are several robots
    floor: str = ""
    # Map image; empty = camera.<vacuum>_map
    map: str | None = None
    # Segments that are never cleaned (phantom rooms); "whole home" = all other rooms
    exclude: list[int] = []
    # Other names for segments (name in the vacuum app → name on the dashboard)
    names: dict[str, str] = {}
    # What every start sets, shown below the quick starts
    description: str = ""
    # Set before every cleaning (entity → value), in this order
    settings: dict[str, Setting] = {}
    # Group → choice → settings; the browser picks per group, otherwise the first choice
    options: dict[str, dict[str, dict[str, Setting]]] = {}
    presets: list[VacuumPreset] = []


class LinkConfig(BaseModel):
    """Dienst im Heimnetz für die Linkliste der Server-Seite."""

    name: str
    url: str | None = None  # über die Domain (Caddy); fehlt bei Diensten nur im Heimnetz
    ip: str | None = None  # direkt im Heimnetz
    note: str | None = None


class PlantConfig(BaseModel):
    """Pflanze mit Bodenfeuchte-Fühler (Ecowitt WH51); die Gieß-Schwelle steht in
    data/plants.json und wird auf der Seite Pflanzen eingestellt."""

    id: str = Field(pattern=r"^[a-z0-9_]{1,32}$")
    name: str
    # Bodenfeuchte in %
    moisture: str
    # Batteriespannung des Fühlers in V
    battery: str | None = None


class MeshConfig(BaseModel):
    """MeshCore-Companion mit WLAN (Heltec V3) und der eigene Repeater."""

    host: str
    port: int = 5000
    # Öffentlicher Schlüssel des Repeaters (64 Hex-Zeichen); Passwort steht in der .env
    repeater: str | None = Field(None, pattern=r"^[0-9a-fA-F]{64}$")


class ShellyConfig(BaseModel):
    """Überwachung und Direktweg der Shellys (homedash.shelly); welche es gibt, kommt aus HA."""

    # So lange muss ein Shelly in HA fehlen, bevor gemeldet wird (kurze WLAN-Aussetzer)
    offline_after_min: int = Field(5, ge=1, le=240)
    # Keine Meldung für diese Geräte (Name wie in HA oder MAC), z. B. abgebaute
    ignore: list[str] = []
    # Adresse statt der aus HA (MAC → IP), z. B. Pro-Geräte, die nur per Kabel antworten
    hosts: dict[str, str] = {}


ENTITY_ID = r"^[a-z_]+\.[a-z0-9_]+$"


class GeneralConfig(BaseModel):
    """Name, language and number format."""

    title: str = Field("Home", max_length=40)
    # Default language of the interface; everyone can switch in the settings
    language: Literal["en", "de"] = "en"
    # Number and date format (BCP 47), empty = by language (en-GB, de-AT)
    locale: str = Field("", max_length=20)


class ModuleConfig(BaseModel):
    """One feature: switched on or off, and which entity fills which role (homedash.modules)."""

    enabled: bool = True
    entities: dict[str, Any] = {}
    options: dict[str, Any] = {}


class RoomEntry(BaseModel):
    entity: str = Field(pattern=ENTITY_ID)
    name: str | None = Field(None, max_length=60)
    # Material Design icon name (e.g. "sofa" or "mdi:sofa")
    icon: str | None = Field(None, max_length=60)
    # Colour of switches: amber, red, blue, cyan, green, purple
    tone: str | None = Field(None, max_length=12)


class RoomConfig(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,32}$")
    name: str = Field(max_length=60)
    icon: str = "home"
    # Rooms with the same group share one tab (e.g. "Living spaces")
    group: str | None = Field(None, max_length=60)
    lights: list[RoomEntry] = []
    covers: list[RoomEntry] = []
    scenes: list[RoomEntry] = []
    climates: list[RoomEntry] = []
    switches: list[RoomEntry] = []
    selects: list[RoomEntry] = []
    # Need a second tap (sirens, locks)
    sirens: list[RoomEntry] = []
    sensors: list[RoomEntry] = []
    # Show the wake-up settings of the light automation (module "automation")
    wake: bool = False

    CONTROL: ClassVar[tuple[str, ...]] = (
        "lights",
        "covers",
        "scenes",
        "climates",
        "switches",
        "selects",
        "sirens",
    )

    def entities(self) -> list[tuple[str, bool]]:
        """(entity_id, may be switched) of everything in the room."""
        out = []
        for kind in (*self.CONTROL, "sensors"):
            out += [(e.entity, kind in self.CONTROL) for e in getattr(self, kind)]
        return out


class ExtraConfig(BaseModel):
    """Additional entities for your own extensions (glob patterns)."""

    # Visible to the browser
    entities: list[str] = []
    # Visible and may be switched (the services allowed per domain: homedash.modules)
    controls: list[str] = []


class DashboardConfig(BaseModel):
    session_max_age_s: int = 2592000
    login_rate_limit_per_minute: int = 10
    max_ws_clients: int = 50
    # Guest login by QR code lasts this long; scanning again starts over
    guest_hours: int = 24
    general: GeneralConfig = GeneralConfig()
    # Features and their entities (homedash.modules); missing modules are off
    modules: dict[str, ModuleConfig] = {}
    rooms: list[RoomConfig] = []
    extra: ExtraConfig = ExtraConfig()
    live: LiveConfig = LiveConfig()
    notify: NotifyConfig = NotifyConfig()
    # Robot vacuums by short key (upstairs, downstairs …), in the order of the dashboard
    vacuum: dict[str, VacuumConfig] = {}
    links: list[LinkConfig] = []
    mesh: MeshConfig | None = None
    plants: list[PlantConfig] = []
    shelly: ShellyConfig = ShellyConfig()
    # Settings of private extensions (homedash.plugins), free-form per plugin
    plugins: dict[str, Any] = {}

    @model_validator(mode="after")
    def _check(self) -> DashboardConfig:
        from homedash.setup import check_config

        problems = check_config(self)
        if problems:
            raise ValueError("; ".join(problems))
        return self


def load_config(path: Path) -> DashboardConfig:
    """Configuration from the YAML file; a missing file gives an empty dashboard to set up."""
    if not path.is_file():
        return DashboardConfig()
    with path.open(encoding="utf-8") as f:
        cfg = DashboardConfig.model_validate(yaml.safe_load(f) or {})
    for name, file in cfg.notify.lookups.items():
        table = json.loads((path.parent / file).read_text(encoding="utf-8"))
        cfg.notify.tables[name] = {k: v for k, v in table.items() if not k.startswith("_")}
    return cfg


@lru_cache
def env() -> EnvSettings:
    return EnvSettings()


def config_path(e: EnvSettings) -> Path:
    return e.config_file or e.data_dir / "dashboard.yaml"
