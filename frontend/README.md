# Frontend

Standalone React/Astryx app. Run npm commands inside this directory, or use
`npm --prefix frontend ...` from the repository root. Dependencies and build
output belong here; there is no root npm project.

```bash
npm ci
npm run dev
npm run check
npm run build
```

The backend starts separately with `uv run --directory backend harness-server`
from the repository root. Vite proxies `/api`, `/oauth` and `/health` to
`http://127.0.0.1:8787`. Set `HARNESS_API_ORIGIN` in the Vite process to override
that address. The static build uses same-origin API requests and is served by
the backend's optional static adapter. Enter the access token in the UI.

Chat, file, memory document, and goal drafts stay in the connected browser tab.
They survive navigation and reload when session storage is available. Logging
out or rejection of the workspace token clears the draft store. If storage
fills up or is blocked, the app keeps drafts in memory and warns that a reload
can lose them.

Chat checks the original request ID after an ambiguous send. If the server
already accepted it, the conversation resumes tracking its reply. If delivery
cannot be confirmed, sending the unchanged draft again reuses that request ID.
A cancelled or interrupted turn does not restart automatically.

```text
src/
  app/          App shell, navigation and session wiring
  api/          HTTP client and shared API types
  components/   Shared presentation components
  features/     Chat, memory, workflows, browser, approvals and other screens
  hooks/        Resource loading and action state
  lib/          Formatting and session utilities
  styles/       Global styles
  main.tsx      React entry point
tests/
  acceptance/   Live HTTP clients and server configuration for smoke checks
```

`npm run check` checks application and acceptance-client types. With the API
running, `npm run test:local`, `npm run test:approvals` and
`npm run test:workflows` perform live acceptance checks. They may make model
calls; the approval check performs one explicitly approved public-page click.
Configuration is read from the repository root `.dev.vars`, never Vite's bundle.
No provider writes are made by these smoke checks.
