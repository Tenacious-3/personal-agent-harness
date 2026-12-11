# Verification ledger

## Current verification index

- **Local release baseline** — main at `1969ce8` includes the audit fixes,
  nightly dreams, reviewed context import, the setup doctor and the offline
  quality evaluator. Both Validate jobs passed Python, frontend, Chromium and
  Docker gates for [PR #45](https://github.com/Tenacious-3/personal-agent-harness/pull/45).
  [Validate run](https://github.com/Tenacious-3/personal-agent-harness/actions/runs/48805807468)
- **Durable work and review** — retained approvals and cancellation, resumable
  chat and document drafts, verified backup and rollback, and task retry
  eligibility and routing to the exact blocking approval.
  [#35 approvals and code convention](https://github.com/Tenacious-3/personal-agent-harness/pull/35),
  [#36 chat and drafts](https://github.com/Tenacious-3/personal-agent-harness/pull/36),
  [#37 workspace backup](https://github.com/Tenacious-3/personal-agent-harness/pull/37),
  [#38 retained tasks](https://github.com/Tenacious-3/personal-agent-harness/pull/38)
- **Local context and delivery** — owner corrections persist, retained records
  link to their source, and connector receipts preserve the preflight and
  dispatch boundary. Nightly dreams and reviewed context import run locally,
  alongside incremental memory projection.
  [#34 projection](https://github.com/Tenacious-3/personal-agent-harness/pull/34),
  [#39 owner corrections](https://github.com/Tenacious-3/personal-agent-harness/pull/39),
  [#40 retained record links](https://github.com/Tenacious-3/personal-agent-harness/pull/40),
  [#41 connector retries](https://github.com/Tenacious-3/personal-agent-harness/pull/41),
  [#42 nightly dreams](https://github.com/Tenacious-3/personal-agent-harness/pull/42),
  [#43 context import](https://github.com/Tenacious-3/personal-agent-harness/pull/43)
- **Setup and reproducibility** — the setup doctor reports readiness with
  credentials redacted. The local Docker test exercised UI sign-in, control of
  the dedicated Chromium profile, and persistence across container recreation
  with synthetic credentials. Two runs of the seven offline quality cases
  produced identical fixture results and zero regressions.
  [#33 Docker sign-in](https://github.com/Tenacious-3/personal-agent-harness/pull/33),
  [#44 setup doctor](https://github.com/Tenacious-3/personal-agent-harness/pull/44),
  [#45 quality evaluator](https://github.com/Tenacious-3/personal-agent-harness/pull/45)
- **Hosted design gate** — the adapter conformance tests use local storage,
  HTTP, scheduling and backup entry points with synthetic responses. The design
  records the staging checks needed before Cloudflare deployment.
  [Cloudflare adapter contracts](CLOUDFLARE-ADAPTERS.md)
- **Live verification** — the historical sections record earlier GPT-6 Luna
  and browser runs at their tested revisions. Current release evidence uses
  offline fixtures and synthetic accounts. Live Google and MCP consent and
  destination access, paid model evaluation, and hosted deployment retain
  their own acceptance gates.

Run `python3 scripts/container-smoke.py --build --bind-database` on Linux/WSL
to repeat the local Docker gate. From a clean checkout, run
`python scripts/build-project-guide.py --check` to verify the offline guide.

The remaining sections are historical. Their results and outstanding checks
refer to the versions tested at the time.

## Google Workspace expansion — November 13, 2026

Adapted the reference `jarvis-parallax` account-bound Google structure to this
Python harness: verified OIDC identity and grant binding for Gmail/Calendar/Sheets
writes; opt-in Drive spreadsheet metadata search; account-bound registrations;
bounded tabs/ranges and reviewed RAW cell updates. See `GOOGLE-WORKSPACE.md`.

The local Windows Python 3.12 suite ran 118 tests: 117 passed and one Windows
symlink test was skipped. TypeScript checks, production frontend build, Python
compilation, locked install, source/wheel package build and tracked-private-file
guard passed. The existing fifteen-screen Chromium/HTTP/SQLite/restart flow
passed. A new real Chromium-to-local-API test passed registration, bounded read,
pending approval, exactly one simulated RAW update, opt-in Drive discovery, tab
selection, discovery disable and restart persistence. Both browser scenarios are
included in the same existing frontend PR check.

New tests cover old grant reconnection, scopes actually granted, failed identity
verification, same-account-only refresh reuse, range and cell bounds, account
isolation, registration limits, discovery expiry/revocation, pending-write
invalidation after reconnect or unregister, RAW content/replay, refresh scope
revocation, reconnect/write serialization, fixed endpoints, response caps,
redirect rejection and read-only agent boundaries. A proposal route cannot
override its path's registered spreadsheet handle.

All Google responses and credentials were synthetic. No live account consent,
Drive listing, spreadsheet read/write, email or calendar mutation was performed.
The new connector scopes require local client setup and fresh consent before
live acceptance can establish real account behavior.

## Repository restructuring — November 11, 2026

The active frontend is now a standalone `frontend/` npm project with feature
screens, shared components/hooks, an API client and HTTP acceptance clients.
The Python service is installed from `backend/src/harness/` using the uv
workspace and committed lockfile. Root npm manifests, root node_modules,
requirements files and the Node-to-Python launcher were removed.

TypeScript checks (including acceptance clients), frontend build and the 88
existing backend tests passed after source moves and HTTP dispatch extraction.
The final full suite passed all 91 tests, including three new configuration
tests for cwd-independent state paths,
explicit roots, API-only mode settings and the default frontend directory.
The backend source distribution and wheel also built successfully.
A Chromium check rendered all 16 screens without JavaScript errors and sent a
synthetic chat through the Vite proxy to the refactored API. The API also served
the built UI directly. These checks used temporary SQLite data and an injected
model runner, not live provider writes or model calls. Existing local state and
credentials were not used by the preview.

Historical commands below refer to older layouts. Use the root and package
READMEs for current uv/npm setup and verification commands.

## Knowledge and provider expansion — November 10, 2026

The user passed `npm run test:knowledge` against the running Python service in
their normal PowerShell terminal. Verified: people/group relationships, source
provenance, graph revisions, full-history indexing, live GPT-6 Luna query
expansion/ranking, repair review with evidence, an unsourced-update hold, and
the credential-free provider catalogue. Temporary graph/memory fixtures were
removed; synthetic chat and source-review audit records may remain. This does
not verify a real provider grant/read/write, supported-source claim review, or
visual UI behavior.

The suite now contains 86 tests. The earlier 85-test run passed 84 with one
Windows symlink skip. After adding source-correction invalidation, full-suite
reruns encountered intermittent restricted-host SQLite read-only and Windows
sharing-lock failures in existing persistence/file fixtures; the failing cases
passed when rerun in isolation. Do not treat this as a clean full 86-test run.
All 25 new feature checks passed when run separately. They cover indexing beyond
the recent-history window, transactional edit/delete
synchronization, legacy backfill, semantic expansion/ranking and usage, sourced
graph revisions/relationships, forgetting derived graph copies, repair transition
and evidence rules, per-source freshness, held updates, invalid claim reviews,
OAuth PKCE/refresh, encrypted provider grants, bounded reads, account binding,
and exactly one approved send using a mocked transport. Source corrections
invalidate old summaries and suppress sourced graph context until owner review. No provider account
write was made. Windows fixture cleanup retries transient sharing locks only.

TypeScript/Python checks and the frontend build passed. The existing dist
folder could not be emptied in this restricted session; building with
`npm run build -- --emptyOutDir false` succeeded and updated the served assets. New History, People, Repairs, Evidence and provider Connections UI
are implemented; visual and live acceptance for these screens remains pending.
The synthetic `npm run test:knowledge` live gate passed as recorded above.
It used three short model calls and no provider writes.

Live source-page support review and each real provider authorization/read remain
unverified. Slack/Mastodon writes additionally require exact owner approval;
Shopify is product-read only and Home Assistant exposes exact entity-state reads
only. Existing baseline live results below do not establish these new features.

History meaning search uses FTS5 across retained messages with GPT-6 Luna query
expansion/ranking; it does not use vector embeddings or promise exhaustive
semantic recall. Source review is model support assessment over bounded excerpts,
not independent fact verification. See KNOWLEDGE-AND-PROVIDERS.md.

## Python migration — current runtime

The user also passed `test:local -- --verify-restart` against the restarted
Python server: memory, chat, the completed scheduled task and its inbox result
survived. Temporary memory and schedule fixtures were removed; synthetic
chat/task audit records were retained. An initial attempt could not reach the
local API; the subsequent successful retry establishes the restart gate.

The user passed the Python HTTP acceptance checks from their normal terminal:
`test:local` verified authentication, rejected unauthenticated access, saved
memory/source lineage, actual memory-search tool use in chat, one-shot scheduled
execution, duplicate suppression and inbox receipt. `test:approvals` verified
pending/rejected browser actions remain blocked, digest mismatch rejection,
one approved public-page click and replay blocking. `test:workflows` verified
specialists, verifier and synthesizer consume dependency results, persisted
checkpoints, one attempt per agent and one final inbox result. Synthetic audit
records remain. The subsequent restart verification recorded above passed and
removed the temporary local memory/schedule fixtures.

The user subsequently passed both live Python smoke gates in a normal
PowerShell terminal: GPT-6 Luna via the Python Agents SDK returned the expected
marker (226 input tokens, 8 output tokens), and Python Playwright launched the
dedicated Chromium profile, navigated to `https://playwright.dev`, read a page
snapshot and captured a screenshot. FastAPI/Uvicorn then reported successful
startup on `http://127.0.0.1:8787`. Python local/restart, approval and workflow
HTTP acceptance checks were subsequently passed as recorded above.

Retry validation on November 10, 2026 (UTC): 61 Python tests ran, with 60
passing and one Windows symlink test skipped. TypeScript and Python compilation
passed. Artifact writes now retry brief Windows sharing violations, with a
regression test. The React build passed into
`.assistant/python-build-validation`; replacing the existing `dist/index.html`
was denied by the restricted host. Python Playwright installation remains
blocked in this terminal (pip returned no matching distribution), so repeat
live Python acceptance from a normal terminal after installing requirements.

The active service is now Python/FastAPI and OpenAI Agents SDK for Python.
`npm run dev`, `npm test`, `test:model`, `test:browser` and network diagnostics
launch Python. React/Astryx and the HTTP acceptance clients remain frontend/test
code. The retired backend and its tests are isolated in `legacy/typescript`.
Cloudflare deployment commands are disabled until hosted Python integration is
implemented.

Python checks cover actual SDK tool schemas, workflow validation, Toronto DST,
real SQLite, memory provenance/forgetting, approval claims and replay, encrypted
Google vault compatibility with mock HTTP, confined files, browser policies,
parallel dependency joins, retries, cancellation and scheduled execution. Runtime
tests use injected models/browsers and an offline event loop that prohibits
network I/O; it is never used by the application server or live smoke commands.

A closed synthetic database created by the Node implementation was copied into
a Python-created file and resumed. Memory/chat survived and a completed stage
was reused. The restricted test host denied writes when reopening the original
Node-created file directly; that direct in-place handover remains a normal-user
terminal acceptance check. No live assistant database or credentials were
modified by these tests.

Python dependency installation was blocked in the restricted terminal. The user
subsequently ran the Python model, browser, local/restart, approval and workflow
acceptance checks successfully in their normal terminal, as recorded above.
Historical results below describe the retired TypeScript runtime separately.

## TypeScript baseline — historical results

- TypeScript validation has passed after local server/UI integration.
- The component suite has 62 tests: 61 passed, 1 skipped in the last full run.
  The skipped symlink test is blocked by Windows test-symlink permissions.
- Tests exercise real SQLite, memory lineage and forgetting, queued schedules,
  approvals/rejection/replay, stale browser URL checks, uncertain outcomes,
  restart recovery, Google token encryption/refresh (mock HTTP), workspace
  confinement and delivery-selection rules.
- The expanded Astryx frontend compiled in an isolated output directory:
  `npm run build -- --outDir ../.assistant/build-validation`.
  The normal output directory was locked by a running process, so that build
  did not replace the UI served by the existing dev server.
- The new Node server reached its ready log on port 8788. Port 8787 was occupied
  by a previous server. Browser access to the restricted-session listener timed
  out; a terminal localhost request also failed. This is not a completed live UI test.
- GPT-6 Luna connection and response passed in the user's normal terminal
  (222 input tokens, 8 output tokens). The earlier restricted-session attempt
  failed with a connection error.
- `playwright-core` and `cron-parser` were subsequently installed from the user's
  terminal. The real cron parser passed timezone/DST tests for Toronto. The browser
  smoke test passed in the user's normal terminal against `https://playwright.dev`:
  launch, navigation, readable snapshot and screenshot. The default `example.com`
  target fails local OS DNS lookup; the DNS guard remains enabled.
- Google OAuth has not been completed. Client configuration and real account
  consent are required. Mock connector tests are not evidence of an active account.
- No VM was created, no Cloudflare deployment was performed, and no real email,
  calendar write, purchase or script execution was performed during verification.

## Live acceptance sequence

1. Stop the older dev server. Run `npm install`, `npm run check`, `npm test`,
   `npm run build`, then `npm run dev` in a normal local terminal.
2. Connect with the existing local access token. Send a short chat and confirm
   the actual model response, usage ledger and persisted history after restart.
3. Save/correct a memory, inspect Lineage, refresh readable memory exports, and
   verify a dream cannot apply against a newer revision.
4. Start the dedicated browser, navigate to a public test page, inspect text and
   screenshot, then test visible/manual takeover and retained login separately.
5. Propose a harmless browser click. Verify it does not run before approval,
   runs once after approval, rejects a changed page, and records its outcome.
6. Schedule a one-shot task, close the UI, leave the server running, reopen and
   confirm task execution and inbox receipt independently. Repeat across restart.
7. Complete Google consent, verify a bounded read, then create a draft action
   proposal. Send/create only after reviewing the exact destination and payload.

## Limits still under review

- The configured token reservation is admission control, not an exact dollar cap
  or a proof of worst-case model cost. Hosted tool fees are additional.
- Browser request interception is not an operating-system network boundary;
  GET side effects and DNS races remain limitations. Some sites need manual use.
- Readable memory projections can fail to overwrite files under the restricted
  filesystem. SQLite remains authoritative; stale managed files are blocked and
  forgetting reports incomplete projection refresh rather than hiding it.
- Forgetting covers recorded claims, exact known copies and optional known
  source messages. It cannot guarantee removal of paraphrases or backups.
- Source-observation gates do not prove every factual statement true.
- Inbox/desktop notices while open are not push delivery when the app is closed.
- The expanded local implementation has not yet been ported to the Cloudflare
  adapter, and is not presented as Muse parity or production-ready.

## User-terminal browser result

The user ran `npm run test:browser` in their normal PowerShell terminal:
Chromium launched successfully, then the OS-level public-address lookup for
`example.com` returned `ENOTFOUND` before page navigation. Thus launch is now
verified outside the agent sandbox; navigation/snapshot/screenshot remain open.
The `doctor:network` command compares OS lookup and configured-resolver DNS
queries for the browser, OpenAI and npm targets, with no networking changes.
The DNS guard now reports a useful error and its failure/private-answer behavior
is covered by six browser-policy tests. TypeScript validation passes.

The user's network doctor showed `example.com` failing OS lookup while direct
configured-resolver A/AAAA queries succeeded. OpenAI and npm resolved through
all tested methods. This establishes a target/resolver-path difference, not its
cause. The smoke test now accepts a public target without changing the policy;
The user subsequently ran `npm run test:browser -- https://playwright.dev` and
reported success for launch, public navigation, readable snapshot and screenshot.
That browser smoke gate is now verified from their normal terminal. It does not
prove persistent login, arbitrary sites, manual takeover or consequential actions.

The next isolated live gate is `npm run test:model`: one short GPT-6 Luna call
with tools disabled and no personal context. The user ran it successfully:
222 input tokens and 8 output tokens were reported. Model connection/response
is now verified from their normal terminal.

Next is `npm run test:local` against the running Node API. It requires an idle
queue, creates synthetic memory/schedule fixtures, checks a real memory-search
tool call in chat, waits for scheduled execution, and verifies inbox receipt.
Its second phase (`--verify-restart`) requires a new runtime instance and checks
on-disk persistence before cleaning up only its known temporary memory/schedule.
It intentionally retains synthetic chat/task audit records. The user completed
both phases successfully, including restart persistence for memory, chat,
completed scheduled task and inbox result. Temporary memory and schedule were
removed; synthetic chat/task audit records remain.

The user passed `npm run test:approvals` against the running local server.
It selects an observed public Playwright documentation link, verifies pending and
rejected proposals do not navigate, rejects a wrong digest, approves one click,
and checks replay rejection plus a single execution receipt. No model calls or
account writes are made. The public tab and synthetic approval/audit records
remain for inspection. The user reported that pending/rejected proposals left
the page unchanged, a wrong digest was rejected, the approved click completed
once, and replay was blocked. This verifies that public-navigation flow; it
does not verify account writes, browser login persistence or manual takeover.

Next local acceptance checks are visible/manual browser control and dedicated
login persistence across browser relaunch. Use the Browser UI to open the
dedicated window, sign in manually to a chosen account, return control to the
assistant, then close/reopen the dedicated browser and check the session.
Credentials must stay in that browser; do not paste them into chat or files.
Google connector acceptance separately requires OAuth client configuration and
consent. Cloudflare deployment remains deferred.

Local startup now claims SQLite process ownership before recovery. A second
updated server cannot take a live state directory, even if given a different
port. A new component test verifies exclusion and release after a clean shutdown.
Google disconnect also retries transient Windows credential-file locks briefly;
if deletion still fails it reports failure instead of claiming disconnection.

## Workflow agents

Workflow DAG validation, parallel specialist execution, dependency joins,
verification/synthesis ordering, chat creation, read-only enforcement, retry
reuse/limits, cancellation, restart checkpoint recovery, receipt repair and
exact-copy memory forgetting passed with real SQLite and an injected model
runner. The Workflows Astryx UI compiled into
`.assistant/workflow-build-validation`. A subsequent normal `npm run build`
also passed and updated the UI served from `dist`.

`npm run test:workflows` is ready for the running updated local server. It uses
four short real GPT-6 Luna calls with synthetic data, checks each dependency
result, one attempt per stage and one final inbox receipt. The user ran this
gate successfully: specialists completed, verifier and synthesizer consumed
their dependency results, each agent ran once, and one final inbox result was
recorded. This validates the synthetic four-agent live flow; failure/restart
cases remain covered by component tests with an injected runner.
Cloudflare's original workflow adapter has
not been expanded to support these local agent graphs.


## Recall and usability release - November 13, 2026

Unified local recall searches retained messages, memories, tasks (including
specialist results), workflow definitions and completed action receipts. New
regressions cover records beyond the newest 500, legacy backfill, source edits,
deletes, existing forget semantics, transaction rollback, cross-table row IDs,
query operators as data, output bounds and read-only specialist access.

Context assembly uses no model calls, caps reference context at 12,000
characters, and retrieves relevant retained excerpts even when recent messages
are large. Long valid chat requests remain accepted. Character counts are not
token estimates. The SDK adapter records provider-reported input/output/cache
usage and request counts; budget accounting continues to include cached input.
No paid live-model call or measured cost reduction is claimed for this release.
Moving the changing timestamp after reference context preserves more shared
prompt prefix, following OpenAI prompt caching guidance:
https://developers.openai.com/api/docs/guides/prompt-caching

Backend regression: 131 tests run, 130 passed, one Windows symlink skip.
TypeScript and production build pass. Chromium acceptance passes for both local
workspace/restart and synthetic Google Workspace flows. The local scenario also
finds a completed specialist result, opens its original source and checks no
horizontal overflow at 390px. Frontend retains the existing large-chunk warning.
Backend packaging, compilation and tracked-private-file checks pass. The Google
fixture replaces synthetic vaults atomically and retries transient Windows file
locks; it never accesses a real account.

MCP connections, importing external chat histories, full session management,
containerized app acceptance and Cloudflare hosting remain future gates in
PLAN.md. This release searches only the harness's own retained records.


## MCP and container development - November 13, 2026

Backend regression: 153 tests run, 152 passed, one Windows symlink skip. Thirteen
MCP service/protocol tests cover explicit grants, actual SDK/FastMCP Streamable
HTTP, changed schemas, grant revocation/reconnect, write/removal serialization,
public-address pinning and TLS host preservation, redirects, oversized/stalled
SSE, compressed responses, credential-safe logs/results, structured results,
local schema validation and unsupported regex/external references.

Runtime regressions exercise the MCP catalog without endpoint/credential leaks,
one-definition inspection, read-only specialist access, retained/forgettable
result receipts and exact approval execution/replay protection. Failed SQLite
initialization now closes its handle, with a separate regression; the historical
Node migration fixture uses bounded retries for transient Windows file access.

Frontend TypeScript/build and all three Chromium acceptance modules pass on the
Windows host. MCP UI acceptance covers add/discover/no implicit access, explicit
permissions, encrypted restart persistence, revoke/remove and mobile layout.
Compilation, backend package build and tracked-private-file guard pass.

The Docker runtime/acceptance images and CI smoke runner are implemented.
Container build/run results must be checked separately; host Python/Chromium
results are not proof of a container pass. No live MCP/Google account calls or
paid model calls were made. Actual Cloudflare setup was deferred by the owner.
