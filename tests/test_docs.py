"""docs/modules.md is generated from the module registry and must not fall behind."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_modules_doc_up_to_date():
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "modules_doc.py"), "--check"], check=False, cwd=ROOT
    )
    assert r.returncode == 0, "run: uv run python scripts/modules_doc.py"
