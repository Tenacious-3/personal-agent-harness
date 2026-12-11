# Cloudflare adapter contracts

Local Docker remains the supported execution and restore baseline. The first
hosted target is a single-owner workspace with a Worker edge, one SQLite-backed
Durable Object holding the workspace state, R2 for durable blobs, and disposable
managed runner containers. Account setup, DNS, application registration, staging,
and deployment are deferred until the owner resumes hosted work. This design
uses no VM and adds no Cloudflare dependency to local startup.

## Authority and adapter seams

The interface operations below specify behavior for future implementations. The
Python/FastAPI application and local Docker remain executable references.

| Adapter | Local assumption to replace | Hosted contract |
| --- | --- | --- |
| Storage | `LocalStore` owns a process-local SQLite connection on a persistent volume. SQL transactions join task state, approvals, schedules, and their journals. | A workspace-scoped Durable Object owns the authoritative SQLite state. Expose versioned commands and queries for tasks, chat turns, memory and privacy revisions, usage, schedules, approvals, and event receipts. Commands use stable request IDs and expected revisions where relevant. Related state transitions and their receipts commit together. |
| Lease | Startup claims SQLite runtime ownership with a local PID. Locks, tasks, and runner handles live in the Python process. | Keep the active generation, lease expiry, and per-attempt fencing token in workspace state. Claim, renew, complete, and recover by compare-and-set. Reject stale runner mutations and callbacks. A lease expiry never proves that an external request was undispatched. |
| Scheduler | A one-second process loop scans due work. A transaction advances each schedule and enqueues its stable task. | Read durable due time and materialize the occurrence in the same transaction as advancing the schedule. Rearm the workspace alarm from the earliest durable due time and have a repair path rearm it after a failed or exhausted delivery. A wakeup carries no authority to execute an occurrence by itself. |
| Artifact | `Workspace` reads local files. Managed memory files are rebuilt from the database. Browser profiles and scratch paths are local. | Put immutable blob versions in private R2 and keep ownership, checksum, state, and privacy revision in a SQLite manifest. `stage`, `publish`, `read`, and `reclaim` must be retryable. A verified published manifest grants visibility. Scratch, browser files, and memory projections are disposable or rebuilt. |
| Credential | The configured `CREDENTIAL_KEY` unlocks encrypted connector files and protected database fields. OAuth state is held by the live process. | Version envelopes with a key ID and authenticate workspace, connector, and purpose as context. Expose specific authorized decrypt operations and scope them to an attempt. Keep wrapping keys in restricted Worker secrets or a dedicated key service. Track OAuth state in workspace storage with an expiry and a one-time claim. |
| Runner | Runtime task handles, browser automation, and model SDK work depend on CPython, the local process, and its filesystem. | Submit the stable run ID and fenced attempt, with bounded capabilities and a durable usage reservation. Use disposable managed containers for CPython execution. Record progress, heartbeats, receipts, and cancellation with the workspace authority. Gate browser control and owner login separately in staging. |
| Identity | Loopback Host checks and a bearer protect the local API. The fixed Google callback verifies one-use OAuth state and obtains provider identity. | Verify an Access JWT at the edge and map validated issuer and subject to server-owned workspace membership. Use a different authenticated path for internal operations, bound to workspace and audience. The exact OAuth callback may accept the provider redirect through a purpose-built state and PKCE exchange. |

SQLite-backed Durable Objects supply strongly consistent storage for each workspace.
Their synchronous transactions cover SQLite work within one object. External providers,
runner RPCs, and R2 calls cross a transaction boundary. A Durable Object point-in-time
restore covers that object's data. Account for object blobs, connector state, and
external effects separately. [Cloudflare SQLite storage API](https://developers.cloudflare.com/durable-objects/api/sqlite-storage-api/)

Containers serve execution and disposable scratch. Treat shutdown, eviction, and
replacement as normal. The local SQLite file remains on the Docker volume in the
local adapter. Hosted runners use the workspace command API and never open a SQLite
database through a mounted object store. Workers Python targets Pyodide, so preserve
the CPython SDK and browser toolchain in the runner. Browser session reuse depends on
a live session. Expired sessions require owner sign-in. [Cloudflare container storage](https://developers.cloudflare.com/containers/faq/),
[Workers Python runtime](https://developers.cloudflare.com/workers/languages/python/how-python-workers-work/),
[Browser Run session reuse](https://developers.cloudflare.com/browser-run/features/reuse-sessions/)

Publish blobs in three steps. Stage a manifest with a stable ID and expected
checksum, upload the immutable object, then verify and publish the manifest under
the current privacy revision. A caller may only read a published version it is
authorized to see. If a purge advances the privacy revision, reject stale publish
and download requests and queue deletion. Reconcile staged entries and unreferenced
objects after a grace period that protects in-progress uploads. Verify object
availability on restore before enabling reads or scheduling.
[R2 consistency](https://developers.cloudflare.com/r2/reference/consistency/)

## Recovery and delivery

Each Durable Object can have one alarm at a time. Alarms can be delayed or
delivered again, and automatic retries are bounded. Keep the next due time and
repair status in SQLite. Re-read due work on each wake and after scheduler changes.
Treat independent repair wakeups as another delivery of the same scheduling command.
Deduplicate ordinary work by schedule ID and due instant. Preserve the existing
nightly dream rules: use the configured IANA time zone, keep one receipt per local
date across time zone changes, move through a gap to the first valid local minute,
choose the earlier instant in a fold, and coalesce downtime to the latest eligible
date. Aggregate wakeups only after recording the resulting occurrence.
[Durable Object alarms](https://developers.cloudflare.com/durable-objects/api/alarms/)

For writes, keep the approval digest, binding, expiry, decision, execution state,
and result or reconciliation evidence. The same approval can only claim dispatch
once. Reused requests recover the existing receipt or return a stable conflict.
Use the approval ID as a downstream idempotency key where a provider supports it.
Preserve the approval and keep dependent work blocked if delivery is uncertain.

| Interruption | Recovery |
| --- | --- |
| Command transaction fails before commit | Retry with the same command ID. The previous state is still authoritative. |
| Occurrence and task commit before the alarm handler replies | Wake again, observe the existing occurrence and task, and rearm. |
| Runner disappears before a result | Recover expired fenced attempts. Resume eligible local work from durable checkpoints and enforce the remaining usage budget. |
| Process stops during approval preflight | Classify as failed with delivery marked undispatched when the durable preflight marker is still present. Require a fresh reviewed decision for another attempt. |
| Process stops after the dispatch boundary or at an ambiguous legacy state | Record an uncertain outcome. Reconcile against the destination or its idempotency receipt before unblocking the dependent task. Avoid automatic external replay. |
| Result commits before the caller receives it | Serve the recorded result or stable conflict for the same command ID. Keep the task and approval terminal. |
| Upload succeeds before its manifest is published | Keep the object private and the artifact invisible. Retry publication with the same checksum or reclaim the abandoned object. |

## Keys and authenticated callbacks

Validate Access signature, issuer, audience, and time claims at the public edge.
Strip caller-supplied identity headers before routing. Internal endpoints must use
private bindings plus a verified internal identity and workspace assignment where
requests cross trust boundaries. Treat a Durable Object or runner address supplied by
a request as untrusted. Audit decisions and receipt IDs without storing credentials in
logs. Access context has propagation limits through bindings and asset routing, so
make verification explicit at the boundary that grants access.
[Cloudflare Access on Workers](https://developers.cloudflare.com/workers/configuration/cloudflare-access/)

Start OAuth inside the authenticated workspace, binding the pending challenge to the
owner, workspace, provider, redirect URI, current connection generation, and expiry.
The hosted callback uses HTTPS. Atomically consume the challenge before sending its
PKCE verifier to the provider, then verify the provider identity and apply the result
only to the still-current connection generation. Invalid, expired, and repeated
callbacks fail before provider exchange. Restarting a local runtime discards pending
local challenges and requires starting sign-in again. Hosted restart behavior must
use the durable challenge and its expiry.

Keep wrapping keys recoverable outside workspace backups and retain old key versions
until their data and backups have been rewrapped and verified. A missing key,
unknown key version, or mismatched envelope context blocks decryption and the
affected connector. Protect transfer archives with encryption, separate their access
from the key, and avoid logging either. Reauthorize connectors and browser sessions
whose grants or callback origins cannot move.
[Workers secrets](https://developers.cloudflare.com/workers/configuration/secrets/)

## Migration and rollback from local Docker

1. Run local readiness and verify the [Docker backup and restore drill](DOCKER.md).
   Record the image/build, schema and archive versions, credential key versions,
   workspace inventory, pending and uncertain approvals, schedule due times, and
   checksum manifest. Verify the original key against an isolated restore. Browser
   profiles are excluded and require a new sign-in.
2. Once hosted staging is authorized, translate a verified archive into an isolated
   workspace with external dispatch disabled. Preserve stable IDs, privacy revisions,
   scheduling keys and cursors, approval digests and receipts, and budget records.
   Verify credentials, blob checksums, and inventory before testing with synthetic
   destinations. Keep the local backup and its matching build independently runnable.
3. Freeze the local writer, scheduler, and connector dispatch before the final
   export. Resolve or record in-flight external actions and take a final inventory.
   Activate one hosted writer only after verification and after fencing the source.
   Check the authenticated UI, one scheduled receipt, callback replay rejection, and
   key recovery before enabling real connector dispatch.
4. To roll back, freeze and fence hosted execution, stop new dispatch, and retain
   a verified copy of its final state and receipts. Restore the verified local
   archive into a fresh directory with its matching build and key. Compare all
   post-cutover work against hosted receipts and provider evidence. Restore or
   explicitly disposition newer state, reject stale approvals, and reconcile uncertain
   writes before resuming schedules or external dispatch. Restoring an archive
   cannot undo effects already committed at a provider.

## Verification boundary

The offline suite runs the existing local runtime and HTTP, storage, and backup
entry points with synthetic provider responses. It probes abrupt process loss,
duplicate wakeups, approval replays, key and context mismatches, rejected OAuth
callbacks, and restored receipts. Run it from `backend` with the package available
on the Python path.

```sh
python -m unittest tests.test_adapter_conformance tests.test_nightly_dreams tests.test_workspace_backup -v
```

Later staging must exercise real alarm eviction and exhausted delivery, stale runner
fences, cross-workspace and cross-audience rejection, crash windows across R2 and
SQLite, callback restart and replay under Access, browser viewer authorization, key
rotation and real restores, and single-writer rollback with provider reconciliation.
These require a separately authorized staging workspace and its own test results.
