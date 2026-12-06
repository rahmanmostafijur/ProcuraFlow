# Release cleanup: what was removed from tracking, and why

Branch `chore/release-cleanup`, cut from `main` at `17d0f7a`. Everything removed is still in git history. Before each
removal, `git grep` showed what referenced the file; the references were rewritten first (commit 1), so after the
removals nothing tracked points at a missing file.

## Removed

| Class | Files | Why it was safe |
|---|---|---|
| Working-process files | `PLAN.md`, `HANDOFF.md`, `NEXT_STEPS.md`, `RELEASE_CHECK.md`, `DESIGN_REVIEW.md`, `docs/WORKLOG.md`, `docs/changes/01-ci.md`, `docs/changes/02-static-checks.md` | They described how the 1.0 build was done (phases, branch state, test counts of a day in November, hand-off to-do lists). Their lasting facts moved to `docs/limits-and-decisions.md` and `AGENTS.md`. |
| Working-process files (Copilot) | `docs/copilot/PROGRESS.md`, `PLAN.md`, `QA.md`, `REPORT.md` | Progress log, build plan, browser-QA record and final report of the Copilot build. The architecture, the limits ("Not verified") and the reasons for each choice stay in `ARCHITECTURE.md`, `TECH_AUDIT.md`, `ADR-001` and `SETUP.md`. |
| QA captures and generated output | `docs/copilot/screens/` (29 PNG files and `report.json`), `docs/qa-screens/report.json` | Evidence for the QA record that was removed; neither README nor any doc shows them. `report.json` is written by `npm run qa:capture`. |
| One-off script | `frontend/scripts/copilot-qa.mjs` | Not in `package.json`, not called by CI or any doc once `QA.md` went. |

Generated or cache output (`*.tsbuildinfo`, `dist`, caches, logs, databases, dumps): **nothing of that kind was tracked.**
`.gitignore` now names every such class so none can be added by accident (`.ruff_cache`, `.mypy_cache`, `.pytest_cache`,
`__pycache__`, `*.tsbuildinfo` anywhere, coverage and Playwright output, `*.log`, `*.sqlite`, `*.db`, `*.dump`, backup and
temp files, `docs/qa-screens/`).

## What changed in the files that stay

- New `docs/limits-and-decisions.md`: the 19 owner decisions, the known limits that are still open, and what has not been
  verified. It was assembled from the removed files. Items that `NEXT_STEPS.md` recorded as fixed on 2026-12-03 (product
  names on order lines, readable dashboard activity, reload prompt after a failed chunk load, blank number fields,
  `demo_reset --confirm`) are not listed as open. The facts were carried over, not re-measured.
- `AGENTS.md` no longer points at `PLAN.md` and `HANDOFF.md`, and gained a short list of tooling gotchas (PowerShell for
  vitest on Windows, port 5173, `npm audit fix`, `requiredNumber`).
- `README.md`, `CHANGELOG.md`, `docs/HANDOVER.md`, `docs/sizing.md`, `docs/copilot/SETUP.md`, `docs/copilot/TECH_AUDIT.md`
  and a comment in `frontend/src/test/axe.ts` were re-pointed.
- The README licence paragraph and `docs/sizing.md` said "the plan describes a one-time licence". They now say "the
  intended model is a one-time licence". The pricing statement itself is unchanged and there is still no `LICENSE` file.

## Deliberately kept

All source, tests, migrations, the demo seed, the Copilot evaluation set (`docs/copilot/eval/`) and its scripts, the
deployment files, CI, `README.md`, `HowToSetup.md`, `AGENTS.md`, `CHANGELOG.md`, `DESIGN.md`, `docs/metrics.md`,
`docs/sizing.md`, `docs/HANDOVER.md` (a delivery runbook that README links), `docs/copilot/{SETUP,ARCHITECTURE,EVAL,TECH_AUDIT,ADR-001}`,
`docs/screenshots/` (used by README) and the npm-wired scripts `qa-capture.mjs`, `capture-screenshots.mjs` and
`check-contrast.mjs`.

Two paths are **untracked** and were left that way:

- `docs/copilot/RESUME_FACTS.md`: a private CV and interview note for the owner. It is not documentation for users, so it
  was not committed to the public history. It is still on disk.
- `docs/design_reference/`: the three mockups for the redesign (6 MB). Committed on the redesign branch only.

## Checks after the cleanup

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check`, `mypy` (strict) | clean, 379 files |
| `tests/test_copilot_docs.py`, `tests/test_copilot_eval.py` (the tests that read docs and `docs/copilot/eval`) | 50 passed |
| Frontend `typecheck`, `lint`, `format:check`, `build`, `check:contrast` | clean |
| Frontend `npm test` | 479 passed, 1 failed: `PortalRouting.test.tsx` timed out at 10 s while the full backend suite ran on the same machine; the file alone passed (3 of 3) |

**The full backend suite was not re-run after the cleanup.** The cleanup changed no backend code. The full suite on merged
`main` (`17d0f7a`, before the cleanup) was started separately; its result is in `docs/release/REPORT.md`.
