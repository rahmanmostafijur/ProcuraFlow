# Known limits, owner decisions and what has not been verified

This page collects what a buyer, an operator or a reviewer should know before relying on ProcuraFlow. It replaces the
build-time hand-off notes. The facts come from the final check of 2026-11-11 and 2026-11-12, the follow-up of
2026-12-03 and the Procurement Copilot reviews of 2026-12-06. They were carried over here as recorded; they were not
re-measured when this page was written.

## Decisions that belong to the owner

None of these was changed by the build. Each is a deliberate choice that can be reversed.

1. **A rejected purchase order ends as `cancelled`**, with the reason kept. The order lifecycle has no way back to draft,
   and adding a `submitted -> draft` transition would change the core state machine. Rejected purchase requests can be
   edited and resubmitted.
2. **Approval rules are seeded only with the demo data.** A fresh installation keeps single-step approval until an
   administrator adds rules, so upgrading changes nothing by surprise.
3. **SMTP credentials live in environment variables**, not the database. The settings page shows whether SMTP is
   configured and can send a test message.
4. **The role and permission matrix is defined in code** (the seed re-applies it), so the roles screen is read-only.
5. **Anonymising a user also redacts that user's name and email inside audit entries about them.** The entries stay.
6. Supplier-uploaded invoices are drafts that only finance can submit.
7. Suppliers see purchase orders from `ordered` onwards; an acknowledgement is not reset by an amendment.
8. Bank account numbers in supplier details are stored unencrypted.
9. Supplier documents need `supplier:write`, so the finance role cannot see them.
10. Payment files cover EUR (SEPA) and USD (NACHA) only; the value date is the next weekday.
11. GDPR anonymisation does not scrub names typed into free-text fields.
12. Supplier emails carry the purchase order details but not the PDF (the outbox has no attachments).
13. **Demo mode signs visitors in without a password, by design.** Whether a public demo should exist, and where, is the
    owner's call; keep it on a deployment with no real data.
14. **Licence, release date and tag.** There is no `LICENSE` file in the repository, so no licence is granted as it
    stands. The 1.0.0 date in `CHANGELOG.md` and the `v1.0.0` tag are not set.

Procurement Copilot decisions (see [docs/copilot/ARCHITECTURE.md](copilot/ARCHITECTURE.md)):

15. `copilot:agent` shows contract prices and budget that other permissions normally gate. The procurement manager holds
    both; the purchasing officer holds `budget:read` but not `catalog:manage`, so the officer sees contract prices through
    a run that the catalogue screens would not show. That is what the feature is for; whether to couple it to another
    permission is a choice.
16. A document's visibility defaults to "everyone who may use the Copilot" because the screen offers that as the default.
17. The model's explanation can repeat a claim from a supplier's own uploaded document ("30-day terms [1]"). It cannot
    change the orders, which are computed in code and re-checked at approval, and the screen labels the text as written
    by the language model from the figures and cited documents.
18. The orders and the run's record of them are committed separately. A crash between the two leaves the run approved
    without its order list while the audit trail holds the ids.
19. Unexpected exceptions are logged with a traceback, which for a programming error may contain values. Provider errors
    are reduced to a code before they are logged.

## Known limits

- A blank "minor units" field on a currency was not checked; blank number fields are rejected in the product, catalogue,
  settings and purchase-order line forms.
- On a phone the lifecycle stepper stacks vertically, and wide tables scroll sideways inside their card.
- The supplier-portal shell has no loading boundary of its own around its pages.
- `demo_reset` prints the shared demo password to its log. The demo guard is a list of blocked requests, so a new route
  that changes users is open until a rule is added. `demo_reset` refuses to run without `DEMO_MODE` or with a different
  database name (`--confirm <database>`).
- Someone who reaches the Render URL directly can choose their own client address, which affects only the per-address
  sign-in throttle.
- An account can be kept locked for the lockout window (15 minutes) by someone who knows its email. An access token
  already issued stays valid until it expires (30 minutes by default) after logout or a password change.
- One company per installation; there is no multi-tenancy.
- `npm audit` with development dependencies shows findings in dev tooling only. CI audits production dependencies. They
  were not investigated one by one. `pip-audit` covers `requirements.txt`, not `requirements-dev.txt`.
- Scanned PDFs without a text layer are refused by the Copilot (no OCR).
- A cancelled open of the agent's checkpointer could leave a half-built index from LangGraph's migration, which would make
  checkpoint reads slower, not wrong. It was not seen; noted for anyone diagnosing slow reads.
- Playwright runs and the business-number comparison script are not part of CI.

## What has not been verified

- **Deployment.** Neon, Render and Vercel, the Docker Compose stack with Caddy and its automatic HTTPS, and the backup and
  restore scripts were not run against real hosting. [HowToSetup.md](../HowToSetup.md) describes them from the files.
  The checks that most need a real environment: the proxy hop count (`TRUSTED_PROXY_HOPS`, read from the
  `failed sign-in client_ip=... forwarded_entries=...` log line), the `refresh_token` cookie through the Vercel
  rewrite, migrations on the direct Neon URL with the application on the pooled one, the Content-Security-Policy on the
  real URL, and the waking notice after a cold start.
- **Real email** (SMTP) and **real S3-compatible storage**: covered by tests against fakes only.
- **Other browsers and devices.** The interface was checked in Chromium with emulated viewports; there was no Firefox,
  Safari, real phone or screen reader. Lighthouse ran once, locally.
- **The Copilot against real AWS Bedrock and Pinecone.** No call was ever made. Retrieval quality, answer quality, latency
  and cost are unmeasured; the evaluation script prints "NOT A REAL RESULT" with fake providers. See
  [docs/copilot/ARCHITECTURE.md](copilot/ARCHITECTURE.md) (Not verified), [docs/copilot/EVAL.md](copilot/EVAL.md) and
  [docs/copilot/TECH_AUDIT.md](copilot/TECH_AUDIT.md).
- **The Copilot's checkpoint tables in a locked-down production database role**, a live Neon connection, a PgBouncer
  pooler, and the agent in the Windows development server.
