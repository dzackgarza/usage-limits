from __future__ import annotations

import json
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from google.protobuf.json_format import MessageToDict
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)

from tests.isolated_home import run_in_home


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
    run_in_home(
        tmp_path,
        __name__,
        "_exercise_sink",
        environment={"OPENROUTER_SINK_TOKEN": secrets.token_hex(16)},
    )


def test_sink_rejects_requests_without_configured_token(tmp_path: Path) -> None:
    run_in_home(tmp_path, __name__, "_exercise_unconfigured_sink")
