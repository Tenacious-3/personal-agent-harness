# Personal assistant: ordered implementation plan

Build a local-first assistant with GPT-6 Luna only, Astryx UI, persistent state,
its own Chromium browser, controlled actions and background work. All active
agent behavior runs in Python and the UI uses React/Astryx. Local Docker is the
supported container baseline. Hosted Python and Cloudflare deployment remain
deferred.

The dedicated Linux VM is explicitly out of scope at the user's request. Do
not provision one or make it a prerequisite for local operation.

| Order | Deliverable | Acceptance gate |
| --- | --- | --- |
| 1 | Local Python/FastAPI server, disk SQLite, authenticated API, durable task queue and recovery | Start without Cloudflare; history survives restart; interrupted writes are not blindly repeated |
| 2 | Dedicated persistent Chromium profile, tabs, navigation, page snapshots, screenshots, manual login | Open a public page, inspect it in UI, retain dedicated logins across relaunch; never use everyday profile |
| 3 | Immutable action payloads, exact approval cards, expiry, atomic execution claims, audit, usage limits | Unapproved/rejected/expired actions never execute; duplicate approval cannot repeat writes; interrupted actions become uncertain |
| 4 | Typed searchable memory, corrections, version checks, goals/steps, summaries, dream proposals | Corrections win over inference; stale dreams conflict; goal progress and evidence remain inspectable |
| 5 | One-shot, interval and timezone cron; events; bounded subtasks; notifications and resumption | UI can close while server stays running; stable occurrence IDs suppress duplicates; unread results remain in inbox |
| 6 | Google OAuth PKCE, encrypted vault, Gmail search/read/send, Calendar list/create | User authorizes real scopes; reads work; sends/event writes require exact approval; disconnect removes credentials |
| 7 | Confined files/artifacts, reviewed reusable procedures, Docker-only code execution | Reject traversal/symlinks; download real outputs; never execute scripts on host; bound resources/time |
| 8 | Cloudflare browser/executor adapters, hosted deployment, real multiuser auth, push delivery | Repeat local acceptance checks on hosted bindings; isolate tenants and test retention/export |

Workflow orchestration is implemented locally: validated DAGs, parallel
specialists, dependency joins, verifier and synthesis agents, persisted stage
results, bounded retries reusing successful stages, cancellation, and a single
final inbox answer. Chat can create teams; the Workflows UI exposes progress,
results and controls. All stages are read-only GPT-6 Luna runs. In the historical
live workflow check, the specialists, verifier and synthesizer ran once each,
consumed dependency results where applicable and
recorded one final inbox receipt. See the [verification ledger](VERIFICATION.md)
for current gates and dated results.

## Local product work

Local keyword search covers retained chat, memory, task and specialist results,
workflow definitions and recorded action outcomes. The agent uses bounded
excerpts and can inspect a specific source. Search requires no model calls.
Navigation groups daily work, knowledge, automation and settings. Settings
shows provider-reported cache usage alongside total usage.

The local application includes owner-managed MCP connections, explicit per-tool
grants, encrypted credentials, bounded results and searchable receipts. Docker
Compose supports persistent state with an optional separate native database bind.
Conversations are resumable, and owners can inspect context sources and reuse
saved workflow teams. Docker supports authenticated dedicated-browser sign-in,
and the workspace projects sourced memory documents incrementally. The
[current verification index](VERIFICATION.md) records the release baseline
and the scope of each check.

The [local-first audit](https://github.com/Tenacious-3/personal-agent-harness/issues/30)
tracks the delivered reliability and product changes. The verification ledger
links the merged PRs and records the current release gates. The
[Cloudflare adapter contracts](CLOUDFLARE-ADAPTERS.md) define the hosted
boundaries and the staging acceptance criteria. Account setup, DNS and
deployment remain deferred.

The local release gate requires passing backend, frontend, Chromium and Docker
checks. Live Google and MCP authorization, paid model evaluation and hosted
deployment each have separate verification boundaries.

## Runtime design

```mermaid
flowchart TD
  UI["Astryx UI"] --> API["Authenticated local API"]
  API --> DB["SQLite state and queue"]
  DB --> RUN["Bounded GPT-6 Luna runner"]
  RUN --> READ["Browser and connector reads"]
  RUN --> PROPOSE["Action proposals"]
  PROPOSE --> DB
  API --> APPROVE["Exact approval"]
  APPROVE --> EXEC["Controlled executor"]
  EXEC --> DB
```

State, cookies, encrypted OAuth credentials and workspace data live under
`.assistant/` and never enter Git. A local process must remain running for
background work. A sleeping/offline laptop is not an always-on cloud service.

## Rules that must be enforced in code

- Distinguish model proposals, authorization, execution and user receipt.
- Tasks persist queued/running/waiting_approval/completed/failed/cancelled state.
- Bind an approval to immutable arguments, digest and expiry. Claim execution
  once; a crash during an external write becomes uncertain, not an automatic retry.
- Stable schedule occurrence IDs; coalesce missed interval ticks after downtime.
- Separate history, summary, memories and current context. Preserve provenance,
  user corrections and optimistic memory revisions.
- Dreams publish evidence-backed proposals first. Approval applies against the
  input revision; inferred preferences never become authorization.
- Public browsing is available; browser click/fill actions require review.
  No arbitrary JavaScript execution tool. Manual login happens in the separate
  browser. Cookies and credentials are never exposed through API/model context.
- Scripts run only in explicitly enabled Docker containers, with no network,
  confined mounts, resource/time bounds and explicit approval. No host shell tool.
- Reserve and record tokens; limit turns, concurrent runs and child tasks.
  Do not advertise a dollar cap without verified model prices.
- Artifact HTML downloads as attachments, not executable pages on the app origin.

## External prerequisites and deferred capability

Gmail/Calendar need the user's own Google OAuth client and consent.
Threads, Instagram, health and device integrations each need supported APIs,
eligible accounts and separate authorization. Interface code does not mean an
account is connected. Image/video/audio generation needs provider-specific
models; using GPT-6 Luna for language does not provide those modalities.

## Research sources

- [Official Muse design](https://muse.ai/blog/how-we-designed-muse): agent
  computer/browser, background goals, editable memory, structured permissions,
  artifacts; product behavior rather than a full backend contract.
- [CodePick guide](https://codepick.dev/en/guides/muse-architecture/): independent
  analysis that explicitly distinguishes observations from unknown internals.
- [Playwright persistent context](https://playwright.dev/docs/api/class-browsertype#browser-type-launch-persistent-context): dedicated user-data directory and lifecycle.
- [OpenAI SDK approvals](https://openai.github.io/openai-agents-js/guides/human-in-the-loop/): interruption/resumption primitives.
- [Google Gmail quickstart](https://developers.google.com/workspace/gmail/api/quickstart/nodejs): API project, scopes and user consent.
- [Cloudflare browser sessions](https://developers.cloudflare.com/browser-run/features/reuse-sessions/): later hosted session management; reuse is not a permanent VM guarantee.

## Verification

The [verification ledger](VERIFICATION.md) indexes the release and records
historical live checks at their tested revisions. Use the local gates for
fixture-backed checks and record any live-account or hosted checks at the
revision that actually ran them.

## Additional target capabilities from Muse's self-description

Treat these as product requirements to evaluate, not independently verified
facts about Muse's internal implementation.

| Requirement | Current implementation or next work |
| --- | --- |
| Claim lineage | Implemented version chain, source IDs, provenance and confidence; source claims still need human/provider verification |
| Human-readable layers | Managed readable files plus reviewed people/group nodes, directed sourced relationships and revision history |
| Semantic retrieval | Saved-memory ranking plus all retained-message FTS5 with Luna query expansion/ranking; vector embeddings remain open |
| Alignment dreams | Read-only synthesis proposals and reviewed revision-safe application; no automatic rewritten system prompt |
| Proactive delivery | Explicit reminders vs changes-only delivery with per-source re-reading, bounded claim-support review and repair records; full factual guarantees and closed-app push remain open |
| Deferred namespaces | A bounded operation dispatcher exists; true on-demand SDK schema loading remains open |
| Side chats and messaging | Local side conversations support rename, archive, restore and retained history. Provider messaging has separate account authorization and action review. |
| Rich documents/media | Text/web artifacts exist; PDF/Office generators and media providers remain open |
| Commerce and phones | Not implemented; provider/payment/device setup and stronger per-action review would be required |

The historical live checks covered public browser navigation, GPT-6 Luna,
memory-search chat, scheduled inbox delivery, restart persistence and the
browser approval flow. The current local gate exercises dedicated sign-in
and restart with synthetic accounts. Real account consent and destination
writes need separate verification. See [the verification index](VERIFICATION.md).

## Knowledge and provider expansion

Implemented locally: full retained-history retrieval, sourced people/group graph,
per-source freshness and bounded claim support review, durable repair threads,
and Slack/Mastodon/Shopify/Home Assistant adapters. See
`KNOWLEDGE-AND-PROVIDERS.md` for limits, setup and APIs. New live acceptance and
provider consent remain pending; baseline live checks do not establish them.


## Cloudflare setup deferred by owner

The owner deferred Cloudflare account and domain setup on November 13, 2026.
The [adapter contracts](CLOUDFLARE-ADAPTERS.md) cover authoritative durable
storage, artifacts, browser and runner recovery, owner authentication,
credentials, scheduled wakeups, migration and rollback. Local conformance
tests check those boundaries through existing application entry points.
Cloudflare staging, account authorization and deployment remain deferred.
The dedicated Linux VM remains out of scope.


## Delivered owner-requested memory work

- The agent maintains sourced memory documents from conversations and events.
  [#8 agent-managed memory documents](https://github.com/Tenacious-3/personal-agent-harness/pull/13)
- In **Schedules**, enable **Nightly dreams** to produce one sourced reflection
  per local date at 3 a.m. in the selected IANA timezone. Review the result in
  Memory or History. The schedule handles DST, restart and catch-up.
  [#9 nightly dreams](https://github.com/Tenacious-3/personal-agent-harness/pull/42)
- In **Memory**, open **Import context** to copy a handoff prompt into
  ChatGPT, Claude or another assistant. Paste the response back into the local
  harness, preview it and select which sourced context to import.
  [#10 external assistant context import](https://github.com/Tenacious-3/personal-agent-harness/pull/43)


## Chat workspace iteration

The owner prioritized the dark conversation workspace and settings dialog from
provided visual references before backlog issues #8–#10. The shipped workspace adds
an icon rail, searchable conversation sidebar, separate chat/activity panes and
real settings for usage, appearance, connectors, approvals and data navigation.
It also completes resumable conversations, bounded source/context details,
reusable owner-saved research teams and a synthetic recall evaluation.

Original historical message rows and their five-column schema remain unchanged;
new conversations use a separate mapping. Archives are reversible and older
messages use keyset pagination. Recent turns/summaries follow the selected chat;
shared memory and explicit all-history recall remain available to the owner.
Saved templates never run on save and cannot grant tool permissions. Token
validation precedes connected views; current-session 401 responses return to a
clear reconnect flow while late old responses cannot sign out a new session.

Daily usage in Settings totals all durable usage rows for the UTC day, including
active reservations and conservative failed-run charges. It does not invent a
subscription plan, monetary price, wallet, voice-call connection or invite flow.
The user-requested original local token must be preserved on Docker updates.
