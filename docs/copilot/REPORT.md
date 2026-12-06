# Procurement Copilot: final report

Branch `feat/procurement-copilot`, cut from `main` at 13f71f2. Nothing was pushed, merged or deployed. The Copilot is
off by default: with `COPILOT_ENABLED` unset the application behaves as before and loads none of the new libraries.

This report separates what was run (with the command or the test that proves it) from what was not. Where a statement
has no evidence behind it, it is written as "not verified".

## What works

| Area | What it does |
|---|---|
| Settings and providers | Every `COPILOT_*` setting comes from the environment, is validated when the Copilot is on, and is listed in `.env.example`. `ChatModel`, `EmbeddingModel` and `VectorStore` are interfaces with real adapters (Bedrock through `langchain-aws`, Pinecone through its own client) and deterministic fakes. The factory refuses real providers in demo mode and answers 404 when the Copilot is off. |
| Documents | Upload of PDF or plain text (type from the content, size and page caps), page-tagged chunks, idempotent by SHA-256, indexing after the response, retry of a failed or abandoned document, delete removes the vectors first. Visibility is one of public, `po:approve`, `finance:manage` or `supplier:write`, and a supplier can be attached. |
| Questions | `POST /copilot/ask` retrieves with the caller's access values, re-checks every hit against its database row, answers only from the cited passages and says it does not know when nothing clears the relevance floor. Citations name the document and page. Supplier-portal accounts cannot reach any Copilot route. |
| Purchasing agent | A LangGraph graph persisted in PostgreSQL: gather facts, write an explanation, wait for a person, create orders. The recommendation (cheapest current contract price per line, tie-breaks, budget verdict, saving) is computed in code from the database as `Decimal`; the model only writes the explanation, and its text is discarded unless it cites a real source and states only figures that exist. Approving needs `po:create`, someone other than the person who started the run, and an unchanged recommendation (fingerprint check, 409 otherwise). The only write is the existing `convert_request`, which creates DRAFT purchase orders. A second approval gets 409. |
| Safety | Document text is cleaned, fenced and treated as data. Rate limits per user, bounded retries and timeouts on every provider call, a usage log without document text or personal data, an audit row for every write. Every Copilot write is blocked in demo mode. |
| Screens | A Copilot page (ask with citations, upload and manage documents) and a recommendation panel on an approved request (orders, figures, budget verdict, cited sources, approve and reject). Both use the existing design system. The sidebar item appears only when the Copilot is on and the person may use it. |
| Evaluation | Seven invented contracts, 50 questions with expected document and page (10 unanswerable) and `python -m app.cli.copilot_eval`, which measures hit rate, reciprocal rank, abstention, latency and cost. |
| Smoke check | `python -m app.cli.copilot_smoke` checks a real Bedrock and Pinecone setup with two invented sentences, shows an estimate and asks for a typed `yes` before building any client. |
| Documentation | `README.md`, `HowToSetup.md`, `.env.example`, `CHANGELOG.md` (Unreleased), `docs/copilot/SETUP.md` (step by step: budget alert first, least-privilege IAM, models, index, configuration, smoke check, operation), `docs/metrics.md` (the saving metric), `PLAN.md`, `ADR-001`, `PROGRESS.md`. |

## Evidence

Run on a throwaway PostgreSQL 18.4 cluster at `127.0.0.1:55433` (Docker could not be started; the documented setup is
PostgreSQL 16, so results on 18.4 are not a claim about 16).

| Check | Result |
|---|---|
| Backend full suite (`python -m pytest -q`, one process) | one run of the whole suite (72 min 33 s): **1,643 passed, 2 failed**. The two failures were the supplier and sign-in sweeps in `test_portal_isolation.py`, which expected 401 from Copilot routes that answer 404 while the Copilot is off. I changed those two tests to run with the Copilot switched on, so its routes are now swept too, and re-ran that file: 11 passed. The whole suite was not run a second time, so there is no single fully green run; the only change after the full run was that test file |
| Backend `ruff check .`, `ruff format --check .` | clean |
| Backend `mypy` (strict) | clean, 369 source files |
| `pip-audit -r requirements.txt` | no known vulnerabilities |
| Frontend `npm test` | 76 files, 477 tests passed |
| Frontend `typecheck`, `lint`, `format:check`, `build` | clean (`check:contrast` ran earlier on the same tokens, no colour changed since) |
| `npm audit --omit=dev` | 0 vulnerabilities |
| Offline evaluation and smoke tests | The scripts, their guards and their refusals are tested against fakes (`test_copilot_eval.py`, `test_copilot_smoke.py`). |
| Migration | One additive migration (`b7d2f4a6c8e0`), with a downgrade covered by the existing round-trip test. |

Three review passes ran on the finished branch (a security review, a Python correctness review and a React review).
Their findings were fixed, each with a test written first, and are in the commit list below. The ones that mattered:

- The agent could not open its checkpointer on any provider URL carrying `ssl=` (every Neon URL): fixed and tested.
- Pinecone throttling and 5xx errors were never retried because the adapter read the wrong attribute: fixed, and the test
  now uses the SDK's real exception classes.
- A failed agent run, or two starts at the same moment, crashed on expired objects and left the run "running" for good,
  blocking its request: fixed, and a run still "running" after ten minutes is expired when a new one is started.
- A partly ordered request got a recommendation that included lines already ordered, so approval failed every time:
  fixed.
- Permission checks now run before any provider, storage or checkpointer is built, so a caller who is not allowed never
  makes the server open one.
- Re-uploading a known file with different visibility is refused (409) instead of silently keeping the old visibility.
- An approval whose orders were committed before a later failure now reports and records them.
- On the screens: the request page stayed stale after an approval (wrong query key), the buttons re-enabled before the
  refetch, and the query cache survived a logout.

## What is not verified

- **Nothing was run against real AWS or Pinecone.** The brief forbade it. The Bedrock and Pinecone adapters, the real
  clients' timeouts and throttling behaviour, the IAM policy in `SETUP.md`, the smoke check and
  `copilot_eval --provider configured` have never run for real. Whether Pinecone answers 404 when deleting ids in a
  namespace that does not exist yet is also unknown; ingestion deletes stale ids before its first upsert.
- **No retrieval accuracy figure exists.** The evaluation was run only with the fake hashing embedding, to prove the
  script works. Its numbers describe the fake, not a model, and are deliberately not quoted here.
- **The screens were never looked at in a browser**: not at 375 px, not on desktop, not in light and dark. They were
  tested with Testing Library, type-checked, linted and built.
- **Windows dev server with the agent is not verified.** `AsyncPostgresSaver` needs the selector event loop; the tests
  set it, and the checkpointer refuses with a clear message on the default Windows loop. Linux and Docker are unaffected.
- **The container image, `deploy/` and a PgBouncer pooler were not exercised** with the new dependencies. Docker could
  not be started.
- **Production behaviour of the checkpoint tables**: they are created by the library's own `setup()` using the
  application's database user. Whether a locked-down production role may do that is not verified.

## Known limits (found in review, not fixed)

These are real, they are small, and each needs a decision rather than a patch:

- The per-user rate limits count usage rows before the provider call and write the row afterwards, so many requests sent
  at the same instant can pass. A failed agent run records no usage row.
- The upload limit counts existing document rows, so uploading and deleting repeatedly is not limited; retries are
  limited only to five attempts per document. Only holders of `copilot:documents` (the administrator by default) can do
  either.
- PDF text extraction has size, page and character caps but no time limit.
- The 15-minute window after which an indexing document may be retried has no heartbeat; a very large document that is
  still being indexed could be retried or deleted.
- Vectors above a retried document's new chunk count can be orphaned if the clean-up delete fails; they are never shown
  (every hit is re-checked against the database) but they cost storage.
- A model-written explanation is checked for figures and citations, not for tone: a hostile document could still add
  misleading wording to the text an approver reads. The screen says whether the text came from the model or a template.
- LangGraph checkpoint rows of finished runs are never pruned.

## Decisions

- No `langchain-pinecone` (it pulls OpenAI libraries) and no `langchain-community` (it conflicts with the pinned
  SQLAlchemy); the Pinecone client is wrapped directly and PDFs are read with `pypdf`. Pins and reasons are in
  `PROGRESS.md`.
- The agent retrieves only public documents of the suppliers it chose, because a run is read by two people whose
  visibility can differ.
- A recommendation with open issues (a line without a product, no supplier) can only be rejected.
- The saving figure lives in `metrics_service.recommendation_saving` and `docs/metrics.md`, as the repository rules
  require.
- The checkpoint tables are created by the library, not by Alembic, because the library versions them itself.
- A run still `running` after ten minutes is treated as orphaned and expired when a new run is started.

## What the owner must do next

1. Read `docs/copilot/SETUP.md` and do step 1 first: the AWS budget alert, before anything that spends money.
2. Create the least-privilege identity, enable the two Bedrock models, create the Pinecone index with the same
   dimension as `COPILOT_EMBEDDING_DIMENSION`, set the four required settings and the three `COPILOT_PRICE_*` values.
3. Run `python -m app.cli.copilot_smoke` once, yourself, and read every line. If a step fails, `SETUP.md` section 9 lists
   the usual causes.
4. Optionally run `python -m app.cli.copilot_eval --provider configured` on your own model to get real retrieval
   numbers, and decide the relevance floor from them.
5. Look at the Copilot page and the request panel in a browser, at phone width and desktop, light and dark.
6. Decide on the known limits above, in particular the concurrent rate limit if the Copilot will be public to many
   users.
7. Review the branch and merge it yourself; nothing was pushed.

## Commits

- `56bc030` docs: plan and architecture decision record for the Procurement Copilot
- `2008eba` feat: add Copilot settings that are off by default and validated when enabled
- `b55aceb` feat: add the Copilot provider interfaces, deterministic fakes and a retry wrapper
- `1d33246` feat: add the Copilot tables (documents, usage log, agent runs)
- `a721256` feat: add the copilot:ask, copilot:documents and copilot:agent permissions
- `039673d` feat: add the Bedrock and Pinecone adapters and the provider factory
- `8efb595` chore: pin the Copilot libraries and raise pydantic to 2.10.6
- `69ea616` feat: read PDF and text files into page-tagged chunks for the Copilot
- `724a6e7` feat: clean and fence untrusted text and validate citations
- `75c9f8e` feat: add document visibility rules and the Copilot usage log with rate limits
- `9332d15` feat: add Copilot document services that index files into the vector store
- `1c2e5c2` feat: add the Copilot documents API
- `9acdd7f` test: cover the Copilot documents API with fake providers
- `c408299` feat: block every Copilot write in demo mode
- `d5d5115` feat: answer questions from the indexed documents with citations
- `e237d16` test: cover Copilot question answering
- `436c098` perf: load pypdf and the LangChain splitters only when a document is indexed
- `a05f4d7` feat: compute the purchasing agent's recommendation in code
- `0208b5f` feat: add the purchasing agent graph with a PostgreSQL checkpointer
- `73564bc` feat: add the agent approval API and the Copilot status endpoint
- `775b30a` test: cover the Copilot status endpoint and the lazy library imports
- `7e26d3a` feat: add the Copilot page for asking questions and managing documents
- `f9d4aaf` feat: show the purchasing recommendation on an approved request
- `186b8be` refactor: move the test PDF builder into the app so the evaluation can reuse it
- `f245e0e` feat: add a retrieval evaluation with invented contracts and 50 questions
- `752fe5b` refactor: share the real-services guard between the Copilot commands
- `6025724` feat: add a smoke check for the real Bedrock and Pinecone setup
- `a03e819` fix: show the provider's own safe error text in the smoke check
- `51ec8a9` fix: log a provider error's safe message so an operator can diagnose it
- `57dbece` refactor: define the recommendation saving once in the metrics service
- `1966c2e` docs: list the Copilot settings in .env.example, switched off
- `4be7183` docs: add step-by-step AWS and Pinecone setup for the Copilot
- `0b47dab` docs: describe the Copilot in the README, setup guide and changelog
- `8b898b9` docs: bring the Copilot progress log up to date
- `f722443` fix: refresh the request after an approval, clear the cache on logout and tighten the Copilot screens
- `ef6a623` fix: give psycopg sslmode so the agent opens its checkpointer on a Neon URL
- `c725323` fix: read the Pinecone client's status_code so throttling and server errors are retried
- `83ed463` test: cover a provider URL with ssl reaching psycopg as sslmode
- `7a69210` fix: a failed or orphaned agent run no longer blocks its request
- `655bc20` fix: recommend only the lines of a request that are not yet ordered
- `2114060` fix: check the Copilot permission before building providers, storage or the checkpointer
- `ed4100b` fix: refuse a known file uploaded with other visibility and let a stale pending document be retried
- `7b84940` fix: report orders that were committed before a later failure, free the connection while a question is answered, health-check the checkpointer pool
- `2741f66` refactor: split the agent service into rules, read model and graph runner
- `a55b123` test: sweep the Copilot routes in the supplier and sign-in isolation checks
- the commit that adds this report and `backend/tests/test_copilot_docs.py`

Nothing was pushed, merged or deployed. No real AWS or Pinecone call was made, `~/.aws` and every credential were left
unread, and no test was deleted, skipped or weakened to get a green run.
