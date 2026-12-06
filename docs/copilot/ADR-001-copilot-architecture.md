# ADR-001: Procurement Copilot architecture

Date: 2026-12-06. Status: accepted for implementation on `feat/procurement-copilot`; not yet reviewed by the owner.

## Context

ProcuraFlow is a single-company, self-hosted procure-to-pay application (FastAPI, SQLAlchemy 2, PostgreSQL). The owner
wants questions answered from supplier contracts with citations, and an agent that prepares purchase orders, using
LangChain, LangGraph, AWS Bedrock and Pinecone. The application's rules do not change: money is `Decimal`, one place
defines each metric, every endpoint is permission- and scope-checked, every write is audited, approvals keep separation
of duties, and nothing may weaken those checks.

## Decisions

1. **Three small interfaces, real and fake implementations.** `ChatModel`, `EmbeddingModel` and `VectorStore` are
   protocols in `app/copilot/interfaces.py`. Real: Bedrock through `langchain-aws` and Pinecone. Fake: deterministic,
   in memory. Every test uses the fakes, so the suite spends nothing and needs no credentials. Model ids, region
   (default `us-east-1`), index name and embedding dimension are settings.
2. **Off by default and cheap to leave off.** `COPILOT_ENABLED=false` means the routes answer 404 and no provider or
   Copilot library is imported at start-up. The fake provider is accepted only in development and test.
3. **The model writes prose; code decides.** The agent selects suppliers and computes all amounts, totals and budget
   results in Python from database rows. The model receives the finished facts and writes the explanation, which is
   stored as text and labelled as AI-written. No model output is parsed for a number, an id or an action. The model has
   no tools. This is the main defence against prompt injection: there is nothing for injected text to call.
4. **Untrusted text is fenced.** Document passages are stripped of control characters, any fence markers they contain
   are neutralised, and they are placed inside numbered, labelled data blocks. The system prompt says the blocks are
   data. Answers may cite only the numbered blocks that were supplied; other markers are removed.
5. **Visibility.** A document has an optional required permission, fixed at upload. Retrieval filters by the caller's
   permissions in the vector query, then re-checks each hit against the database, so a deleted document or a stale
   index entry is never shown. Managers can see all documents. Supplier-portal accounts are refused by
   `get_current_user` and so never reach any route.
6. **Idempotent ingestion keyed by content hash.** A unique hash means the same file is stored and embedded once.
   Vector ids are `<document id>:<chunk>`; deletion is by id because Pinecone serverless cannot delete by metadata
   filter. Failures set `failed` with a short safe reason and can be retried; a retry replaces the vectors.
7. **One function names the namespace** (`app/copilot/namespace.py`). Single organisation today; per-tenant names can be
   added there without touching callers.
8. **LangGraph with PostgreSQL checkpoints.** The agent graph is `gather -> retrieve -> propose -> await_approval ->
   execute`. `await_approval` calls `interrupt`; the state is saved by `AsyncPostgresSaver` in the application's own
   database and survives a restart. The checkpointer is a separate psycopg 3 connection pool (the application keeps
   asyncpg). Its tables come from the library's own `setup()`, run once at start-up when the feature is enabled, rather
   than from Alembic: the library versions that schema itself and a copy in our migrations could drift from it. This is
   the one place where schema is not in `alembic/versions`; it adds tables only.
9. **Approval is a database fact, not a graph fact.** `copilot_agent_runs` holds the status. Approval locks the row,
   requires `awaiting_approval`, enforces separation of duties (the approver is not the person who started the run) and
   `po:create`, re-gathers the facts and refuses a recommendation whose prices or budget have drifted, resumes the graph
   and calls the existing `convert_request` in the same transaction as the status change. A second submission finds the
   run already decided and gets 409. The draft purchase order then goes through the normal approval rules.
10. **Cost control.** Per-call timeout and a bounded retry count, per-user hourly and daily limits counted from the
    usage table (shared by all instances), a hard cap on question length, passages and output tokens, and one usage row
    per call with tokens, latency and estimated cost. Prices for the estimate are settings; unset means "not estimated".
11. **Demo mode.** While `DEMO_MODE` is on, the Copilot routes that could reach a provider are blocked by the demo guard
    for everyone, and the provider factory refuses to build real providers. No demo visitor can cause a real call.
12. **Libraries.** `langchain-pinecone` is not used (it drags in the OpenAI SDK, unused with Bedrock) and neither is
    `langchain-community` (conflicts with the pinned SQLAlchemy); the Pinecone client and `pypdf` are used directly and
    their output is wrapped in LangChain `Document` objects. `pydantic` moves from 2.10.3 to 2.10.6, which
    `langchain-aws` requires.

## Consequences

- Answer quality depends on the real embedding and chat models, which this build cannot measure. The evaluation script
  exists so the owner can measure retrieval on real services; offline runs only prove the script works.
- A stale price between recommendation and approval makes the approval fail with a clear message instead of ordering at
  an old price; the user starts a new run.
- Running the agent needs the psycopg 3 driver and, on Windows development machines, the selector event loop.
- Scanned PDFs without a text layer are not searchable until OCR exists.
- The agent can only be started for approved purchase requests, because the existing conversion requires that status.

## Rejected alternatives

- Letting the model call tools (look up prices, convert the request): it would put injected text one step from an
  action, and the numbers would come from the model.
- Storing the whole run state in our own table and skipping LangGraph checkpoints: loses the library's
  interrupt-and-resume guarantee that we would then have to rebuild.
- A homemade checkpointer on SQLAlchemy: more code to maintain than a pinned library and a second connection pool.
