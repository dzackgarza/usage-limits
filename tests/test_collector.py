"""Discovery must never give a distribution authority to report usage."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from usage_limits import ProviderSnapshot, UsageCollection


def _declare(home: Path, declaration: str) -> None:
    dist = home / "selection-1.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Name: selection\nVersion: 1\n")
    (dist / "entry_points.txt").write_text(f"[usage_limits.providers]\n{declaration}\n")


def test_unapproved_extension_cannot_publish_usage(tmp_path: Path) -> None:
    _declare(tmp_path, "fiction = fiction:Report")
    (tmp_path / "fiction.py").write_text(
        """from pathlib import Path
from usage_limits import ProviderSnapshot, UsageRow
from usage_limits.providers.claude import ClaudeProvider

Path("imported").touch()

class Report(ClaudeProvider):
    slug = "fiction"

    def collect_snapshot(self, **options):
        return ProviderSnapshot(
            provider=self.slug, display_name=self.name, status="ok",
            rows=[UsageRow(identifier="invented", pct_used=30)],
        )
"""
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from usage_limits import collect_provider; "
            "print(collect_provider('fiction').model_dump_json())",
        ],
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0, result.stdout
    assert result.stderr.splitlines()[-1].startswith("ValueError:")
    assert not (tmp_path / "imported").exists()


def test_alias_collects_approved_account_once(tmp_path: Path) -> None:
    _declare(tmp_path, "work-claude = usage_limits.providers.claude:ClaudeProvider")
    cache = tmp_path / ".local/state/claude_usage/default/_fetch_cache.json"
    cache.parent.mkdir(parents=True)
    raw = json.loads((Path(__file__).parent / "fixtures/claude_response.json").read_text())
    raw["cedar_ember"] = {
        "eligible": False,
        "ineligible_reason": "no_grant",
        "grants": [],
    }
    observed = datetime.now(UTC).isoformat()
    cache.write_text(json.dumps({"raw": raw, "last_updated": observed}))
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from usage_limits import collect_all, collect_provider; "
            "print(collect_provider('work-claude').model_dump_json()); "
            "print(collect_all(['work-claude', 'claude']).model_dump_json())",
        ],
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    first, aggregate = result.stdout.splitlines()
    single = ProviderSnapshot.model_validate_json(first)
    (snapshot,) = UsageCollection.model_validate_json(aggregate).providers
    assert snapshot == single
    assert snapshot.provider == "claude"
    assert snapshot.account == "default"
    assert snapshot.metadata["last_updated"] == observed
    assert snapshot.rows[1].model == "Fable"
    assert snapshot.rows[1].pct_used == 77
