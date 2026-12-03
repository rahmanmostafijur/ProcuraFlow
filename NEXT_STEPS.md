# Next steps

State as of 2026-12-03: the 1.0 build is finished and merged into `main` (there is no `vibe96` branch any more). Nothing
has been deployed: the Render, Neon and Vercel services and the Docker Compose stack were never run against real
hosting. What the owner still has to do is below. `RELEASE_CHECK.md` has the results of the final check and the
decisions that are the owner's to make; `docs/HANDOVER.md` is the hand-over summary.

Measured on branch `chore/finish-1.0` (6 commits on top of `main` at 46fac59):

| Check | Result |
|---|---|
| Backend tests | 1,301 passed, 0 failed (1 h 05 min, PostgreSQL 16 on 127.0.0.1:55432) |
| Backend `ruff check`, `ruff format --check`, `mypy` (strict) | clean; 311 files |
| `pip-audit -r requirements.txt` | no known vulnerabilities |
| Frontend tests | 74 files, 448 tests passed |
| Frontend `typecheck`, `lint`, `format:check`, `check:contrast` | clean; all 56 token pairings meet WCAG AA |
| Frontend `build` | passed; entry chunk 309.34 kB (102.97 kB gzip), largest chunk (dashboard) 396.92 kB (110.06 kB gzip), 95 JS files, CSS 43.71 kB |
| `npm audit --omit=dev` | 0 vulnerabilities (react-router 7.18.7) |
| `npm audit` (dev dependencies included) | 11 findings: 8 moderate, 2 high, 1 critical; all in the dev tooling |

## 1. Owner decisions and release (yours)

- The 15 "Decisions to review" in `RELEASE_CHECK.md`. Nothing there was changed.
- The `LICENSE` file, the 1.0.0 release date in `CHANGELOG.md` and the `v1.0.0` tag.
- Merge `chore/finish-1.0` into `main` once you have read it. It is not merged and not pushed.

## 2. Deploy (manual, needs your accounts)

Two routes, both written up in `HowToSetup.md`: Docker Compose with Caddy (sections 6 to 10) and Render, Neon and
Vercel (section 11).

For Render, Neon and Vercel:

1. **Neon.** Create the project. Copy both connection strings: the pooled (`-pooler`) one and the direct one.
2. **Render.** New > Blueprint from this repo (`render.yaml`). It asks for `DATABASE_URL` (pooled string),
   `DEFAULT_ADMIN_EMAIL` and `DEFAULT_ADMIN_PASSWORD` (unique, 12+ characters). Also add `MIGRATION_DATABASE_URL`
   set to the **direct** Neon string. `SEED_DEMO_DATA` and `TRUSTED_PROXY_HOPS` are preset in `render.yaml`; remove
   `SEED_DEMO_DATA` for a real deployment.
3. **`frontend/vercel.json`.** Replace `REPLACE-WITH-YOUR-RENDER-SERVICE` in the `/api` rewrite with the exact Render
   hostname, commit and push.
4. **Vercel.** Import the repo with Root Directory `frontend`. No environment variables.

## 3. Verify on real hosting (nothing below has been checked)

Work through `HowToSetup.md` section 6.3 (Docker Compose) or the checks at the end of section 11 (Render, Neon,
Vercel). The ones that most need a real environment:

- **Proxy hop count.** `TRUSTED_PROXY_HOPS` assumes client -> Vercel -> Render with Render appending its peer. Fail one
  sign-in through the Vercel URL and read the Render log line `failed sign-in client_ip=<addr> forwarded_entries=<n>`.
  If it shows `None` with another count, set the variable to that count; if it shows a Vercel or Render address, do
  not raise it.
- **Vercel rewrite and cookies.** The `refresh_token` cookie is `HttpOnly`, `Secure`, `SameSite=Lax`, path
  `/api/v1/auth`, on the Vercel domain, and rotates on reload.
- **Neon pooler.** Migrations use the direct URL; the app runs on the pooled one.
- **Content-Security-Policy** on the real URL: no violations in the console.
- **Real email** (SMTP), **real S3-compatible storage**, **Caddy's automatic HTTPS** and the **backup and restore
  scripts**: none was run (see "What was not verified" in `RELEASE_CHECK.md`).
- **Cold start.** After 15+ minutes idle the login page shows the waking notice and never spins forever.

## 4. Known limits

Fixed on `chore/finish-1.0` and no longer limits: purchase order lines show the product name; dashboard recent
activity reads as a sentence; a failed lazy chunk load shows a reload prompt instead of a blank screen; a blank number
field is rejected in the product, catalog, settings and purchase-order line forms; `demo_reset` needs the database name
(`--confirm <database>`, or typed at a terminal). `RELEASE_CHECK.md` still lists these five under "Known limits"
because it records the state at the final check.

Still open:

- A blank currency "minor units" field was not looked at; it was not in the list of fixes.
- `npm audit` with dev dependencies shows 11 findings in dev tooling (see the table). CI audits production dependencies
  only. They were not investigated one by one and not fixed.
- The `pytest` 8.3.4 and `pytest-asyncio` 0.24.0 pins in `requirements-dev.txt` were not audited in this pass
  (`pip-audit` was run on `requirements.txt` only).
- On a phone the lifecycle stepper stacks vertically and wide tables scroll sideways inside their card.
- The sign-in page's left brand panel is mostly empty.
- The supplier-portal shell has no loading boundary of its own around its pages.
- `demo_reset` still prints the shared demo password to its log. The demo guard is a list of blocked requests, so a new
  route that changes users is open until a rule is added.
- Someone who reaches the Render URL directly can choose their own client address, affecting only the per-address
  throttle check.
- An account can be kept locked for 15 minutes by someone who knows its email. An access token already issued stays
  valid until it expires (30 minutes by default) after logout or a password change.
- One company per installation; there is no multi-tenancy.
- Playwright and the business-number script are not part of CI.

## 5. Optional improvements, not started

- Playwright end-to-end tests for the critical flows, run in CI.
- Scaling past one instance: run `alembic upgrade head` as a pre-deploy step and set `RUN_MIGRATIONS_ON_START=false`.

## 6. Working environment notes

- Backend tests need PostgreSQL. A throwaway container named `pf-audit-pg` (postgres:16-alpine, user and password
  `procuraflow`, databases `procuraflow` and `procuraflow_test`) listens on `127.0.0.1:55432`. Run with
  `TEST_DATABASE_URL=postgresql+asyncpg://procuraflow:procuraflow@127.0.0.1:55432/procuraflow_test` and
  `backend/.venv/Scripts/python -m pytest`. Use `127.0.0.1`, not `localhost`, on this Windows host. Run one pytest
  process at a time. The full suite takes about an hour.
- Run frontend tests from PowerShell with an upper-case drive letter (`D:\ProcuraFlow\frontend`).
- `npm run build` and `tsc -b` can rewrite tracked `*.tsbuildinfo` files; do not stage them.
