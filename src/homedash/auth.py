"""Login: Benutzer mit bcrypt-Hash und Rechten in data/users.json, Gastzugang per QR-Code
(data/guest.json), signiertes Session-Cookie, Rate-Limit.

Rollen: Administrator (Recht `admin`), Benutzer (eigenes Konto mit Rechten), Gast (kein Konto,
eine befristete Anmeldung über den Gast-Code)."""

from __future__ import annotations

import getpass
import hmac
import json
import os
import re
import secrets
import sys
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import bcrypt
from fastapi import Depends, HTTPException, Request, WebSocket, status
from pydantic import BaseModel, Field, field_validator

# Vergleich gegen einen echten Hash auch bei unbekanntem Benutzer: gleiche Laufzeit
_DUMMY_HASH = bcrypt.hashpw(b"x", bcrypt.gensalt(rounds=12))

# Pages of the frontend (web/src/lib/pages.js), in display order. Plugins may append their own
# (homedash.plugins) before the app starts.
PAGES: list[str] = [
    "overview",
    "rooms",
    "energy",
    "camera",
    "babycam",
    "heating",
    "car",
    "devices",
    "weather",
    "pets",
    "plants",
    "server",
    "network",
    "mesh",
]
# Page names of older versions (stored in users.json and guest.json)
LEGACY_PAGES = {
    "uebersicht": "overview",
    "raeume": "rooms",
    "energie": "energy",
    "kamera": "camera",
    "babykamera": "babycam",
    "heizung": "heating",
    "auto": "car",
    "geraete": "devices",
    "wetter": "weather",
    "tiere": "pets",
    "pflanzen": "plants",
    "netzwerk": "network",
}
NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"
MIN_PASSWORD = 10
GUEST_NAME = "Gast"
# Ausgangsrechte für Gäste, bis ein Administrator sie festlegt: nur ansehen, wenige Seiten
GUEST_PAGES = ("overview", "rooms", "weather")
# Hidden pages: new accounts don't get them, an admin has to grant them (plugins add theirs)
OPT_IN_PAGES: list[str] = []


def default_pages() -> list[str]:
    return [p for p in PAGES if p not in OPT_IN_PAGES]


class Permissions(BaseModel):
    # Administrator darf alles und verwaltet die Benutzer
    admin: bool = False
    # Aktionen in HA auslösen; ohne: nur ansehen
    control: bool = False
    # Kamerabilder (Eingang, Babykamera, Staubsauger-Karte, Drucker)
    camera: bool = False
    # Sichtbare Seiten; steuert nur die Anzeige, der Zustands-Stream ist für alle gleich
    pages: list[str] = Field(default_factory=default_pages)

    @field_validator("pages")
    @classmethod
    def _known_pages(cls, value: list[str]) -> list[str]:
        value = {LEGACY_PAGES.get(p, p) for p in value}
        unknown = value - set(PAGES)
        if unknown:
            raise ValueError(f"Unbekannte Seite: {', '.join(sorted(unknown))}")
        return [p for p in PAGES if p in value]

    def effective(self) -> Permissions:
        if self.admin:
            return Permissions(admin=True, control=True, camera=True, pages=list(PAGES))
        return self


def stored_perms(raw: dict) -> dict:
    """Stored rights: pages that no longer exist (e.g. a removed plugin) are dropped."""
    if isinstance(raw.get("pages"), list):
        known = set(PAGES)
        raw = {**raw, "pages": [p for p in raw["pages"] if LEGACY_PAGES.get(p, p) in known]}
    return raw


class Account(Permissions):
    hash: str
    # Steigt bei Passwortwechsel; ältere Sessions gelten dann nicht mehr
    ver: int = 0


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def valid_name(name: str) -> bool:
    return re.fullmatch(NAME_PATTERN, name) is not None


class UserStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, Account]:
        if not self.path.exists():
            return {}
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        # Altes Format {name: hash}: das waren die per Kommandozeile angelegten Verwalter
        return {
            name: Account(hash=v, admin=True, control=True, camera=True)
            if isinstance(v, str)
            else Account.model_validate(stored_perms(v))
            for name, v in raw.items()
        }

    def save(self, users: dict[str, Account]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        data = {name: acc.model_dump() for name, acc in users.items()}
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def get(self, username: str) -> Account | None:
        return self.load().get(username)

    def verify(self, username: str, password: str) -> Account | None:
        acc = self.get(username)
        try:
            ok = bcrypt.checkpw(password.encode(), acc.hash.encode() if acc else _DUMMY_HASH)
        except ValueError:
            ok = False
        return acc if acc is not None and ok else None


def new_guest_token() -> str:
    return secrets.token_urlsafe(18)


class GuestAccess(BaseModel):
    """Ein Code für alle Gäste (steht im QR-Code); jede Anmeldung damit gilt einige Stunden."""

    token: str = Field(default_factory=new_guest_token)
    # Steigt beim Erneuern des Codes und beim Ausschalten; alte Gast-Sessions gelten dann nicht mehr
    ver: int = 0
    enabled: bool = True
    created: float = Field(default_factory=time.time)
    perms: Permissions = Field(default_factory=lambda: Permissions(pages=list(GUEST_PAGES)))

    def matches(self, token: str) -> bool:
        return self.enabled and hmac.compare_digest(token.encode(), self.token.encode())


class GuestStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> GuestAccess:
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw.get("perms"), dict):
                raw["perms"] = stored_perms(raw["perms"])
            return GuestAccess.model_validate(raw)
        # Erster Aufruf: Code anlegen, damit er gleich bleibt, bis jemand ihn erneuert
        guest = GuestAccess()
        self.save(guest)
        return guest

    def save(self, guest: GuestAccess) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(guest.model_dump_json(indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)


def session_secret(data_dir: Path) -> str:
    """Schlüssel fürs Session-Cookie; wird beim ersten Start erzeugt und bleibt im Volume."""
    path = data_dir / "session_secret"
    if path.exists():
        value = path.read_text(encoding="utf-8").strip()
        if len(value) >= 32:
            return value
    data_dir.mkdir(parents=True, exist_ok=True)
    value = secrets.token_hex(32)
    path.write_text(value, encoding="utf-8")
    os.chmod(path, 0o600)
    return value


class LoginRateLimiter:
    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= self.per_minute:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Zu viele Login-Versuche")
        hits.append(now)


@dataclass(frozen=True)
class User:
    name: str
    perms: Permissions
    # Nur Gäste: Ende der Anmeldung (Unix-Zeit)
    guest_until: float | None = None

    @property
    def role(self) -> str:
        if self.guest_until is not None:
            return "guest"
        return "admin" if self.perms.admin else "user"


def _resolve(session: dict, store: UserStore, guests: GuestStore) -> User | None:
    """Benutzer der Session – nur solange es ihn noch gibt und sein Passwort gleich blieb.
    Gäste: solange die Frist läuft und der Code nicht erneuert oder ausgeschaltet wurde."""
    if "guest" in session:
        guest = guests.load()
        until = session.get("until", 0)
        if not guest.enabled or session["guest"] != guest.ver or until <= time.time():
            return None
        # Gäste sind nie Administratoren, auch wenn die Datei es behauptet
        return User(GUEST_NAME, guest.perms.model_copy(update={"admin": False}), until)
    name = session.get("user")
    if not name:
        return None
    acc = store.get(name)
    if acc is None or session.get("ver", 0) != acc.ver:
        return None
    return User(name, acc.effective())


def session_user(request: Request) -> User | None:
    return _resolve(request.session, request.app.state.users, request.app.state.guests)


def current_user(request: Request) -> User:
    user = session_user(request)
    if user is None:
        request.session.clear()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Login erforderlich")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_account(user: CurrentUser) -> User:
    # Gäste haben kein Konto (kein Passwort, nichts zu ändern)
    if user.role == "guest":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Gäste haben kein eigenes Konto.")
    return user


AccountUser = Annotated[User, Depends(require_account)]


def require_admin(user: CurrentUser) -> User:
    if not user.perms.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Nur für Administratoren.")
    return user


def require_control(user: CurrentUser) -> User:
    if not user.perms.control:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Schalten ist für dieses Konto nicht freigegeben."
        )
    return user


def require_camera(user: CurrentUser) -> User:
    if not user.perms.camera:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Kamerabilder sind für dieses Konto nicht freigegeben."
        )
    return user


def require_page(page: str, label: str):
    """Daten, die mehr verraten als HA-Zustände, nur mit der passenden Seite"""

    def check(user: CurrentUser) -> User:
        if page not in user.perms.pages:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"Die {label} ist für dieses Konto nicht freigegeben."
            )
        return user

    return check


AdminUser = Annotated[User, Depends(require_admin)]
ControlUser = Annotated[User, Depends(require_control)]
CameraUser = Annotated[User, Depends(require_camera)]
# Fahrten verraten, wo jemand war
CarUser = Annotated[User, Depends(require_page("car", "Auto-Seite"))]
# Geräte, Adressen und Dienste im Heimnetz
ServerUser = Annotated[User, Depends(require_page("server", "Server-Seite"))]
NetworkUser = Annotated[User, Depends(require_page("network", "Netzwerk-Seite"))]
# Nachrichten und Knoten im Funknetz
MeshUser = Annotated[User, Depends(require_page("mesh", "Mesh-Seite"))]
# Wann die Tiere draußen waren (und mit wem der Hund weg war)
PetsUser = Annotated[User, Depends(require_page("pets", "Tiere-Seite"))]
# Status des Lasers (Dateinamen der Aufträge)
DevicesUser = Annotated[User, Depends(require_page("devices", "Geräte-Seite"))]
# Gieß-Schwellen der Pflanzen
PlantsUser = Annotated[User, Depends(require_page("plants", "Pflanzen-Seite"))]


def websocket_user(ws: WebSocket) -> User | None:
    return _resolve(ws.session, ws.app.state.users, ws.app.state.guests)


def same_name(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _cli(argv: list[str]) -> int:
    from homedash.config import env

    store = UserStore(env().data_dir / "users.json")
    if len(argv) == 2 and argv[0] == "add":
        name = argv[1]
        if not valid_name(name):
            print("Name: letters, digits, . _ - (at most 32 characters).", file=sys.stderr)
            return 1
        pw = getpass.getpass(f"Password for {name}: ")
        if len(pw) < MIN_PASSWORD:
            print(f"At least {MIN_PASSWORD} characters.", file=sys.stderr)
            return 1
        if pw != getpass.getpass("Repeat: "):
            print("Passwords do not match.", file=sys.stderr)
            return 1
        users = store.load()
        old = users.get(name)
        # New from the command line = administrator; existing accounts keep their rights
        if old:
            users[name] = old.model_copy(update={"hash": hash_password(pw), "ver": old.ver + 1})
        else:
            users[name] = Account(hash=hash_password(pw), admin=True, control=True, camera=True)
        store.save(users)
        print(f"User {name} saved.")
        return 0
    if len(argv) == 2 and argv[0] == "remove":
        users = store.load()
        if users.pop(argv[1], None) is None:
            print("Unknown user.", file=sys.stderr)
            return 1
        store.save(users)
        print(f"User {argv[1]} removed.")
        return 0
    if argv == ["list"]:
        for name, acc in store.load().items():
            print(f"{name}{'  (admin)' if acc.admin else ''}")
        return 0
    print("Usage: python -m homedash.auth add|remove <name> | list", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
