"""Dashboard-API: Login, Zustands-Stream, freigegebene Aktionen, Kamera (Live, Sprechen,
Meldungen), Verlauf, Wetter, Auto, Server, Netzwerk und Mesh."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, status
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.background import BackgroundTask
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.websockets import WebSocketDisconnect

from homedash import plugins as plugin_loader
from homedash import setup as setup_mod
from homedash.auth import (
    GUEST_NAME,
    MIN_PASSWORD,
    NAME_PATTERN,
    PAGES,
    Account,
    AccountUser,
    AdminUser,
    CameraUser,
    CarUser,
    ControlUser,
    CurrentUser,
    DevicesUser,
    GuestStore,
    LoginRateLimiter,
    MeshUser,
    NetworkUser,
    Permissions,
    PetsUser,
    PlantsUser,
    ServerUser,
    UserStore,
    hash_password,
    new_guest_token,
    session_secret,
    session_user,
    websocket_user,
)
from homedash.config import (
    DashboardConfig,
    EnvSettings,
    NotifyGroup,
    config_path,
    env,
    load_config,
)
from homedash.ha import HAError, HomeAssistant
from homedash.hostsensors import HostSensors
from homedash.laser import KIND as LASER_KIND
from homedash.laser import DemoLaser, Laser
from homedash.layouts import LayoutBody, LayoutStore
from homedash.live import relay, ws_url
from homedash.logs import LEVELS, UNITS, LogsError, journal
from homedash.mesh import Mesh, MeshError, MeshStore
from homedash.modules import schema as modules_schema
from homedash.network import Network, OPNsense, PiHole, UniFi
from homedash.pets import MAX_DAYS as PETS_MAX_DAYS
from homedash.pets import Pets, PetStore
from homedash.plants import KIND as PLANTS_KIND
from homedash.plants import Plants, PlantStore
from homedash.policy import Policy, PolicyError
from homedash.push import (
    HISTORY_MAX,
    Device,
    EventStore,
    Extra,
    Notifier,
    NotifyLog,
    PushStore,
    Subscription,
    load_vapid,
    public_key,
)
from homedash.recordings import Recordings, RecordingsError, byte_range
from homedash.server import DockerHost, Proxmox, Server, parse_hosts
from homedash.shelly import KIND as SHELLY_KIND
from homedash.shelly import Shellies
from homedash.speedtest import RunRefused, Speedtest
from homedash.teslamate import TeslaMate, TeslaMateError
from homedash.vacuum import Vacuum, VacuumError

log = logging.getLogger("homedash")

MAX_HISTORY_HOURS = 24 * 7
MAX_STATISTICS_DAYS = 366
MAX_ENTITIES_PER_QUERY = 12
# Laufende Zustands-Streams prüfen so oft, ob die Anmeldung noch gilt (Gast abgelaufen, Konto weg)
WS_RECHECK_S = 60

# Karten-Kacheln (OpenStreetMap) und Regenradar (RainViewer) kommen von außen
CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https://tile.openstreetmap.org https://tilecache.rainviewer.com; "
    "connect-src 'self' https://api.rainviewer.com; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


class LoginBody(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class PasswordBody(BaseModel):
    password: str = Field(min_length=MIN_PASSWORD, max_length=256)


class OwnPasswordBody(PasswordBody):
    current: str = Field(max_length=256)


class NewUserBody(Permissions):
    name: str = Field(pattern=NAME_PATTERN)
    password: str = Field(min_length=MIN_PASSWORD, max_length=256)


class GuestLoginBody(BaseModel):
    token: str = Field(max_length=64)


class GuestBody(Permissions):
    # Gäste werden nie Administratoren
    admin: Literal[False] = False
    enabled: bool = True


class PushDeviceBody(BaseModel):
    sub: Subscription
    events: list[str] = Field(max_length=20)


class EndpointBody(BaseModel):
    endpoint: str = Field(max_length=1024)


class CallBody(BaseModel):
    domain: str = Field(pattern=r"^[a-z_]+$", max_length=40)
    service: str = Field(pattern=r"^[a-z_]+$", max_length=60)
    entity_id: str | list[str]
    data: dict = Field(default_factory=dict)


class PlantBody(BaseModel):
    # Gießen melden unter diesem Wert (%); null = keine Meldung
    water_below: int | None = Field(None, ge=1, le=90)


class MeshSendBody(BaseModel):
    # „c0“ = Kanal 0, „d“ + 12 Hex-Zeichen = Direktnachricht an diesen Kontakt
    to: str = Field(pattern=r"^(c\d{1,2}|d[0-9a-f]{12})$")
    text: str = Field(min_length=1, max_length=150)


class MeshTraceBody(BaseModel):
    # Nachbar des eigenen Repeaters: Schlüssel-Anfang aus der Nachbarliste
    prefix: str = Field(pattern=r"^[0-9a-f]{8}$")


class MeshChannelBody(BaseModel):
    # „#public“ = Hashtag-Kanal, sonst privat
    name: str = Field(min_length=1, max_length=31)
    # Nur private Kanäle: 32 Hex-Zeichen; leer = neu ausgewürfelt
    key: str | None = Field(None, pattern=r"^[0-9a-fA-F]{32}$")


class VacuumBody(BaseModel):
    # Segment-Nummern; leer/None = ganze Wohnung
    rooms: list[int] | None = Field(None, max_length=32)
    options: dict[str, str] = Field(default_factory=dict, max_length=5)


def _ids(raw: str) -> list[str]:
    ids = [x.strip() for x in raw.split(",") if x.strip()]
    if not ids or len(ids) > MAX_ENTITIES_PER_QUERY:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültige Entitäten-Liste.")
    return ids


def create_app(
    e: EnvSettings | None = None,
    cfg: DashboardConfig | None = None,
    ha: HomeAssistant | None = None,
    tm: TeslaMate | None = None,
    server: Server | None = None,
    network: Network | None = None,
    speedtest: Speedtest | None = None,
    mesh: Mesh | None = None,
) -> FastAPI:
    e = e or env()
    cfg_file = config_path(e)
    cfg = cfg or load_config(cfg_file)
    # One allowlist for everything: a passed-in connection (tests) brings its own
    policy = ha.policy if ha is not None else Policy(*setup_mod.access(cfg))
    if ha is None and e.demo:
        from homedash.demo import DemoHA

        ha = DemoHA(policy, lambda: app.state.cfg)
    ha = ha or HomeAssistant(e.ha_url, e.ha_token.get_secret_value(), policy)
    tm = tm or TeslaMate(e.teslamate_db_url.get_secret_value())
    tls = e.lan_verify_tls
    server = server or Server(
        Proxmox(e.proxmox_url, e.proxmox_token.get_secret_value(), tls),
        [DockerHost(name, url) for name, url in parse_hosts(e.docker_hosts)],
        HostSensors(),
    )
    network = network or Network(
        OPNsense(
            e.opnsense_url,
            e.opnsense_key.get_secret_value(),
            e.opnsense_secret.get_secret_value(),
            tls,
        ),
        UniFi(e.unifi_url, e.unifi_key.get_secret_value(), e.unifi_site, tls),
        PiHole(e.pihole_url, e.pihole_password.get_secret_value(), tls),
        e.lan_subnet,
    )
    speedtest = speedtest or Speedtest(e.speedtest_url, e.speedtest_token.get_secret_value(), tls)
    users = UserStore(e.data_dir / "users.json")
    guests = GuestStore(e.data_dir / "guest.json")
    layouts = LayoutStore(e.data_dir / "layouts.json")
    limiter = LoginRateLimiter(cfg.login_rate_limit_per_minute)
    devices = PushStore(e.data_dir / "push.json")
    events = EventStore(e.data_dir / "events", cfg.notify.keep_days)
    vapid = load_vapid(e.data_dir)
    notify_log = NotifyLog(e.data_dir / "meldungen.jsonl")
    notifier = Notifier(ha, cfg.notify, devices, users, events, vapid, e.push_subject, notify_log)
    mesh = mesh or Mesh(
        cfg.mesh,
        e.meshcore_repeater_password.get_secret_value(),
        MeshStore(e.data_dir / "mesh.json"),
        notifier.send,
    )
    if mesh.configured:
        notifier.extra.update(
            mesh_direct=Extra("Mesh: Direktnachricht", "mesh", group="mesh"),
            mesh_channel=Extra("Mesh: Kanal-Nachricht", "mesh", group="mesh"),
            mesh_node=Extra("Mesh: neuer Knoten", "mesh", group="mesh"),
        )
        notifier.extra_groups["mesh"] = NotifyGroup(
            title="Mesh",
            info="Direktnachrichten, Nachrichten im Kanal und neue Knoten im Funknetz",
        )
    plants = Plants(ha, cfg.plants, PlantStore(e.data_dir / "plants.json"), notifier.send)
    if plants.configured:
        notifier.extra[PLANTS_KIND] = Extra(
            "Pflanzen gießen",
            "plants",
            info="Erde 30 Minuten unter der Gieß-Schwelle, dann täglich 8–20 Uhr, bis gegossen ist",
        )
    pets = Pets(ha, lambda: app.state.cfg, PetStore(e.data_dir / "pets.json"))
    shellies = Shellies(
        ha,
        cfg.shelly,
        e.data_dir / "shelly.json",
        e.shelly_password.get_secret_value(),
        notifier.send,
    )
    ha.direct_switch = shellies.switch
    notifier.extra[SHELLY_KIND] = Extra(
        "Shelly nicht erreichbar",
        "network",
        info=f"Ein Shelly fehlt Home Assistant länger als {cfg.shelly.offline_after_min} Minuten,"
        " und wenn er wieder da ist",
    )
    laser = make_laser(cfg, e.demo)
    if laser is not None:
        laser.notify = notifier.send
        notifier.extra[LASER_KIND] = Extra(
            "Laser fertig",
            "devices",
            info="Wenn ein Auftrag fertig ist oder mit Alarm abbricht (ab 2 Minuten Laufzeit)",
        )
    recordings = Recordings(
        e.nas_host,
        e.nas_share,
        e.nas_path,
        e.nas_user,
        e.nas_password.get_secret_value(),
        e.data_dir / "thumbs",
    )

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not users.load():
            log.warning("Noch kein Benutzer angelegt: python -m homedash.auth add <name>")
        tasks = [asyncio.create_task(ha.run()), asyncio.create_task(shellies.run())]
        if cfg.notify.events:
            tasks.append(asyncio.create_task(notifier.run()))
        if mesh.configured:
            tasks.append(asyncio.create_task(mesh.run()))
        if plants.configured:
            tasks.append(asyncio.create_task(plants.run()))
        if laser is not None:
            tasks.append(asyncio.create_task(laser.run()))
        # Läuft immer: Tiere lassen sich in der Einrichtung später dazunehmen
        tasks.append(asyncio.create_task(pets.run()))
        if server.sensors:
            tasks.append(asyncio.create_task(server.sensors.run()))
        for ctx in loaded_plugins:
            tasks += [asyncio.create_task(t()) for t in ctx.tasks]
        yield
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await ha.close()
        await shellies.close()
        await tm.close()
        await server.close()
        await network.close()
        await speedtest.close()

    app = FastAPI(title="Home-Dashboard", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.ha = ha
    app.state.users = users
    app.state.guests = guests
    app.state.notifier = notifier
    app.state.cfg = cfg
    # Called with the user name when an account is deleted (plugins hook in here)
    app.state.on_user_removed = []

    def make_plugin_ctx(name: str) -> plugin_loader.PluginContext:
        return plugin_loader.PluginContext(
            app=app,
            cfg=cfg,
            env=e,
            ha=ha,
            notifier=notifier,
            users=users,
            name=name,
            settings=cfg.plugins.get(name) or {},
            services={
                "events": events,
                "network": network,
                "speedtest": speedtest,
                "vacuum": cfg.vacuum,
                "policy": policy,
            },
        )

    loaded_plugins = plugin_loader.load(e.plugins_dir, make_plugin_ctx)

    def apply_access(new: DashboardConfig) -> None:
        visible, controls = setup_mod.access(new)
        for ctx in loaded_plugins:
            visible |= ctx.visible
            controls |= ctx.controls
        policy.update(visible, controls)

    apply_access(cfg)
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_secret(e.data_dir),
        session_cookie="homedash",
        max_age=cfg.session_max_age_s,
        same_site="strict",
        https_only=e.cookie_secure,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("Content-Security-Policy", CSP)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.exception_handler(HAError)
    async def ha_error(_: Request, exc: HAError):
        return JSONResponse({"detail": str(exc)}, status_code=status.HTTP_502_BAD_GATEWAY)

    @app.exception_handler(TeslaMateError)
    async def teslamate_error(_: Request, exc: TeslaMateError):
        # 4xx statt 502/503: das Frontend hielte sonst das Dashboard selbst für weg
        return JSONResponse({"detail": str(exc)}, status_code=status.HTTP_424_FAILED_DEPENDENCY)

    @app.exception_handler(RecordingsError)
    async def recordings_error(_: Request, exc: RecordingsError):
        return JSONResponse({"detail": str(exc)}, status_code=status.HTTP_424_FAILED_DEPENDENCY)

    @app.exception_handler(PolicyError)
    async def policy_error(_: Request, exc: PolicyError):
        return JSONResponse({"detail": str(exc)}, status_code=status.HTTP_403_FORBIDDEN)

    def allowed(entity_id: str) -> str:
        if not policy.entity_allowed(entity_id):
            raise PolicyError(f"{entity_id} ist nicht freigegeben.")
        return entity_id

    # ---- Login ------------------------------------------------------------------------------

    @app.post("/api/login")
    async def login(body: LoginBody, request: Request):
        limiter.check(request.client.host if request.client else "?")
        acc = await asyncio.to_thread(users.verify, body.username, body.password)
        if acc is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Benutzer oder Passwort falsch.")
        request.session.clear()
        request.session["user"] = body.username
        request.session["ver"] = acc.ver
        return {"user": body.username}

    @app.post("/api/logout")
    async def logout(request: Request):
        request.session.clear()
        return {"ok": True}

    @app.post("/api/guest/login")
    async def guest_login(body: GuestLoginBody, request: Request):
        limiter.check(request.client.host if request.client else "?")
        # Wer mit eigenem Konto angemeldet ist, bleibt es – ein Scan macht niemanden zum Gast
        current = session_user(request)
        if current is not None and current.role != "guest":
            return {"user": current.name, "role": current.role}
        guest = guests.load()
        if not guest.matches(body.token):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Dieser Gast-Code gilt nicht (mehr). Bitte beim Gastgeber nachfragen.",
            )
        # Jeder Scan beginnt die Frist neu
        until = int(time.time()) + cfg.guest_hours * 3600
        request.session.clear()
        request.session["guest"] = guest.ver
        request.session["until"] = until
        log.info("Gast angemeldet bis %s", datetime.fromtimestamp(until, UTC).isoformat())
        return {"user": GUEST_NAME, "role": "guest", "guest_until": until}

    @app.get("/api/me")
    async def me(user: CurrentUser):
        return {
            "user": user.name,
            "role": user.role,
            "guest_until": user.guest_until,
            **user.perms.model_dump(),
            # Gäste haben kein Konto: ihre Anordnung bleibt im Browser
            "layout": {} if user.role == "guest" else layouts.get(user.name),
            "ha_connected": ha.connected,
            "ha_version": ha.version,
        }

    @app.post("/api/me/password")
    async def own_password(body: OwnPasswordBody, request: Request, user: AccountUser):
        limiter.check(request.client.host if request.client else "?")
        if await asyncio.to_thread(users.verify, user.name, body.current) is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Aktuelles Passwort stimmt nicht.")
        ver = await set_password(user.name, body.password)
        # Diese Session bleibt angemeldet, alle anderen Geräte müssen sich neu anmelden
        request.session["ver"] = ver
        return {"ok": True}

    def own_page(page: str) -> str:
        if page not in PAGES:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Unbekannte Seite.")
        return page

    @app.put("/api/me/layout/{page}")
    async def save_layout(page: str, body: LayoutBody, user: AccountUser):
        layouts.set(user.name, own_page(page), body.order)
        return {"ok": True}

    @app.delete("/api/me/layout/{page}")
    async def reset_layout(page: str, user: AccountUser):
        layouts.set(user.name, own_page(page), None)
        return {"ok": True}

    # ---- Benutzerverwaltung (nur Administratoren) -------------------------------------------

    def account(all_users: dict[str, Account], name: str) -> Account:
        acc = all_users.get(name)
        if acc is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Unbekannter Benutzer.")
        return acc

    def public(name: str, acc: Account) -> dict:
        return {"name": name, **acc.model_dump(include=set(Permissions.model_fields))}

    async def set_password(name: str, password: str) -> int:
        hashed = await asyncio.to_thread(hash_password, password)
        # Laden und Speichern ohne await dazwischen: keine verlorenen Änderungen
        all_users = users.load()
        acc = account(all_users, name)
        all_users[name] = acc.model_copy(update={"hash": hashed, "ver": acc.ver + 1})
        users.save(all_users)
        return acc.ver + 1

    @app.get("/api/users")
    async def list_users(_: AdminUser):
        return [public(name, acc) for name, acc in sorted(users.load().items())]

    @app.post("/api/users", status_code=status.HTTP_201_CREATED)
    async def create_user(body: NewUserBody, _: AdminUser):
        hashed = await asyncio.to_thread(hash_password, body.password)
        all_users = users.load()
        if body.name in all_users:
            raise HTTPException(status.HTTP_409_CONFLICT, "Diesen Benutzer gibt es schon.")
        all_users[body.name] = Account(hash=hashed, **body.model_dump(exclude={"name", "password"}))
        users.save(all_users)
        log.info("Benutzer %s angelegt", body.name)
        return public(body.name, all_users[body.name])

    @app.put("/api/users/{name}")
    async def update_user(name: str, body: Permissions, user: AdminUser):
        all_users = users.load()
        acc = account(all_users, name)
        if name == user.name and not body.admin:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Die eigenen Administratorrechte bleiben."
            )
        all_users[name] = acc.model_copy(update=body.model_dump())
        users.save(all_users)
        log.info("Rechte von %s geändert", name)
        return public(name, all_users[name])

    @app.put("/api/users/{name}/password")
    async def reset_password(name: str, body: PasswordBody, request: Request, user: AdminUser):
        ver = await set_password(name, body.password)
        if name == user.name:
            request.session["ver"] = ver
        log.info("Passwort von %s neu gesetzt", name)
        return {"ok": True}

    @app.delete("/api/users/{name}")
    async def delete_user(name: str, user: AdminUser):
        if name == user.name:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Das eigene Konto lässt sich nicht löschen."
            )
        all_users = users.load()
        account(all_users, name)
        del all_users[name]
        users.save(all_users)
        layouts.remove(name)
        for hook in app.state.on_user_removed:
            hook(name)
        log.info("Benutzer %s gelöscht", name)
        return {"ok": True}

    # ---- Gastzugang (nur Administratoren) ----------------------------------------------------

    def guest_public() -> dict:
        guest = guests.load()
        return {
            "enabled": guest.enabled,
            "token": guest.token,
            "created": guest.created,
            "hours": cfg.guest_hours,
            **guest.perms.model_dump(exclude={"admin"}),
        }

    @app.get("/api/guest")
    async def get_guest(_: AdminUser):
        return guest_public()

    @app.put("/api/guest")
    async def update_guest(body: GuestBody, _: AdminUser):
        guest = guests.load()
        perms = Permissions(**body.model_dump(exclude={"enabled"}))
        # Ausschalten beendet alle Gast-Anmeldungen; nach dem Einschalten gilt der Ausdruck wieder
        ver = guest.ver + 1 if guest.enabled and not body.enabled else guest.ver
        guests.save(guest.model_copy(update={"perms": perms, "enabled": body.enabled, "ver": ver}))
        log.info("Gastzugang geändert (%s)", "an" if body.enabled else "aus")
        return guest_public()

    @app.post("/api/guest/rotate")
    async def rotate_guest(_: AdminUser):
        guest = guests.load()
        guests.save(
            guest.model_copy(
                update={"token": new_guest_token(), "ver": guest.ver + 1, "created": time.time()}
            )
        )
        log.info("Gast-Code erneuert, alle Gast-Anmeldungen beendet")
        return guest_public()

    # ---- Configuration and setup ------------------------------------------------------------

    @app.get("/api/config")
    async def client_config(_: CurrentUser):
        """Modules that are on, their entities and the rooms – the frontend builds its pages
        from this."""
        return {
            **setup_mod.client_config(app.state.cfg, e),
            "plugin_pages": [p for ctx in loaded_plugins for p in ctx.pages],
            "demo": e.demo,
        }

    @app.get("/api/setup/schema")
    async def setup_schema(_: AdminUser):
        return modules_schema()

    @app.get("/api/setup")
    async def setup_get(_: AdminUser):
        return {
            "config": await asyncio.to_thread(setup_mod.raw, cfg_file),
            "file": str(cfg_file),
            "restart": can_restart(),
        }

    @app.get("/api/setup/entities")
    async def setup_entities(_: AdminUser):
        return await ha.all_entities()

    @app.put("/api/setup")
    async def setup_put(body: dict, _: AdminUser):
        try:
            new = DashboardConfig.model_validate(body)
        except ValidationError as exc:
            # One sentence per problem, "; " between them (the frontend translates each)
            msgs = []
            for err in exc.errors():
                where = ".".join(str(p) for p in err["loc"])
                msg = err["msg"].removeprefix("Value error, ")
                msgs.append(msg if err["type"] == "value_error" else f"{where}: {msg}")
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "; ".join(msgs)) from exc
        try:
            await asyncio.to_thread(setup_mod.save, cfg_file, body)
        except OSError as exc:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"{cfg_file} lässt sich nicht schreiben: {exc.strerror}"
            ) from exc
        app.state.cfg = new
        apply_access(new)
        with contextlib.suppress(HAError):
            await ha.refilter()
        log.info("Configuration saved")
        return {"ok": True, "restart": can_restart()}

    @app.post("/api/setup/restart")
    async def setup_restart(_: AdminUser):
        if not can_restart():
            raise HTTPException(status.HTTP_409_CONFLICT, "Bitte das Dashboard selbst neu starten.")
        log.info("Restart requested from the setup page")
        # Exit code ≠ 0: systemd (Restart=on-failure) and Docker (unless-stopped) start it again
        asyncio.get_running_loop().call_later(0.5, os._exit, 3)
        return {"ok": True}

    @app.get("/api/brand")
    async def brand():
        """Name and language for the login page (no login needed, nothing secret)."""
        general = app.state.cfg.general
        return {"title": general.title, "language": general.language}

    @app.get("/api/health")
    async def health():
        return {"ok": True, "ha_connected": ha.connected}

    # ---- Zustände ---------------------------------------------------------------------------

    @app.get("/api/states")
    async def states(_: CurrentUser):
        return ha.snapshot()

    def same_origin(socket: WebSocket) -> bool:
        origin = socket.headers.get("origin")
        return not origin or urlparse(origin).netloc == socket.headers.get("host")

    @app.websocket("/api/ws")
    async def ws(socket: WebSocket):
        if not same_origin(socket):
            await socket.close(code=4403)
            return
        if not websocket_user(socket):
            await socket.close(code=4401)
            return
        if ha.listener_count >= cfg.max_ws_clients:
            await socket.close(code=4429)
            return
        await socket.accept()
        checked = time.monotonic()
        try:
            async with contextlib.aclosing(ha.listen()) as stream:
                async for msg in stream:
                    # Gast-Frist um, Code erneuert, Konto gelöscht: der offene Stream endet auch
                    if time.monotonic() - checked > WS_RECHECK_S:
                        if not websocket_user(socket):
                            await socket.close(code=4401)
                            return
                        checked = time.monotonic()
                    await socket.send_json(msg)
        except (WebSocketDisconnect, RuntimeError):
            pass

    @app.post("/api/call")
    async def call(body: CallBody, _: ControlUser):
        ids = [body.entity_id] if isinstance(body.entity_id, str) else body.entity_id
        direct = await ha.call_service(body.domain, body.service, ids, body.data)
        return {"ok": True, "direct": direct}

    @app.post("/api/vacuum/{key}/clean")
    async def vacuum_clean(key: str, body: VacuumBody, _: ControlUser):
        vac = cfg.vacuum.get(key)
        if vac is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Diesen Staubsauger gibt es nicht.")
        try:
            rooms = await Vacuum(ha, vac).clean(body.rooms, body.options)
        except VacuumError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        return {"ok": True, "rooms": rooms}

    # ---- Kamera -----------------------------------------------------------------------------

    # Vor /api/camera/{entity_id}, sonst hielte FastAPI „events“ für eine Entität
    @app.get("/api/camera/events")
    async def camera_events(_: CameraUser):
        return await asyncio.to_thread(events.list)

    @app.get("/api/camera/events/{name}")
    async def camera_event_image(name: str, _: CameraUser):
        f = events.file(name)
        if f is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Kein solches Standbild.")
        return FileResponse(f, media_type="image/jpeg")

    @app.get("/api/camera/{entity_id}")
    async def camera(entity_id: str, _: CameraUser):
        allowed(entity_id)
        content, ctype = await ha.camera_snapshot(entity_id)
        return Response(content, media_type=ctype, headers={"Cache-Control": "no-store"})

    @app.get("/api/camera/{entity_id}/stream")
    async def camera_stream(entity_id: str, _: CameraUser):
        allowed(entity_id)
        chunks, ctype, upstream = await ha.camera_stream(entity_id)
        return StreamingResponse(
            chunks, media_type=ctype, background=BackgroundTask(upstream.aclose)
        )

    @app.websocket("/api/live/{stream}")
    async def live(socket: WebSocket, stream: str):
        """WebRTC-Aushandlung mit go2rtc. Ansehen braucht das Kamera-Recht, Sprechen zusätzlich
        das Schalten-Recht."""
        talk = stream in cfg.live.talk

        def permitted() -> bool:
            user = websocket_user(socket)
            return user is not None and user.perms.camera and (user.perms.control or not talk)

        if not same_origin(socket):
            await socket.close(code=4403)
            return
        if websocket_user(socket) is None:
            await socket.close(code=4401)
            return
        if not talk and stream not in cfg.live.streams:
            await socket.close(code=4404)
            return
        if not permitted():
            await socket.close(code=4403)
            return
        await socket.accept()
        await relay(socket, ws_url(e.go2rtc_url, stream), permitted)

    # ---- Aufnahmen vom NAS -------------------------------------------------------------------

    @app.get("/api/recordings/days")
    async def recording_days(_: CameraUser):
        if not recordings.configured:
            return {"configured": False, "days": []}
        return {"configured": True, "days": await recordings.days()}

    @app.get("/api/recordings")
    async def recording_list(_: CameraUser, day: date):
        return await recordings.clips(day)

    @app.get("/api/recordings/thumb/{path:path}")
    async def recording_thumb(path: str, _: CameraUser):
        image = await recordings.thumb(path)
        return Response(
            image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"}
        )

    @app.get("/api/recordings/file/{path:path}")
    async def recording_file(path: str, request: Request, _: CameraUser, download: bool = False):
        size = await recordings.size(path)
        try:
            part = byte_range(request.headers.get("range"), size)
        except ValueError:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        start, end = part or (0, size - 1)
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(end - start + 1),
            "Cache-Control": "private, max-age=3600",
        }
        if part:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{path.rsplit("/", 1)[-1]}"'
        return StreamingResponse(
            recordings.stream(path, start, end),
            status_code=206 if part else 200,
            media_type="video/mp4" if path.endswith(".mp4") else "image/jpeg",
            headers=headers,
        )

    # ---- Meldungen (Web-Push) ---------------------------------------------------------------
    # Gehören zu einem Konto (Gäste haben keins); Kamera-Meldungen nur mit Kamera-Recht

    def own_device(endpoint: str, user) -> Device:
        device = devices.find(endpoint)
        if device is None or device.user != user.name:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Dieses Gerät bekommt keine Meldungen.")
        return device

    @app.get("/api/push")
    async def push_info(user: AccountUser):
        return {"key": public_key(vapid), "events": notifier.catalog(user)}

    @app.post("/api/push/device")
    async def push_device(body: PushDeviceBody, user: AccountUser):
        if set(body.events) - set(notifier.available(user)):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unbekannte Meldung.")
        events = notifier.normalize(body.events)
        if events:
            devices.put(Device(user=user.name, sub=body.sub, events=events))
        else:
            devices.remove(body.sub.endpoint)
        return {"events": events}

    @app.post("/api/push/device/state")
    async def push_device_state(body: EndpointBody, user: AccountUser):
        device = devices.find(body.endpoint)
        if device is None or device.user != user.name:
            return {"events": []}
        # Ältere Abos (einzelne Meldungen einer heutigen Gruppe) so zeigen, wie man sie schaltet
        return {"events": notifier.normalize(device.events)}

    @app.post("/api/push/device/remove")
    async def push_device_remove(body: EndpointBody, user: AccountUser):
        own_device(body.endpoint, user)
        devices.remove(body.endpoint)
        return {"ok": True}

    @app.post("/api/push/test")
    async def push_test(body: EndpointBody, user: AccountUser):
        device = own_device(body.endpoint, user)
        payload = {
            "title": "Testmeldung",
            "body": "So sieht eine Meldung vom Dashboard aus.",
            "tag": "test",
            "url": "/einstellungen/",
        }
        if not await notifier.send("test", payload, [device]):
            raise HTTPException(
                status.HTTP_424_FAILED_DEPENDENCY, "Der Push-Dienst hat die Meldung abgelehnt."
            )
        return {"ok": True}

    @app.get("/api/push/history")
    async def push_history(
        user: AccountUser,
        day: date | None = None,
        limit: int = Query(HISTORY_MAX, ge=1, le=HISTORY_MAX),
    ):
        # Nur Meldungen, die dieses Konto auch bekommen dürfte (Kamera, Mesh-Seite)
        kinds = notifier.visible(user)
        return await asyncio.to_thread(notify_log.list, kinds, limit, day)

    # ---- Protokoll der Dienste (nur Admins) -------------------------------------------------

    @app.get("/api/logs")
    async def logs(
        _: AdminUser,
        unit: str = "homedash",
        level: str = "info",
        quiet: bool = True,
        q: str = Query("", max_length=100),
        limit: int = Query(300, ge=1, le=2000),
    ):
        if unit not in UNITS or level not in LEVELS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unbekannter Dienst oder Stufe.")
        try:
            entries = await journal(unit, limit, level, quiet, q)
        except LogsError as exc:
            raise HTTPException(status.HTTP_424_FAILED_DEPENDENCY, str(exc)) from exc
        return {"units": UNITS, "entries": entries}

    # ---- Verlauf, Statistik, Logbuch, Wetter ------------------------------------------------

    @app.get("/api/history")
    async def history(
        _: CurrentUser,
        entity_id: str,
        hours: int = Query(24, ge=1, le=MAX_HISTORY_HOURS),
    ):
        ids = [allowed(x) for x in _ids(entity_id)]
        end = datetime.now(UTC)
        return await ha.history(ids, end - timedelta(hours=hours), end)

    @app.get("/api/statistics")
    async def statistics(
        _: CurrentUser,
        entity_id: str,
        hours: int = Query(24, ge=1, le=MAX_STATISTICS_DAYS * 24),
        period: str = Query("hour", pattern="^(5minute|hour|day|week|month)$"),
        types: str = Query(
            "mean", pattern="^(mean|min|max|sum|state|change)(,(mean|min|max|sum|state|change))*$"
        ),
    ):
        ids = [allowed(x) for x in _ids(entity_id)]
        end = datetime.now(UTC)
        return await ha.statistics(ids, end - timedelta(hours=hours), end, period, types.split(","))

    @app.get("/api/logbook")
    async def logbook(
        _: CurrentUser,
        entity_id: str,
        hours: int = Query(24, ge=1, le=MAX_HISTORY_HOURS),
    ):
        allowed(entity_id)
        end = datetime.now(UTC)
        return await ha.logbook(entity_id, end - timedelta(hours=hours), end)

    @app.get("/api/forecast/{entity_id}")
    async def forecast(
        _: CurrentUser,
        entity_id: str,
        type: str = Query("daily", pattern="^(daily|hourly|twice_daily)$"),
    ):
        allowed(entity_id)
        if not entity_id.startswith("weather."):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Keine Wetter-Entität.")
        return await ha.forecast(entity_id, type)

    # ---- Auto (TeslaMate) --------------------------------------------------------------------

    @app.get("/api/car")
    async def car(_: CarUser):
        return await tm.overview()

    @app.get("/api/car/visited")
    async def car_visited(_: CarUser, days: int = Query(0, ge=0, le=3650)):
        return await tm.visited(days or None)

    # ---- Server und Netzwerk (lesend, bis auf den Speedtest) ----------------------------------

    @app.get("/api/server")
    async def server_overview(_: ServerUser):
        return await server.snapshot()

    @app.get("/api/server/links")
    async def server_links(_: ServerUser):
        return [link.model_dump(exclude_none=True) for link in cfg.links]

    @app.get("/api/shelly")
    async def shelly_overview(_: NetworkUser):
        return shellies.overview()

    @app.get("/api/network")
    async def network_overview(_: NetworkUser):
        return await network.snapshot()

    @app.get("/api/speedtest")
    async def speedtest_overview(_: NetworkUser, days: int = 7):
        return await speedtest.snapshot(days)

    # Das Einzige auf den Server-Seiten, das etwas auslöst: eine Messung
    @app.post("/api/speedtest/run")
    async def speedtest_run(_: NetworkUser, __: ControlUser):
        try:
            return await speedtest.run()
        except RunRefused as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    # ---- Tiere ----------------------------------------------------------------------------------

    @app.get("/api/pets/stats")
    async def pets_stats(_: PetsUser, days: int = Query(30, ge=1, le=PETS_MAX_DAYS)):
        await pets.fresh()
        return {"pets": pets.stats(days)}

    # ---- Laser ---------------------------------------------------------------------------------

    @app.get("/api/laser")
    async def laser_status(_: DevicesUser):
        if laser is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Kein Laser eingerichtet.")
        return laser.snapshot()

    # ---- Pflanzen ------------------------------------------------------------------------------

    @app.get("/api/plants")
    async def plants_overview(_: PlantsUser):
        return {"plants": plants.overview()}

    @app.put("/api/plants/{plant}")
    async def plants_set(plant: str, body: PlantBody, _: PlantsUser, __: ControlUser):
        try:
            return await asyncio.to_thread(plants.set_threshold, plant, body.water_below)
        except KeyError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Unbekannte Pflanze.") from exc

    # ---- Mesh (MeshCore) ----------------------------------------------------------------------

    @app.get("/api/mesh")
    async def mesh_overview(user: MeshUser, hours: int = Query(24, ge=1, le=168)):
        return mesh.snapshot(hours, keys=user.perms.admin)

    @app.post("/api/mesh/send")
    async def mesh_send(body: MeshSendBody, _: MeshUser, __: ControlUser):
        try:
            return await mesh.send(body.to, body.text)
        except MeshError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    # Kanäle ändern die Einstellungen des Heltec und zeigen Schlüssel: nur Administratoren
    @app.post("/api/mesh/channels")
    async def mesh_add_channel(body: MeshChannelBody, _: MeshUser, __: AdminUser):
        try:
            return await mesh.add_channel(body.name, body.key)
        except MeshError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    @app.delete("/api/mesh/channels/{idx}")
    async def mesh_remove_channel(idx: int, _: MeshUser, __: AdminUser):
        try:
            await mesh.remove_channel(idx)
        except MeshError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        return {"ok": True}

    # Kostet Sendezeit im Funk: nur mit Schalten-Recht und nicht öfter als alle zwei Minuten
    @app.post("/api/mesh/repeater/refresh")
    async def mesh_refresh(_: MeshUser, __: ControlUser):
        try:
            await mesh.refresh_repeater()
        except MeshError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        return {"ok": True}

    @app.post("/api/mesh/trace")
    async def mesh_trace(body: MeshTraceBody, _: MeshUser, __: ControlUser):
        try:
            return await mesh.trace(body.prefix)
        except MeshError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    # Name of the installed app = title from the configuration (no login: browsers fetch it
    # without cookies; the title is not secret)
    @app.get("/manifest.webmanifest", include_in_schema=False)
    async def manifest():
        path = e.static_dir / "manifest.webmanifest"
        if not path.is_file():
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        data = json.loads(path.read_text(encoding="utf-8"))
        general = app.state.cfg.general
        data["name"] = data["short_name"] = general.title
        data["lang"] = general.locale or ("de-AT" if general.language == "de" else "en-GB")
        return JSONResponse(data, media_type="application/manifest+json")

    if e.static_dir.is_dir():
        app.mount("/", SpaFiles(directory=e.static_dir, html=True), name="web")

    return app


class SpaFiles(StaticFiles):
    """Static build; unknown pages (room tabs, plugin pages) get the app shell 200.html."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            fallback = Path(str(self.directory)) / "200.html"
            if exc.status_code != 404 or path.startswith("api/") or not fallback.is_file():
                raise
            return FileResponse(fallback, headers={"Cache-Control": "no-cache"})


def make_laser(cfg: DashboardConfig, demo: bool) -> Laser | None:
    """The laser of the module "laser", if it is on and has an address (demo: a made-up job)."""
    if not setup_mod.enabled(cfg, "laser"):
        return None
    if demo:
        return DemoLaser()
    opts = cfg.modules["laser"].options
    host = str(opts.get("host") or "").strip()
    return Laser(host, int(opts.get("port") or 8080)) if host else None


def can_restart() -> bool:
    """Running under a supervisor that starts the dashboard again (systemd or Docker)."""
    return bool(os.environ.get("INVOCATION_ID")) or os.path.exists("/.dockerenv")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # Jede Anfrage an HA einzeln im Journal ist nur Rauschen
    logging.getLogger("httpx").setLevel(logging.WARNING)
    e = env()
    if not e.ha_token.get_secret_value() and not e.demo:
        raise SystemExit(
            "HA_TOKEN is missing in .env (long-lived access token from HA), "
            "or start with DEMO=true."
        )
    # Offene Streams (Kamera, Ereignisse von Plugins) halten das Beenden sonst bis zum systemd-Timeout
    # auf; die Browser verbinden sich nach dem Neustart von selbst wieder
    uvicorn.run(
        create_app(e),
        host=e.host,
        port=e.port,
        proxy_headers=True,
        log_level="info",
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    main()
