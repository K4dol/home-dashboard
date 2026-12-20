"""Private extensions: Python files or packages (folders with ``__init__.py``) in ``PLUGINS_DIR``
(default ``plugins/`` next to ``src/``), loaded once at start.

A plugin is a module with a ``setup(ctx)`` function. It may add API routes to ``ctx.app``,
background tasks, pages and entities. Its settings live under ``plugins: <name>:`` in
dashboard.yaml (``ctx.settings``). Plugins run with the full rights of the dashboard – only put
code there that you wrote or read.

Example ``plugins/hello.py``::

    def setup(ctx):
        @ctx.app.get("/api/x/hello")
        async def hello(user: ctx.auth.CurrentUser):
            return {"hello": user.name}

Frontend parts go to ``web/src/plugins/`` (see docs/plugins.md).
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from homedash import auth

log = logging.getLogger(__name__)


@dataclass
class PluginContext:
    app: Any
    cfg: Any
    env: Any
    ha: Any
    notifier: Any
    users: Any
    name: str = ""
    # The plugin's own section of dashboard.yaml (plugins: <name>:)
    settings: dict = field(default_factory=dict)
    # Other parts of the dashboard a plugin may use (events, network, speedtest, vacuum, policy)
    services: dict = field(default_factory=dict)
    # Coroutines started with the app and cancelled when it stops
    tasks: list[Callable[[], Coroutine]] = field(default_factory=list)
    # Extra entities (glob patterns) the browser may see or switch
    visible: set[str] = field(default_factory=set)
    controls: set[str] = field(default_factory=set)
    # Extra pages for the permissions (key → shown by default to new accounts)
    pages: dict[str, bool] = field(default_factory=dict)
    auth: Any = auth

    def add_page(self, key: str, *, default: bool = True) -> None:
        """A page of the plugin that admins can grant like any other page."""
        self.pages[key] = default
        if key not in auth.PAGES:
            auth.PAGES.append(key)
        if not default and key not in auth.OPT_IN_PAGES:
            auth.OPT_IN_PAGES.append(key)


def load(directory: Path, make_ctx: Callable[[str], PluginContext]) -> list[PluginContext]:
    """Import every plugin and call its setup(); a broken plugin is logged and skipped."""
    if not directory.is_dir():
        return []
    loaded = []
    for path in sorted(directory.iterdir()):
        if path.name.startswith(("_", ".")):
            continue
        if path.is_dir() and (path / "__init__.py").is_file():
            # A package: its modules import each other relatively (from . import helpers)
            name, file, search = path.name, path / "__init__.py", [str(path)]
        elif path.suffix == ".py":
            name, file, search = path.stem, path, None
        else:
            continue
        try:
            spec = importlib.util.spec_from_file_location(
                f"homedash_plugin_{name}", file, submodule_search_locations=search
            )
            if spec is None or spec.loader is None:
                continue
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            setup = getattr(module, "setup", None)
            if setup is None:
                log.warning("Plugin %s has no setup(ctx), skipped", name)
                continue
            ctx = make_ctx(name)
            setup(ctx)
            loaded.append(ctx)
            log.info("Plugin %s loaded", name)
        except Exception:
            log.exception("Plugin %s failed to load", name)
    return loaded
