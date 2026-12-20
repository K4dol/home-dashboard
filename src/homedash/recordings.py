"""Aufnahmen der Kamera vom NAS: Die Reolink lädt per FTP Clips (MP4) und Vorschaubilder (JPG)
in Jahr/Monat/Tag-Ordner. Das Backend liest sie per SMB (nur lesen) und reicht sie mit
Range-Anfragen an den Browser weiter, damit man im Clip springen kann.

Dateinamen: Kamaroschka_00_20260917070510.mp4 – 00 = Weitwinkel, 01 = Tele, dann Startzeit."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from pathlib import Path

import smbclient
from smbprotocol.exceptions import SMBException

log = logging.getLogger("homedash.recordings")

CLIP = re.compile(r"^[A-Za-z0-9-]+_(\d{2})_(\d{14})\.(mp4|jpg)$")
# Relativer Pfad, wie ihn das Frontend zurückschickt: 2026/09/17/Kamaroschka_00_….mp4
REL_PATH = re.compile(r"^(\d{4})/(\d{2})/(\d{2})/([A-Za-z0-9-]+_\d{2}_\d{14}\.(?:mp4|jpg))$")
# Vorschaubild gehört zum Clip, wenn es so kurz nach dessen Start entstand
THUMB_WINDOW_S = 30
CHUNK = 256 * 1024
DAYS_TTL_S = 300
THUMB_WIDTH = 320
MAX_THUMBS = 5000


class RecordingsError(RuntimeError):
    """NAS nicht eingerichtet oder nicht erreichbar; Nachricht ist anzeigbar."""


def parse_path(rel: str) -> tuple[str, str, str, str]:
    m = REL_PATH.match(rel)
    if not m:
        raise RecordingsError("Ungültiger Pfad.")
    return m[1], m[2], m[3], m[4]


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Range-Kopf (bytes=a-b, bytes=a-, bytes=-n) → (start, ende einschließlich).
    None = ganze Datei; ValueError = nicht erfüllbar (416)."""
    if not header:
        return None
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not m or not (m[1] or m[2]):
        raise ValueError(header)
    if not m[1]:
        start, end = max(0, size - int(m[2])), size - 1
    else:
        start = int(m[1])
        end = min(int(m[2]), size - 1) if m[2] else size - 1
    if start > end or start >= size:
        raise ValueError(header)
    return start, end


def pair_clips(names: list[str], day: str) -> list[dict]:
    """Clips eines Tages mit ihrem Vorschaubild, nach Startzeit."""
    clips, thumbs = [], []
    for name in names:
        m = CLIP.match(name)
        if not m:
            continue
        lens, stamp, ext = m[1], datetime.strptime(m[2], "%Y%m%d%H%M%S"), m[3]
        (clips if ext == "mp4" else thumbs).append((stamp, lens, name))
    clips.sort()
    thumbs.sort()
    out = []
    for stamp, lens, name in clips:
        thumb = next(
            (
                t
                for ts, tl, t in thumbs
                if tl == lens and timedelta(0) <= ts - stamp <= timedelta(seconds=THUMB_WINDOW_S)
            ),
            None,
        )
        out.append(
            {
                "path": f"{day}/{name}",
                "lens": int(lens),
                # Ortszeit der Kamera, ohne Zone – so steht sie im Dateinamen
                "start": stamp.isoformat(),
                "thumb": f"{day}/{thumb}" if thumb else None,
            }
        )
    return out


class Recordings:
    def __init__(self, host: str, share: str, path: str, user: str, password: str, thumb_dir: Path):
        self.configured = bool(host and share)
        self.host = host
        self.root = rf"\\{host}\{share}" + (
            "\\" + path.strip("/\\").replace("/", "\\") if path.strip("/\\") else ""
        )
        self.user = user
        self.password = password
        self.thumb_dir = thumb_dir
        self._days: tuple[float, list[str]] | None = None
        self._ffmpeg = asyncio.Semaphore(2)

    # ---- SMB (blockierend, läuft in Threads) -------------------------------------------------

    def _session(self) -> None:
        smbclient.register_session(
            self.host, username=self.user, password=self.password, connection_timeout=10
        )

    def _call(self, fn, *args):
        if not self.configured:
            raise RecordingsError("Kein NAS eingerichtet (NAS_HOST/NAS_SHARE in .env).")
        for attempt in (1, 2):
            try:
                self._session()
                return fn(*args)
            except FileNotFoundError:
                raise
            except (SMBException, OSError, ValueError) as e:
                # Verbindung eingeschlafen (NAS im Ruhezustand): einmal frisch verbinden
                smbclient.reset_connection_cache()
                if attempt == 2:
                    log.warning("NAS nicht erreichbar: %s", e)
                    raise RecordingsError("NAS mit den Aufnahmen nicht erreichbar.") from e
        return None

    def _subdirs(self, path: str, width: int) -> list[str]:
        # Nur Datumsordner – @Recycle, .Qdbglog & Co. bleiben draußen
        return sorted(
            e.name
            for e in smbclient.scandir(path)
            if e.is_dir() and e.name.isdigit() and len(e.name) == width
        )

    def _list_days(self) -> list[str]:
        days = []
        for y in self._subdirs(self.root, 4):
            for m in self._subdirs(rf"{self.root}\{y}", 2):
                days += [f"{y}-{m}-{d}" for d in self._subdirs(rf"{self.root}\{y}\{m}", 2)]
        return sorted(days, reverse=True)

    def _list_day(self, day: date) -> list[str]:
        try:
            return [e.name for e in smbclient.scandir(rf"{self.root}\{day:%Y}\{day:%m}\{day:%d}")]
        except FileNotFoundError:
            return []

    def _file(self, rel: str) -> str:
        y, m, d, name = parse_path(rel)
        return rf"{self.root}\{y}\{m}\{d}\{name}"

    def _size(self, rel: str) -> int:
        return smbclient.stat(self._file(rel)).st_size

    def _read(self, rel: str) -> bytes:
        with smbclient.open_file(self._file(rel), "rb") as f:
            return f.read()

    # ---- Abfragen ----------------------------------------------------------------------------

    async def days(self) -> list[str]:
        if self._days and time.monotonic() - self._days[0] < DAYS_TTL_S:
            return self._days[1]
        days = await asyncio.to_thread(self._call, self._list_days)
        self._days = (time.monotonic(), days)
        return days

    async def clips(self, day: date) -> list[dict]:
        names = await asyncio.to_thread(self._call, self._list_day, day)
        return pair_clips(names, f"{day:%Y/%m/%d}")

    async def size(self, rel: str) -> int:
        try:
            return await asyncio.to_thread(self._call, self._size, rel)
        except FileNotFoundError:
            raise RecordingsError("Diese Aufnahme gibt es nicht (mehr).") from None

    async def stream(self, rel: str, start: int, end: int) -> AsyncIterator[bytes]:
        """Bytes start..end (einschließlich) in Stücken; die Datei bleibt dabei offen."""
        f = await asyncio.to_thread(self._call, lambda: smbclient.open_file(self._file(rel), "rb"))
        try:
            await asyncio.to_thread(f.seek, start)
            left = end - start + 1
            while left > 0:
                chunk = await asyncio.to_thread(f.read, min(CHUNK, left))
                if not chunk:
                    break
                left -= len(chunk)
                yield chunk
        finally:
            await asyncio.to_thread(f.close)

    async def thumb(self, rel: str) -> bytes:
        """Verkleinertes Vorschaubild; die Originale haben bis zu 4K."""
        parse_path(rel)
        cached = self.thumb_dir / (hashlib.sha256(rel.encode()).hexdigest()[:32] + ".jpg")
        if cached.exists():
            return cached.read_bytes()
        try:
            original = await asyncio.to_thread(self._call, self._read, rel)
        except FileNotFoundError:
            raise RecordingsError("Dieses Vorschaubild gibt es nicht (mehr).") from None
        async with self._ffmpeg:
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-loglevel", "error", "-i", "pipe:0",
                "-vf", f"scale={THUMB_WIDTH}:-2", "-q:v", "6", "-f", "image2", "pipe:1",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )  # fmt: skip
            small, _ = await proc.communicate(original)
        if proc.returncode != 0 or not small:
            return original
        self.thumb_dir.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(small)
        self._prune_thumbs()
        return small

    def _prune_thumbs(self) -> None:
        files = sorted(self.thumb_dir.glob("*.jpg"), key=lambda f: f.stat().st_mtime)
        for f in files[:-MAX_THUMBS]:
            f.unlink(missing_ok=True)
