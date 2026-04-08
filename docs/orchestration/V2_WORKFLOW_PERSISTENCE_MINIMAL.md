# V2 Workflow Persistence Minimal

## Scope

This round moves the v2 workflow layer from memory-only state to a minimal
persistent store that can survive process restarts.

The goal is intentionally narrow:

- persist workflow snapshots
- reload them after restart
- preserve waiting/control state
- preserve iteration/context/evidence refs

This round does not yet attempt automatic post-restart execution resume.

## Chosen Persistence Scheme

Current choice:

- file-based persistence

More specifically:

- one workflow record per JSON file

Reasoning:

- the existing workflow model already serializes cleanly to dictionaries
- file storage keeps implementation small and transparent for debugging
- no SQLite schema or migration layer is needed in the first phase-2 round
- easier to inspect and repair manually during draft/internal evolution

## Persistence Boundary

The persistence boundary remains:

- `WorkflowStore`

Current store implementations:

- `InMemoryWorkflowStore`
- `FileWorkflowStore`

The manager logic continues to depend only on the store protocol:

- `save(record)`
- `get(workflow_id)`
- `list(workspace_id=None)`

## Persisted Entities

`FileWorkflowStore` persists the full `WorkflowRecord` snapshot, including:

- `WorkflowContext`
- all `WorkflowIterationRecord` entries
- all `WorkflowEvent` entries
- `latest_result`
- `pending_user_input`
- `blocked_reason`
- `created_at`

This means the following workflow data is preserved:

- `current_iteration_index`
- `delta_refs`
- `evidence_refs`
- `artifact_refs`
- `task_ids`
- `pending_confirmation_id`
- current waiting/input/block state
- iteration action proposals
- iteration confirmation requests
- iteration design deltas and evidence bundles

## Recovery Model

Recovery is dictionary-driven.

The following objects now support `from_dict(...)` reconstruction:

- `WorkflowContext`
- `WorkflowIterationRecord`
- `WorkflowEvent`
- `WorkflowResult`
- `WorkflowRecord`

On load, `FileWorkflowStore`:

1. reads `<workflow_id>.json`
2. parses JSON
3. reconstructs `WorkflowRecord`
4. returns the same workflow snapshot shape used by the manager

## Default Server Behavior

When no manager is injected explicitly:

- `FpgaMcpV2DraftServer`
- `FpgaMcpV2PublicServer`

now create a `WorkflowManager` backed by:

- `FileWorkflowStore(default_workflow_store_dir())`

Current default directory:

- `.fpga_mcp/workflow_store/v2` under the current working directory

This keeps existing public and draft method names unchanged while making the
default v2 server path restart-readable.

## Supported Recovery States

Current persisted-and-readable states include:

- `draft`
- `running`
- `waiting_for_input`
- `waiting_for_confirmation`
- `blocked`
- `succeeded`
- `failed`
- `canceled`

In particular, the following are explicitly preserved:

- `pending_confirmation`
- `pending_user_input`
- confirm/reject/cancel results
- latest workflow result data

## Current Non-Goals

This round does not yet support:

- automatic execution continuation after process restart
- automatic reattachment of in-flight external tool processes
- replaying partially completed adapter operations
- durable event compaction or archival policy
- concurrent multi-process writers to the same workflow store

So the current guarantee is:

- restart can recover workflow state for read/query/control

but not:

- restart can continue a half-executed adapter call automatically

## Atomicity

`FileWorkflowStore.save(...)` writes by:

1. serializing to JSON
2. writing a temporary `.tmp` file
3. replacing the target `.json` file atomically

This is the current minimal protection against partial writes.

## Read Semantics

`list(...)` scans all workflow JSON files in the store root and reconstructs
records individually.

For the current minimal round:

- malformed files are skipped during listing
- missing files return `None` on direct `get(...)`

This biases toward store availability over strict fail-fast listing behavior.

## Constraints

This round keeps all phase-1 boundaries intact:

- no v1 interface changes
- no v2 public method-name changes
- no workflow state mixed into v1 task state
- no adapter output field-name changes

## Future Evolution

Likely next persistence steps:

1. add explicit store metadata/versioning
2. add migration support
3. decide whether SQLite is needed for concurrency/query volume
4. add restart-aware execution resume policy
5. add cleanup/retention rules for terminal workflows
