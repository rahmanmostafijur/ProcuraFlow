# Procurement Copilot: plan

Status and blockers are in `PROGRESS.md`; the final account of what was built and verified is `REPORT.md`; the
architecture decisions are in `ADR-001-copilot-architecture.md`.

## What it is

Two features behind one switch, off by default:

1. **Document Q&A with citations.** Staff upload PDF and text files (supplier contracts, price lists, policies). A
   question is answered only from retrieved passages, each answer cites document and page, and when retrieval is weak the
   Copilot says it does not know instead of answering.
2. **A purchasing agent with a human gate.** For an *approved* purchase request the agent gathers catalog and contract
   prices, suppliers and the budget position from the existing services, proposes the supplier for each line and why,
   then **stops and waits for a person**. Only an approval creates a **draft** purchase order, through the existing
   request-to-order conversion. The agent never approves, orders or pays.

With `COPILOT_ENABLED` unset the application behaves as before: the routes answer 404, no provider is built and no
Copilot library is imported at start-up.

## Principles

- **The model writes prose, code decides.** Supplier choice, prices, quantities, totals and budget figures are computed
  in Python from the database as `Decimal`. The model gets those facts and writes the explanation. It has no tools and
  its text is never parsed for numbers or actions.
- **Document text is untrusted data.** It is cleaned, fenced and labelled as data in every prompt. At worst a document
  produces a wrong sentence in an answer; no tool or approval exists on that path. Tests use malicious documents.
- **Access follows the signed-in user.** Retrieval is filtered by visibility in the vector query and checked again
  against the database. Supplier-portal accounts have no access. A record outside the caller's scope answers 404.
- **Every write is audited,** approvals keep separation of duties and are safe against double submission.
- **Offline by default.** All tests use deterministic fakes. No test, script or default configuration calls AWS or
  Pinecone; only `copilot_smoke`, run by a person after confirming a cost estimate, does.
- **Cost is bounded:** timeouts, bounded retries, per-user rate limits, a usage log (tokens, latency, estimated cost,
  never document text or personal data).

## Layout (backend)

| Path | Content |
|---|---|
| `app/copilot/interfaces.py` | the three small interfaces (chat model, embeddings, vector store) and result types |
| `app/copilot/fakes.py` | deterministic fakes used by every test |
| `app/copilot/bedrock.py`, `pinecone_store.py` | the real implementations |
| `app/copilot/providers.py` | builds providers from settings; refuses real ones in demo mode |
| `app/copilot/namespace.py` | the one function that names the Pinecone namespace |
| `app/copilot/loaders.py`, `text.py` | PDF/text to LangChain documents and chunks; cleaning and fencing untrusted text |
| `app/copilot/agent/` | LangGraph graph, deterministic fact gathering and recommendation |
| `app/copilot/checkpointer.py` | PostgreSQL checkpoint store lifecycle |
| `app/services/copilot_*.py` | documents, ingestion, Q&A, usage and rate limits, agent runs |
| `app/routers/copilot_*.py` | HTTP layer |
| `app/cli/copilot_eval.py`, `copilot_smoke.py` | evaluation and real-service smoke test |

## Data model (the migration only adds)

- `copilot_documents`: file, content hash (unique), optional supplier, visibility, ingestion status (`pending`,
  `indexing`, `ready`, `failed`), attempts, page and chunk counts, a short safe error text.
- `copilot_agent_runs`: request, creator, status (`running`, `awaiting_approval`, `approved`, `rejected`, `failed`),
  LangGraph thread id, the recommendation (JSON, amounts as strings), the decision and the orders created. One open run
  per request (partial unique index).
- `copilot_usage`: one row per provider call: user, kind, model, tokens, latency, estimated cost.
- The LangGraph checkpoint tables come from the library's own `setup()` (see the ADR).

## Permissions (new codes in `app/core/permissions.py`)

| Code | Grants | Roles |
|---|---|---|
| `copilot:ask` | ask questions; see the documents you may read | admin, procurement manager, purchasing officer, finance |
| `copilot:documents` | upload, delete, re-index; see every document | admin, procurement manager |
| `copilot:agent` | start, view and reject runs; approving also needs `po:create` | admin, procurement manager, purchasing officer |

Approving also requires: not being the person who started the run, being able to see the purchase request, holding
`po:create`. Supplier accounts never pass `get_current_user`, so they reach none of it.

## Work order

| Step | Content |
|---|---|
| 1 | this plan, the ADR |
| 2 | interfaces, settings, migration, fakes |
| 3 | ingestion |
| 4 | Q&A API |
| 5 | agent and approval API |
| 6 | frontend |
| 7 | evaluation set and script |
| 8 | smoke script (written, never run) |
| 9 | README, HowToSetup, `.env.example`, CHANGELOG, `SETUP.md` |
| 10 | all checks, full backend suite, report |

## Out of scope

Multi-tenancy (one namespace function keeps the door open), streaming, conversation memory, any agent action other than
the gated draft purchase order, re-ranking, OCR (a PDF without a text layer is reported and not indexed).
