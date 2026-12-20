import bcrypt
import pytest
from fastapi.testclient import TestClient

from homedash.app import create_app
from homedash.auth import Account, UserStore
from homedash.config import DashboardConfig, EnvSettings
from homedash.ha import HomeAssistant
from homedash.policy import Policy
from homedash.setup import access

CFG = DashboardConfig(
    login_rate_limit_per_minute=3,
    modules={
        "camera": {"entities": {"camera": "camera.eingang"}},
        "weather": {"entities": {"forecast": "weather.home"}},
        "pool": {"entities": {"pump": "switch.pool"}},
    },
    extra={"controls": ["light.wohn*"]},
)


class FakeHA(HomeAssistant):
    """Ohne Netz: merkt sich Aufrufe, liefert feste Zustände."""

    def __init__(self, policy):
        super().__init__("http://ha.invalid:8123", "token", policy)
        self.calls = []
        self.connected = True
        self.states = {
            "light.wohnzimmer": {"entity_id": "light.wohnzimmer", "state": "on", "attributes": {}},
        }

    async def run(self):
        return None

    async def registry(self):
        # Gerätelisten für homedash.shelly, ohne als Aufruf zu zählen
        return getattr(self, "registry_data", ([], []))

    async def _command(self, payload):
        self.calls.append(payload)


def fast_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()


@pytest.fixture
def env(tmp_path):
    UserStore(tmp_path / "users.json").save(
        {
            "admin": Account(hash=fast_hash("geheim-genug"), admin=True),
            "kind": Account(hash=fast_hash("auch-geheim"), pages=["overview", "pets"]),
        }
    )
    # TeslaMate, NAS und Heimnetz leer: die lokale .env soll in Tests nichts Echtes ansprechen
    return EnvSettings(
        ha_token="x",
        teslamate_db_url="",
        nas_host="",
        proxmox_url="",
        docker_hosts="",
        opnsense_url="",
        unifi_url="",
        pihole_url="",
        speedtest_url="",
        data_dir=tmp_path,
        static_dir=tmp_path / "nope",
        # Never the private plugins of the checkout
        plugins_dir=tmp_path / "no-plugins",
    )


@pytest.fixture
def fake_ha():
    return FakeHA(Policy(*access(CFG)))


@pytest.fixture
def client(env, fake_ha):
    with TestClient(create_app(env, CFG, fake_ha)) as c:
        yield c


@pytest.fixture
def logged_in(client):
    r = client.post("/api/login", json={"username": "admin", "password": "geheim-genug"})
    assert r.status_code == 200
    return client


@pytest.fixture
def as_kind(client):
    """Eingeschränkter Benutzer: nur ansehen, keine Kamera, zwei Seiten."""
    r = client.post("/api/login", json={"username": "kind", "password": "auch-geheim"})
    assert r.status_code == 200
    return client
