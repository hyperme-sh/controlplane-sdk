"""Generate the shared MCP tool projection from Plane's status contract."""

import json
from pathlib import Path

OPERATION = "readSquadTaskStatus"
SCOPE = {"version", "forum_id", "delegation_id", "source_task_id", "assignment_id", "session_id"}
STATUS = ("queued", "delivered", "completed", "cancelled", "failed", "unknown")
DESIRED = ("paused", "running", "stopped")


def _closed(properties: dict) -> dict:
    return {"type": "object", "additionalProperties": False,
            "properties": properties, "required": sorted(properties)}


def generate(example: dict) -> dict:
    """Project only the task selector. The host binds all authority fields."""
    if example["operationId"] != OPERATION or set(example["request"]) != SCOPE:
        raise ValueError("Review the Plane operation and request scope")
    result = example["success"]
    if (set(result) != {"version", "task_id", "status", "desired"}
            or result["version"] != 1 or example["request"]["version"] != 1
            or result["status"] not in STATUS or result["desired"] not in DESIRED):
        raise ValueError("Review the Plane result")
    if example["denied"] != {"detail": {"code": "squad_task_unavailable"}}:
        raise ValueError("Review the Plane refusal")
    return {
        "tool": {
            "name": example["operationId"],
            "description": "Read the status of an already delegated Squad task as its owner.",
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
            "inputSchema": _closed({"source_task_id": {"type": "string", "format": "uuid"}}),
            "outputSchema": _closed({
                "version": {"type": "integer", "const": 1},
                "task_id": {"type": "string", "format": "uuid"},
                "desired": {"type": "string", "enum": list(DESIRED)},
                "status": {"type": "string", "enum": list(STATUS)},
            }),
        },
        "authority": {"actor": "owner", "scope": "forum:read"},
        "errors": {"401": "owner_session_required", "403": example["denied"]["detail"]["code"],
                   "422": "invalid_request", "5xx": "unavailable"},
    }


def render(example: dict) -> str:
    return json.dumps(generate(example), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    source = Path("sdk/openapi/owners/squad-task-status.json")
    print(render(json.loads(source.read_text(encoding="utf-8"))), end="")
