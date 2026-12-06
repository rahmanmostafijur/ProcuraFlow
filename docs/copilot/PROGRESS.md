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
- The LangGraph checkpoint tables are created by the library's own `setup()`, not by an Alembic migration, because the
  library versions them itself. They are prepared when the application starts (second session, below), not on first use.
- On Windows the agent needs the selector event loop (psycopg async); the checkpointer refuses with a clear log message
  on the proactor loop. Linux and Docker are unaffected. Not verified: running the dev server on Windows with the agent.

- The recommendation's saving (estimate minus recommended total) is defined once in
  `metrics_service.recommendation_saving` and listed in `docs/metrics.md`, as the repository rules require.

## Blockers

None stopped the work. Things that could not be done in this build, by design or by environment:

- No real AWS or Pinecone call was made (forbidden by the brief), so the Bedrock and Pinecone adapters, the smoke
  check and `--provider configured` evaluation are untested against the real services.
- Docker could not be started in the first session, so the container image and `deploy/` were not exercised then. The second
  session could, and did (below).

## Second session (2026-12-06, later): finishing everything that needs no real AWS or Pinecone account

### Environment

- Docker worked. Tests ran against `postgres:16-alpine` (container `pf-audit-pg`, `127.0.0.1:55432`), the documented
  PostgreSQL 16 setup, so the full-suite figures in `REPORT.md` are on 16, not 18.
- No real AWS or Pinecone call was made, no credential file was read, and `copilot_smoke` was not run.

### Done, each with tests written first

| Item | Result |
|---|---|
| Technology audit | `TECH_AUDIT.md`. One real defect found and fixed: the Bedrock adapter ignored `max_output_tokens`. Real LangChain-AWS and Pinecone SDK classes now run against a stubbed AWS client and a local imitation of Pinecone (`test_copilot_sdk_wire.py`). |
| Atomic rate limits | A per-person advisory lock, then a reserved usage row; concurrency tests (`test_copilot_limits.py`). The old check-then-record function was removed. |
| Upload limit cannot be evaded | Counted from the audit log, so delete and re-upload does not return the allowance. |
| PDF parsing | In a child process with a time and size limit, killed on timeout, never blocking the event loop; a refused file is `failed` with a retryable reason (`test_copilot_pdf_isolation.py`). New setting `COPILOT_PDF_TIMEOUT_SECONDS`. |
| Indexing heartbeat | Every 15 s while indexing; stale after 2 minutes; a taken-over job stops (`test_copilot_heartbeat.py`). No new column and no migration: the heartbeat uses `updated_at`. |
| Checkpoint pruning | `python -m app.cli.copilot_maintenance`, bounded, never a run awaiting a decision; also requeues stalled documents (`test_copilot_maintenance.py`). New setting `COPILOT_CHECKPOINT_RETENTION_DAYS`. |
| Evaluation banner | Offline output starts with `NOT A REAL RESULT: fake providers`; `EVAL.md` says how to run it for real. |
| Browser QA | `QA.md` and `docs/copilot/screens/`. It found a real start-up deadlock (first agent request never answered), fixed by preparing the checkpoint tables at start-up and bounding the open to 30 s (`test_copilot_checkpointer_startup.py`), and three front-end defects, fixed with tests. |
| Neon URL handling | Pooled and direct Neon-style URLs reach psycopg the same way, and the checkpointer opens from a URL with libpq-style parameters (`test_copilot_agent.py`). A live Neon connection was **not** made. |
| Docker | The backend image builds and runs under Compose with `COPILOT_ENABLED=false` on PostgreSQL 16.4: `/health`, `/api/health` and `/api/ready` answer 200, migrations apply to head `b7d2f4a6c8e0`, and no checkpoint tables exist, so nothing of the Copilot is touched. The same image also ran with the Copilot on and fake providers for the browser QA. |

### Decisions

- The full backend suite was started early, before the last documentation and front-end changes; later code changes were
  tested on their own files. `REPORT.md` says which commit the full run covers.
- The heartbeat reuses `updated_at` rather than adding a column, to keep to "migrations only add" with nothing new to add.
- The upload limit is counted from the audit log rather than from the table of documents, because a delete removes the
  row but the audit entry stays.

### Not done or not verified

- Anything that needs real AWS or Pinecone (see `REPORT.md`).
- The `caddy` and frontend image of the Compose stack was not built in this session unless `REPORT.md` says otherwise.
- The agent in the Windows development server, and a live Neon connection.
- 22 of the 29 final QA screenshots were checked only by the automated scan (`QA.md`).

### Reviews of the finished branch (second session)

A security review of the whole branch and a correctness review of this session's backend changes were run by separate
reviewers who could read the code but not run it. Neither found a critical or high issue. What they found, and what was
done (each fix with a test written first):

| Finding | Outcome |
|---|---|
| PDF reads shared the application's thread pool, so a few hostile files could stall file storage | Fixed: a pool of two threads of their own (`test_only_a_few_pdfs_are_read_at_once_...`) |
| The PDF child inherited the server's environment, with every secret | Fixed: a minimal environment (`test_the_child_process_gets_none_of_the_servers_secrets`) |
| Any `copilot:agent` holder who could see a request could reject someone else's recommendation | Fixed in the API and the screen: starter or `po:create` only (`test_someone_who_neither_started_the_run_nor_can_create_orders_cannot_reject_it`, two panel tests) |
| A document that died on its fifth attempt stayed "indexing" with no Retry | Fixed: maintenance closes it as failed with a reason; a document deleted mid-pass no longer aborts the pass |
| A double click at the last allowance answered 429 instead of showing the open run | Fixed (`test_a_second_start_that_loses_the_race_at_the_last_allowance_...`) |
| During a database outage every agent request waited for its own 30 s attempt behind a lock | Fixed: 503 at once for 5 s after a failure (`test_after_a_failed_open_the_next_requests_answer_503_at_once_...`) |
| The heartbeat's clean-up could swallow a cancellation aimed at the job | Fixed (one line; the heartbeat tests still pass) |
| Killing a timed-out PDF worker might leave the real interpreter running on Windows | Checked, not reproduced: on this Windows host and Python 3.12 venv, ending the launcher also ended the real `python.exe`. Production is Linux, where there is no launcher. Not otherwise tested on other Windows setups |

Reviewed and left as they are, with the reason:

- `copilot:agent` shows contract prices and budget that other permissions normally gate. The procurement manager holds
  both; the purchasing officer holds `budget:read` but not `catalog:manage`, so the officer sees contract prices through
  a run that the catalog screens would not show. That is what the feature is for, so it is documented in `SETUP.md`
  rather than coupled to another permission; whether to tighten it is the owner's decision.
- A document's visibility defaults to "everyone who may use the Copilot" because the screen offers it as the default
  choice; documented.
- The model's explanation can repeat a claim from a supplier's own uploaded document ("30-day terms [1]"). It cannot
  change the orders, which are computed in code and re-checked at approval, and the screen labels the text as written by
  the language model from the figures and cited documents.
- Unexpected exceptions are logged with a traceback, which for a programming error may contain values; provider errors
  are reduced to a code before they are logged.
- The orders and the run's record of them are committed separately; a crash between the two leaves the run approved
  without its order list while the audit trail holds the ids.
- A cancelled open of the checkpointer could leave a half-built index from LangGraph's migration (slower checkpoint
  reads, not wrong answers). Not seen; noted for anyone diagnosing slow reads.
- `pip-audit` and `npm audit --omit=dev` were run by me afterwards: clean (the reviewers did not run them).
