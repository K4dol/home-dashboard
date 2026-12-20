import asyncio
import time
from datetime import datetime, timedelta

import pytest
import yaml
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from homedash.app import create_app
from homedash.auth import Account, UserStore
from homedash.config import (
    ROOT,
    LiveConfig,
    NotifyClear,
    NotifyConfig,
    NotifyEvent,
    NotifyGroup,
    NotifyNearer,
    load_config,
)
from homedash.policy import Policy
from homedash.push import (
    PLACEHOLDER,
    Device,
    EventStore,
    Extra,
    Notifier,
    NotifyLog,
    PushStore,
    Subscription,
)
from homedash.setup import access

from .conftest import CFG, fast_hash

CAM_CFG = CFG.model_copy(
    update={
        "live": LiveConfig(streams={"eingang": "Weitwinkel"}, talk="eingang_talk"),
        "notify": NotifyConfig(
            camera="camera.eingang",
            events={
                "person": NotifyEvent(entity="binary_sensor.person", title="Person", camera=True),
                "power": NotifyEvent(
                    entity="sensor.netz",
                    to="not_connected",
                    title="Stromausfall",
                    clear=NotifyClear(to="grid", title="Strom wieder da"),
                ),
                "tank": NotifyEvent(
                    entity="input_boolean.tank_voll", title="Tank voll", remind="08:00"
                ),
                "lightning": NotifyEvent(
                    entity="sensor.blitz_zeit",
                    to="*",
                    title="Blitz",
                    body="{sensor.blitz_km} km",
                    cooldown_s=1800,
                    nearer=NotifyNearer(entity="sensor.blitz_km", title="Näher"),
                    clear=NotifyClear(after_min=30, title="Vorbei"),
                ),
                "waste": NotifyEvent(
                    entity="sensor.muell_tage",
                    to="1",
                    at="18:00",
                    title="Müll",
                    body="{sensor.muell_typ} wird morgen abgeholt",
                ),
                "alarm": NotifyEvent(
                    entity="sensor.alarm",
                    to="*",
                    skip=["0"],
                    title="Alarm {sensor.alarm}",
                    body="{sensor.alarm|codes}",
                    cooldown_s=0,
                ),
            },
            tables={"codes": {"561": "Kalibrierung EEV"}},
        ),
    }
)
SUB = {
    "endpoint": "https://push.example/abc",
    "keys": {"p256dh": "BPk", "auth": "xyz"},
}


@pytest.fixture
def cam_client(env, fake_ha):
    users = UserStore(env.data_dir / "users.json")
    all_users = users.load()
    # Darf Kamerabilder sehen, aber nichts schalten – also auch nicht sprechen
    all_users["oma"] = Account(hash=fast_hash("oma-passwort"), camera=True)
    users.save(all_users)
    with TestClient(create_app(env, CAM_CFG, fake_ha)) as c:
        yield c


def login(c, name, password):
    assert c.post("/api/login", json={"username": name, "password": password}).status_code == 200
    return c


def close_code(c, path):
    with pytest.raises(WebSocketDisconnect) as e, c.websocket_connect(path):
        pass
    return e.value.code


def test_live_needs_login(cam_client):
    assert close_code(cam_client, "/api/live/eingang") == 4401


def test_live_needs_camera_permission(cam_client):
    login(cam_client, "kind", "auch-geheim")
    assert close_code(cam_client, "/api/live/eingang") == 4403


def test_live_only_configured_streams(cam_client):
    login(cam_client, "admin", "geheim-genug")
    assert close_code(cam_client, "/api/live/irgendwas") == 4404


def test_talk_needs_control(cam_client):
    login(cam_client, "oma", "oma-passwort")
    assert close_code(cam_client, "/api/live/eingang_talk") == 4403


def test_live_rejects_foreign_origin(cam_client):
    login(cam_client, "admin", "geheim-genug")
    with (
        pytest.raises(WebSocketDisconnect) as e,
        cam_client.websocket_connect(
            "/api/live/eingang", headers={"origin": "https://evil.example"}
        ),
    ):
        pass
    assert e.value.code == 4403


def test_push_device_lifecycle(cam_client):
    login(cam_client, "oma", "oma-passwort")
    info = cam_client.get("/api/push").json()
    assert info["key"]
    assert [e["kind"] for e in info["events"]] == [
        "person",
        "power",
        "tank",
        "lightning",
        "waste",
        "alarm",
        # Shellys: Seite Netzwerk (homedash.shelly)
        "shelly",
    ]
    r = cam_client.post("/api/push/device", json={"sub": SUB, "events": ["person"]})
    assert r.status_code == 200
    state = cam_client.post("/api/push/device/state", json={"endpoint": SUB["endpoint"]})
    assert state.json() == {"events": ["person"]}
    assert cam_client.post("/api/push/device/remove", json={"endpoint": SUB["endpoint"]}).is_success
    state = cam_client.post("/api/push/device/state", json={"endpoint": SUB["endpoint"]})
    assert state.json() == {"events": []}


def test_push_rejects_unknown_event(cam_client):
    login(cam_client, "admin", "geheim-genug")
    r = cam_client.post("/api/push/device", json={"sub": SUB, "events": ["ufo"]})
    assert r.status_code == 400


def test_camera_push_needs_camera(cam_client):
    # Ohne Kamera-Recht: Strom und Müll ja, Erkennungen nicht
    login(cam_client, "kind", "auch-geheim")
    info = cam_client.get("/api/push").json()
    assert [e["kind"] for e in info["events"]] == ["power", "tank", "lightning", "waste", "alarm"]
    r = cam_client.post("/api/push/device", json={"sub": SUB, "events": ["person"]})
    assert r.status_code == 400
    r = cam_client.post("/api/push/device", json={"sub": SUB, "events": ["power"]})
    assert r.json() == {"events": ["power"]}


def test_push_device_of_other_user_hidden(cam_client):
    login(cam_client, "admin", "geheim-genug")
    cam_client.post("/api/push/device", json={"sub": SUB, "events": ["person"]})
    cam_client.post("/api/logout")
    login(cam_client, "oma", "oma-passwort")
    state = cam_client.post("/api/push/device/state", json={"endpoint": SUB["endpoint"]})
    assert state.json() == {"events": []}
    r = cam_client.post("/api/push/device/remove", json={"endpoint": SUB["endpoint"]})
    assert r.status_code == 404


def test_event_images_only_by_valid_name(cam_client, env):
    EventStore(env.data_dir / "events", 7).add("person", datetime.now(), b"jpg")
    login(cam_client, "admin", "geheim-genug")
    events = cam_client.get("/api/camera/events").json()
    assert [e["kind"] for e in events] == ["person"]
    assert cam_client.get(f"/api/camera/events/{events[0]['name']}").content == b"jpg"
    assert cam_client.get("/api/camera/events/..%2Fusers.json").status_code == 404


class RecordingNotifier(Notifier):
    def __init__(self, *args):
        super().__init__(*args)
        self.detections = []

    async def detected(self, kind, title=None):
        self.detections.append(f"{kind}:{title}" if title else kind)

    async def cleared(self, kind):
        self.detections.append(f"{kind}:ok")


@pytest.fixture
def notifier(env, fake_ha):
    return RecordingNotifier(
        fake_ha,
        CAM_CFG.notify,
        PushStore(env.data_dir / "push.json"),
        UserStore(env.data_dir / "users.json"),
        EventStore(env.data_dir / "events", 7),
        None,
        "https://example",
    )


def state(value, eid="binary_sensor.person"):
    return {"type": "state", "entity_id": eid, "state": {"state": value}}


def snapshot(eid, value):
    return {"type": "snapshot", "states": [{"entity_id": eid, "state": value}]}


async def test_notifier_reports_rising_edge_once(notifier):
    await notifier.handle(snapshot("binary_sensor.person", "off"))
    await notifier.handle(state("on"))
    await notifier.handle(state("on"))
    await notifier.handle(state("off"))
    # Gleich wieder erkannt: innerhalb der Sperrzeit keine zweite Meldung
    await notifier.handle(state("on"))
    assert notifier.detections == ["person"]


async def test_notifier_ignores_unknown_previous_state(notifier):
    # Nach dem Start ohne Gesamtstand weiß niemand, ob die Erkennung neu ist
    await notifier.handle(state("on"))
    assert notifier.detections == []


async def test_notifier_reports_outage_and_all_clear(notifier):
    notifier.cfg = notifier.cfg.model_copy(update={"cooldown_s": 0})
    await notifier.handle(snapshot("sensor.netz", "grid"))
    # Kurz keine Verbindung zum Wechselrichter: weder Ausfall noch Entwarnung
    await notifier.handle(state("unavailable", "sensor.netz"))
    await notifier.handle(state("grid", "sensor.netz"))
    assert notifier.detections == []
    await notifier.handle(state("not_connected", "sensor.netz"))
    await notifier.handle(state("unavailable", "sensor.netz"))
    await notifier.handle(state("not_connected", "sensor.netz"))
    await notifier.handle(state("grid", "sensor.netz"))
    assert notifier.detections == ["power", "power:ok"]


async def test_notifier_daily_reminder(notifier, fake_ha):
    fake_ha.states["sensor.muell_tage"] = {"entity_id": "sensor.muell_tage", "state": "1"}
    evening = datetime(2026, 10, 28, 18, 0, 5).astimezone()
    await notifier.tick(evening.replace(hour=17, minute=59))
    await notifier.tick(evening)
    await notifier.tick(evening.replace(second=45))
    assert notifier.detections == ["waste"]
    # Am nächsten Abend ist die Abholung heute, nicht morgen
    fake_ha.states["sensor.muell_tage"]["state"] = "0"
    await notifier.tick(evening.replace(day=29))
    assert notifier.detections == ["waste"]


async def test_notifier_reminds_daily_until_cleared(notifier, fake_ha):
    tank = fake_ha.states["input_boolean.tank_voll"] = {"state": "off"}
    await notifier.handle(snapshot("input_boolean.tank_voll", "off"))
    tank["state"] = "on"
    await notifier.handle(state("on", "input_boolean.tank_voll"))
    assert notifier.detections == ["tank"]
    # Am selben Tag schon gemeldet: keine Erinnerung
    today = datetime.now().astimezone().replace(hour=8, minute=0)
    await notifier.tick(today)
    assert notifier.detections == ["tank"]
    await notifier.tick(today + timedelta(days=1))
    assert notifier.detections == ["tank", "tank"]
    tank["state"] = "off"
    await notifier.tick(today + timedelta(days=2))
    assert notifier.detections == ["tank", "tank"]


async def test_notifier_lightning_each_strike_with_pause(notifier, fake_ha):
    km = fake_ha.states["sensor.blitz_km"] = {"state": "27"}
    await notifier.handle(snapshot("sensor.blitz_zeit", "2026-10-24T06:59:37+00:00"))
    await notifier.handle(state("2026-10-24T07:10:00+00:00", "sensor.blitz_zeit"))
    assert notifier.detections == ["lightning"]
    # Neuer Blitz in der Pause, kaum näher: nichts
    km["state"] = "20"
    await notifier.handle(state("2026-10-24T07:11:00+00:00", "sensor.blitz_zeit"))
    # Neustart von HA: kurz unbekannt, dann derselbe Zeitpunkt – kein neuer Blitz
    await notifier.handle(state("unknown", "sensor.blitz_zeit"))
    await notifier.handle(state("2026-10-24T07:11:00+00:00", "sensor.blitz_zeit"))
    assert notifier.detections == ["lightning"]
    # Halb so weit wie bei der letzten Meldung: trotz Pause melden
    km["state"] = "12"
    await notifier.handle(state("2026-10-24T07:12:00+00:00", "sensor.blitz_zeit"))
    km["state"] = "8"
    await notifier.handle(state("2026-10-24T07:13:00+00:00", "sensor.blitz_zeit"))
    assert notifier.detections == ["lightning", "lightning:Näher"]


async def test_notifier_lightning_all_clear_after_quiet(notifier, fake_ha):
    fake_ha.states["sensor.blitz_km"] = {"state": "10"}
    await notifier.handle(snapshot("sensor.blitz_zeit", "a"))
    await notifier.handle(state("b", "sensor.blitz_zeit"))
    now = datetime.now().astimezone()
    await notifier.tick(now + timedelta(minutes=20))
    # Weiterer Blitz in der Pause: keine Meldung, aber die Ruhezeit beginnt neu
    await notifier.handle(state("c", "sensor.blitz_zeit"))
    await notifier.tick(now + timedelta(minutes=29))
    assert notifier.detections == ["lightning"]
    await notifier.tick(now + timedelta(minutes=31))
    await notifier.tick(now + timedelta(minutes=60))
    assert notifier.detections == ["lightning", "lightning:ok"]


async def test_notifier_waits_for_values_of_same_packet(notifier, fake_ha):
    ev = notifier.cfg.events["lightning"].model_copy(update={"delay_s": 0.05})
    notifier.cfg = notifier.cfg.model_copy(update={"events": {"lightning": ev}})
    km = fake_ha.states["sensor.blitz_km"] = {"state": "30"}
    await notifier.handle(snapshot("sensor.blitz_zeit", "a"))
    await notifier.handle(state("b", "sensor.blitz_zeit"))
    km["state"] = "5"
    assert notifier.detections == []
    await asyncio.sleep(0.1)
    assert notifier.detections == ["lightning"]
    assert notifier._mark["lightning"] == 5


def test_clear_needs_state_or_quiet_time():
    with pytest.raises(ValueError):
        NotifyClear(title="x")
    with pytest.raises(ValueError):
        NotifyClear(title="x", to="off", after_min=5)


def test_notifier_fills_in_states(notifier, fake_ha):
    fake_ha.states["sensor.muell_typ"] = {"entity_id": "sensor.muell_typ", "state": "Gelber Sack"}
    body = notifier.cfg.events["waste"].body
    assert notifier._text(body) == "Gelber Sack wird morgen abgeholt"


async def test_notifier_skips_values(notifier):
    # Alarmnummer: jeder neue Code ist eine Meldung, das Zurückgehen auf 0 nicht
    await notifier.handle(snapshot("sensor.alarm", "0"))
    await notifier.handle(state("561", "sensor.alarm"))
    await notifier.handle(state("0", "sensor.alarm"))
    await notifier.handle(state("327", "sensor.alarm"))
    assert notifier.detections == ["alarm", "alarm"]


def test_notifier_looks_up_texts(notifier, fake_ha):
    fake_ha.states["sensor.alarm"] = {"entity_id": "sensor.alarm", "state": "561"}
    ev = notifier.cfg.events["alarm"]
    assert notifier._text(ev.title) == "Alarm 561"
    assert notifier._text(ev.body) == "Kalibrierung EEV"
    fake_ha.states["sensor.alarm"]["state"] = "999"
    assert notifier._text(ev.body) == "ohne Beschreibung"


def test_recipients_need_camera_permission(notifier, env):
    store = PushStore(env.data_dir / "push.json")
    store.put(Device(user="kind", sub=Subscription(**SUB), events=["person", "power"]))
    assert notifier.recipients("person") == []
    assert [d.user for d in notifier.recipients("power")] == ["kind"]
    store.put(Device(user="admin", sub=Subscription(**SUB), events=["person"]))
    assert [d.user for d in notifier.recipients("person")] == ["admin"]


def test_dashboard_config_matches_go2rtc():
    cfg = load_config(ROOT / "config" / "dashboard.example.yaml")
    go2rtc = yaml.safe_load((ROOT / "deploy" / "go2rtc.example.yaml").read_text(encoding="utf-8"))
    for name in [*cfg.live.streams, *cfg.live.talk]:
        assert name in go2rtc["streams"], f"{name} fehlt in deploy/go2rtc.example.yaml"
    # go2rtc nur lokal: der Browser kommt ausschließlich über das Backend dran
    assert go2rtc["api"]["listen"].startswith("127.0.0.1:")


def test_notify_entities_are_allowed():
    cfg = load_config(ROOT / "config" / "dashboard.example.yaml")
    policy = Policy(*access(cfg))
    ids = [cfg.notify.camera]
    for ev in cfg.notify.events.values():
        texts = [ev.title, ev.body] + ([ev.clear.title, ev.clear.body] if ev.clear else [])
        ids += [ev.entity, *(m[0] for t in texts for m in PLACEHOLDER.findall(t))]
        if ev.nearer:
            ids.append(ev.nearer.entity)
        ids += [e for e in (ev.when, ev.camera) if isinstance(e, str)]
    assert all(policy.entity_allowed(e) for e in ids), ids


def test_talk_accepts_one_or_more_streams():
    assert LiveConfig(talk="eingang_talk").talk == ["eingang_talk"]
    assert LiveConfig(talk=["a", "b"]).talk == ["a", "b"]
    assert LiveConfig().talk == []


async def test_notifier_only_when_switched_on(notifier, fake_ha):
    # Babyphone: Erkennungen melden nur, solange der Schalter an ist
    notifier.cfg = notifier.cfg.model_copy(update={"cooldown_s": 0})
    notifier.cfg.events["cry"] = NotifyEvent(
        entity="binary_sensor.cry", title="Baby weint", when="input_boolean.baby"
    )
    notifier._kinds["binary_sensor.cry"] = ["cry"]
    try:
        fake_ha.states["input_boolean.baby"] = {"entity_id": "input_boolean.baby", "state": "off"}
        await notifier.handle(snapshot("binary_sensor.cry", "off"))
        await notifier.handle(state("on", "binary_sensor.cry"))
        await notifier.handle(state("off", "binary_sensor.cry"))
        assert notifier.detections == []
        fake_ha.states["input_boolean.baby"]["state"] = "on"
        await notifier.handle(state("on", "binary_sensor.cry"))
        assert notifier.detections == ["cry"]
    finally:
        del notifier.cfg.events["cry"]


def test_event_store_kinds_with_underscore(tmp_path):
    store = EventStore(tmp_path, 7)
    name = store.add("baby_cry", datetime(2026, 12, 2, 3, 14, 0), b"jpg")
    assert store.file(name)
    assert store.list()[0]["kind"] == "baby_cry"


async def test_history_records_sent_notifications(env, fake_ha):
    # Auch ohne Gerät, das die Meldung bekommt; Testmeldungen an ein Gerät nicht
    log = NotifyLog(env.data_dir / "meldungen.jsonl")
    n = Notifier(
        fake_ha,
        CAM_CFG.notify,
        PushStore(env.data_dir / "push.json"),
        UserStore(env.data_dir / "users.json"),
        EventStore(env.data_dir / "events", 7),
        None,
        "https://example",
        log,
    )
    await n.send("power", {"title": "Stromausfall", "body": "Netz weg"})
    await n.send("person", {"title": "Person", "body": "Eingang"})
    await n.send("test", {"title": "Testmeldung"}, [])
    entries = log.list({"power", "person", "test"}, 10)
    assert [e["kind"] for e in entries] == ["person", "power"]
    assert entries[1]["title"] == "Stromausfall"
    assert entries[1]["devices"] == 0
    assert log.list({"power"}, 10)[0]["body"] == "Netz weg"


def test_history_keeps_newest(tmp_path):
    log = NotifyLog(tmp_path / "m.jsonl", keep=3)
    for i in range(5):
        log.add({"ts": time.time(), "kind": "power", "title": str(i)})
    assert [e["title"] for e in log.list({"power"}, 10)] == ["4", "3", "2"]


def test_history_only_allowed_kinds(cam_client, env):
    log = NotifyLog(env.data_dir / "meldungen.jsonl")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    log.add({"ts": time.time(), "time": now, "kind": "person", "title": "Person"})
    log.add({"ts": time.time(), "time": now, "kind": "power", "title": "Stromausfall"})
    login(cam_client, "kind", "auch-geheim")
    assert [e["kind"] for e in cam_client.get("/api/push/history").json()] == ["power"]
    cam_client.post("/api/logout")
    login(cam_client, "admin", "geheim-genug")
    assert [e["kind"] for e in cam_client.get("/api/push/history").json()] == ["power", "person"]
    today = datetime.now().date()
    r = cam_client.get(f"/api/push/history?day={today}").json()
    assert len(r) == 2
    assert cam_client.get(f"/api/push/history?day={today - timedelta(days=1)}").json() == []


GROUP_CFG = CAM_CFG.notify.model_copy(
    update={
        "groups": {"baby": NotifyGroup(title="Babykamera", info="Geschrei und Bewegung")},
        "events": {
            **CAM_CFG.notify.events,
            "baby_cry": NotifyEvent(
                entity="binary_sensor.cry",
                title="Baby weint",
                group="baby",
                cooldown_s=0,
                camera="camera.baby",
            ),
            "baby_motion": NotifyEvent(
                entity="binary_sensor.bewegung", title="Bewegung", group="baby"
            ),
        },
    }
)


def test_group_is_one_switch(notifier, env):
    # Einstellungen: ein Schalter „Babykamera“ statt einer Zeile je Meldung
    notifier.cfg = GROUP_CFG
    admin = UserStore(env.data_dir / "users.json").load()["admin"]
    user = type("U", (), {"perms": admin.effective()})()
    catalog = notifier.catalog(user)
    assert [e["kind"] for e in catalog].count("baby") == 1
    assert {
        "kind": "baby",
        "title": "Babykamera",
        "info": "Geschrei und Bewegung",
        "icon": None,
        "camera": True,
    } in catalog
    assert "baby_cry" not in notifier.available(user)
    assert {"baby_cry", "baby_motion"} <= notifier.visible(user)
    # Gruppe abonniert: jede ihrer Meldungen kommt an
    store = PushStore(env.data_dir / "push.json")
    store.put(Device(user="admin", sub=Subscription(**SUB), events=["baby"]))
    assert [d.user for d in notifier.recipients("baby_cry")] == ["admin"]
    assert [d.user for d in notifier.recipients("baby_motion")] == ["admin"]
    assert notifier.recipients("person") == []
    # Alte Einzel-Abos werden zur Gruppe, Unbekanntes fällt weg
    assert notifier.normalize(["baby_cry", "baby_motion", "power", "weg"]) == ["baby", "power"]
    # … und gelten schon vor dem nächsten Speichern für die ganze Gruppe
    store.put(Device(user="admin", sub=Subscription(**SUB), events=["baby_cry"]))
    assert [d.user for d in notifier.recipients("baby_motion")] == ["admin"]


def test_extra_group_needs_page(notifier, env):
    # Mesh-Meldungen als ein Schalter, nur mit der Mesh-Seite
    notifier.extra.update(
        mesh_a=Extra("A", "mesh", group="mesh"), mesh_b=Extra("B", "mesh", group="mesh")
    )
    notifier.extra_groups["mesh"] = NotifyGroup(title="Mesh", info="Nachrichten")
    users = UserStore(env.data_dir / "users.json").load()
    admin = type("U", (), {"perms": users["admin"].effective()})()
    kind = type("U", (), {"perms": users["kind"].effective().model_copy(update={"pages": []})})()
    assert notifier.available(admin).count("mesh") == 1
    assert "mesh" not in notifier.available(kind)
    assert notifier.catalog(admin)[-1] == {
        "kind": "mesh",
        "title": "Mesh",
        "info": "Nachrichten",
        "icon": None,
        "camera": False,
    }


async def test_no_cooldown_reports_every_detection(notifier):
    notifier.cfg = GROUP_CFG
    notifier._kinds["binary_sensor.cry"] = ["baby_cry"]
    await notifier.handle(snapshot("binary_sensor.cry", "off"))
    for value in ("on", "off", "on", "off", "on"):
        await notifier.handle(state(value, "binary_sensor.cry"))
    assert notifier.detections == ["baby_cry"] * 3


def test_group_must_exist():
    with pytest.raises(ValueError, match="unbekannte Gruppe"):
        NotifyConfig(events={"x": NotifyEvent(entity="binary_sensor.x", title="X", group="weg")})
