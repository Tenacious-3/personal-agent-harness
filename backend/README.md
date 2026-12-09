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
