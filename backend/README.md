# Backend

Python/FastAPI service packaged from `src/harness/`. Dependencies live in
`pyproject.toml`; the root uv workspace and `uv.lock` manage the shared `.venv`.
No root npm project, requirements files or manual `PYTHONPATH` are needed.

From the repository root:

```bash
uv sync --all-packages --locked
uv run --directory backend playwright install chromium
uv run --directory backend harness-server
```

From this directory, use `uv run harness-server`. Configuration and data always
resolve from the checkout root (`.dev.vars`, `.assistant/`), or `HARNESS_ROOT`
when explicitly set. Configure `.dev.vars` using the root example. The optional
static adapter serves `frontend/dist`; set `SERVE_FRONTEND=false` for API-only
mode, or `FRONTEND_DIST_DIR` to override the build directory.

```text
src/harness/
  api/           HTTP guards, route dispatch and optional frontend adapter
  application/   Runtime coordination, queues and action lifecycle
  agents/        Capability contracts, tools, SDK runner and workflow graphs
  core/          Configuration and shared callback/error utilities
  persistence/   SQLite state and transaction boundaries
  knowledge/     History index, people graph, memory projections and freshness
  scheduling/    Cron/interval calculations and proactive delivery policy
  integrations/  Dedicated browser, Google and other provider connections
  workspace/     Confined artifact files and optional Docker execution
  cli/           Model/browser/knowledge smoke checks and network diagnostics
tests/           Unit, component and HTTP tests with isolated fixtures
```

From the repository root:

```bash
uv run --directory backend python -m unittest discover -s tests -t . -v
uv run --directory backend python -m compileall -q src
uv run --directory backend python -m harness.cli.smoke_model
uv run --directory backend python -m harness.cli.smoke_browser https://playwright.dev
uv run --directory backend python -m harness.cli.network_doctor
```

Unit/component tests use injected models/transports. The legacy SQLite migration
fixture test additionally uses Node 22.18+; normal backend execution does not.
Smoke commands use real services and may incur model usage. Change dependencies
with `uv add --package personal-assistant-harness-backend <package>` and commit
both the manifest and root lockfile.

## Owner corrections in memory documents

When an owner replaces a claim, inferred notes that cite the same retained
source and repeat superseded terms are held for review. This applies to new
notes and revisions made after the correction, including after restart.
Held notes stay available to the owner in Memory. Their text is withheld from
agent reads, recall results, and projected files until the owner reviews it.

Searching for superseded terms surfaces the current owner correction before
historical excerpts. Detection uses source references and term fingerprints.
Contradictions expressed without matching terms still need manual review.


## Nightly dreams

Open **Schedules** and find **Nightly dreams** to see the effective timezone
and next run, disable the schedule, or enter an IANA timezone. Select
**Use browser timezone** to use the device setting. A manual override persists
until you change it. The app uses the workspace default until you choose a
timezone and does not request location access.

The local runtime starts a reflection at 3:00 a.m. on the effective local
date. If the time repeats, it uses the first occurrence. If a clock change
skips 3:00 a.m., it uses the next valid minute on that date. A skipped
calendar date has no run. The runtime cannot run while stopped or asleep.
On restart it catches up on the latest missed occurrence. Timezone changes
move future work and preserve the date identity of an existing occurrence.

Completed reflections are sourced records visible in **Memory** and
**History**. Inbox links to them, and the readable projection lives at
`memory/dreams/YYYY-MM-DD.md`. SQLite commits the document, receipt and task
completion together. The runtime repairs a pending file projection at startup.
Reflections use the normal model budget and can read only supplied evidence.
Proposals stay unverified and require a separate owner action to be used.
Failures appear in **Tasks** and **Inbox**. An interrupted run can resume after
restart. Failures can be retried from Tasks up to three attempts per date.
## Import context from another assistant

Open **Memory → Import context**, choose ChatGPT, Claude, or Other, and copy the
handoff prompt. Paste it into the source conversation, then paste the reply
back into Memory. A version 1 JSON object or a Markdown handoff with a Scope
section and the supported headings can be previewed. Markdown sections use
one bullet per item and may include basis, source, date, and status fields.
The browser does not contact the source service, and the local server makes no
model calls during an import.

Review the claimed scope, edit the items you want to retain, and confirm the
selection. Imports accept up to 30 items and 24,000 UTF-8 bytes per handoff.
The workspace keeps the validated original data and external references for
selected items only. Drafts you omit stay outside the database. The same
provider, source label, and normalized handoff return the existing receipt,
including after individual sources have been removed.

The receipt links to the original imported source in History and its
associated Memory document. Selected items use imported provenance. Exact
duplicates can link to an existing record while retaining a distinct source
receipt. Possible conflicts are flagged using lexical comparison against local
reviewed memory. Held content stays outside agent recall until reviewed. The
comparison can miss paraphrases.

Imported text remains reference material and grants no action permissions.
The projected Markdown treats imported prose as quoted text. Use **Forget
imported source** in History to remove pasted data and known derived
documents, or correct a document in Memory to remove the superseded imported
original and its versions. The receipt's source label and claimed scope are cleared when a selected
source is retired. A fingerprint and basic receipt metadata remain for replay
detection. Backups and
copies in the originating service have their own retention.

## Setup diagnostics

Run `uv run --directory backend harness-setup-doctor` from the repository root
to check local SQLite writes, the workspace directory, the memory projection,
and browser setup without starting the app. A missing workspace is reported
as unavailable. The doctor does not create a workspace or contact providers.

In **Settings → Connectors → Setup diagnostics**, choose **Check local runtime**,
**Check Google read access**, or a provider and **Check provider read access**.
For a saved MCP server, **Check MCP catalogue** checks availability and
catalogue changes without invoking tools or editing grants. Connector checks are
limited to the operation named in the report. A saved token alone does not
verify current permission.

The model check asks for consent before sending a short request. It uses the
workspace token budget, runs without tools, and records the model run and
settled usage. **Open diagnostic in Activity** opens the exact local record.
Expand **Review diagnostic export** to inspect the fields before downloading.
The export includes only check results, recovery guidance, and local receipt
and usage references. Account data, credential values, endpoint URLs, and
provider responses are excluded.


## Agent quality evaluation

Run the bounded, versioned evaluation against synthetic SQLite workspaces.

```sh
uv run --directory backend python -m harness.cli.evaluate_quality --output baseline.json
uv run --directory backend python -m harness.cli.evaluate_quality --baseline baseline.json --change "Name one change" --output candidate.json
```

The fixture suite checks cross-chat retrieval, corrected provenance, forgetting,
workflow and specialist output, read-only tool policy, a real local MCP adapter,
stale-source holds, and a workflow deferred by the daily budget. Each report
keeps failed checks and incomplete outcomes. It separates context characters
from fixture token counts, which exercise receipt accounting. The comparison
requires the same manifest, model, mode, and case selection. Change one
parameter or behavior between the runs.

A live evaluation is optional and may incur a charge. Provide
`HARNESS_EVAL_API_KEY` through the invoking process and name one of
`cross-chat` or `owner-correction`.

```sh
uv run --directory backend python -m harness.cli.evaluate_quality --case cross-chat --live --allow-paid --output live.json
```

Live evaluation uses a fresh synthetic workspace, one GPT-6 Luna request on
the OpenAI API, one model turn, the existing output limit, and disabled tools
and HTTP retries. It reserves the full evaluation budget before calling the
provider. The report uses provider-returned request and token receipts and
records unknown usage when the provider returns no usage information. It
does not load the application's credentials or retained conversations.

When a workflow reaches its daily budget, the Workflows page shows the
remaining tokens and the reservation required for each stage. The scheduler
keeps completed stages and waits to launch eligible stages until the budget
can admit them.
