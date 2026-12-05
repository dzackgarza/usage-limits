"""The hosted gate must not import a real user's configuration or secrets."""

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_hosted_acceptance_isolates_process_environment(tmp_path: Path) -> None:
    ambient_home = tmp_path / "ambient-home"
    config = ambient_home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("this is invalid TOML\n")
    probe = tmp_path / "test_hosted_probe.py"
    probe.write_text(
        """import os
from pathlib import Path

from usage_limits.config import settings


def test_boundary():
    assert not Path.home().joinpath('.config/usage-limits/config.toml').exists()
    assert 'DEEPSEEK_API_KEY' not in os.environ
    assert 'GH_TOKEN' not in os.environ
    assert settings.core.state_dir_base == '.local/state'
"""
    )
    env = {
        **os.environ,
        "HOME": str(ambient_home),
        "DEEPSEEK_API_KEY": "not-a-credential",
        "GH_TOKEN": "not-a-credential",
    }
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/test_hosted.py"), str(probe)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text() == "this is invalid TOML\n"
