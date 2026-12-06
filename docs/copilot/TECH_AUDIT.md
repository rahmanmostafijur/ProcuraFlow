# Technology audit: where each technology is used, and what has really been run

Written 2026-12-06 from the code on this branch. "Exercised" means a test in this repository runs it; the test is named
so it can be found. Nothing here was run against AWS or Pinecone: those two services have never been called.

## Summary

| Technology | Used for | Real code exercised | Real service exercised |
|---|---|---|---|
| RAG | Answering questions and explaining agent recommendations from uploaded contracts, with citations | Yes, the whole pipeline, with fake models | No |
| Pinecone | Vector storage and similarity search, filtered by who may read each passage | Yes, the real SDK against a server on 127.0.0.1 | No |
| LangChain | Document model and splitter for ingestion; the Bedrock chat and embedding classes | Yes, the real classes against a stubbed boto3 client | No |
| LangGraph | The purchasing agent: its steps, the human-approval interrupt, and saved state in PostgreSQL | Yes, with the real library and a real PostgreSQL | n/a |
| AWS Bedrock | The chat model (answers, explanations) and the embedding model | Only through LangChain's classes with a stubbed client | No |

None of the five is a name-only dependency, and none is unused where it should matter. One real defect was found and
fixed by this audit (under LangChain). Where the application deliberately does *not* use a library's higher-level
feature, that is listed under the heading with the reason.

## RAG

- **Where.** Ingestion: `copilot_ingestion_service.ingest_document` reads the stored file,
  `loaders.parse_document_isolated` turns it into page-tagged documents, `loaders.split_documents` makes chunks,
  `_write_vectors` embeds and upserts them. Retrieval: `copilot_qa_service.retrieve_passages` embeds the question,
  queries the vector store with the caller's access values, re-checks every hit against its database row
  (`_readable_documents`), and drops hits under the relevance floor. Generation: `copilot_qa_service.ask` builds a prompt
  with the passages fenced as data (`copilot/text.py`), calls the chat model, and `resolve_citations` keeps only an
  answer that cites a passage it was given; otherwise the answer is "not found", and when nothing is retrieved the model
  is not called at all. The agent reuses `retrieve_passages` in `agent/graph.write_explanation`.
- **What it does there.** Grounds answers in the company's own contracts, names document and page, and refuses to
  answer when nothing relevant exists.
- **Exercised.** The whole path runs in `test_copilot_documents.py`, `test_copilot_qa.py` and `test_copilot_agent.py`
  with a hashing embedding, an in-memory vector store and a scripted chat model: citations, abstention, visibility,
  hostile document text, provider outages. **Not verified:** retrieval quality with a real embedding model. No accuracy
  figure exists; `EVAL.md` says how to get one.
- **Deliberate choice.** Retrieval is the application's own code behind three small interfaces rather than a LangChain
  retriever or chain, because the access filter, the database re-check and the citation rule must be in one place that
  a test can pin down.

## Pinecone

- **Where.** `copilot/pinecone_store.py`: `PineconeVectorStore` (`upsert`, `query`, `delete`) and `build_vector_store`.
  It is the only code that imports `pinecone`. Vector ids are `<document id>:<chunk index>`; every vector carries an
  `access` value, and `query` sends it as a metadata filter, so visibility is enforced by the store and again by the
  database row.
- **What it does there.** Stores one vector per chunk with its text and page, answers nearest-neighbour queries
  inside a namespace, and deletes by id (serverless indexes cannot delete by metadata filter).
- **Exercised.** `test_copilot_sdk_wire.py` runs the real `AsyncIndex` from the Pinecone SDK against a small HTTP server
  on 127.0.0.1 that imitates the data-plane endpoints. It checks the request bodies on the wire (batched upserts, the
  `access` filter, namespace, `topK`, delete by id, the API key header), the unpacking of a match, and that the SDK's own
  400, 429 and 503 responses become permanent or transient errors without quoting the response, and that the retry
  wrapper recovers from a brief 503. `test_copilot_adapters.py` covers the adapter with a hand-written index.
- **Not verified.** Anything about the real service: that the index host lookup (`_look_up_host`, which calls
  `describe_index`) works, that the real service accepts these filters and metadata, its real throttling, and whether
  deleting ids in a namespace that does not exist yet returns 404.
- **Deliberate choice.** The official client is used directly, not `langchain-pinecone`, which pulls in OpenAI libraries
  a Bedrock product has no use for (`PROGRESS.md`, `ADR-001`).

## LangChain

- **Where.**
  - `copilot/loaders.py`: `langchain_core.documents.Document` carries page text with its page number, and
    `RecursiveCharacterTextSplitter` makes the chunks (`split_documents`). This is real logic: chunk size and overlap
    come from settings and each chunk keeps its page.
  - `copilot/bedrock.py`: `build_chat_model` creates `langchain_aws.ChatBedrockConverse` and `build_embedding_model`
    creates `langchain_aws.BedrockEmbeddings`. `BedrockChatModel.complete` calls `ainvoke` with
    `langchain_core.messages.SystemMessage` and `HumanMessage` and the per-call `max_tokens`; `BedrockEmbeddingModel`
    calls `aembed_documents` and `aembed_query`. Query embedding is the first step of retrieval, so LangChain is part
    of retrieval as well as ingestion.
- **What it does there.** Translates messages and parameters to the Bedrock Converse and InvokeModel APIs, reports
  token usage, and provides the document model and splitter. The application wraps these classes behind its own
  `ChatModel` and `EmbeddingModel` interfaces to add retries, timeouts, error translation and cost accounting.
- **Exercised.** `test_copilot_loaders.py` runs the real documents and splitter. `test_copilot_sdk_wire.py` runs the real
  `ChatBedrockConverse` and `BedrockEmbeddings` through `build_chat_model` and `build_embedding_model` against a stubbed
  boto3 client: system prompt, user message, `modelId`, temperature, per-call `maxTokens`, token usage, the embedding
  `dimensions` and a wrong-size vector, and throttling and access-denied errors. The stub means no credential was read.
- **Not verified.** That the real Bedrock service accepts the model ids and parameters chosen in the settings.
- **Defect found and fixed by this audit.** The chat adapter ignored its `max_output_tokens` argument, so the smoke
  check's small cap never reached the model. It is now passed on every call and tested.
- **Deliberate choice.** No LangChain chains, retrievers or agents: the retrieval path and the agent are the code
  described under RAG and LangGraph, because their rules need to be explicit.

## LangGraph

- **Where.** `copilot/agent/graph.py` builds a `StateGraph`: `gather` → `write_explanation` → `await_approval` →
  `create_orders`. `await_approval` calls `langgraph.types.interrupt`, which stops the run until the service resumes
  it with `Command(resume=decision)` (`services/copilot_agent_runner.continue_graph`). The state is saved by
  `AsyncPostgresSaver` in the application's PostgreSQL (`copilot/checkpointer.py`), under the run's thread id. Nodes take
  the database session, providers and acting user from the run context, which is never stored.
- **What it does there.** It owns the order of the steps, the pause for a human decision, and the persistence between
  the recommendation and the decision, so a server restart in between loses nothing. Only `create_orders` writes
  anything, and only after the service has checked permission, separation of duties and an unchanged recommendation.
  `services/copilot_maintenance_service.prune_checkpoints` removes the saved state of finished runs through the
  checkpointer's own `adelete_thread`.
- **Exercised.** `test_copilot_agent.py` runs the real graph, interrupt and PostgreSQL saver (PostgreSQL 16), including
  `test_a_run_survives_a_restart_between_the_recommendation_and_the_decision`, approval and rejection, two approvals at
  once, and recovery after a failure while creating orders. `test_copilot_maintenance.py` prunes real checkpoint rows and
  then approves a run that kept its state.
- **Not verified.** The checkpointer on a Neon pooled connection string (the URL handling is tested, a live connection
  is not), on a locked-down production database role, and in the dev server on Windows.

## AWS Bedrock

- **Where.** `copilot/bedrock.py`, reached only through LangChain's classes (above) and only when
  `COPILOT_PROVIDER=aws` and demo mode is off (`copilot/providers.build_providers`). It is the only module that names
  Bedrock error codes (`translate_error`).
- **What it does there.** Provides the chat model that writes answers and agent explanations, and the embedding model
  for chunks and questions. It cannot act: the chat interface has no tools, and what it writes is checked before use.
- **Exercised.** Through LangChain's real classes with a stubbed client (see LangChain). `test_copilot_adapters.py`
  checks that the factory passes the configured ids, region, timeout and dimension.
- **Not verified, and why.** No call to the real service was made, because that costs money and needs an AWS account,
  which the owner has not set up. The model ids, access to the models, the IAM policy in `SETUP.md`, real latency, real
  token counts and real cost are all unknown until the smoke check is run (`SETUP.md`, section 6).
