"""The retrieval evaluation: the invented corpus is well formed, the metrics are right, and nothing real is called."""

import asyncio
import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from app.cli import copilot_eval
from app.copilot.eval_corpus import (
    DEFAULT_EVAL_DIR,
    CorpusError,
    EvalDocument,
    EvalQuestion,
    ExpectedSource,
    load_documents,
    load_questions,
)
from app.copilot.evaluation import (
    FAKE_NOTICE,
    EvalReport,
    QuestionResult,
    RetrievedSource,
    build_chunks,
    estimate_run,
    run_evaluation,
)
from app.copilot.fakes import FakeChatModel, HashEmbeddingModel, InMemoryVectorStore
from app.copilot.interfaces import ProviderError, VectorMatch
from app.copilot.providers import Providers
from app.core.config import Settings
from tests.conftest_copilot import copilot_settings

CORPUS = DEFAULT_EVAL_DIR / "corpus.json"
QUESTIONS = DEFAULT_EVAL_DIR / "questions.json"


class CountingVectors(InMemoryVectorStore):
    """An in-memory store that can say how many vectors remain in any namespace and can fail on demand."""

    def __init__(self, fail_queries: bool = False) -> None:
        super().__init__()
        self.fail_queries = fail_queries

    def total(self) -> int:
        return sum(len(records) for records in self._namespaces.values())

    async def query(
        self, namespace: str, vector: Sequence[float], top_k: int, access_values: Sequence[str]
    ) -> list[VectorMatch]:
        if self.fail_queries:
            raise ProviderError("the store is down")
        return await super().query(namespace, vector, top_k, access_values)


def fake_providers(vectors: InMemoryVectorStore | None = None, dimension: int = 256) -> Providers:
    return Providers(
        chat=FakeChatModel(),
        embeddings=HashEmbeddingModel(dimension),
        vectors=vectors or InMemoryVectorStore(),
        is_real=False,
    )


def write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def result(
    id_: str, *, answerable: bool, rank: int | None, retrieved: int = 1, latency: float = 10.0
) -> QuestionResult:
    sources = tuple(RetrievedSource(file="a.pdf", page=1, score=0.9) for _ in range(retrieved))
    return QuestionResult(
        id=id_, question="q", answerable=answerable, retrieved=sources, hit_rank=rank, latency_ms=latency
    )


def report(results: list[QuestionResult], *, real: bool = False, cost: Decimal | None = None) -> EvalReport:
    return EvalReport(
        provider="fake",
        is_real=real,
        embedding_model_id="m",
        top_k=4,
        min_relevance=0.3,
        documents=1,
        chunks=1,
        results=tuple(results),
        index_tokens=100,
        query_tokens=20,
        cost_usd=cost,
    )


# --- the shipped corpus ---------------------------------------------------------------------------------------------


def test_the_shipped_corpus_and_questions_are_well_formed() -> None:
    documents = load_documents(CORPUS)
    questions = load_questions(QUESTIONS, documents)

    assert len(documents) >= 5
    assert len(questions) == 50
    assert sum(1 for question in questions if not question.is_answerable) >= 5
    assert all(question.expected for question in questions[:30])


def test_every_answerable_question_points_at_a_page_that_exists() -> None:
    documents = {document.file: document for document in load_documents(CORPUS)}
    for question in load_questions(QUESTIONS, list(documents.values())):
        for source in question.expected:
            assert 1 <= source.page <= len(documents[source.file].pages)


def test_the_invented_contracts_hold_no_addresses_or_links() -> None:
    text = CORPUS.read_text(encoding="utf-8").lower()
    assert "@" not in text
    assert "http" not in text


# --- loading errors -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        {},
        {"documents": []},
        {"documents": [{"file": "a.pdf", "title": "A", "pages": []}]},
        {"documents": [{"file": "a.pdf", "title": "A", "pages": ["  "]}]},
        {"documents": [{"file": "", "title": "A", "pages": ["x"]}]},
        {"documents": [{"file": "a.pdf", "title": "A", "pages": ["x"]}] * 2},
    ],
)
def test_a_malformed_corpus_is_refused_with_a_message(tmp_path: Path, content: object) -> None:
    with pytest.raises(CorpusError):
        load_documents(write_json(tmp_path / "corpus.json", content))


def test_a_missing_or_invalid_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(CorpusError, match="could not be read"):
        load_documents(tmp_path / "nope.json")
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(CorpusError, match="not valid JSON"):
        load_documents(broken)


def _doc() -> list[EvalDocument]:
    return [EvalDocument(file="a.pdf", title="A", pages=("one", "two"))]


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"id": "q1", "question": "x", "expected": [{"file": "zzz.pdf", "page": 1}]}, "not in the corpus"),
        ({"id": "q1", "question": "x", "expected": [{"file": "a.pdf", "page": 3}]}, "not a page"),
        ({"id": "q1", "question": "x", "expected": [{"file": "a.pdf", "page": 0}]}, "not a page"),
        ({"id": "q1", "question": "x", "expected": [{"file": "a.pdf", "page": True}]}, "not a page"),
        ({"id": "q1", "question": "x", "expected": "a.pdf"}, "must be a list"),
        ({"id": "", "question": "x", "expected": []}, "needs an 'id'"),
        ({"id": "q1", "question": " ", "expected": []}, "needs an 'id'"),
    ],
)
def test_a_question_with_a_bad_expected_source_is_refused(tmp_path: Path, entry: object, message: str) -> None:
    with pytest.raises(CorpusError, match=message):
        load_questions(write_json(tmp_path / "q.json", {"questions": [entry]}), _doc())


def test_duplicate_question_ids_are_refused(tmp_path: Path) -> None:
    entry = {"id": "q1", "question": "x", "expected": []}
    with pytest.raises(CorpusError, match="unique"):
        load_questions(write_json(tmp_path / "q.json", {"questions": [entry, entry]}), _doc())


# --- chunks and the run ---------------------------------------------------------------------------------------------


def test_chunks_carry_the_document_and_the_page_an_upload_would_cite() -> None:
    documents = load_documents(CORPUS)
    chunks = build_chunks(documents, copilot_settings())

    assert {item.file for item in chunks} == {document.file for document in documents}
    first = next(item for item in chunks if item.file == documents[0].file)
    assert first.document_id == 1
    assert first.chunk.page == 1
    pages = {item.chunk.page for item in chunks if item.file == documents[0].file}
    assert pages == set(range(1, len(documents[0].pages) + 1))


def test_a_run_asks_every_question_and_leaves_no_vectors_behind() -> None:
    documents = load_documents(CORPUS)
    questions = load_questions(QUESTIONS, documents)
    vectors = CountingVectors()

    outcome = asyncio.run(
        run_evaluation(fake_providers(vectors), copilot_settings(), documents, questions, provider_name="fake")
    )

    assert len(outcome.results) == 50
    assert outcome.chunks > 0
    assert vectors.total() == 0
    assert outcome.index_tokens > 0
    assert outcome.query_tokens > 0
    assert all(r.latency_ms >= 0 for r in outcome.results)


def test_a_failing_store_still_clears_what_was_written() -> None:
    documents = load_documents(CORPUS)
    questions = load_questions(QUESTIONS, documents)
    vectors = CountingVectors(fail_queries=True)

    with pytest.raises(ProviderError):
        asyncio.run(
            run_evaluation(fake_providers(vectors), copilot_settings(), documents, questions, provider_name="fake")
        )

    assert vectors.total() == 0


def test_a_question_that_shares_the_words_of_a_page_finds_that_page_with_the_fakes() -> None:
    documents = [
        EvalDocument(file="a.pdf", title="A", pages=("Payment terms are net 45 days from the invoice date.",)),
        EvalDocument(file="b.pdf", title="B", pages=("Hex bolt M10 costs 0.19 per unit in boxes of 250.",)),
    ]
    questions = [
        EvalQuestion("q1", "What are the payment terms and when is the invoice due?", (ExpectedSource("a.pdf", 1),)),
        EvalQuestion("q2", "How much does a hex bolt M10 cost per unit?", (ExpectedSource("b.pdf", 1),)),
    ]

    outcome = asyncio.run(
        run_evaluation(fake_providers(), copilot_settings(), documents, questions, provider_name="fake")
    )

    assert [r.hit_rank for r in outcome.results] == [1, 1]
    assert outcome.hit_rate == 1.0


def test_the_estimate_is_computed_without_providers_and_needs_a_price_for_a_cost() -> None:
    documents = load_documents(CORPUS)
    questions = load_questions(QUESTIONS, documents)

    unpriced = estimate_run(documents, questions, copilot_settings())
    priced = estimate_run(documents, questions, copilot_settings(copilot_price_embed_per_1k=Decimal("0.02")))

    assert unpriced.cost_usd is None
    assert unpriced.embedding_tokens > 0
    assert priced.cost_usd == (Decimal("0.02") * priced.embedding_tokens / 1000).quantize(Decimal("0.000001"))
    assert (priced.documents, priced.questions) == (len(documents), 50)


# --- the metrics ----------------------------------------------------------------------------------------------------


def test_hit_rate_and_reciprocal_rank_count_only_answerable_questions() -> None:
    outcome = report(
        [
            result("a", answerable=True, rank=1),
            result("b", answerable=True, rank=2),
            result("c", answerable=True, rank=None),
            result("d", answerable=False, rank=None),
        ]
    )

    assert outcome.hit_rate == pytest.approx(2 / 3)
    assert outcome.mean_reciprocal_rank == pytest.approx((1 + 0.5) / 3)


def test_abstention_is_measured_separately_for_answerable_and_unanswerable_questions() -> None:
    outcome = report(
        [
            result("a", answerable=True, rank=None, retrieved=0),
            result("b", answerable=True, rank=1),
            result("c", answerable=False, rank=None, retrieved=0),
            result("d", answerable=False, rank=None, retrieved=2),
        ]
    )

    assert outcome.false_abstention_rate == 0.5
    assert outcome.abstention_rate == 0.5


def test_latency_percentiles_use_the_nearest_rank() -> None:
    outcome = report([result(str(n), answerable=True, rank=1, latency=float(n)) for n in range(1, 101)])

    assert outcome.latency_ms(50) == 50.0
    assert outcome.latency_ms(95) == 95.0


def test_an_empty_run_has_no_rates_instead_of_a_division_error() -> None:
    outcome = report([])

    assert outcome.hit_rate is None
    assert outcome.mean_reciprocal_rank is None
    assert outcome.abstention_rate is None
    assert outcome.latency_ms(50) is None
    assert "n/a" in outcome.summary_text()


def test_a_report_from_fake_providers_says_it_is_not_an_accuracy_figure() -> None:
    outcome = report([result("a", answerable=True, rank=1)])

    assert FAKE_NOTICE in outcome.summary_text()
    assert outcome.to_dict()["notice"] == FAKE_NOTICE


def test_a_report_from_real_providers_carries_no_fake_notice() -> None:
    outcome = report([result("a", answerable=True, rank=1)], real=True, cost=Decimal("0.001"))

    assert FAKE_NOTICE not in outcome.summary_text()
    assert outcome.to_dict()["notice"] is None
    assert outcome.to_dict()["estimated_cost_usd"] == "0.001"
    assert "$0.001" in outcome.summary_text()


def test_an_unknown_cost_is_said_to_be_unknown_not_zero() -> None:
    assert "unknown" in report([result("a", answerable=True, rank=1)]).summary_text()


# --- the command ----------------------------------------------------------------------------------------------------


def never_build(_settings: object) -> Providers:
    raise AssertionError("a provider was built when none should be")


def never_ask(_prompt: str) -> str:
    raise AssertionError("the person was prompted when they should not have been")


def real_settings(**overrides: object) -> Settings:
    return copilot_settings(
        copilot_provider="aws",
        copilot_chat_model_id="chat-model-for-tests",
        copilot_embedding_model_id="embedding-model-for-tests",
        copilot_pinecone_api_key="not-a-real-key",
        copilot_pinecone_index_name="test-index",
        **overrides,
    )


def test_the_default_run_uses_the_fakes_and_writes_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(copilot_eval, "get_settings", copilot_settings)
    output = tmp_path / "report.json"

    code = copilot_eval.main(["--output", str(output)], ask=never_ask)

    assert code == copilot_eval.EXIT_OK
    assert FAKE_NOTICE in capsys.readouterr().out
    written = json.loads(output.read_text(encoding="utf-8"))
    assert written["is_real"] is False
    assert written["questions"] == 50


def test_a_broken_corpus_stops_the_command_with_a_message(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = copilot_eval.main(["--corpus", str(tmp_path / "missing.json")])

    assert code == copilot_eval.EXIT_REFUSED
    assert "Cannot run" in capsys.readouterr().err


def test_the_configured_mode_refuses_when_the_copilot_is_off(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(copilot_eval, "get_settings", lambda: copilot_settings(copilot_enabled=False))
    monkeypatch.setattr(copilot_eval, "build_providers", never_build)

    code = copilot_eval.main(["--provider", "configured"], ask=never_ask)

    assert code == copilot_eval.EXIT_REFUSED
    assert "COPILOT_ENABLED" in capsys.readouterr().err


def test_the_configured_mode_refuses_in_demo_mode(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(copilot_eval, "get_settings", lambda: real_settings(demo_mode=True))
    monkeypatch.setattr(copilot_eval, "build_providers", never_build)

    code = copilot_eval.main(["--provider", "configured"], ask=never_ask)

    assert code == copilot_eval.EXIT_REFUSED
    assert "Demo mode" in capsys.readouterr().err


def test_the_configured_mode_with_the_fake_provider_points_to_the_offline_mode(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(copilot_eval, "get_settings", copilot_settings)
    monkeypatch.setattr(copilot_eval, "build_providers", never_build)

    code = copilot_eval.main(["--provider", "configured"], ask=never_ask)

    assert code == copilot_eval.EXIT_REFUSED
    assert "--provider fake" in capsys.readouterr().err


@pytest.mark.parametrize("answer", ["", "no", "y", "YES please", "yes!"])
def test_anything_but_yes_cancels_before_a_real_client_is_built(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answer: str
) -> None:
    monkeypatch.setattr(copilot_eval, "get_settings", real_settings)
    monkeypatch.setattr(copilot_eval, "build_providers", never_build)

    code = copilot_eval.main(["--provider", "configured"], ask=lambda _: answer)

    captured = capsys.readouterr()
    assert code == copilot_eval.EXIT_REFUSED
    assert "Nothing was called" in captured.err
    assert "embedding tokens" in captured.out


def test_the_estimate_is_shown_before_the_question_is_asked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(copilot_eval, "get_settings", lambda: real_settings(copilot_price_embed_per_1k=Decimal("0.02")))
    monkeypatch.setattr(copilot_eval, "build_providers", never_build)
    shown_before_prompt: list[str] = []

    def ask(_prompt: str) -> str:
        shown_before_prompt.append(capsys.readouterr().out)
        return "no"

    copilot_eval.main(["--provider", "configured"], ask=ask)

    assert "estimated cost $" in shown_before_prompt[0]
    assert "test-index" in shown_before_prompt[0]


def test_typing_yes_builds_the_providers_once_and_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = real_settings()
    built: list[object] = []

    def build(received: object) -> Providers:
        built.append(received)
        return fake_providers()

    monkeypatch.setattr(copilot_eval, "get_settings", lambda: settings)
    monkeypatch.setattr(copilot_eval, "build_providers", build)

    code = copilot_eval.main(["--provider", "configured"], ask=lambda _: " Yes ")

    assert code == copilot_eval.EXIT_OK
    assert built == [settings]
    assert "Questions: 50" in capsys.readouterr().out
