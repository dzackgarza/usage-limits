"""The collector must own interpretation of declared provider measurements."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict, cast

from pydantic import TypeAdapter

from usage_limits.contracts import ProviderSnapshot
from usage_limits.providers.claude import ClaudeUsageResponse


class ObservedModule(TypedDict):
    operation: str
    module: str


class ObservedCollection(TypedDict):
    interpreters: list[ObservedModule]
    providers: list[ProviderSnapshot]


def test_measurement_interpretation_belongs_to_collector(tmp_path: Path) -> None:
    """A real cached response exposes which code interprets each published claim."""
    raw = cast(
        ClaudeUsageResponse,
        json.loads(
            (Path(__file__).parent / "fixtures/claude_response.json").read_text()
        ),
    )
    raw["cedar_ember"] = {
        "eligible": False,
        "ineligible_reason": "no_grant",
        "grants": [],
    }
    cache = tmp_path / ".local/state/claude_usage/default/_fetch_cache.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(
        json.dumps({"raw": raw, "last_updated": datetime.now(UTC).isoformat()})
    )
    script = r"""
import json
import sys
import threading
from types import FrameType
from usage_limits.registry import collect_all

operations = {"to_rows", "availability", "saved_resets", "metadata"}
interpreters = []
NativeArgument = object

def record(frame: FrameType, operation: str, receiver: NativeArgument) -> None:
    if operation not in operations:
        return
    module = frame.f_globals["__name__"]
    if receiver is not None:
        module = type(receiver).__module__
    interpreters.append({"operation": operation, "module": module})

def profile(frame: FrameType, event: str, argument: NativeArgument) -> None:
    if event == "call":
        record(frame, frame.f_code.co_name, frame.f_locals.get("self"))

threading.setprofile_all_threads(profile)
collection = collect_all(["claude"])
print(json.dumps({"interpreters": interpreters, "providers": collection.model_dump(mode="json")["providers"]}))
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    observed = TypeAdapter(ObservedCollection).validate_json(result.stdout)
    (snapshot,) = observed["providers"]
    assert [(row.identifier, row.pct_used) for row in snapshot.rows] == [
        ("Claude (weekly)", 100),
        ("Claude (Fable)", 77),
        ("Claude (API Spend $250)", 99),
    ]
    assert snapshot.saved_resets is not None
    assert snapshot.saved_resets.available_count == 0
    assert snapshot.saved_resets.applicable_now_count == 0
    interpreters = observed["interpreters"]
    assert interpreters
    assert {item["module"] for item in interpreters} == {"usage_limits.measurements"}, (
        interpreters
    )
