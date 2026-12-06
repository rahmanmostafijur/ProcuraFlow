# Measuring retrieval: the Copilot evaluation

This page explains what the evaluation measures, how to run it offline to check the script, how to run it once for
real, and where to paste the result. **No real result exists yet.** Every figure the script has printed so far came from
fake providers and must not be quoted.

## What it measures, and what it does not

The script indexes six invented contracts (20 pages) the way an upload does, asks 50 questions, and checks whether the
page that answers each question came back. Forty questions have an answer in the documents; ten do not.

| Figure | Meaning |
|---|---|
| Retrieval hit rate | Of the 40 answerable questions, the share where an expected document and page is among the passages kept |
| Mean reciprocal rank | The average of 1 / position of the first expected page among the passages kept (1.0 means always first) |
| Nothing retrieved, answerable | Of the 40, the share where nothing scored above the relevance floor; the Copilot would wrongly say it does not know |
| Nothing retrieved, unanswerable | Of the 10, the share where nothing scored above the floor; the Copilot would rightly say it does not know |
| Query latency p50, p95 | Time to embed the question and query the index, per question. It is not the time to answer |
| Embedding tokens, estimated cost | Tokens sent to the embedding model for indexing and for the questions, and their cost if you set `COPILOT_PRICE_EMBED_PER_1K` |

A passage counts as "kept" when its score is at least `COPILOT_MIN_RELEVANCE` and it is among the `COPILOT_TOP_K`
best. So the figures describe your embedding model together with those two settings and the chunk settings.

It does **not** measure: the chat model, whether an answer is correct or well worded, whether citations are right in a
generated answer, the agent, or cost and latency of a full question. Those need the smoke check and human reading.
It runs on six short, clean, invented documents, so a good score here does not promise the same on scanned or messy
real contracts.

## Run it offline (checks the script, costs nothing)

From `backend/`, with the virtual environment active:

```bash
python -m app.cli.copilot_eval
```

It uses a hashed bag of words instead of an embedding model and an in-memory vector store, calls nothing and spends
nothing. Its output starts with the line `NOT A REAL RESULT: fake providers` and ends with a notice, and the JSON written
by `--output` carries `"is_real": false` and the same notice. Use it to confirm the script and the data load, never to
judge retrieval.

## Run it for real (once the owner has set up AWS and Pinecone)

Do the setup in [SETUP.md](SETUP.md) first (sections 1 to 6, including the smoke check). Then:

1. In the environment (not in a file you commit) set `COPILOT_ENABLED=true`, `COPILOT_PROVIDER=aws`, the region, the
   two model ids, `COPILOT_EMBEDDING_DIMENSION` equal to the index's dimension, `COPILOT_PINECONE_API_KEY` and
   `COPILOT_PINECONE_INDEX_NAME`. AWS credentials come from the usual AWS mechanisms, as in SETUP.md.
2. Copy the embedding model's price from the AWS price page into `COPILOT_PRICE_EMBED_PER_1K`, or the cost line will
   say "unknown".
3. Run, keeping the full per-question result:

   ```bash
   python -m app.cli.copilot_eval --provider configured --output docs/copilot/eval/results-YYYY-MM-DD.json
   ```

4. It refuses to start if demo mode is on, the Copilot is off or the provider is `fake`. Otherwise it prints the model
   ids, the index, the number of chunks, questions and embedding tokens and the estimated cost, and waits. Only the exact
   word `yes` continues; anything else cancels with nothing called.
5. The run writes the chunks to a throwaway namespace (`<prefix>-eval-<random>`), asks the questions, and deletes the
   vectors it wrote, also when it fails. It never touches the namespace your documents are in. If the process is killed
   hard, a few eval vectors may remain in that throwaway namespace; delete the namespace in the Pinecone console.
6. Read the per-question `results` in the JSON for the questions that missed; a hit rate alone hides which contracts
   or phrasings fail.

If the hit rate is low, the settings to try are `COPILOT_MIN_RELEVANCE`, `COPILOT_TOP_K`, `COPILOT_CHUNK_SIZE` and
`COPILOT_CHUNK_OVERLAP`. Chunk settings only affect documents indexed afterwards, and the evaluation re-chunks the
corpus on every run, so it sees a change at once. Change one thing per run and keep each result file.

## Measure on text like yours

Add contracts to `docs/copilot/eval/corpus.json` and questions to `docs/copilot/eval/questions.json`, or pass
`--corpus` and `--questions`. A document is `{"file", "title", "pages": [...]}`; a question is
`{"id", "question", "expected": [{"file", "page"}]}`, with an empty `expected` for a question the documents cannot
answer. Every expected file and page is checked when the data is read, so a typo fails loudly. Use invented or
anonymised text if the file will be committed.

## Where to paste the result

Paste the summary the script printed and the date below, add the result file next to the data, and only then quote
figures elsewhere (README, a portfolio page). Quote them with the model ids and settings they were measured with.

### Results

| Date | Embedding model | Chunk size / overlap | top_k / min relevance | Hit rate | MRR | Nothing retrieved (answerable / unanswerable) | Latency p50 / p95 | Embedding cost | Result file |
|---|---|---|---|---|---|---|---|---|---|
| *not run yet* | | | | | | | | | |
