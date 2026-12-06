# Changelog

All notable changes to ProcuraFlow are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [semantic versioning](https://semver.org/).

## [Unreleased]

### Added

- **Procurement Copilot (off by default).** Document questions with citations and a purchasing agent that waits for a
  person. With `COPILOT_ENABLED` unset nothing changes and none of its libraries is loaded.
  - Upload PDF and text files for suppliers and contracts (existing upload validation and storage), indexed with
    LangChain loaders and splitters into Pinecone, idempotent by content hash, with visible and retryable failures;
    deleting a document removes its vectors. New permissions `copilot:ask`, `copilot:documents` and `copilot:agent`.
  - `POST /copilot/ask` answers only from retrieved passages, cites document and page, says it does not know when
    retrieval is weak, filters by what the signed-in user may read, and gives supplier portal accounts no access.
  - A LangGraph purchasing agent for approved requests: it gathers catalog and contract prices, suppliers and the budget
    through existing services, computes the recommendation in code from the database as `Decimal`, and stops for a
    different person with `po:create` to approve. Approval re-checks the prices, is safe against double submission,
    keeps separation of duties, and only then creates draft purchase orders through the existing request conversion.
    State is kept in PostgreSQL (LangGraph's own checkpoint tables, prepared when the application starts; opening them
    inside a request is limited to 30 seconds and answers 503 rather than waiting for ever).
  - Document text is untrusted data and can never trigger a tool or an approval (tests include malicious documents).
    Timeouts, bounded retries, per-user rate limits, a usage log of tokens, latency and estimated cost (no document
    text or personal data), an audit event for every write, and no real provider call in demo mode.
  - Per-person limits are taken atomically (a lock, then a reserved usage row), so concurrent requests cannot exceed
    them, and the upload limit is counted from the audit log so deleting a document does not give the allowance back.
  - A PDF is read in a child process stopped after `COPILOT_PDF_TIMEOUT_SECONDS` (default 60), so a hostile file cannot
    stall the server; a refused or timed-out file is marked failed with a reason and can be retried.
  - Indexing has a heartbeat: a document with no sign of life for 2 minutes is offered for retry, and a live job is never
    run twice.
  - The PDF reader runs with a minimal environment, at most two at a time on its own threads; Reject on a recommendation is
    limited to the person who started it or someone with `po:create`; a document that stalls on its last attempt is closed
    as failed with a reason; a second click on "Get a recommendation" returns the open run even at the last allowance;
    after a failed open of the agent's state store, requests answer 503 at once for 5 seconds.
  - `python -m app.cli.copilot_maintenance [--prune] [--requeue]`: removes old saved state of finished agent runs
    (`COPILOT_CHECKPOINT_RETENTION_DAYS`, default 30; never a run awaiting a decision) in bounded batches and requeues
    stalled documents. Meant for cron; does nothing while the Copilot is off.
  - A Copilot page (ask with citations, documents with status, retry and delete) and a recommendation panel on approved
    requests; the menu entry appears only when the Copilot is on and the person may use it.
  - `python -m app.cli.copilot_eval`: retrieval hit rate, reciprocal rank, abstention, latency and embedding cost over
    six invented contracts and 50 questions (`docs/copilot/eval/`); offline with fakes by default, in which case the
    output starts with `NOT A REAL RESULT: fake providers`. How to run it for real: `docs/copilot/EVAL.md`.
  - `python -m app.cli.copilot_smoke`: a one-off check of the real Bedrock and Pinecone setup with a cost estimate and a
    typed confirmation; never run by the tests.
  - Setup, least-privilege IAM and a budget alert: `docs/copilot/SETUP.md`; plan, decisions and the report of what was
    and was not verified are beside it.
- New dependencies, all pinned: `langchain-core`, `langchain-aws`, `langchain-text-splitters`, `langgraph`,
  `langgraph-checkpoint-postgres`, `psycopg[binary,pool]` (for the agent's checkpoint store only), `pinecone`, `pypdf`.
  `pydantic` moves from 2.10.3 to 2.10.6, the oldest release `langchain-aws` accepts.
- One additive migration, `b7d2f4a6c8e0`: `copilot_documents`, `copilot_agent_runs` and `copilot_usage`.

### Changed

- **Frontend redesign, stage 1 (foundation).** The brand moves from emerald to teal in light and dark; green is kept for
  status only. Inter (variable, `@fontsource-variable/inter`, pinned) replaces Plus Jakarta Sans. Base controls, cards,
  dialogs, the data table and the command palette are restyled (flat bordered cards, one soft menu shadow, 120 to 200 ms
  motion that is fully off under reduced motion), and every record status, including Copilot runs and documents, has a
  chip with a word. `npm run check:contrast` now checks 114 pairings. No backend, permission or API change. Notes:
  `docs/redesign/STAGE-NOTES.md`.
- **Frontend redesign, stage 2 (shell, dashboard, requests, approvals).** The sidebar marks the current page with a bar
  and a tint, shows the approval count, and ends with a Copilot card (only while the Copilot is on and the person may
  use it) and the version. The top bar has search with its shortcut, notifications, the theme toggle and an account menu
  with company, base currency and fiscal-year start. The dashboard greets the person, links its stat tiles to the lists
  they count, charts spend by supplier and by month, and lists what needs the person's attention; overdue payables and
  invoice exceptions show only for people who may read invoices. The requests list and the approvals queue are dense,
  sortable tables with readable status chips. No backend, permission or API change.

## [1.0.0] - release date to be set when the release check passes

Version 1.0.0 turns the earlier procurement, inventory and delivery tool into a complete, self-hosted procure-to-pay
application for small and mid-size companies. It was built in nine phases, one commit per step. Known limits, the owner's
decisions and what was and was not verified are in `docs/limits-and-decisions.md`.

### Added

- **Company settings (phase 1).** One settings record per installation: company and legal name, address, tax/VAT id,
  logo, brand colour, base currency, fiscal-year start month, date format, time zone, PO number prefix, invoice
  tolerance, default payment terms. New `settings:manage` permission. Public branding endpoint for the sign-in page.
  A storage interface (`app/storage/`) with a local-disk backend, first used for the logo.
- **Currencies and tax (phase 2).** ISO 4217 currencies with hand-maintained exchange rates, editable tax rates
  (VAT or sales tax, inclusive or exclusive, reverse charge), per-line tax snapshots on purchase orders, stored
  subtotal, tax and grand totals, and base-currency totals fixed at approval. Suppliers gain default currency,
  country, VAT number and payment terms. New `finance` role and `finance:manage` permission.
- **Metrics integrity (phase 2 onward).** One service (`metrics_service.py`) owns every business number; definitions
  are documented in `docs/metrics.md` and a consistency test reads each metric through every screen's API.
- **Purchase requests and approvals (phase 3).** Requests with lines, notes and attachments, conversion into draft
  purchase orders, approval rules by document type and amount band with ordered steps copied onto the document,
  delegation for a date range, per-user approval limits, separation of duties, "My approvals" queue. New roles
  `employee` and `department_manager`. Generic attachments with access derived from the parent record.
- **Budgets (phase 3).** Budgets per cost centre and fiscal year with spent, committed and remaining; optional blocking
  of over-budget approvals and a configurable warning level; transfers between cost centres with approval and history.
- **Catalog and amendments (phase 3).** Catalog items with contract price, supplier and lead time; amendments to
  ordered purchase orders with versions, a readable diff, and re-approval when the total rises.
- **Supplier invoices, receipts and payments (phase 4).** Invoices against PO lines with duplicate detection, two-way
  and three-way matching using the settings tolerance, exception handling through the approval rules, goods receipts
  with accepted and rejected quantities, returns to supplier, manual and partial payments, and payment runs that a
  second person must release.
- **Email and documents (phase 5).** Branded PO PDF, an email outbox written inside the business transaction and
  delivered over SMTP (logged instead when SMTP is not configured), editable sandboxed email templates, password reset
  and invitations with hashed single-use tokens, a profile page, a notification centre, and a daily job
  (`python -m app.cli.daily_jobs`) for expiring supplier documents and overdue approvals.
- **Storage, exports and GDPR (phase 6).** Optional S3-compatible storage; upload validation by content signature and
  size; QuickBooks Online and Xero bill CSVs plus PO, invoice and supplier CSVs through one writer that neutralises
  spreadsheet formulas; GDPR export and anonymisation that keep financial records intact; supplier documents with
  computed expiry status; second-approver rule for supplier bank-detail changes; SEPA (pain.001) and NACHA/ACH payment
  files from a released payment run; a lite supplier portal with isolated, scoped access.
- **Design system and redesign (phase 7).** Design tokens with light and dark themes, self-hosted fonts, `Intl`-based
  money and date formatting, a component library with a development-only `/design-system` page, a scope-aware search
  endpoint for the command palette, and every screen redesigned with a grouped sidebar, document pages (request, PO,
  invoice, payment run) and an invoice page. A Playwright capture (`npm run qa:capture`) takes every page at three
  viewport sizes in light and dark with axe-core, overflow and console checks (204 captures, none with findings after
  the fixes), and axe-core also runs in the frontend tests.
- **Landing page and demo mode (phase 8).** A public landing page at `/` (Lighthouse on the production build:
  performance 94, accessibility 100, best practices 100, SEO 100). `DEMO_MODE=true` gives one-click sign-in for every
  role including two supplier-portal accounts, blocks destructive admin actions, and only logs outgoing email;
  `python -m app.cli.demo_reset` rebuilds a 12-month, three-currency demo company through the application's own API,
  so totals, approvals, matching and stock agree. Demo mode in production needs `ALLOW_DEMO_IN_PRODUCTION=true` as well.
- **Documentation and deployment (phase 9).** `README.md`, `HowToSetup.md`, `AGENTS.md`, this changelog, a complete
  `.env.example`, `docs/metrics.md`, `docs/sizing.md`, a Docker Compose stack with Caddy and automatic HTTPS
  (`deploy/`), and database backup and restore scripts for Linux/macOS (`.sh`) and Windows (`.ps1`).

### Security

- Production and staging refuse to start with a placeholder, marker-containing, short (under 32 characters) or
  repetitive `JWT_SECRET_KEY`, with a missing, default or short (under 8 characters) database password, and with
  `DEMO_MODE=true` unless `ALLOW_DEMO_IN_PRODUCTION=true`; outside development and test the seed refuses a default or
  short (under 12 characters) admin password.
- Behaviour kept from the earlier releases: short-lived access tokens, rotated refresh tokens in an `HttpOnly`
  cookie, reuse detection, a 30-day absolute session cap, a Postgres-backed sign-in throttle, trusted-proxy hop
  counting for client addresses, role and permission checks on every endpoint, an audit log on every write, and
  record-level scope checks that answer 404 so identifiers cannot be probed.

### Changed

- Frontend dependency versions are pinned exactly; build artefacts are no longer tracked. zod is upgraded to 4.6.7
  and `@hookform/resolvers` to 5.9.2; `follow-redirects` is bumped in the lockfile, which clears the `npm audit`
  advisory. Starlette's `HTTP_422_UNPROCESSABLE_CONTENT` replaces the deprecated `..._ENTITY` name.
- The shell and sign-in pages load on demand, which shrinks the entry bundle from 492 kB to 306 kB.
- Status badges everywhere use the token-based `StatusBadge`; the legacy light-only `Badge` is removed.
- Dashboard and reports read stored base-currency amounts and use the company time zone for "this month".
- Migrations only add or widen columns and tables; each has a working downgrade covered by the round-trip test.

### Known limits and decisions to review

Listed in `docs/limits-and-decisions.md`. Notably: a rejected purchase order ends as `cancelled`
with the reason kept; approval rules exist only in demo data until an admin adds them; SMTP credentials live in
environment variables; the role matrix is defined in code; account numbers are stored unencrypted; payment files cover
EUR (SEPA) and USD (NACHA) only; supplier emails carry PO details but not the PDF; purchase order lines show a
product id, not a name, because the order item response carries only `product_id`.

### Baseline

The 1.0.0 work started from the application as of commit `06d6cfe` (suppliers, products, purchase orders, inventory
ledger, deliveries, dashboard, reports, RBAC, audit log). Its history is in `git log`.
