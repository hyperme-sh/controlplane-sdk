# Shared owner status tool

[HM-023](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
uses [Plane's read operation](https://github.com/hyperme-sh/plane/blob/main/docs/features/squad-task-status.md).
The [synthetic owner example](https://github.com/hyperme-sh/plane/blob/13afb19a13dbe122547e49f8944e80c94f1a96a3/products/hypermesh/tests/fixtures/squad-task-status.json)
is copied to sdk/openapi/owners. Regenerate from the repository root with

```sh
python3 src/spanopticon_sdk_gen/squad_status.py > src/spanopticon_sdk_gen/squad-task-status.json
```

Only the tool member belongs in discovery. Conductor supplies the owner session,
tenant, bot, forum, delegation, assignment and session from the trusted binding
and rechecks access for each call. The source task UUID selects a task within
that binding. The returned task UUID is Plane's correlation ID.

Use the same tool definition for legacy and current SDKs when tools are
negotiated. No Python MCP runtime is installed by this generator. Independent
client checks belong to [Spanopticon](https://github.com/hyperme-sh/spanopticon/pull/304).
