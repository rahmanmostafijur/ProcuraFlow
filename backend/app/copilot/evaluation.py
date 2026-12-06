"""Measures how well retrieval finds the page that answers a question: hit rate, latency and embedding cost.

It builds PDFs from the invented contracts, reads them with the same parser and splitter as an upload, writes the
chunks to the vector store under a throwaway namespace, asks every question and checks whether the expected document
and page came back. The throwaway namespace is emptied afterwards, also when the run fails.

Only retrieval is measured. The chat model is not called, so no answer text is judged.

Run with the fake providers, the figures prove the script works and say nothing about retrieval quality: the fake
embedding is a hashed bag of words. ``EvalReport.summary_text`` says so whenever the providers are not real.
"""

import math
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.copilot.eval_corpus import EvalDocument, EvalQuestion
from app.copilot.ingest_types import Chunk
from app.copilot.interfaces import PUBLIC_ACCESS, VectorRecord, estimate_tokens
from app.copilot.loaders import parse_document, split_documents
from app.copilot.namespace import vector_namespace
from app.copilot.providers import Providers
from app.copilot.synthetic_pdf import make_pdf
from app.core.config import Settings
from app.core.file_types import KINDS, PDF
from app.services.copilot_usage_service import estimate_cost

EMBED_BATCH = 50
FAKE_BANNER = "NOT A REAL RESULT: fake providers"
FAKE_NOTICE = (
    "These providers are fakes (a hashed bag of words stands in for the embedding model), so the figures above show "
    "that the script runs and say nothing about how well retrieval works. Do not quote them as accuracy."
)


@dataclass(frozen=True)
class IndexedChunk:
    document_id: int
    file: str
    chunk: Chunk


@dataclass(frozen=True)
class RunEstimate:
    documents: int
    chunks: int
    questions: int
    embedding_tokens: int
    cost_usd: Decimal | None


@dataclass(frozen=True)
class RetrievedSource:
    file: str
    page: int
    score: float


@dataclass(frozen=True)
class QuestionResult:
    id: str
    question: str
    answerable: bool
    retrieved: tuple[RetrievedSource, ...]
    # 1-based position of the first expected page among the passages kept, or None.
    hit_rank: int | None
    latency_ms: float

    @property
    def abstained(self) -> bool:
        """True when nothing scored high enough to be shown as a source: the Copilot would say it does not know."""
        return not self.retrieved


@dataclass(frozen=True)
class EvalReport:
    provider: str
    is_real: bool
    embedding_model_id: str
    top_k: int
    min_relevance: float
    documents: int
    chunks: int
    results: tuple[QuestionResult, ...]
    index_tokens: int
    query_tokens: int
    cost_usd: Decimal | None

    @property
    def answerable(self) -> list[QuestionResult]:
        return [result for result in self.results if result.answerable]

    @property
    def unanswerable(self) -> list[QuestionResult]:
        return [result for result in self.results if not result.answerable]

    @property
    def hit_rate(self) -> float | None:
        answerable = self.answerable
        return sum(1 for r in answerable if r.hit_rank is not None) / len(answerable) if answerable else None

    @property
    def mean_reciprocal_rank(self) -> float | None:
        answerable = self.answerable
        if not answerable:
            return None
        return sum(1 / r.hit_rank for r in answerable if r.hit_rank is not None) / len(answerable)

    @property
    def abstention_rate(self) -> float | None:
        """Of the questions the documents cannot answer, the share where nothing was retrieved (higher is better)."""
        unanswerable = self.unanswerable
        return sum(1 for r in unanswerable if r.abstained) / len(unanswerable) if unanswerable else None

    @property
    def false_abstention_rate(self) -> float | None:
        """Of the questions the documents do answer, the share where nothing was retrieved (lower is better)."""
        answerable = self.answerable
        return sum(1 for r in answerable if r.abstained) / len(answerable) if answerable else None

    def latency_ms(self, percentile: int) -> float | None:
        return _percentile([r.latency_ms for r in self.results], percentile)

    def to_dict(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "is_real": self.is_real,
            "embedding_model_id": self.embedding_model_id,
            "top_k": self.top_k,
            "min_relevance": self.min_relevance,
            "documents": self.documents,
            "chunks": self.chunks,
            "questions": len(self.results),
            "answerable": len(self.answerable),
            "unanswerable": len(self.unanswerable),
            "hit_rate": self.hit_rate,
            "mean_reciprocal_rank": self.mean_reciprocal_rank,
            "abstention_rate": self.abstention_rate,
            "false_abstention_rate": self.false_abstention_rate,
            "latency_ms_p50": self.latency_ms(50),
            "latency_ms_p95": self.latency_ms(95),
            "embedding_tokens_index": self.index_tokens,
            "embedding_tokens_queries": self.query_tokens,
            "estimated_cost_usd": str(self.cost_usd) if self.cost_usd is not None else None,
            "notice": None if self.is_real else FAKE_NOTICE,
            "results": [
                {
                    "id": r.id,
                    "answerable": r.answerable,
                    "hit_rank": r.hit_rank,
                    "latency_ms": round(r.latency_ms, 2),
                    "retrieved": [{"file": s.file, "page": s.page, "score": round(s.score, 4)} for s in r.retrieved],
                }
                for r in self.results
            ],
        }

    def summary_text(self) -> str:
        lines = [
            f"Provider: {self.provider} ({'real services' if self.is_real else 'fake providers'}), "
            f"embedding model {self.embedding_model_id}",
            f"Corpus: {self.documents} documents, {self.chunks} chunks; top_k {self.top_k}, "
            f"minimum relevance {self.min_relevance}",
            f"Questions: {len(self.results)} ({len(self.answerable)} answerable, {len(self.unanswerable)} not)",
            f"Retrieval hit rate (answerable): {_percent(self.hit_rate)}",
            f"Mean reciprocal rank (answerable): {_number(self.mean_reciprocal_rank)}",
            f"Nothing retrieved, answerable questions: {_percent(self.false_abstention_rate)}",
            f"Nothing retrieved, unanswerable questions: {_percent(self.abstention_rate)}",
            f"Query latency: p50 {_ms(self.latency_ms(50))}, p95 {_ms(self.latency_ms(95))}",
            f"Embedding tokens: {self.index_tokens} indexing, {self.query_tokens} questions",
            f"Estimated embedding cost: {_cost(self.cost_usd)}",
        ]
        if not self.is_real:
            lines = [FAKE_BANNER, "", *lines, "", FAKE_NOTICE]
        return "\n".join(lines)


def _percentile(values: Sequence[float], percentile: int) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile / 100 * len(ordered)))
    return ordered[rank - 1]


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _number(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def _ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1f} ms"


def _cost(value: Decimal | None) -> str:
    return "unknown (no COPILOT_PRICE_EMBED_PER_1K set)" if value is None else f"${value}"


def build_chunks(documents: Sequence[EvalDocument], settings: Settings) -> list[IndexedChunk]:
    """The chunks an upload of each document would produce. Document ids are 1, 2, ... in corpus order."""
    pdf_type = KINDS[PDF][0]
    indexed: list[IndexedChunk] = []
    for number, document in enumerate(documents, start=1):
        pdf = make_pdf(list(document.pages))
        pages = parse_document(pdf, pdf_type, max_pages=settings.copilot_max_document_pages)
        chunks = split_documents(
            pages, chunk_size=settings.copilot_chunk_size, chunk_overlap=settings.copilot_chunk_overlap
        )
        indexed.extend(IndexedChunk(document_id=number, file=document.file, chunk=chunk) for chunk in chunks)
    return indexed


def estimate_run(
    documents: Sequence[EvalDocument], questions: Sequence[EvalQuestion], settings: Settings
) -> RunEstimate:
    """What a run would embed and cost, worked out without calling any provider."""
    chunks = build_chunks(documents, settings)
    tokens = sum(estimate_tokens(item.chunk.text) for item in chunks) + sum(
        estimate_tokens(question.question) for question in questions
    )
    return RunEstimate(
        documents=len(documents),
        chunks=len(chunks),
        questions=len(questions),
        embedding_tokens=tokens,
        cost_usd=estimate_cost(settings, embedding_tokens=tokens),
    )


def _record_id(item: IndexedChunk) -> str:
    return f"{item.document_id}:{item.chunk.index}"


async def _index(providers: Providers, namespace: str, items: Sequence[IndexedChunk]) -> int:
    tokens = 0
    for start in range(0, len(items), EMBED_BATCH):
        batch = items[start : start + EMBED_BATCH]
        embedded = await providers.embeddings.embed_documents([item.chunk.text for item in batch])
        tokens += embedded.input_tokens
        await providers.vectors.upsert(
            namespace,
            [
                VectorRecord(
                    id=_record_id(item),
                    vector=vector,
                    text=item.chunk.text,
                    metadata={
                        "document_id": item.document_id,
                        "page": item.chunk.page or 0,
                        "chunk": item.chunk.index,
                        "access": PUBLIC_ACCESS,
                    },
                )
                for item, vector in zip(batch, embedded.vectors, strict=True)
            ],
        )
    return tokens


async def _ask_one(
    providers: Providers, settings: Settings, namespace: str, question: EvalQuestion, files_by_id: dict[int, str]
) -> QuestionResult:
    started = time.perf_counter()
    vector = await providers.embeddings.embed_query(question.question)
    matches = await providers.vectors.query(namespace, vector, settings.copilot_top_k, [PUBLIC_ACCESS])
    latency = (time.perf_counter() - started) * 1000

    retrieved: list[RetrievedSource] = []
    for match in matches:
        document_id, page = match.metadata.get("document_id"), match.metadata.get("page")
        if match.score < settings.copilot_min_relevance or not isinstance(document_id, int):
            continue
        file = files_by_id.get(document_id)
        if file is not None:
            retrieved.append(RetrievedSource(file=file, page=page if isinstance(page, int) else 0, score=match.score))

    expected = {(source.file, source.page) for source in question.expected}
    rank = next((n for n, source in enumerate(retrieved, start=1) if (source.file, source.page) in expected), None)
    return QuestionResult(
        id=question.id,
        question=question.question,
        answerable=question.is_answerable,
        retrieved=tuple(retrieved),
        hit_rank=rank,
        latency_ms=latency,
    )


async def run_evaluation(
    providers: Providers,
    settings: Settings,
    documents: Sequence[EvalDocument],
    questions: Sequence[EvalQuestion],
    *,
    provider_name: str,
) -> EvalReport:
    items = build_chunks(documents, settings)
    namespace = vector_namespace(f"eval-{uuid.uuid4().hex[:8]}", settings=settings)
    files_by_id = {item.document_id: item.file for item in items}
    try:
        index_tokens = await _index(providers, namespace, items)
        results = [await _ask_one(providers, settings, namespace, question, files_by_id) for question in questions]
    finally:
        await providers.vectors.delete(namespace, [_record_id(item) for item in items])
    query_tokens = sum(estimate_tokens(question.question) for question in questions)
    return EvalReport(
        provider=provider_name,
        is_real=providers.is_real,
        embedding_model_id=providers.embeddings.model_id,
        top_k=settings.copilot_top_k,
        min_relevance=settings.copilot_min_relevance,
        documents=len(documents),
        chunks=len(items),
        results=tuple(results),
        index_tokens=index_tokens,
        query_tokens=query_tokens,
        cost_usd=estimate_cost(settings, embedding_tokens=index_tokens + query_tokens),
    )
