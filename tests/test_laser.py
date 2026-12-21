import asyncio

from homedash.app import make_laser
from homedash.config import DashboardConfig, ModuleConfig
from homedash.laser import (
    ESTIMATE_AFTER_S,
    KIND,
    NOTIFY_MIN_S,
    DemoLaser,
    Laser,
    Status,
    message,
    parse,
    telnet_query,
)

IDLE = "<Idle|MPos:0.000,0.000,0.000|FS:0,0|Pn:P>"


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def laser():
    clock = Clock()
    return Laser("192.0.2.10", clock=clock), clock


def test_parse_idle_and_sd_job():
    assert parse(IDLE) == Status("Idle", None, None, 0.0)
    s = parse("<Run|MPos:1.0,2.0,0.0|FS:1200,800|SD:42.17,/sd/Coaster big.gc|Ov:100,100,100>\r\n")
    assert s == Status("Run", 42.17, "Coaster big.gc", 1200.0)
    assert parse("<Hold:0|MPos:0,0,0|FS:0,0>").state == "Hold"
    assert parse("ok") is None


def test_job_estimate_and_done():
    las, clock = laser()
    las.update(parse(IDLE))
    assert las.snapshot()["job"] is None and las.snapshot()["online"]

    las.update(parse("<Run|FS:1000,0|SD:0.00,/sd/a.gc>"))
    clock.t += 30
    las.update(parse("<Run|FS:1000,0|SD:5.00,/sd/a.gc>"))
    job = las.snapshot()["job"]
    assert job["file"] == "a.gc" and job["progress"] == 5.0
    assert job["remaining_s"] is None, "erst nach einer Minute schätzen"

    clock.t += ESTIMATE_AFTER_S
    las.update(parse("<Run|FS:1000,0|SD:15.00,/sd/a.gc>"))
    job = las.snapshot()["job"]
    # 15 % in 90 s → 85 % in 510 s
    assert job["remaining_s"] == 510
    assert job["end"] == int((clock.t + 510) * 1000)

    clock.t += 600
    las.update(parse(IDLE))
    snap = las.snapshot()
    assert snap["job"] is None
    assert snap["last"]["done"] and snap["last"]["file"] == "a.gc"
    assert snap["last"]["end"] - snap["last"]["start"] == 690_000


def test_pause_does_not_count_as_running_time():
    las, clock = laser()
    las.update(parse("<Run|SD:0.00,/sd/a.gc>"))
    clock.t += 100
    las.update(parse("<Run|SD:10.00,/sd/a.gc>"))
    las.update(parse("<Hold:0|SD:10.00,/sd/a.gc>"))
    clock.t += 1000
    las.update(parse("<Run|SD:10.00,/sd/a.gc>"))
    job = las.snapshot()["job"]
    assert job["remaining_s"] == 900, "die Pause zählt nicht"
    las.update(parse("<Hold:0|SD:10.00,/sd/a.gc>"))
    assert las.snapshot()["job"]["paused"]


def test_streamed_job_without_progress_and_switched_off():
    las, clock = laser()
    las.update(parse("<Run|FS:800,0>"))
    clock.t += 120
    las.update(parse("<Run|FS:800,0>"))
    job = las.snapshot()["job"]
    assert job["progress"] is None and job["remaining_s"] is None and job["start"]

    las.update(None)  # Steckdose aus
    snap = las.snapshot()
    assert not snap["online"] and snap["state"] is None
    assert snap["last"] and not snap["last"]["done"]


def test_alarm_ends_job_not_done():
    las, _ = laser()
    las.update(parse("<Run|SD:50.0,/sd/a.gc>"))
    las.update(parse("<Alarm|MPos:0,0,0>"))
    last = las.snapshot()["last"]
    assert last["alarm"] and not last["done"]


async def test_telnet_query_reads_one_report():
    got = []

    async def serve(reader, writer):
        got.append(await reader.read(1))
        writer.write(b"ok\r\n" + IDLE.encode() + b"\r\n")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        assert await telnet_query("127.0.0.1", port) == IDLE
    assert got == [b"?"]


async def test_telnet_query_unreachable():
    server = await asyncio.start_server(lambda r, w: None, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    server.close()
    await server.wait_closed()
    assert await telnet_query("127.0.0.1", port) is None


def test_make_laser():
    cfg = DashboardConfig(modules={"laser": ModuleConfig(options={"host": "192.0.2.10"})})
    las = make_laser(cfg, demo=False)
    assert las.host == "192.0.2.10" and las.port == 8080
    assert make_laser(DashboardConfig(), demo=False) is None
    assert make_laser(DashboardConfig(modules={"laser": ModuleConfig()}), demo=False) is None
    assert isinstance(make_laser(cfg, demo=True), DemoLaser)
    assert make_laser(cfg, demo=True).snapshot()["job"]["remaining_s"] > 0


def test_api_without_laser(logged_in):
    assert logged_in.get("/api/laser").status_code == 404


async def test_notification_when_done_not_for_framing_or_power_cut():
    sent = []

    async def notify(kind, payload):
        sent.append((kind, payload))
        return 1

    clock = Clock()
    replies = iter(
        [
            "<Run|FS:600,0>",  # Rahmen abfahren
            IDLE,
            "<Run|SD:0.0,/sd/Coaster.gc>",
            "<Run|SD:60.0,/sd/Coaster.gc>",
            IDLE,
            "<Run|SD:10.0,/sd/b.gc>",
            None,  # Steckdose aus
        ]
    )

    async def query():
        return next(replies)

    las = Laser("192.0.2.10", query=query, clock=clock, notify=notify)
    for step in (30, 10, 1500, 1500, 10, NOTIFY_MIN_S * 2, 10):
        await las.poll()
        clock.t += step
    assert len(sent) == 1, "nur der echte Auftrag, kein Rahmen, kein Ausschalten"
    kind, note = sent[0]
    assert kind == KIND
    assert note["title"] == "Laser fertig" and note["body"] == "Coaster.gc · 50 min"
    assert note["url"] == "/devices/#laser"


def test_message_alarm_and_long_job():
    job = {"file": None, "start": 0.0, "end": 5400.0, "done": False, "alarm": True}
    assert message(job)["title"] == "Laser abgebrochen"
    assert message(job)["body"] == "Auftrag: Alarm nach 1 h 30 min"
    assert message({**job, "end": 60.0}) is None
