import json
from importlib.resources import files
from pathlib import Path

import pytest

from spanopticon_sdk_gen.squad_status import generate, render


@pytest.fixture
def example():
    path = Path(__file__).resolve().parents[1] / "sdk/openapi/owners/squad-task-status.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_generated_operation_is_reproducible_and_minimal(example):
    artifact = files("spanopticon_sdk_gen").joinpath("squad-task-status.json")
    assert artifact.read_text(encoding="utf-8") == render(example)
    projection = generate(example)
    tool = projection["tool"]
    assert tool["annotations"]["readOnlyHint"]
    assert tool["inputSchema"]["required"] == ["source_task_id"]
    assert set(tool["inputSchema"]["properties"]) == {"source_task_id"}
    assert set(tool["outputSchema"]["required"]) == set(example["success"])
    for schema in ("inputSchema", "outputSchema"):
        assert tool[schema]["additionalProperties"] is False
    assert projection["errors"]["403"] == "squad_task_unavailable"


@pytest.mark.parametrize("section,field", [
    ("request", "action"), ("request", "principal"), ("success", "payload"),
    ("denied", "task_id"),
])
def test_owner_contract_drift_requires_review(example, section, field):
    example[section][field] = "unexpected"
    with pytest.raises(ValueError):
        generate(example)
