"""Private extensions: single files and packages, settings, pages and the allowlist."""

import textwrap

import pytest
from fastapi.testclient import TestClient

from homedash import auth
from homedash.app import create_app
from homedash.config import DashboardConfig
from homedash.policy import Policy
from homedash.setup import access

from .conftest import CFG, FakeHA


@pytest.fixture(autouse=True)
def own_pages(monkeypatch):
    # add_page changes module lists; every test starts from the real ones
    monkeypatch.setattr(auth, "PAGES", list(auth.PAGES))
    monkeypatch.setattr(auth, "OPT_IN_PAGES", list(auth.OPT_IN_PAGES))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text))


def make(env, tmp_path, cfg=CFG):
    env = env.model_copy(update={"plugins_dir": tmp_path / "plugins"})
    ha = FakeHA(Policy(*access(cfg)))
    return TestClient(create_app(env, cfg, ha)), ha


def login(c):
    assert (
        c.post("/api/login", json={"username": "admin", "password": "geheim-genug"}).status_code
        == 200
    )


def test_file_and_package_plugins(env, tmp_path):
    write(
        tmp_path / "plugins" / "hello.py",
        """
        def setup(ctx):
            @ctx.app.get("/api/x/hello")
            async def hello(user: ctx.auth.CurrentUser):
                return {"text": ctx.settings.get("greeting", "Hi") + " " + user.name}
        """,
    )
    write(tmp_path / "plugins" / "pack" / "helpers.py", "VALUE = 42\n")
    write(
        tmp_path / "plugins" / "pack" / "__init__.py",
        """
        from . import helpers

        def setup(ctx):
            @ctx.app.get("/api/x/pack")
            async def pack(_: ctx.auth.CurrentUser):
                return {"value": helpers.VALUE}
        """,
    )
    cfg = CFG.model_copy(update={"plugins": {"hello": {"greeting": "Servus"}}})
    c, _ = make(env, tmp_path, cfg)
    with c:
        assert c.get("/api/x/hello").status_code == 401
        login(c)
        assert c.get("/api/x/hello").json() == {"text": "Servus admin"}
        assert c.get("/api/x/pack").json() == {"value": 42}


def test_broken_plugin_is_skipped(env, tmp_path):
    write(tmp_path / "plugins" / "broken.py", "def setup(ctx):\n    raise RuntimeError('x')\n")
    write(tmp_path / "plugins" / "_private_helper.py", "raise SystemExit('never imported')\n")
    write(tmp_path / "plugins" / "ok.py", "def setup(ctx):\n    ctx.add_page('notes')\n")
    c, _ = make(env, tmp_path)
    with c:
        assert c.get("/api/health").json()["ok"]
    assert "notes" in auth.PAGES


def test_plugin_entities_join_the_allowlist(env, tmp_path):
    write(
        tmp_path / "plugins" / "lock.py",
        """
        def setup(ctx):
            ctx.visible.add("sensor.secret_*")
            ctx.controls.add("input_boolean.plugin_lock")
        """,
    )
    c, ha = make(env, tmp_path)
    with c:
        assert ha.policy.entity_allowed("sensor.secret_alarm")
        assert ha.policy.entity_allowed("input_boolean.plugin_lock")
        ha.policy.check_call("input_boolean", "turn_on", ["input_boolean.plugin_lock"], {})
        assert not ha.policy.entity_allowed("sensor.other")


def test_opt_in_page(env, tmp_path):
    write(
        tmp_path / "plugins" / "plan.py",
        "def setup(ctx):\n    ctx.add_page('plan', default=False)\n",
    )
    c, _ = make(env, tmp_path, DashboardConfig())
    with c:
        pass
    assert "plan" in auth.PAGES and "plan" in auth.OPT_IN_PAGES
