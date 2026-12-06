# Procurement Copilot: progress log

Running notes written while building. `REPORT.md` is the final account. Nothing here is a claim of verification unless
it names the command that was run.

## Environment used for this build

- Docker Desktop could not be started from the build session, and the PostgreSQL 18 service on 127.0.0.1:5432 refused
  the project's default password (its credentials were not looked for). Tests therefore ran against a **throwaway
  PostgreSQL 18 cluster** made with the installed `initdb` in a scratch directory, listening on `127.0.0.1:55433`
  (databases `procuraflow_test`, `procuraflow`; user and password `procuraflow`).
  `TEST_DATABASE_URL=postgresql+asyncpg://procuraflow:procuraflow@127.0.0.1:55433/procuraflow_test`.
  The documented setup (PostgreSQL 16 container on 55432) was not used; results on PostgreSQL 18.4 are not a claim
  about 16.
- Baseline before any change: `tests/test_supplier_documents.py` and `tests/test_migrations.py`, 25 passed.

## Dependency decisions (checked on PyPI, 2026-12-06)

| Package | Pin | Why |
|---|---|---|
| `langchain-core` | 1.9.1 | `Document`, `Embeddings`, chat model base classes |
| `langchain-aws` | 1.10.0 | `ChatBedrockConverse`, `BedrockEmbeddings`; needs `pydantic>=2.10.6` |
| `langchain-text-splitters` | 1.2.0 | chunking |
| `langgraph` | 1.2.25 | agent graph, `interrupt`, `Command`, runtime context |
| `langgraph-checkpoint-postgres` | 3.2.1 | `AsyncPostgresSaver` (psycopg 3 with psycopg-pool) |
| `psycopg[binary,pool]` | 3.3.9 | driver for the checkpointer only (the app keeps asyncpg) |
| `pinecone` | 10.3.0 | official client, used directly |
| `pypdf` | 7.2.0 | PDF text, wrapped in LangChain `Document` objects |
| `pydantic` | 2.10.3 to 2.10.6 | smallest bump that satisfies langchain-aws |

- `langchain-pinecone` was not used: it pulls `langchain-openai`, `openai` and `tiktoken`, which a Bedrock-based
  product has no use for. The Pinecone client is wrapped directly behind the `VectorStore` interface.
- `langchain-community` was not used: it conflicts with the pinned `sqlalchemy==2.0.36`. PDF pages are read with
  `pypdf` and wrapped in LangChain `Document` objects instead.

## Gotchas found

- `AsyncPostgresSaver` (psycopg async) does not work on the Windows default `ProactorEventLoop` (pool timeout); it
  works on the selector loop. Tests set `WindowsSelectorEventLoopPolicy` on Windows; Linux is unaffected. A spike
  script showed interrupt, restart with a new graph object and resume all working on the selector loop.
- The real Bedrock classes build a boto3 client in their validators and would read the default credential chain. Tests
  never construct them: adapters take an injected model and the factory is tested with the classes replaced by stubs.
- Pinecone serverless cannot delete by metadata filter: vector ids are `<document id>:<chunk index>` and deletion is by
  id, using the chunk count stored on the document.
- Hooks in this setup ask for a short fact statement before the first Bash call, before creating a file and before a
  destructive command.

## Status

| Step | State |
|---|---|
| 1 plan and ADR | done |
| 2 interfaces, settings, migration, fakes | done, tests pass |
| 3 ingestion (documents API) | done, 35 tests pass |
| 4 question answering API | done, 46 tests pass |
| 5 agent and approval API | done, 41 agent tests and 10 status tests pass |
| 6 frontend | done; unit tests, typecheck, lint, build pass; not looked at in a browser |
| 7 evaluation | done; script proven offline only, no accuracy figures exist |
| 8 smoke script | done; never run against real services |
| 9 docs | done (README, HowToSetup, .env.example, CHANGELOG, SETUP.md) |
| 10 full checks | done; results and the one caveat about the full run are in REPORT.md |

## Decisions made while building

- The agent's retrieval only reads public documents of the chosen suppliers, because the run is read by more than
  one person (the person who started it and the person who approves it) and their visibility can differ.
- A recommendation with open issues (a line without a product, no supplier for a line) cannot be approved; it can only
  be rejected, which frees the request for a new run.
- Approval re-derives the recommendation from the database and compares a fingerprint (suppliers, lines, quantities,
  prices, budget verdict). If it differs the run is marked failed and the approver gets 409. The budget amounts are not
  in the fingerprint, only the verdict, so ordinary spending elsewhere does not invalidate a run.
- The model's explanation is shown only if it cites a real source and states no figure outside the recommendation
  (prices, quantities, totals, lead times, budget amounts) or the cited sources; otherwise a template is shown. A model
  outage never blocks a recommendation.
- LangGraph and the document loaders are imported on first use. They cost about two seconds and one second of start-up
  time, which an installation with the Copilot off should not pay.
- The LangGraph checkpoint tables are created by the library's own `setup()` the first time the agent runs, not by an
  Alembic migration, because the library versions them itself.
- On Windows the agent needs the selector event loop (psycopg async); the checkpointer refuses with a clear log message
  on the proactor loop. Linux and Docker are unaffected. Not verified: running the dev server on Windows with the agent.

- The recommendation's saving (estimate minus recommended total) is defined once in
  `metrics_service.recommendation_saving` and listed in `docs/metrics.md`, as the repository rules require.

## Blockers

None stopped the work. Things that could not be done in this build, by design or by environment:

- No real AWS or Pinecone call was made (forbidden by the brief), so the Bedrock and Pinecone adapters, the smoke
  check and `--provider configured` evaluation are untested against the real services.
- Docker could not be started, so the container image and `deploy/` were not exercised with the new dependencies.
