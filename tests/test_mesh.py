import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from meshcore import EventType
from meshcore.events import Event

from homedash.app import create_app
from homedash.config import MeshConfig
from homedash.mesh import (
    Mesh,
    MeshError,
    MeshStore,
    channel_key,
    hops,
    rates,
    split_channel_text,
)

from .conftest import CFG

REPEATER = "069b1575fd045aec480cb2ae42f5db9b5b19cd3a0465258a4a105a7ce569ce27"
FRIEND = "47056937d61d7787581738cdef5812bd24fa082777174275becc7fc58a662ff5"
SUB = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "k", "auth": "a"}}


def contact(key, name, type_=1, path_len=0, advert=1):
    return {
        "public_key": key,
        "type": type_,
        "adv_name": name,
        "out_path_len": path_len,
        "last_advert": advert,
        "lastmod": 1_793_000_000,
        "adv_lat": 0.0,
        "adv_lon": 0.0,
    }


PUBLIC_KEY = "8b3387e9c5cdea6ac9e5edbaa115cd72"


class FakeCommands:
    def __init__(self):
        self.sent = []
        self.slots = {0: ("Public", bytes.fromhex(PUBLIC_KEY))}

    async def set_channel(self, idx, name, secret):
        self.slots[idx] = (name, secret)
        return Event(EventType.OK, {})

    async def get_channel(self, idx):
        if idx >= 8:
            return Event(EventType.ERROR, {})
        name, secret = self.slots.get(idx, ("", bytes(16)))
        payload = {"channel_idx": idx, "channel_name": name, "channel_secret": secret}
        return Event(EventType.CHANNEL_INFO, payload)

    async def send_chan_msg(self, idx, text):
        self.sent.append(("chan", idx, text))
        return Event(EventType.OK, {})

    async def send_msg(self, dst, text):
        self.sent.append(("msg", dst["public_key"], text))
        payload = {"type": 0, "expected_ack": bytes.fromhex("a1b2c3d4"), "suggested_timeout": 5000}
        return Event(EventType.MSG_SENT, payload)


class FakeMC:
    def __init__(self):
        self.commands = FakeCommands()
        self.contacts = {}


@pytest.fixture
def mesh(tmp_path):
    notes = []

    async def notify(kind, payload):
        notes.append((kind, payload))

    m = Mesh(MeshConfig(host="x.invalid", repeater=REPEATER), "", MeshStore(tmp_path / "m.json"))
    m.notify = notify
    m.notes = notes
    m.mc = FakeMC()
    m.connected = True
    m.info = {"name": "AT-WichtelHome"}
    m.device = {"max_channels": 8}
    m.channels = [{"idx": 0, "name": "Public", "key": PUBLIC_KEY}]
    m.contacts = {FRIEND: contact(FRIEND, "AT-Friend")}
    return m


def test_hops_and_channel_text():
    assert hops(255) is None and hops(-1) is None and hops(0) == 0 and hops(3) == 3
    assert split_channel_text("AT-Friend: Servus: wie gehts") == ("AT-Friend", "Servus: wie gehts")
    assert split_channel_text("ohne Absender") == (None, "ohne Absender")


def test_rates_per_hour_and_restart():
    h = 3_600_000
    samples = [
        {"t": 0, "uptime": 100, "rx": 10, "tx": 4, "tx_air": 0},
        {"t": h, "uptime": 3700, "rx": 70, "tx": 10, "tx_air": 36},
        # Neustart: Zähler beginnen bei null, der Abschnitt fällt weg
        {"t": 2 * h, "uptime": 50, "rx": 2, "tx": 1, "tx_air": 0},
        {"t": 3 * h, "uptime": 3650, "rx": 32, "tx": 1, "tx_air": 72},
    ]
    out = rates(samples, ("rx", "tx", "tx_air"))
    assert [r["t"] for r in out] == [h, 3 * h]
    assert out[0]["rx"] == 60 and out[0]["tx"] == 6
    # 36 s Sendezeit in einer Stunde = 1 %
    assert out[0]["tx_air"] == pytest.approx(1) and out[1]["tx_air"] == pytest.approx(2)


def test_store_keeps_known_nodes_and_limits(tmp_path):
    store = MeshStore(tmp_path / "m.json")
    assert store.learn(["aa", "bb", "aa"]) == ["aa", "bb"]
    assert store.learn(["bb", "cc"]) == ["cc"]
    now = int(time.time() * 1000)
    store.add_sample("local", {"t": now - 8 * 86400_000})
    store.add_sample("local", {"t": now})
    again = MeshStore(tmp_path / "m.json")
    assert again.data["known"] == ["aa", "bb", "cc"]
    assert [s["t"] for s in again.data["local"]] == [now], "älter als 7 Tage fällt weg"


async def test_direct_message_is_stored_and_notified(mesh):
    payload = {"pubkey_prefix": FRIEND[:12], "txt_type": 0, "path_len": 0, "text": "Servus"}
    await mesh._on_direct(Event(EventType.CONTACT_MSG_RECV, payload))
    # Antwort auf einen Repeater-Befehl ist keine Nachricht
    await mesh._on_direct(Event(EventType.CONTACT_MSG_RECV, {**payload, "txt_type": 1}))
    msgs = mesh.store.data["messages"]
    assert len(msgs) == 1
    assert msgs[0]["name"] == "AT-Friend" and msgs[0]["conv"] == f"d{FRIEND[:12]}"
    assert msgs[0]["hops"] == 0
    kind, note = mesh.notes[0]
    assert kind == "mesh_direct" and note["body"] == "Servus" and note["url"] == "/mesh/"


async def test_channel_message_names_sender(mesh):
    payload = {"channel_idx": 0, "txt_type": 0, "path_len": 2, "text": "Bert: Hallo Welt"}
    await mesh._on_channel(Event(EventType.CHANNEL_MSG_RECV, payload))
    msg = mesh.store.data["messages"][0]
    assert (msg["name"], msg["text"], msg["conv"], msg["hops"]) == ("Bert", "Hallo Welt", "c0", 2)
    assert mesh.notes[0][1]["title"] == "Mesh · Public"


async def test_send_to_channel_and_contact_with_ack(mesh):
    await mesh.send("c0", "  Hallo  ")
    assert mesh.mc.commands.sent[0] == ("chan", 0, "Hallo")

    msg = await mesh.send(f"d{FRIEND[:12]}", "Servus zurück")
    assert mesh.mc.commands.sent[1] == ("msg", FRIEND, "Servus zurück")
    assert msg["status"] == "sent"
    await mesh._on_ack(Event(EventType.ACK, {"code": "a1b2c3d4"}))
    assert mesh.store.data["messages"][-1]["status"] == "acked"

    with pytest.raises(MeshError):
        await mesh.send("c5", "gibt es nicht")
    with pytest.raises(MeshError):
        await mesh.send("d000000000000", "unbekannt")
    with pytest.raises(MeshError):
        await mesh.send("c0", "x" * 140)


async def test_hashtag_channel_gets_key_from_name(mesh):
    ch = await mesh.add_channel(" #Public ")
    assert ch == {"idx": 1, "name": "#public", "key": channel_key("#public").hex()}
    # gleicher Schlüssel wie meshcli/App: sha256("#public")[:16]
    assert mesh.mc.commands.slots[1] == ("#public", channel_key("#public"))
    with pytest.raises(MeshError, match="gibt es schon"):
        await mesh.add_channel("#PUBLIC")
    with pytest.raises(MeshError, match="keinen eigenen Schlüssel"):
        await mesh.add_channel("#town", "00" * 16)


async def test_private_channel_with_given_or_random_key(mesh):
    ch = await mesh.add_channel("Verein", "AB" * 16)
    assert ch["key"] == "ab" * 16 and ch["idx"] == 1
    rnd = await mesh.add_channel("Familie")
    assert rnd["idx"] == 2 and len(rnd["key"]) == 32 and rnd["key"] != "00" * 16
    with pytest.raises(MeshError, match="gehört schon"):
        await mesh.add_channel("Kopie", PUBLIC_KEY)
    with pytest.raises(MeshError, match="zu lang"):
        await mesh.add_channel("x" * 32)


async def test_remove_channel_clears_slot_and_messages(mesh):
    await mesh.add_channel("#public")
    payload = {"channel_idx": 1, "txt_type": 0, "path_len": 1, "text": "Bert: Servus"}
    await mesh._on_channel(Event(EventType.CHANNEL_MSG_RECV, payload))
    await mesh.remove_channel(1)
    assert mesh.mc.commands.slots[1] == ("", bytes(16))
    assert [c["name"] for c in mesh.channels] == ["Public"]
    assert mesh.store.data["messages"] == []
    # der freie Platz wird wieder genutzt
    assert (await mesh.add_channel("#town"))["idx"] == 1
    with pytest.raises(MeshError):
        await mesh.remove_channel(5)


async def test_send_needs_connection(mesh):
    mesh.connected = False
    with pytest.raises(MeshError):
        await mesh.send("c0", "Hallo")


def test_snapshot_lists_contacts_and_repeater(mesh):
    mesh.contacts[REPEATER] = contact(REPEATER, "Repeater", type_=2, path_len=-1, advert=0)
    t = int(time.time() * 1000)
    mesh.store.data["status"] = {
        "t": t,
        "status": {"uptime": 60, "nb_recv": 5},
        "neighbours": [{"prefix": FRIEND[:8], "secs_ago": 30, "snr": 6.5}],
    }
    snap = mesh.snapshot()
    rep = snap["repeater"]
    assert rep["neighbours"][0]["name"] == "AT-Friend"
    assert rep["neighbours"][0]["heard"] == t - 30_000
    own = next(c for c in snap["contacts"] if c["own_repeater"])
    # Von Hand angelegt, nie ein Advert: nie gehört, Weg unbekannt
    assert own["heard"] is None and own["hops"] is None and own["type"] == "repeater"


NEIGHBOUR = "644e4f4d"


def with_neighbour(mesh):
    mesh.store.data["status"] = {
        "t": int(time.time() * 1000),
        "status": {},
        "neighbours": [{"prefix": NEIGHBOUR, "secs_ago": 60, "snr": -8.5}],
    }


async def test_trace_through_own_repeater(mesh):
    with_neighbour(mesh)
    calls = []

    async def send_trace(tag, path):
        calls.append(path)
        path_nodes = [{"hash": "06", "snr": 9.0}, {"hash": "64", "snr": -8.5}]
        path_nodes += [{"hash": "06", "snr": -6.0}, {"snr": 10.25}]
        # Die Antwort kommt als eigenes Ereignis, nicht als Rückgabe des Befehls
        asyncio.get_running_loop().call_soon(
            lambda: asyncio.ensure_future(
                mesh._on_trace(Event(EventType.TRACE_DATA, {"tag": tag, "path": path_nodes}))
            )
        )
        return Event(EventType.MSG_SENT, {"suggested_timeout": 3000})

    mesh.mc.commands.send_trace = send_trace
    r = await mesh.trace(NEIGHBOUR.upper())
    assert calls == ["06,64,06"]
    assert r["ok"] and r["snr"] == [9.0, -8.5, -6.0, 10.25]
    assert mesh.snapshot()["repeater"]["neighbours"][0]["trace"] == r
    # Gleich noch einmal: Sendezeit sparen
    with pytest.raises(MeshError):
        await mesh.trace(NEIGHBOUR)
    # Nur Nachbarn aus der Liste
    mesh._traced = 0
    with pytest.raises(MeshError):
        await mesh.trace("aaaaaaaa")


async def test_trace_without_answer(mesh, monkeypatch):
    with_neighbour(mesh)
    monkeypatch.setattr("homedash.mesh.RADIO_TIMEOUT_S", 0.05)

    async def send_trace(tag, path):
        return Event(EventType.MSG_SENT, {"suggested_timeout": 10})

    mesh.mc.commands.send_trace = send_trace
    r = await mesh.trace(NEIGHBOUR)
    assert r["ok"] is False and "snr" not in r
    assert not mesh._traces


def test_unconfigured_mesh(tmp_path):
    assert Mesh(None, "", MeshStore(tmp_path / "m.json")).snapshot() == {"configured": False}


# ---- API ------------------------------------------------------------------------------------


@pytest.fixture
def mesh_client(env, fake_ha, mesh):
    async def offline():
        # Keine Verbindung zum echten Heltec
        return None

    mesh.run = offline
    cfg = CFG.model_copy(update={"mesh": mesh.cfg})
    with TestClient(create_app(env, cfg, fake_ha, mesh=mesh)) as c:
        yield c


def login(c, user, pw):
    assert c.post("/api/login", json={"username": user, "password": pw}).status_code == 200


def test_mesh_api_needs_page_and_control(mesh_client, mesh):
    login(mesh_client, "kind", "auch-geheim")
    assert mesh_client.get("/api/mesh").status_code == 403
    assert mesh_client.post("/api/mesh/send", json={"to": "c0", "text": "x"}).status_code == 403
    assert mesh_client.post("/api/mesh/trace", json={"prefix": "644e4f4d"}).status_code == 403
    kinds = [e["kind"] for e in mesh_client.get("/api/push").json()["events"]]
    assert not any(k.startswith("mesh") for k in kinds)

    mesh_client.post("/api/logout")
    login(mesh_client, "admin", "geheim-genug")
    snap = mesh_client.get("/api/mesh?hours=168").json()
    assert snap["connected"] and snap["channels"][0]["name"] == "Public"
    assert mesh_client.post("/api/mesh/send", json={"to": "c0", "text": "Hallo"}).is_success
    assert mesh.mc.commands.sent == [("chan", 0, "Hallo")]
    bad = mesh_client.post("/api/mesh/send", json={"to": "c9", "text": "Hallo"})
    assert bad.status_code == 409
    assert mesh_client.post("/api/mesh/send", json={"to": "x", "text": "Hallo"}).status_code == 422
    trace = mesh_client.post("/api/mesh/trace", json={"prefix": "644e4f4d"})
    assert trace.status_code == 409  # kein solcher Nachbar
    assert mesh_client.post("/api/mesh/trace", json={"prefix": "nope"}).status_code == 422


def test_channel_keys_and_changes_only_for_admin(mesh_client, env):
    from homedash.auth import Account, UserStore

    from .conftest import fast_hash

    users = UserStore(env.data_dir / "users.json")
    all_users = users.load()
    all_users["mama"] = Account(hash=fast_hash("mama-geheim"), control=True, pages=["mesh"])
    users.save(all_users)
    login(mesh_client, "mama", "mama-geheim")
    assert "key" not in mesh_client.get("/api/mesh").json()["channels"][0]
    assert mesh_client.post("/api/mesh/channels", json={"name": "#town"}).status_code == 403
    assert mesh_client.delete("/api/mesh/channels/0").status_code == 403

    mesh_client.post("/api/logout")
    login(mesh_client, "admin", "geheim-genug")
    channels = mesh_client.get("/api/mesh").json()["channels"]
    assert channels[0] == {"idx": 0, "name": "Public", "key": PUBLIC_KEY, "hashtag": False}
    r = mesh_client.post("/api/mesh/channels", json={"name": "#town"})
    assert r.json()["name"] == "#town"
    bad = mesh_client.post("/api/mesh/channels", json={"name": "x", "key": "nope"})
    assert bad.status_code == 422
    assert mesh_client.delete(f"/api/mesh/channels/{r.json()['idx']}").is_success


def test_mesh_notifications_in_settings(mesh_client):
    login(mesh_client, "admin", "geheim-genug")
    # Ein Schalter „Mesh“ für Direktnachrichten, Kanal und neue Knoten
    kinds = [e["kind"] for e in mesh_client.get("/api/push").json()["events"]]
    assert "mesh" in kinds and "mesh_direct" not in kinds
    r = mesh_client.post("/api/push/device", json={"sub": SUB, "events": ["mesh"]})
    assert r.json() == {"events": ["mesh"]}
    notifier = mesh_client.app.state.notifier
    assert [d.user for d in notifier.recipients("mesh_direct")] == ["admin"]
    assert [d.user for d in notifier.recipients("mesh_node")] == ["admin"]
