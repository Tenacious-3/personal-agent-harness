# Current local architecture

The active backend is Python/FastAPI. Agent execution, tools, workflows,
memory, dreams, scheduling and approvals are Python modules; React/Astryx is
the UI. uv installs and launches the packaged Python service. Retired
TypeScript code is archived outside the build in `legacy/typescript`.
Cloudflare integration is deferred; the earlier Worker is not deployed by
the current commands.

The current implementation runs on the user's computer. **There is no VM.**
Cloudflare remains a later deployment adapter, not a dependency of local startup.
All language-model requests use GPT-6 Luna, including memory ranking and summaries.
See [Cloudflare adapter contracts](CLOUDFLARE-ADAPTERS.md) for the hosted
authority, failure semantics, and migration plan.

```mermaid
flowchart TD
  UI["Astryx UI"] --> API["Loopback Python API"]
  API --> DB["SQLite state"]
  DB --> RUN["Agent runner and task queue"]
  RUN --> READ["Read capabilities"]
  RUN --> PROPOSE["Proposed write"]
  PROPOSE --> DB
  API --> APPROVE["Owner approval card"]
  APPROVE --> EXEC["One-claim action executor"]
  EXEC --> DB
```

## Package boundaries

`frontend/` owns its npm manifest, lockfile, dependencies, tests and `dist/` output.
There is no root npm project. UI screens live in `src/features/`, shared controls
in `src/components/`, data hooks in `src/hooks/`, and HTTP transport in
`src/api/client.ts`. The app shell and navigation live in `src/app/`.

The root uv workspace installs the package defined by `backend/pyproject.toml`
from `backend/src/harness/`; `uv.lock` locks Python dependencies. HTTP guards,
routes and the optional static adapter live in `api/`; `application/runtime.py`
coordinates agent work without owning HTTP response construction. `agents/`
separates capability contracts, tool schemas, the SDK runner and workflows.
`persistence/`, `knowledge/`, `scheduling/`, `integrations/`, `workspace/`, `core/`
and `cli/` contain their respective services. All imports use the installed
`harness` package; neither Node nor `PYTHONPATH` is required to run the API.

Vite proxies API/OAuth requests during development. `SERVE_FRONTEND=false` runs
the API alone. The optional static adapter uses a configurable build directory.
Backend secrets are never loaded by Vite. Configuration and data resolve from
the checkout root, independent of the launch directory, or from `HARNESS_ROOT`.

## Ownership

| Concern | Owner |
| --- | --- |
| UI, theme and review forms | `frontend/src/` |
| HTTP limits, static assets, loopback binding and Host checks | `backend/src/harness/api/server.py` |
| Authentication, queue, tool dispatch, resumption and delivery decisions | `backend/src/harness/application/runtime.py` |
| Durable transactions, revisions, action digest and recovery | `backend/src/harness/persistence/store.py` |
| Model/tool feedback loop | `backend/src/harness/agents/runner.py` using OpenAI Agents SDK |
| Dedicated Chromium lifecycle and public-network policy | `backend/src/harness/integrations/browser.py` |
| Google OAuth, verified grants and fixed Google API endpoints | `backend/src/harness/integrations/google.py` |
| Account-bound spreadsheet registrations and bounded Sheets operations | `backend/src/harness/integrations/google_sheets.py` |
| Confined artifacts and optional Docker execution | `backend/src/harness/workspace/files.py` |
| Human-readable memory projections | `backend/src/harness/knowledge/memory.py` |
| Timezone cron and missed-tick coalescing | `backend/src/harness/scheduling/cron.py` |
| Full-history search, people graph and repair records | `backend/src/harness/knowledge/index.py` |
| Per-source freshness and bounded claim support review | `backend/src/harness/knowledge/freshness.py` |
| Additional provider grants and bounded operations | `backend/src/harness/integrations/providers.py` |
| Duplicate/source-observation delivery gate | `backend/src/harness/scheduling/proactivity.py` |

## Data boundaries

`.assistant/assistant.sqlite` owns conversation history, memories, revision
lineage, goals, task state, schedules, approvals, inbox, usage and audit events.
The raw transcript, summary, curated memory and current prompt are distinct.
Saved-memory search supports keywords or bounded GPT-6 Luna ranking. A separate
FTS5 index covers every retained message; semantic history search expands queries
and ranks candidates with Luna. It is not a vector embedding index. Sourced
people/group revisions, relationships, repairs and freshness reports share SQLite.

`.assistant/browser-profile` belongs only to the assistant. It never opens the
user's everyday browser data. Cookies persist; tab identities can change when
headless/manual modes restart the browser. Manual control blocks agent browser
operations. Password input is left to the user in the dedicated window.

`.assistant/credentials` is outside the tool workspace. New Google/provider
tokens use version-2 `dcrypt.TextCrypt` envelopes with JSON payloads, not pickle.
The dcrypt RSA key bundle uses 2048-bit keys and is itself Fernet-encrypted with
the existing credential secret. Both encrypted layers bind the intended store
context; no unencrypted private-key bundle is written to disk. Legacy Google
version-1 and provider AES-GCM envelopes remain readable and migrate only on a
successful save. The older application cannot read version-2 files; a rollback
requires restoring the matching pre-upgrade state backup. Status/model/tool APIs
do not expose token values.
`.assistant/workspace` contains artifacts, reviewed procedures, and managed
memory files. Relative-path checks and symlink checks confine file operations.

## Execution and authorization

Google grants now include a verified account identity, stored granted scopes and
a fresh connection ID. Gmail, Calendar and Sheets action proposals bind that
identity and connection ID; replacing the connection invalidates stale actions.
OAuth/refresh/execution coordination prevents a connection replacement from
silently changing the account used by an approved action. Old vaults lacking
identity require fresh consent for identity-bound features and writes.

Drive access is opt-in spreadsheet metadata discovery, not general file content.
Account-bound Sheets registrations grant either a single bounded range or a
spreadsheet whose individual operations still require bounded ranges. Discovery
handles are short-lived and connection-bound. RAW cell updates use the existing
approval/execution lifecycle. See `GOOGLE-WORKSPACE.md` for scopes and limits.

The model proposes tools and consumes actual results. External writes pass
through immutable approvals with an expiry and SHA-256 digest. An owner decision
permits one atomic execution claim. The runtime records the dispatch attempt
before invoking the destination write. A rejection or interruption while still
in preflight is recorded as not sent and needs a fresh approval if the action
is still required. An interruption or failure after dispatch leaves the outcome
uncertain until checked. Recording a checked outcome never repeats the write.
Old in-flight records without a preflight marker still require review.

Task and schedule state persist separately from SDK inference state. Queue
recovery requeues bounded interrupted runs and holds uncertain writes for review.
Schedule dispatch atomically enqueues its stable occurrence ID and advances the
schedule. Background work continues only while the local server is running.
The scheduler selects queued work oldest-first in keyset-paginated batches,
independently of the bounded recent-task lists used by the UI and history APIs.
Completed history therefore cannot hide older queued tasks.

Subtasks are bounded and read-only; child results are handed back explicitly.
Managed goal-step completion needs a reference to a source or artifact observed
by that task. A human can explicitly update goal state independently.

Token reservations limit admission across runs; final usage is recorded. These
are not exact cost ceilings, and hosted search has additional charges. The
current tool surface is a bounded operation dispatcher; fully lazy SDK schema
loading is not implemented.

## Proactivity and outputs

Explicit reminders can deliver each occurrence. Changes-only research schedules
compare fingerprints, re-read bounded source excerpts and require a per-source
freshness and model-based claim-support review. Unsupported/incomplete reviews
are held with a repair thread. Results and
delivery decisions remain inspectable separately. This checks observations and
freshness; it does not prove every claim. Desktop notifications currently work
only while Inbox is open, not as closed-app push.

Dreams create evidence-backed proposals. Applying reviewed text requires the
captured memory revision. They do not rewrite executable system instructions or
silently authorize new work. Readable memory projections are conveniences; if
refresh fails, stale managed files are blocked while SQLite stays authoritative.

Generated HTML is text/attachment data on the app origin. No host-shell tool is
exposed. Optional script execution requires explicitly enabled Docker and a
preloaded image, with no network and read-only workspace mounts. There is no VM
provisioning or arbitrary persistent Linux process environment.

## Verification boundary

See `VERIFICATION.md` for actual checks. Unit/component tests use model/browser
adapters and mock Google HTTP. Chromium launch, real account consent, full live
model use and Cloudflare deployment are not inferred from passing tests.
