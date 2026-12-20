"""Live-Bild und Gegensprechen über go2rtc. Das Backend reicht nur die WebRTC-Aushandlung
zwischen Browser und go2rtc durch (go2rtc lauscht lokal); Bild und Ton laufen danach direkt
per WebRTC zu Port 8555. Die Zugangsdaten der Kamera kennt nur go2rtc."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable
from urllib.parse import quote

import websockets
from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

log = logging.getLogger("homedash.live")

# Mehr braucht WebRTC nicht; alles andere (MSE, HLS, Stream-Verwaltung) bleibt bei go2rtc
BROWSER_TYPES = {"webrtc/offer", "webrtc/candidate"}
MAX_MESSAGE = 64 * 1024
RECHECK_S = 60


def ws_url(go2rtc_url: str, stream: str) -> str:
    return go2rtc_url.replace("http", "ws", 1).rstrip("/") + f"/api/ws?src={quote(stream)}"


async def relay(socket: WebSocket, url: str, still_allowed: Callable[[], bool]) -> None:
    """Hält beide Verbindungen, bis eine Seite schließt oder die Anmeldung nicht mehr gilt.
    Schließt go2rtc die Aushandlung, endet auch die WebRTC-Verbindung."""
    try:
        upstream = await websockets.connect(url, max_size=MAX_MESSAGE, open_timeout=5)
    except (OSError, TimeoutError, websockets.WebSocketException) as e:
        log.warning("go2rtc nicht erreichbar: %s", e)
        await socket.close(code=4502)
        return

    async def to_go2rtc() -> None:
        while True:
            raw = await socket.receive_text()
            if len(raw) > MAX_MESSAGE:
                return
            msg = json.loads(raw)
            if not isinstance(msg, dict) or msg.get("type") not in BROWSER_TYPES:
                return
            await upstream.send(json.dumps({"type": msg["type"], "value": msg.get("value")}))

    async def to_browser() -> None:
        async for raw in upstream:
            if isinstance(raw, str):
                await socket.send_text(raw)

    async def watch() -> None:
        # Gast-Frist um, Recht entzogen, Konto gelöscht: Bild und Ton enden auch
        while still_allowed():
            await asyncio.sleep(RECHECK_S)

    async with upstream:
        tasks = [asyncio.create_task(t()) for t in (to_go2rtc, to_browser, watch)]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            for t in tasks:
                with contextlib.suppress(
                    asyncio.CancelledError,
                    WebSocketDisconnect,
                    RuntimeError,
                    ValueError,
                    websockets.WebSocketException,
                ):
                    await t
    # Hat der Browser schon geschlossen (Seite verlassen, Handy gesperrt), ist nichts mehr zu tun
    with contextlib.suppress(RuntimeError, WebSocketDisconnect):
        await socket.close()
