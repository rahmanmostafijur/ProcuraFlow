# Work log

Tracks the production-readiness and redesign work. Each task group has a change record in
`docs/changes/` (issue text plus pull-request description), because the GitHub CLI is not signed in on
the development machine; branches are merged locally with `--no-ff` so every group stays one reviewable
unit in history.

Status values: `todo`, `in progress`, `done`, `blocked (owner action)`.

## Baseline (measured 2026-10-22, before any change)

| Check | Result |
|---|---|
| Backend tests | 242 passed (pytest 8.3.4, Postgres 16) |
| Frontend tests | 58 passed in 12 files (Vitest) |
| Production JS bundle | one chunk, 828.40 kB (243.54 kB gzip); CSS 19.31 kB |
| Linters | none configured |

## Section 0: set-up

| Item | Status |
|---|---|
| Repository-local git identity set to the personal address | done |
| Read README, NEXT_STEPS, backend, frontend, tests and migrations | done |
| This work log | done |

## Engineering tasks

Tasks 3 to 12 below were superseded by the ProcuraFlow 1.0 plan in [`PLAN.md`](../PLAN.md), which was built and merged
into `main` (the `vibe96` branch no longer exists). The status column was re-checked on 2026-12-03 against the
repository, not against this file's old claims. "Not done" means the code or pin still shows the old state; "not
verified" means it was not looked at in that re-check.

| # | Task group | Status (2026-12-03) | Change record |
|---|---|---|---|
| 1 | CI on GitHub Actions: backend (Postgres 16, migrations, pytest), frontend (typecheck, lint, unit tests, build), e2e, dependency audit; README badges | done (merged); `.github/workflows` holds `ci.yml` and `audit.yml`; whether the e2e job exists was not checked | [01-ci](changes/01-ci.md) |
| 2 | Static checks: ruff (lint + format), mypy (strict where reachable), ESLint (typescript-eslint, react-hooks, jsx-a11y), Prettier; findings fixed; wired into CI | done (merged); ruff, mypy, ESLint and Prettier all pass today | [02-static-checks](changes/02-static-checks.md) |
| 3 | Password hashing: passlib replaced by pwdlib (Argon2id), bcrypt hashes verified and rehashed on login; tests | not done: `requirements.txt` still pins `passlib[bcrypt]==1.7.4` and `bcrypt==4.0.1` | |
| 4 | Repo hygiene: build artifacts removed and ignored, outdated docs fixed, local paths removed, pytest 9 with matching pytest-asyncio | partly: pytest is still 8.3.4 with pytest-asyncio 0.24.0; the rest was not re-checked | |
| 5 | Low-stock notifications wired to the `notifications` table | not verified | |
| 6 | Observability: JSON logs with request ID, Prometheus `/metrics`, meaningful `/health` and `/ready` | partly: `/health`, `/api/health` and `/api/ready` exist (`AGENTS.md`); no Prometheus package is pinned in `requirements.txt`; request-ID logging not verified | |
| 7 | Migrations as a Render pre-deploy step, `RUN_MIGRATIONS_ON_START=false` | not verified | |
| 8 | Route-level code splitting; before and after bundle sizes measured | done: one 828.40 kB chunk at the baseline, now 95 JS files with a 309.34 kB entry chunk (102.97 kB gzip) | |
| 9 | Frontend redesign (React 19, Tailwind 4, shadcn/ui, lucide) | not done as written: React 18.3.1 and Tailwind 3.4.19 stay (see `PLAN.md`); the redesign itself was done in phase 7 with a token-based design system | |
| 10 | Playwright end-to-end tests run in CI against Docker Compose | not done: Playwright is used for screenshots and visual QA only and is not part of CI | |
| 11 | Demo readiness: read-only Viewer demo account and realistic seed history | done differently in phase 8: `DEMO_MODE`, one-click role sign-in and `python -m app.cli.demo_reset` | |
| 12 | Documentation | done in phase 9 (`README.md`, `HowToSetup.md`, `docs/`); `NEXT_STEPS.md` rewritten 2026-12-03 | |

## Owner actions

Collected in `NEXT_STEPS.md` (section 1: decisions, `LICENSE`, 1.0.0 date and tag, merge; section 2: deploy).

## Measured results

Baseline above: 2026-10-22. Final check of the 1.0 build: `RELEASE_CHECK.md` (2026-11-11 and 2026-11-12). Latest,
measured 2026-12-03 on branch `chore/finish-1.0`:

| Check | Result |
|---|---|
| Backend tests | 1,301 passed, 0 failed, 1 h 05 min (baseline: 242) |
| Backend ruff, ruff format, mypy (strict) | clean; 311 files |
| `pip-audit -r requirements.txt` | no known vulnerabilities |
| Frontend tests | 74 files, 448 tests passed (baseline: 12 files, 58 tests) |
| Frontend typecheck, lint, format check, contrast check | clean; 56 token pairings meet WCAG AA |
| Production JS bundle | 95 files; entry chunk 309.34 kB (102.97 kB gzip); largest chunk 396.92 kB (110.06 kB gzip); CSS 43.71 kB (baseline: one chunk, 828.40 kB) |
| `npm audit --omit=dev` | 0 vulnerabilities |
| `npm audit` with dev dependencies | 11 findings (8 moderate, 2 high, 1 critical), all in dev tooling; not fixed |

Changes on `chore/finish-1.0`, one commit each: react-router-dom bumped to 7.18.7, product name on purchase order
lines, readable dashboard activity text, reload prompt for a failed lazy chunk, blank number fields rejected,
`demo_reset` confirmation. Not observed failing first (test written after the code in the same step): the frontend
test that purchase order lines show the product name.
