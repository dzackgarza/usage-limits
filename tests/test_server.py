from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from google.protobuf.json_format import MessageToDict
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)


def _exercise_sink() -> None:
    from usage_limits.server import app

    client = TestClient(app)
    headers = {"X-OTLP-Token": os.environ["OPENROUTER_SINK_TOKEN"]}
    state = Path.home() / ".local/state/openrouter_usage/traces.json"
    today = datetime.now(UTC).date().isoformat()

    assert client.get("/status").status_code == 401
    assert client.get("/status", headers={"X-OTLP-Token": "wrong"}).status_code == 401
    assert not state.exists()

    request = ExportTraceServiceRequest()
    resource = request.resource_spans.add()
    attribute = resource.resource.attributes.add()
    attribute.key = "service.name"
    attribute.value.string_value = "openrouter"
    scope = resource.scope_spans.add()
    for index in (1, 2):
        span = scope.spans.add()
        span.name = f"request{index}"
        span.span_id = index.to_bytes(8, "big")
        span.trace_id = (1).to_bytes(16, "big")
    payload = MessageToDict(request)

    for expected in (2, 4):
        response = client.post("/v1/traces", json=payload, headers=headers)
        assert response.status_code == 200
        assert response.json() == {}
        assert json.loads(state.read_text()) == {today: expected}
        status = client.get("/status", headers=headers)
        assert status.status_code == 200
        assert status.json() == {
            "status": "ok",
            "today": today,
            "usage": {today: expected},
        }


def _exercise_unconfigured_sink() -> None:
    from usage_limits.server import app

    response = TestClient(app).get("/status")
    assert response.status_code == 500
    assert response.json()["detail"] == "OPENROUTER_SINK_TOKEN not set locally"


def test_sink_persists_traces_and_requires_authentication(tmp_path: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from tests.test_server import _exercise_sink; _exercise_sink()",
        ],
        env={
            "HOME": str(tmp_path),
            "PATH": os.environ["PATH"],
            "OPENROUTER_SINK_TOKEN": "local-test-token",
        },
        check=True,
        timeout=20,
    )


def test_sink_rejects_requests_without_configured_token(tmp_path: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from tests.test_server import _exercise_unconfigured_sink; _exercise_unconfigured_sink()",
        ],
        env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]},
        check=True,
        timeout=20,
    )
