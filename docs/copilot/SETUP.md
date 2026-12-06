# Setting up the Procurement Copilot

The Copilot answers questions about your uploaded contracts and policies (with the document and page it used) and
prepares purchasing recommendations that a person approves. It is **off by default**. This page takes you from nothing
to a working, cost-limited installation: AWS, Pinecone, the settings, one confirmed test, and what to watch afterwards.

Written for: the person who administers the installation and owns the AWS and Pinecone accounts.

**What this page does not claim.** The build ran entirely against built-in fakes. No AWS or Pinecone call has ever been
made by this code, so the steps below follow the vendors' documented behaviour but were **not verified against a live
account**. Console labels change; where a label here differs from what you see, trust the console. Prices are not
quoted here because they change: copy them from the vendors' price pages on the day you set up.

## What it costs and what it uses

| Piece | Service | What it is used for | Billed |
|---|---|---|---|
| Chat model | Amazon Bedrock | Writes the answer to a question and the "why" text of a recommendation | Per input and output token |
| Embedding model | Amazon Bedrock | Turns document passages and questions into vectors | Per input token |
| Vector index | Pinecone (serverless) | Stores the vectors and finds the passages closest to a question | Per Pinecone plan: storage plus read and write units |

Everything else (the documents, the recommendations, the usage log, the agent's saved state) lives in your own
PostgreSQL database and file storage. Your documents' text is sent to AWS (to be embedded and, when it answers a
question, to the chat model) and to Pinecone (stored as passages next to their vectors). **Do not enable the Copilot
for documents you are not allowed to send to those two providers.**

Cost levers, all settings: `COPILOT_ASK_LIMIT_PER_HOUR`, `COPILOT_AGENT_LIMIT_PER_DAY` and
`COPILOT_UPLOAD_LIMIT_PER_HOUR` (per person), `COPILOT_MAX_DOCUMENT_BYTES` and `COPILOT_MAX_DOCUMENT_PAGES` (per file),
`COPILOT_MAX_OUTPUT_TOKENS` and `COPILOT_TOP_K` (per question). Every call is also written to the usage log with its
tokens, latency and an estimated cost (section 8).

## Before you start

- An AWS account you control, and a person who can create IAM users or roles in it.
- A Pinecone account.
- A working ProcuraFlow installation that has run `alembic upgrade head` on this version (the Copilot's tables are in
  that migration, which only adds tables and columns).

Do the steps in this order. **Step 1 (the budget alert) comes before anything that can spend money.**

## 1. Put a budget alert on the AWS account

An AWS budget alerts you; it does **not** stop spending. Treat it as the smoke detector, and keep the per-person limits
above as the sprinkler.

1. Sign in to the AWS console as the account owner or an administrator, and open **Billing and Cost Management**.
2. Open **Budgets**, then **Create budget**, and choose a **cost budget** with a **monthly** period.
3. Set an amount you are comfortable losing in a bad month (start small, for example a few tens of US dollars).
4. Add alert thresholds at 50 %, 80 % and 100 % of the **actual** cost, and a fourth at 100 % of the **forecasted** cost.
   Send them to at least two people's email addresses.
5. Optional, recommended: create a second budget filtered to the service **Amazon Bedrock**, so the Copilot's spend
   is visible apart from everything else on the account.
6. Make sure **Cost Explorer** is enabled (Billing and Cost Management, Cost Explorer) so you can see spend by service.

Billing data lags by hours. A runaway cost shows up late; this is why the limits per person matter.

## 2. Create a least-privilege identity for the application

The application needs exactly one AWS permission: to call Bedrock models. It must not use your administrator or root
credentials, and its credentials must never be written into the repository or a committed `.env`.

**Preferred: an IAM role** attached to wherever the backend runs (an EC2 instance profile, an ECS task role, and so on).
Then no secret key exists at all. **If the backend runs outside AWS** (Render, your own server): create a dedicated IAM
user named for the purpose, for example `procuraflow-copilot`, with **no console access**, attach only the policy below,
create one access key for it, and give the key to the backend as the standard environment variables
`AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` (never as `COPILOT_*` settings; the application reads the standard
credential chain). Rotate that key on a schedule you can keep, for example every 90 days.

The policy (replace `REGION`, `CHAT_MODEL` and `EMBEDDING_MODEL` with your values from step 3):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InvokeTheTwoModelsOnly",
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": [
        "arn:aws:bedrock:REGION::foundation-model/CHAT_MODEL",
        "arn:aws:bedrock:REGION::foundation-model/EMBEDDING_MODEL"
      ]
    }
  ]
}
```

Notes on that policy:

- The chat calls use the Bedrock Converse API, which AWS authorizes with `bedrock:InvokeModel`. Nothing else
  (no list, no streaming, no model management, no other service) is needed.
- If the chat model ID you choose starts with a geography prefix such as `us.` or `eu.`, it is a **cross-region
  inference profile**. AWS then requires permission on the profile in your account and on the underlying model in each
  region the profile can route to. Add `arn:aws:bedrock:REGION:ACCOUNT_ID:inference-profile/CHAT_MODEL` to the
  resources (with your AWS account number as `ACCOUNT_ID`), and widen the chat model's `foundation-model` resource to
  `arn:aws:bedrock:*::foundation-model/CHAT_MODEL`. Check the current AWS page on inference profiles; this is the part
  most likely to need adjusting.
- Test the policy in the IAM policy simulator before attaching it if you can.

## 3. Choose the Bedrock models and check access

1. In the console, switch to the region you will use (the default setting is `us-east-1`, set with
   `COPILOT_AWS_REGION`) and open **Amazon Bedrock**, then the **model catalog**.
2. Pick a **chat model**. Any model that supports the Converse API and follows short instructions well will do; a
   smaller, cheaper model is a sensible start. Copy its exact **model ID** (or inference profile ID).
3. Pick an **embedding model**. A model that returns **1024-dimension** vectors (for example Amazon Titan Text
   Embeddings V2, whose ID looks like `amazon.titan-embed-text-v2:0`) matches the default
   `COPILOT_EMBEDDING_DIMENSION=1024`. If you choose a model with a different size, set the dimension to that size and
   create the Pinecone index with the same one (step 4). *Titan V2's ID and its configurable dimension are from
   memory of the AWS documentation and were not checked in a live console.*
4. Make sure your account **has access** to both models. Many models are available as soon as the account can use
   Bedrock; some (Anthropic models in particular) ask you to submit a short use-case form or accept terms the first
   time. The console's model access or model catalog page says which.
5. Write both IDs down; they go into `COPILOT_CHAT_MODEL_ID` and `COPILOT_EMBEDDING_MODEL_ID`.
6. Copy the per-1,000-token **price** of each model from the AWS Bedrock pricing page into
   `COPILOT_PRICE_CHAT_INPUT_PER_1K`, `COPILOT_PRICE_CHAT_OUTPUT_PER_1K` and `COPILOT_PRICE_EMBED_PER_1K`
   (US dollars). These only feed the estimate in the usage log and the cost estimate in the commands below; without
   them the log says "not estimated" rather than guessing.

## 4. Create the Pinecone index

1. In the Pinecone console create (or choose) a **project**, and inside it create an **index** with:
   - **Type:** dense, **serverless**, in an AWS region close to your backend (use what your plan offers).
   - **Dimension:** the embedding model's size from step 3 (**1024** for the default).
   - **Metric:** **cosine**. The relevance threshold (`COPILOT_MIN_RELEVANCE`, default 0.3) is a cosine similarity.
   - **Name:** for example `procuraflow-copilot`.
2. Create an **API key** for that project. If your plan lets you limit what a key may do, allow it to read and write
   data in this index; the application also describes the index once to learn its address, which needs read access to
   the index's description. To avoid that call, copy the index's **host** from the console into
   `COPILOT_PINECONE_INDEX_HOST`.
3. Keep the key out of source control. It goes into `COPILOT_PINECONE_API_KEY` in the environment of the backend only.

The Copilot stores its vectors in one namespace named `<COPILOT_NAMESPACE_PREFIX>-default`. Vector ids are
`<document id>:<passage number>`; deleting a document deletes those ids.

## 5. Configure ProcuraFlow

Set these in the environment of the backend (see [.env.example](../../.env.example), which lists every setting):

```bash
COPILOT_ENABLED=true
COPILOT_PROVIDER=aws
COPILOT_AWS_REGION=us-east-1
COPILOT_CHAT_MODEL_ID=<from step 3>
COPILOT_EMBEDDING_MODEL_ID=<from step 3>
COPILOT_EMBEDDING_DIMENSION=1024
COPILOT_PINECONE_API_KEY=<from step 4>
COPILOT_PINECONE_INDEX_NAME=procuraflow-copilot
COPILOT_PRICE_CHAT_INPUT_PER_1K=<from step 3>
COPILOT_PRICE_CHAT_OUTPUT_PER_1K=<from step 3>
COPILOT_PRICE_EMBED_PER_1K=<from step 3>
```

With `COPILOT_ENABLED=true` and the `aws` provider, the application **refuses to start** if the chat model ID, the
embedding model ID, the Pinecone key or the index name is missing: a half-set deployment fails at start-up, not on
someone's first question. Do not enable it for everyone yet; do steps 6 and 7 first, with the same values, on your
own machine or a copy.

Other points:

- **The agent's saved state.** The first time a purchasing run starts, LangGraph creates its own tables in your
  PostgreSQL database (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`). The
  database user in `DATABASE_URL` therefore needs permission to create tables at that moment. Behind a connection
  pooler in transaction mode this is expected to work, because the agent turns prepared statements off for its own
  connections; that was tested against a plain PostgreSQL only.
- **Windows.** The agent's state store needs the selector event loop. Docker and Linux are unaffected. On a Windows
  development machine run the API under the selector loop (for example by calling
  `asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())` before the server starts); without it the
  application logs a clear message and answers 503 for purchasing runs instead of failing obscurely. *Running the
  Windows development server with the agent was not verified.*
- **Demo mode.** With `DEMO_MODE=true` the Copilot cannot be used: every write is blocked, and real providers are
  refused, so a public demo can never trigger a paid call.
- **Who can do what.** `copilot:ask` (admin, procurement manager, purchasing officer, finance) asks questions;
  `copilot:documents` (admin, procurement manager) uploads and removes documents; `copilot:agent` (admin, procurement
  manager, purchasing officer) starts and rejects recommendations. **Approving** a recommendation also needs
  `po:create` and cannot be done by the person who started it. Supplier portal accounts have no access.

## 6. Run the smoke check (once, by a person)

`python -m app.cli.copilot_smoke` checks that the real services behave as the Copilot expects. It writes two invented
sentences to a throwaway namespace, finds the public one again (the private one must stay hidden), asks the chat model
one short question and deletes what it wrote. It reads none of your documents.

```bash
cd backend
python -m app.cli.copilot_smoke
```

It first prints where it will send calls, what it will send and an **estimated cost**, then waits. Only the exact answer
`yes` continues; anything else cancels before any client is built. It refuses outright while the Copilot is off, the
provider is `fake`, or demo mode is on.

Each step prints `PASS` or `FAIL` with a reason, including the provider's error code where there is one (for example
`Bedrock refused the request (AccessDeniedException)`). The cost is a few thousand tokens at most plus a handful of
vector operations. Typical failures: a model ID that is not enabled for your account, a missing IAM permission, a wrong
region, or an index whose dimension or metric does not match (the message says which setting to fix).

**This command was written and tested against fakes only and has never been run against the real services.** If a step
fails in a way the message does not explain, treat that as a bug report on the smoke script, not on your setup.

## 7. Measure retrieval on your own model (optional)

`python -m app.cli.copilot_eval` indexes six invented contracts the way an upload does, asks 50 questions with known
answers (10 of them unanswerable) and reports the retrieval **hit rate**, **reciprocal rank**, how often nothing is
retrieved, **latency** and **embedding cost**. Only retrieval is measured; the chat model is not called.

- **Default (`--provider fake`).** Offline and free. It proves the script runs. **Its numbers say nothing about how
  well retrieval works** (a hashed bag of words stands in for the embedding model) and the report says so. Do not quote
  them.
- **`--provider configured`.** Uses your real services from the environment, prints an estimate, and waits for `yes`,
  like the smoke check. This is the run that tells you how your chosen embedding model, chunk size and relevance
  threshold perform on this kind of text. Add `--output report.json` to keep the full per-question result.

The data is in `docs/copilot/eval/` (`corpus.json`, `questions.json`). Add your own contracts and questions in the same
format to measure on text like yours; every expected document and page is validated when the file is read.

## 8. Operate it

- **Look at usage.** Every provider call is one row in `copilot_usage`: person, kind (`ask`, `agent_run`, `ingest`),
  model, tokens, latency and estimated cost. It holds no question text, no document text and nothing about the person
  beyond their id. Example, the last 30 days by kind:

  ```sql
  SELECT kind, count(*) AS calls, sum(input_tokens) AS input_tokens, sum(output_tokens) AS output_tokens,
         sum(estimated_cost_usd) AS estimated_cost_usd
  FROM copilot_usage
  WHERE created_at > now() - interval '30 days'
  GROUP BY kind ORDER BY kind;
  ```

  A `NULL` estimated cost means a price setting was not set, not that the call was free. The AWS bill is the truth;
  the log is an estimate.
- **Rate limits** are counted from the same table, so every instance shares them and a restart resets nothing. A person
  who reaches one gets a 429 with a `Retry-After` header. Failed provider calls count.
- **Server log.** When a provider call fails, the person sees a generic message and the server log gets the provider's
  error code (for example `copilot ask failed: ProviderError: Bedrock refused the request (AccessDeniedException)`).
  The log never contains question text or document text.
- **Documents.** Uploads are checked like every other upload (type, size, content), a file already uploaded is
  recognised by its content hash and not indexed twice, and a failed file shows its reason and can be retried. Deleting a
  document removes its vectors. A PDF with no text layer (a scan) is refused: there is no OCR.
- **Reading a PDF is time-limited.** Each PDF is read in a separate process that is stopped after
  `COPILOT_PDF_TIMEOUT_SECONDS` (60 by default, 1 to 600). A file that is too large, has too many pages or takes too long
  is marked `failed` with a reason, and the server carries on; Retry runs it again.
- **Who may do what with a recommendation.** `copilot:agent` lets someone start and read recommendations. A recommendation
  shows contract prices, lead times and the cost centre's remaining budget, so give the permission only to roles that may
  see those. By default the administrator, procurement manager and purchasing officer hold it; the purchasing officer
  holds `budget:read` but not `catalog:manage`, so a run shows that role contract prices it could not otherwise open,
  which is how the feature is meant to work. Only the person who started a run or
  someone with `po:create` can reject it, and approving needs `po:create` and a different person from the starter.
  A document's visibility is chosen at upload; left unset it is readable by everyone who may use the Copilot, so choose
  a narrower one for anything restricted.
- **The PDF reader has no secrets.** It runs with a minimal environment (`PATH`, and on Windows `SYSTEMROOT`), at most
  two at a time, so a hostile file cannot see the server's keys or occupy the threads that serve file storage.
- **Stalled indexing is retried by itself.** While a document is being indexed its row is touched every 15 seconds. If
  that stops for 2 minutes (the server restarted, say) Retry accepts the document again, and so does the maintenance
  command below. A job that finds its document was taken over stops, so one document is never indexed twice at once. A document that stalls on its fifth and last attempt is closed as `failed`
  with a reason (delete it and upload again); it does not stay "reading".
- **Run the maintenance command from cron** (`python -m app.cli.copilot_maintenance`, see HowToSetup.md section 8). Once a
  day it deletes the saved state of finished agent runs older than `COPILOT_CHECKPOINT_RETENTION_DAYS` (30), at most 200
  runs per pass, and never a run that is waiting for a decision; it also puts stalled documents back in the queue. It
  does nothing while the Copilot is off.
- **Changing the embedding model or dimension later** means creating a new index and re-uploading, because vectors from
  different models cannot be compared. Keep the old index until the new one answers well.
- **Rotating secrets.** Replace the IAM access key or the Pinecone key in the backend environment and restart. Nothing
  in the database holds them.
- **Turning it off.** Unset `COPILOT_ENABLED` and restart. The routes answer 404, the menu entry disappears and the
  Copilot libraries are no longer loaded. Existing documents, runs and usage rows stay in the database.

## 9. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| The backend refuses to start with `COPILOT_ENABLED=true with COPILOT_PROVIDER=aws needs these settings` | One of the four required settings is empty. The message names it. |
| `COPILOT_PROVIDER=fake is only for development and test` | `fake` is refused anywhere but development and test. Use `aws`, or switch the environment. |
| The Copilot menu entry is missing | The Copilot is off, or your role holds neither `copilot:ask` nor `copilot:documents`. |
| Questions answer "not found" for things that are in a document | The document may still be `Waiting` or `Reading`, or failed (see its reason). Or the passage scores below `COPILOT_MIN_RELEVANCE`; run the evaluation on your model before lowering it. |
| `The embedding model returned N values but COPILOT_EMBEDDING_DIMENSION is M` (server log) | The setting and the model disagree. Set the dimension to the model's, and create the index with the same one. |
| `The Pinecone index has dimension N` (server log) | The index was created with a different dimension than `COPILOT_EMBEDDING_DIMENSION`. Create a new index. |
| People see "The AI service is busy or unreachable right now" (503) | A provider throttled or timed out after the bounded retries. Wait and retry; check the AWS and Pinecone status pages and your Bedrock quotas. |
| People see "The AI service refused the request" (502) | Read the server log line `... failed: ProviderError: <provider> refused the request (<code>)`. `AccessDeniedException` is the IAM policy or model access (step 2 and 3); a Pinecone 401 or 403 is the key. |
| Approving a recommendation answers 409 "prices changed" | A catalog price, quantity or budget verdict changed since the run was made; the run is marked failed on purpose. Start a new one. |
| Approving answers 403 | You started the run (someone else must approve), or you lack `po:create`. |
| The log says `copilot checkpointer could not be prepared at start-up`, or purchasing runs answer 503 | The agent's checkpoint tables are prepared when the application starts. The usual cause is that the database user cannot create tables (or indexes) there. Grant it permission once, or run the application once with a privileged database user, then restart. The application keeps starting and everything but the agent still works. |
| Agent requests answer 503 straight away for a few seconds after one failed | After a failed attempt to open the agent's state store the next requests are refused for 5 seconds instead of each waiting for its own 30-second attempt. Fix the database connection or permissions, then retry. |
| On a Windows development machine the agent reports it cannot run on the proactor event loop | Use the selector event loop (section 5) or develop in Docker or WSL. |

## 10. What was and was not verified

See the "Not verified" section of [ARCHITECTURE.md](ARCHITECTURE.md). In short: the application logic, permissions, rate limits,
audit, approval safety and the user interface are covered by tests that run against fakes. Nothing that talks to AWS or
Pinecone has been run, and no accuracy or cost figure exists for the real services. Section 6 and section 7
(`--provider configured`) are how you obtain those.
