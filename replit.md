# DDG Kestrel

Product name: DDG Kestrel (owner, 18 Dec 2026). The repo and this Replit app keep the name DDG_Science; the Python package keeps the name watchtower.

A dashboard for a system that watches slow-building ground hazards from space and scores its own record in the open.

**Code is written by Claude and arrives through GitHub. Replit hosts only: do not write or change code here.**
Plan and rules: project docs `businesses/ddg-science/handoff.md` and the newest roadmap.

## Run & Operate

- `pnpm --filter @workspace/api-server run dev` — run the API server
- `pnpm --filter @workspace/spark run dev` — run the dashboard
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from the OpenAPI spec
- `pnpm --filter @workspace/db run push` — push DB schema changes (dev only; also runs after each merge)
- Required env: `DATABASE_URL` (Postgres; no tables yet). No other secrets: the dashboard needs none.

## Where things live

- `pipeline/` — Python data pipeline (package `watchtower`). Runs on GitHub Actions, never on Replit.
- `pipeline/watchtower/sources/registry.yaml` — the one list of data sources. `artifacts/spark/src/data/sources.json` is generated from it (`watchtower sources-json`); CI fails if they differ.
- `artifacts/spark/` — the dashboard (React, three.js). The folder keeps Replit's original name; the product is DDG Kestrel.
- `artifacts/api-server/` — API. `GET /api/status` reads `status.json` from the repo's public `data` branch (written by the "Publish status" GitHub workflow) and caches it for a minute.
- `lib/db/src/schema/` — database tables. `lib/api-spec/openapi.yaml` — API contract.
- `artifacts/spark/src/tokens.css` — Night Glass brand tokens, copied from DDG_Control. Never edit here.

## Gotchas

- Brand: only `--ng-*` tokens, never red, amber only for problems, status is always a dot plus a word.
- Results flow one way: GitHub Actions → `data` branch → dashboard. The dashboard never writes to GitHub.
- No login anywhere during development (owner, 18 Dec 2026).
