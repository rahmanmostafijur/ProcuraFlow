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
| 1 plan and ADR | plan written, ADR next |
| 2 to 10 | not started |

## Blockers

None so far.
