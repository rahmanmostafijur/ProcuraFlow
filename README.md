# ProcuraFlow

[![CI](https://github.com/rahmanmostafijur/ProcuraFlow/actions/workflows/ci.yml/badge.svg)](https://github.com/rahmanmostafijur/ProcuraFlow/actions/workflows/ci.yml)
[![Dependency audit](https://github.com/rahmanmostafijur/ProcuraFlow/actions/workflows/audit.yml/badge.svg)](https://github.com/rahmanmostafijur/ProcuraFlow/actions/workflows/audit.yml)

A lean, self-hosted procure-to-pay application for small and mid-size companies. ProcuraFlow takes a purchase from the
first request, through approval, ordering, receiving and the supplier's invoice, to payment, with role-based access,
an audit trail on every write and numbers that agree on every screen.

It runs as one installation for one company: your server, your database, your data. The plan positions it as a
one-time licence with no monthly fee and full source code (see [Licence](#licence)).

## Contents

[Features](#features) - [Architecture](#architecture) - [Procurement Copilot](#procurement-copilot) -
[Technology stack](#technology-stack) - [Quick start](#quick-start) - [Configuration](#configuration) -
[Screenshots](#screenshots) - [Security](#security) - [Testing](#testing) - [Documentation](#documentation) -
[Licence](#licence)

## Features

**Buying**
- Purchase requests by any employee, with approval rules by document type and amount band, ordered approval steps,
  delegation while away, per-user approval limits and separation of duties (nobody approves their own document).
- Conversion of an approved request into one draft purchase order per chosen supplier.
- Purchase orders with a guarded state machine (`draft`, `submitted`, `approved`, `ordered`, `partially_received`,
  `received`, `cancelled`), multi-currency totals, per-line tax, branded PDF, amendments with versions and a readable diff.
- Budgets per cost centre and fiscal year (spent, committed, remaining), optional blocking of over-budget approvals,
  warnings at a set percentage, transfers with approval and history.
- Catalog items with contract price, supplier and lead time.

**Receiving and paying**
- Goods receipts with accepted and rejected quantities, returns to supplier, an append-only inventory ledger and
  delivery tracking (on time, delayed, partial).
- Supplier invoices matched two-way (price) and three-way (price and received quantity), duplicate detection,
  exceptions routed through the approval rules, manual and partial payments.
- Payment runs that a second person must release, with SEPA (EUR) and NACHA/ACH (USD) payment files.

**Suppliers**
- Supplier records, documents with expiry tracking (valid, expiring soon, expired), bank details changed only with a
  second approver, and a lite supplier portal where invited suppliers see only their own orders, acknowledge them,
  upload invoices and keep their documents current.

**Control and compliance**
- Single company settings: currencies, exchange rates, tax rates, fiscal year, time zone, number prefixes, tolerances.
- Roles: admin, procurement manager, purchasing officer, warehouse manager, finance, department manager, employee,
  viewer, and a supplier account for the portal. Permissions are data (`app/core/permissions.py`), not scattered checks.
- Audit log, GDPR export and anonymisation that keep financial records intact, accounting CSV exports (QuickBooks Online
  and Xero bill layouts), email outbox with editable templates, notification centre.

**Numbers you can trust**
- One service computes every business figure; the dashboard, reports and badges call the same functions and tests prove
  they agree. See [docs/metrics.md](docs/metrics.md).

**Procurement Copilot (optional, off by default)**
- Ask questions about uploaded contracts, price lists and policies (PDF or text). Every answer cites the document and
  page it came from, and says it does not know when nothing relevant is found. Who may read a document is decided per
  document, and supplier portal accounts have no access.
- A purchasing agent for approved requests: it compares current catalog prices, suppliers and the budget, proposes
  what to buy from whom and why, then **waits for a different person to approve**. Only that approval creates draft
  purchase orders, through the existing request conversion. Prices, totals and budget figures are computed from the
  database, never by the model; document text is treated as data and cannot trigger an action.
- Uses LangChain and LangGraph with Amazon Bedrock and Pinecone. Setup, least-privilege IAM and a budget alert are in
  [docs/copilot/SETUP.md](docs/copilot/SETUP.md). With `COPILOT_ENABLED` unset the application behaves exactly as before.

**Landing page and demo**
- A public landing page at `/` and a demo mode (`DEMO_MODE=true`): one-click sign-in for every role, including a
  supplier, destructive admin actions blocked, email logged and never sent. `python -m app.cli.demo_reset` rebuilds a
  12-month, three-currency demo company through the application's own API. See [HowToSetup.md](HowToSetup.md).

## Architecture

```mermaid
flowchart LR
    Browser["Browser<br/>React 18 SPA"] -->|"HTTPS"| Caddy["Caddy<br/>static files, TLS, /api proxy"]
    Caddy -->|"/api/*"| API["FastAPI<br/>routers, services"]
    API --> DB[("PostgreSQL 16")]
    API --> Files["File storage<br/>local volume or S3-compatible"]
    API -->|"SMTP (optional)"| Mail["Mail server"]
    API -.->|"Copilot (optional, off by default)"| AI["Amazon Bedrock<br/>Pinecone"]
    Cron["cron: daily jobs,<br/>email retry, backups"] --> API
    Cron --> DB
```

Inside the API each layer has one job:

```mermaid
flowchart TD
    R["Routers: HTTP, authentication, permission and scope checks"] --> S["Services: business rules, transactions, metrics"]
    S --> M["SQLAlchemy 2 async models"]
    M --> P[("PostgreSQL")]
    S --> St["Storage interface"]
    S --> E["Email outbox"]
```

Routers handle HTTP and delegate to services, the only place that changes business state. A record outside the
caller's scope answers 404, so identifiers cannot be probed.

## Procurement Copilot

**The problem.** Buyers keep contract terms in PDFs, and choosing a supplier means finding the price, the lead time and
the payment terms by hand, then checking the budget. The Copilot is an optional module that answers questions from the
company's own contracts, with the page cited, and prepares a purchasing recommendation for an approved request. A
person decides; nothing is ordered until someone other than the requester approves.

**How it works.**
- *Documents.* Managers upload contracts, price lists and policies (PDF or text). Each is read, cut into passages that
  keep their page number, turned into vectors and stored with a note of who may read it. A PDF is read in a child
  process with a time limit, so a hostile file cannot hang the server.
- *Questions.* A question is turned into a vector, matched against the passages the asker may read, and answered by a
  language model from those passages only. The answer must cite a passage it was given. If nothing relevant is found the
  Copilot says so and the model is not called.
- *Recommendation.* For an approved request, ordinary code picks the cheapest current contract price per line, the
  supplier, the saving and the budget verdict from the database, using `Decimal`. The model only writes the
  explanation. The run then waits. Approving needs `po:create` and a different person from the one who started it, and
  is refused if prices or budget have changed since; the only thing it does is call the existing request conversion,
  which creates **draft** purchase orders that follow the normal approval rules.

```mermaid
flowchart LR
    U["Browser"] --> API["FastAPI<br/>permission and scope checks"]
    API --> DB[("PostgreSQL<br/>documents, runs, usage,<br/>agent checkpoints")]
    API -->|"embed, answer, explain"| BR["Amazon Bedrock<br/>via LangChain"]
    API -->|"store and search passages"| PC["Pinecone"]
    API --> LG["LangGraph agent<br/>gather, explain, wait for a person, create draft orders"]
    LG --> DB
```

**Why each technology.**

| Technology | Why it is here |
|---|---|
| RAG | Answers come from the company's own contracts, with document and page, instead of from what a model remembers |
| Pinecone | Managed vector search with a metadata filter, used so the store itself only returns passages the asker may read (the database re-checks every hit) |
| LangChain | The document model and text splitter for ingestion, and the Bedrock chat and embedding classes (`langchain-aws`) |
| LangGraph | The agent's steps and the pause for a human decision, saved in PostgreSQL so a restart between recommendation and approval loses nothing |
| AWS Bedrock | The chat model and the embedding model, reached with the owner's own AWS credentials or IAM role and billed to their AWS account |

The application owns the retrieval rules, the access filter and the citation check rather than using a LangChain chain
or retriever, so that each can be tested in one place. Details: [docs/copilot/ARCHITECTURE.md](docs/copilot/ARCHITECTURE.md)
and, for where each technology is used and what has really been run, [docs/copilot/TECH_AUDIT.md](docs/copilot/TECH_AUDIT.md).

**Security.**
- Document text is untrusted. It is cleaned, fenced as numbered data blocks and never treated as an instruction. The
  chat model has no tools, and no model output is parsed for a number, an id or an action, so text hidden in a contract
  has nothing to call. The only path to an order is the human approval above.
- Every route is permission-checked (`copilot:ask`, `copilot:documents`, `copilot:agent`); a document the caller may not
  read answers 404; supplier-portal accounts cannot reach any of it. Per-person limits, timeouts and a usage log (with
  no question or document text) bound cost, and every write is audited.
- Off by default: with `COPILOT_ENABLED` unset the routes answer 404 and none of its libraries are loaded. In demo mode
  no real provider can be called.

**Limitations.**
- **Not yet verified against real AWS or Pinecone.** The adapters are tested with the real library classes against a
  stubbed AWS client and a local imitation of Pinecone, and the agent against a real PostgreSQL, but no call has been
  made to either service. Retrieval quality, answer quality, latency and cost on real models are unmeasured; no figure
  is quoted here because none exists. The owner runs the smoke check and the evaluation: see
  [docs/copilot/SETUP.md](docs/copilot/SETUP.md) and [docs/copilot/EVAL.md](docs/copilot/EVAL.md).
- Scanned PDFs without a text layer are refused (no OCR). The agent starts only from an approved request. One company
  per installation; there is no per-customer separation of the vector store.
- What was and was not run: the "Not verified" section of [docs/copilot/ARCHITECTURE.md](docs/copilot/ARCHITECTURE.md) and [docs/limits-and-decisions.md](docs/limits-and-decisions.md).

## Technology stack

| Layer | Technology |
|---|---|
| API | Python 3.12, FastAPI, async SQLAlchemy 2 with asyncpg, Pydantic v2, Alembic, PyJWT, passlib/bcrypt, ReportLab, Pillow, Jinja2 (sandboxed email templates) |
| Database | PostgreSQL 16 (money as `Numeric`, `Decimal` in code) |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS 3 with design tokens, TanStack Query, React Router, React Hook Form with Zod, Recharts |
| Copilot (optional) | LangChain, LangGraph with a PostgreSQL checkpoint store, Amazon Bedrock through `langchain-aws`, Pinecone, pypdf |
| Tests and checks | pytest, pytest-asyncio, httpx; Vitest and Testing Library; ruff, strict mypy, ESLint, Prettier, `tsc` |
| Deployment | Docker Compose with Caddy (automatic HTTPS), or Render + Neon + Vercel |

Exact versions are pinned in `backend/requirements.txt` and `frontend/package.json`.

## Quick start

Prerequisites: Python 3.12, Node.js 20 or newer (CI uses 22), PostgreSQL 16 (or Docker). Full instructions for
Windows, macOS and Linux are in [HowToSetup.md](HowToSetup.md).

```bash
# 1. Database (skip if you already run PostgreSQL 16)
docker run -d --name procuraflow-db -e POSTGRES_USER=procuraflow -e POSTGRES_PASSWORD=procuraflow \
  -e POSTGRES_DB=procuraflow -p 127.0.0.1:5432:5432 postgres:16-alpine

# 2. Backend
cd backend
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp ../.env.example .env                           # development defaults work as they are
alembic upgrade head
python -m app.seeds.seed                          # roles, permissions, first admin, sample data
uvicorn app.main:app --reload                     # http://localhost:8000, docs at /docs

# 3. Frontend, in a second terminal
cd frontend
npm ci
npm run dev                                       # http://localhost:5173
```

Sign in with the admin email and password from your `.env` (`DEFAULT_ADMIN_EMAIL`, `DEFAULT_ADMIN_PASSWORD`). The
placeholder password is accepted only in development and test.

Production with Docker Compose and Caddy, in short:

```bash
cp .env.example .env     # set SITE_ADDRESS, JWT_SECRET_KEY, POSTGRES_PASSWORD, admin email and password
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build
```

The step-by-step version, backups, upgrades and troubleshooting are in [HowToSetup.md](HowToSetup.md).

## Configuration

Every setting is listed, with comments and safe placeholders, in [.env.example](.env.example). The rules that matter:

- `ENVIRONMENT` defaults to `production`. In production and staging the API **refuses to start** with a placeholder,
  short or repetitive `JWT_SECRET_KEY` (under 32 characters or fewer than 10 different ones), with a missing, default
  or very short database password, or with `DEMO_MODE=true` unless `ALLOW_DEMO_IN_PRODUCTION=true` is also set; the
  seed refuses a default or short (under 12 characters) admin password.
- Never commit a real `.env`. Generate secrets with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- Demo sample data (`SEED_DEMO_DATA`) is for demonstrations; a real installation does not need it.
- The Copilot is off unless `COPILOT_ENABLED=true`. Enabling it with the AWS provider requires the model IDs and the
  Pinecone settings, or the API refuses to start; AWS credentials come from the standard AWS chain, never from the
  `COPILOT_*` settings. See [docs/copilot/SETUP.md](docs/copilot/SETUP.md).

## Screenshots

The images are 1920x1080 captures of the demo company (fictional data, see `backend/app/demo/`), taken by
`npm run screenshots` in `frontend/` against a backend running with `DEMO_MODE=true` after
`python -m app.cli.demo_reset --confirm <database>`.

![Landing page](docs/screenshots/landing.png)
![Sign-in with one-click demo roles](docs/screenshots/login.png)
![Dashboard](docs/screenshots/dashboard.png)
![Dashboard in dark mode](docs/screenshots/dashboard-dark.png)
![Purchase requests](docs/screenshots/requests.png)
![My approvals](docs/screenshots/approvals.png)
![Purchase orders](docs/screenshots/purchase-orders.png)
![Purchase order with lifecycle, approval history and versions](docs/screenshots/purchase-order.png)
![Supplier invoices](docs/screenshots/invoices.png)
![Supplier invoice with three-way match](docs/screenshots/invoice.png)
![Payment runs](docs/screenshots/payment-run.png)
![Budgets](docs/screenshots/budgets.png)
![Suppliers](docs/screenshots/suppliers.png)
![Inventory](docs/screenshots/inventory.png)
![Reports](docs/screenshots/reports.png)
![Supplier portal](docs/screenshots/supplier-portal.png)
![Company settings](docs/screenshots/settings.png)

## Security

- Short-lived access tokens held in memory only; rotating refresh tokens in an `HttpOnly`, `SameSite=Lax` cookie
  (`Secure` outside development) scoped to `/api/v1/auth`. Reuse of a used refresh token after a short grace window
  revokes the whole login family and is audited. A session never outlives `SESSION_ABSOLUTE_DAYS` (default 30).
- Sign-in throttling per account and per client address, stored in PostgreSQL so it survives restarts and is shared
  by every instance; the answer is `429` with `Retry-After`. Keys are HMAC hashes, so typed emails are not stored.
- Forwarded headers are trusted only by hop count (`TRUSTED_PROXY_HOPS`), never by wildcard.
- Role and permission checks on every endpoint, record-level scope checks that answer 404, supplier portal isolation
  enforced in one scoped query layer, an audit log on every write, spreadsheet-formula neutralisation in CSV exports,
  upload validation by content signature, and a strict Content-Security-Policy on the served frontend.
- Known limits are listed in [docs/limits-and-decisions.md](docs/limits-and-decisions.md): access tokens already issued stay valid until they expire (30 minutes by default)
  after logout; someone who knows an account's email can keep it locked for the lockout window; account numbers in
  supplier bank details are stored unencrypted.

Report a vulnerability privately to the repository owner rather than in a public issue.

## Testing

```bash
# Backend (needs a disposable PostgreSQL database; never use real data)
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://procuraflow:procuraflow@127.0.0.1:5432/procuraflow_test
python -m pytest -q
ruff check . && ruff format --check . && mypy

# Frontend
cd frontend
npm test && npm run typecheck && npm run lint && npm run format:check && npm run build
```

The suites cover authentication and refresh-token rotation, the sign-in throttle, proxy-header trust, permissions per
role, scope (identifier) checks, the purchase order and invoice state machines, matching, budgets, payment runs and
files, the supplier portal's isolation, the metrics consistency tests, and a migration upgrade, downgrade and upgrade
round trip. Test counts change with every phase; run the suites for current numbers rather than trusting a figure
written here. CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs lint, types, migrations, tests and the
frontend build on every push and pull request.

## Documentation

| File | Content |
|---|---|
| [HowToSetup.md](HowToSetup.md) | Local development, configuration, database, production deployment, backups, upgrades, troubleshooting |
| [docs/HANDOVER.md](docs/HANDOVER.md) | Runbook for delivering it to a company: trial install, delivery day, acceptance script, roles, upkeep, hand-over list |
| [.env.example](.env.example) | Every setting with comments and safe placeholders |
| [docs/metrics.md](docs/metrics.md) | Definition, formula, source tables and screens for every number |
| [docs/copilot/SETUP.md](docs/copilot/SETUP.md) | Procurement Copilot: AWS and Pinecone setup, least-privilege IAM, budget alert, smoke check, operation. Also in that folder: [ARCHITECTURE.md](docs/copilot/ARCHITECTURE.md), [TECH_AUDIT.md](docs/copilot/TECH_AUDIT.md), [EVAL.md](docs/copilot/EVAL.md) and [ADR-001](docs/copilot/ADR-001-copilot-architecture.md) |
| [docs/sizing.md](docs/sizing.md) | Server sizing, monthly cost ranges, storage growth |
| [AGENTS.md](AGENTS.md) | Build, test and convention guide for contributors and automated tools |
| [CHANGELOG.md](CHANGELOG.md) | Release notes |
| [docs/limits-and-decisions.md](docs/limits-and-decisions.md) | Known limits, decisions that belong to the owner, what has not been verified |

## Licence

The intended model is a one-time licence with source code included, but **no `LICENSE` file exists in this repository
yet**, so no licence is granted by this repository as it stands. Add the licence text you intend to ship before
distributing the code, and update this section to match. All design, text and names in the project are original.
