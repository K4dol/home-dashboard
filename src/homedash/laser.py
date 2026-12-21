"""Laser engraver with GRBL firmware on an ESP32 (Grbl_Esp32 / ESP3D, e.g. Atomstack, Two Trees).

Reads the GRBL status report (``?``) over the telnet data port, a short connection per query,
and keeps track of the current job: state, progress from the SD card and an estimate of when it
ends. Only reads – the dashboard never sends G-code or starts/stops a job.

Why telnet and not the websocket of the web interface: ESP3D allows one "active" websocket
client, so polling there would keep kicking an open web interface out. The telnet port takes one
client too, but only for a fraction of a second per query.

When a job ends (or stops with an alarm) a push notification goes out (kind ``laser_done``) –
not for short runs such as framing the work piece before engraving.

A status report looks like ``<Run|MPos:…|FS:1200,800|SD:42.17,/sd/job.gc>``; the ``SD`` field
is there only while a job runs from the SD card (bytes read, so the estimate is rough).
Jobs streamed from a computer have no progress – then only "running since" is known.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

log = logging.getLogger("homedash.laser")

# Seconds between queries: while a job runs, when idle, when the laser is off/unreachable
POLL_RUN_S = 10
POLL_IDLE_S = 30
POLL_OFF_S = 60
TIMEOUT_S = 3
# Estimate the end only after this much running time and progress (the start is jumpy)
ESTIMATE_AFTER_S = 60
ESTIMATE_AFTER_PCT = 1.0
# A job that ended stays visible as "done" for this long
DONE_KEEP_S = 6 * 3600
# Shorter jobs (framing, test lines) send no notification
NOTIFY_MIN_S = 120

KIND = "laser_done"

_REPORT = re.compile(rb"<([^>]*)>")

# GRBL states that mean a job is in progress (Hold = paused, Door = lid open during a job)
BUSY = {"Run", "Hold", "Door"}

Query = Callable[[], Awaitable[str | None]]
Notify = Callable[[str, dict], Awaitable[int]]


@dataclass
class Status:
    state: str
    progress: float | None = None
    file: str | None = None
    feed: float | None = None


def parse(report: str) -> Status | None:
    """``<Run|MPos:…|FS:500,0|SD:12.5,/sd/a.gc>`` → Status; None if it is not a report."""
    m = re.search(r"<([^>]*)>", report)
    if not m:
        return None
    parts = m.group(1).split("|")
    s = Status(state=parts[0].split(":", 1)[0])
    for p in parts[1:]:
        key, _, value = p.partition(":")
        if key == "SD":
            pct, _, name = value.partition(",")
            with contextlib.suppress(ValueError):
                s.progress = max(0.0, min(100.0, float(pct)))
            s.file = name.rsplit("/", 1)[-1] or None
        elif key in ("FS", "F"):
            with contextlib.suppress(ValueError):
                s.feed = float(value.split(",", 1)[0])
    return s


async def telnet_query(host: str, port: int) -> str | None:
    """One status report over the data port; None when the laser does not answer."""
    writer = None
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), TIMEOUT_S)
        writer.write(b"?")
        await writer.drain()
        buf = b""
        deadline = time.monotonic() + TIMEOUT_S
        while time.monotonic() < deadline:
            chunk = await asyncio.wait_for(reader.read(1024), deadline - time.monotonic())
            if not chunk:
                break
            buf += chunk
            m = _REPORT.search(buf)
            if m:
                return m.group(0).decode("ascii", "replace")
        return None
    except (OSError, TimeoutError):
        return None
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()


class Laser:
    def __init__(
        self,
        host: str,
        port: int = 8080,
        query: Query | None = None,
        clock: Callable[[], float] = time.time,
        notify: Notify | None = None,
    ):
        self.host = host
        self.notify = notify
        self.port = port
        self.query = query or (lambda: telnet_query(self.host, self.port))
        self.clock = clock
        self.online = False
        self.status: Status | None = None
        self.seen: float | None = None
        # Current job: start, first observed progress (t, %), seconds spent running
        self.job: dict | None = None
        self.last: dict | None = None
        self._tick: float | None = None

    @property
    def configured(self) -> bool:
        return bool(self.host)

    async def run(self) -> None:
        while True:
            try:
                await self.poll()
            except Exception as e:  # noqa: BLE001 – a failure must not end the polling
                log.warning("Laser nicht abgefragt: %s", e)
            busy = self.status is not None and self.status.state in BUSY
            await asyncio.sleep(POLL_RUN_S if busy else POLL_IDLE_S if self.online else POLL_OFF_S)

    async def poll(self) -> None:
        raw = await self.query()
        s = parse(raw) if raw else None
        ended = self.update(s)
        if ended and self.notify is not None:
            msg = message(ended)
            if msg:
                await self.notify(KIND, msg)

    def update(self, s: Status | None) -> dict | None:
        """Take a status report (None = no answer); returns the job if it just ended."""
        now = self.clock()
        ended = None
        if s is None:
            # Switched off or out of reach: a running job is over (we do not know how)
            if self.job is not None:
                ended = self._finish(now, done=False)
            self.online = False
            self.status = None
            self._tick = None
            return ended
        self.online = True
        self.seen = now
        busy = s.state in BUSY or s.progress is not None
        if busy:
            if self.job is None:
                self.job = {"start": now, "file": s.file, "p0": None, "t0": None, "run_s": 0.0}
                self._tick = None
            job = self.job
            if s.file:
                job["file"] = s.file
            if self._tick is not None and self.status and self.status.state == "Run":
                job["run_s"] += now - self._tick
            if s.progress is not None and job["p0"] is None:
                job["p0"], job["run_at_p0"] = s.progress, job["run_s"]
            job["progress"] = s.progress
            self._tick = now
        elif self.job is not None:
            ended = self._finish(now, done=s.state != "Alarm", alarm=s.state == "Alarm")
        self.status = s
        return ended

    def _finish(self, now: float, done: bool, alarm: bool = False) -> dict:
        job = self.job or {}
        self.last = {
            "file": job.get("file"),
            "start": job.get("start"),
            "end": now,
            "done": done,
            "alarm": alarm,
        }
        self.job = None
        self._tick = None
        return self.last

    def remaining_s(self) -> float | None:
        """Seconds left from the progress per running second since the first observation."""
        job = self.job
        if not job or job.get("p0") is None or job.get("progress") is None:
            return None
        pct = job["progress"]
        ran = job["run_s"] - job["run_at_p0"]
        gained = pct - job["p0"]
        if ran < ESTIMATE_AFTER_S or gained < ESTIMATE_AFTER_PCT:
            return None
        return (100.0 - pct) * ran / gained

    def snapshot(self) -> dict:
        now = self.clock()
        ms = lambda t: int(t * 1000) if t is not None else None
        out: dict = {
            "online": self.online,
            "state": self.status.state if self.status else None,
            "seen": ms(self.seen),
            "job": None,
            "last": None,
        }
        if self.job is not None:
            left = self.remaining_s()
            out["job"] = {
                "file": self.job.get("file"),
                "start": ms(self.job["start"]),
                "progress": self.job.get("progress"),
                "remaining_s": round(left) if left is not None else None,
                "end": ms(now + left) if left is not None else None,
                "paused": bool(self.status and self.status.state in ("Hold", "Door")),
            }
        if self.last is not None and now - self.last["end"] < DONE_KEEP_S:
            out["last"] = {k: ms(v) if k in ("start", "end") else v for k, v in self.last.items()}
        return out


def _duration(s: float) -> str:
    m = round(s / 60)
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


def message(job: dict) -> dict | None:
    """Push notification for a job that ended; None for short runs and power cuts."""
    start = job.get("start")
    took = job["end"] - (job["end"] if start is None else start)
    if not (job.get("done") or job.get("alarm")) or took < NOTIFY_MIN_S:
        return None
    what = job.get("file") or "Auftrag"
    if job.get("alarm"):
        title, body = "Laser abgebrochen", f"{what}: Alarm nach {_duration(took)}"
    else:
        title, body = "Laser fertig", f"{what} · {_duration(took)}"
    return {"title": title, "body": body, "tag": KIND, "url": "/devices/#laser"}


class DemoLaser(Laser):
    """Made-up job for DEMO=true: started 40 minutes ago, a bit more than half done."""

    def __init__(self) -> None:
        super().__init__("demo")
        now = self.clock()
        self.online = True
        self.status = Status("Run", 58.0, "coaster.gc", 1200)
        self.job = {
            "start": now - 2400,
            "file": "coaster.gc",
            "p0": 0.0,
            "run_at_p0": 0.0,
            "run_s": 2400.0,
            "progress": 58.0,
        }
        self.seen = now

    async def run(self) -> None:
        return None
