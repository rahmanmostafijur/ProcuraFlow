# ProcuraFlow 1.0: where things stand

Updated 2026-12-03. The 1.0 build was done in nine phases (`PLAN.md`) and merged into `main`; the working branches were
deleted. The results of the final check are in `RELEASE_CHECK.md`, and `docs/HANDOVER.md` is the hand-over summary.
`NEXT_STEPS.md` is the list of what is left for the owner, with the latest measured numbers.

## Procurement Copilot (branch `feat/procurement-copilot`, not pushed)

Built overnight on its own branch: document Q&A with citations and a human-approved purchasing agent, off by default.
`docs/copilot/REPORT.md` is the account of what works, what was and was not verified (nothing ran against real AWS or
Pinecone) and what the owner must do next; `docs/copilot/SETUP.md` is the setup guide.

## State

Branch `chore/finish-1.0` (cut from `main` at 46fac59, six commits, not merged, not pushed) adds the security bump and
five fixes on top of the finished build: react-router-dom 7.18.7, the product name on purchase order lines, readable
dashboard activity text, a reload prompt when a lazy chunk fails to load, blank number fields rejected where they were
read as 0, and a database-name confirmation for `demo_reset`. Nothing is half-done in the working tree.

Left for the owner (out of scope for the build): deploying (Neon, Render, Vercel need the owner's accounts), the
decisions listed in `RELEASE_CHECK.md`, the `LICENSE` file, the 1.0.0 date and tag.

| Phase | Where |
|---|---|
| 1 company settings, 2 currencies and tax, 3 requests, approvals, budgets, catalog, amendments | `git log --oneline` |
| 4 invoices, receipts, matching, payments, runs; 5 email, PDF, reset and invitations; 6 storage, exports, GDPR, portal | `git log --oneline` |
| 7 design system, every screen redesigned, visual QA | `DESIGN.md`, `DESIGN_REVIEW.md` |
| 8 landing page and demo mode | `backend/app/demo/`, `backend/app/core/demo_guard.py`, `frontend/src/features/landing/` |
| 9 documentation and deployment | `README.md`, `HowToSetup.md`, `deploy/`, `docs/sizing.md` |

Measured on `chore/finish-1.0`: backend 1,301 tests passed; frontend 74 files, 448 tests passed; ruff, mypy, typecheck,
lint, format check and the contrast check clean; `npm audit --omit=dev` and `pip-audit -r requirements.txt` report
nothing. Alembic has a single head, `c4e6a8b0d2f1`.

## Useful commands

- Demo company: set `DEMO_MODE=true`, then `python -m app.cli.demo_reset --confirm <database name>` (it empties the
  database except roles and currencies; it refuses to run without `DEMO_MODE` or with a different database name; at a
  terminal it asks for the name when `--confirm` is left out). About 80 seconds.
- Visual QA: `npm run qa:capture` in `frontend/` (needs the demo backend and the dev server; the script refuses to run
  against anything that is not ProcuraFlow). Documentation screenshots: `npm run screenshots`.
- Backend tests need PostgreSQL; the container is `pf-audit-pg` on 127.0.0.1:55432 (see below and `AGENTS.md`).

## Things that bit (worth knowing)

- Run frontend tests from PowerShell with an upper-case drive letter (`D:\ProcuraFlow\frontend`). From Git Bash the
  working directory is `/d/...`, vitest then loads two copies of itself and every file fails with "failed to find the
  current suite".
- Another project's dev server may hold port 5173. Start Vite with `--strictPort` and check the page title; the QA
  scripts do the second part themselves.
- `npm audit fix` can prune `node_modules`; run `npm ci` afterwards.
- Never run two pytest processes at once: they share one test database. The full backend suite took 1 h 05 min on a
  quiet machine; an earlier run on a loaded machine had failures that did not repeat (see `RELEASE_CHECK.md`).
- Editor hooks in this setup may ask for a short statement before the first edit of a file, and edits to
  `eslint.config.js` are blocked; satisfy lint in the source, not in the config.
- `z.coerce.number()` in zod 4 turns an empty string into 0. Number fields that must not be blank use
  `requiredNumber` in `frontend/src/lib/requiredNumber.ts`.

## How to resume

1. `git pull`, then read `RELEASE_CHECK.md`, `NEXT_STEPS.md` and this file.
2. Start Docker Desktop. If the test database container is missing:
   `docker run -d --name pf-audit-pg -e POSTGRES_USER=procuraflow -e POSTGRES_PASSWORD=procuraflow -e POSTGRES_DB=procuraflow_test -p 127.0.0.1:55432:5432 postgres:16-alpine`
   (create a second database `procuraflow` in it to run the app).
3. Backend tools are in `backend\.venv\Scripts`; use `127.0.0.1`, not `localhost`. Alembic head is `c4e6a8b0d2f1`.
4. Frontend checks from `frontend/`: `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm test`,
   `npm run build`, `npm run check:contrast`.
5. One commit per step, conventional messages, no tool or vendor attribution anywhere.
