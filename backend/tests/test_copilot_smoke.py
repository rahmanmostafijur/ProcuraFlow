"""The smoke check for the real services: its steps and its guards, tested against fakes. It is never run for real."""

import asyncio
from collections.abc import Sequence
from decimal import Decimal

import pytest

from app.cli import copilot_smoke
from app.copilot.fakes import FakeChatModel
from app.copilot.interfaces import PUBLIC_ACCESS, ProviderError, VectorMatch
from app.copilot.providers import Providers
from app.copilot.smoke import QUERY_ATTEMPTS, SmokeStep, Wait, estimate_smoke, run_smoke
from app.core.config import Settings
from tests.cli_helpers import CountingVectors, fake_providers, never_ask, never_build, real_settings
from tests.conftest_copilot import copilot_settings


def ready_chat() -> FakeChatModel:
    return FakeChatModel(lambda _system, _user: "ready")


async def no_wait(_seconds: float) -> None:
    return None


def run(providers: Providers, settings: Settings | None = None, wait: Wait = no_wait) -> list[SmokeStep]:
    return asyncio.run(run_smoke(providers, settings or copilot_settings(), wait=wait))


def names(steps: list[SmokeStep]) -> list[str]:
    return [step.name for step in steps]


# --- the steps ------------------------------------------------------------------------------------------------------


def test_every_step_passes_against_well_behaved_services_and_nothing_is_left_behind() -> None:
    vectors = CountingVectors()

    steps = run(fake_providers(vectors, chat=ready_chat()))

    assert all(step.passed for step in steps), steps
    assert names(steps) == [
        "embed two sentences",
        "write two vectors",
        "find the public sentence",
        "ask the chat model",
        "delete the vectors",
    ]
    assert vectors.total() == 0


def test_a_model_with_the_wrong_dimension_stops_the_run_before_anything_is_written() -> None:
    vectors = CountingVectors()
    providers = fake_providers(vectors, dimension=128, chat=ready_chat())

    steps = run(providers, copilot_settings(copilot_embedding_dimension=256))

    assert [step.passed for step in steps] == [False, True]
    assert "COPILOT_EMBEDDING_DIMENSION" in steps[0].detail
    assert "128" in steps[0].detail
    assert vectors.total() == 0


class IgnoresAccess(CountingVectors):
    """A store that forgets to apply the access filter: the private sentence would leak."""

    async def query(
        self, namespace: str, vector: Sequence[float], top_k: int, access_values: Sequence[str]
    ) -> list[VectorMatch]:
        return await super().query(namespace, vector, top_k, [PUBLIC_ACCESS, "finance:manage"])


def test_a_store_that_leaks_the_private_sentence_fails_the_check() -> None:
    vectors = IgnoresAccess()

    steps = run(fake_providers(vectors, chat=ready_chat()))

    failed = next(step for step in steps if not step.passed)
    assert failed.name == "find the public sentence"
    assert "not allowed to see" in failed.detail
    assert "ask the chat model" not in names(steps)
    assert vectors.total() == 0


class SlowToIndex(CountingVectors):
    """Like a serverless index: a write becomes visible only after a few queries."""

    def __init__(self, hidden_for: int) -> None:
        super().__init__()
        self._hidden_for = hidden_for

    async def query(
        self, namespace: str, vector: Sequence[float], top_k: int, access_values: Sequence[str]
    ) -> list[VectorMatch]:
        if self._hidden_for > 0:
            self._hidden_for -= 1
            return []
        return await super().query(namespace, vector, top_k, access_values)


def test_a_write_that_becomes_visible_late_is_found_by_retrying() -> None:
    waits: list[float] = []

    async def record_wait(seconds: float) -> None:
        waits.append(seconds)

    steps = run(fake_providers(SlowToIndex(hidden_for=2), chat=ready_chat()), wait=record_wait)

    assert all(step.passed for step in steps), steps
    assert len(waits) == 2
    assert "3 attempt" in next(step for step in steps if step.name == "find the public sentence").detail


def test_a_write_that_never_becomes_visible_fails_after_the_attempt_limit() -> None:
    waits: list[float] = []

    async def record_wait(seconds: float) -> None:
        waits.append(seconds)

    vectors = SlowToIndex(hidden_for=10_000)

    steps = run(fake_providers(vectors, chat=ready_chat()), wait=record_wait)

    failed = next(step for step in steps if not step.passed)
    assert failed.name == "find the public sentence"
    assert len(waits) == QUERY_ATTEMPTS
    assert vectors.total() == 0


def test_an_empty_chat_reply_fails_the_check_and_still_cleans_up() -> None:
    vectors = CountingVectors()

    steps = run(fake_providers(vectors, chat=FakeChatModel(lambda _s, _u: "  ")))

    failed = next(step for step in steps if not step.passed)
    assert failed.name == "ask the chat model"
    assert steps[-1].name == "delete the vectors"
    assert vectors.total() == 0


def test_a_provider_error_is_reported_without_its_message_and_cleanup_still_runs() -> None:
    secret = "arn:aws:iam::123456789012:role/internal-name"
    vectors = CountingVectors()
    chat = FakeChatModel(failures=[ProviderError(secret)])

    steps = run(fake_providers(vectors, chat=chat))

    failed = next(step for step in steps if not step.passed)
    assert failed.name == "provider call"
    assert secret not in failed.detail
    assert "ProviderError" in failed.detail
    assert steps[-1].passed
    assert vectors.total() == 0


class FailsToDelete(CountingVectors):
    async def delete(self, namespace: str, ids: Sequence[str]) -> None:
        raise ProviderError("cannot delete")


def test_a_failed_cleanup_is_reported_with_the_namespace_to_clear_by_hand() -> None:
    steps = run(fake_providers(FailsToDelete(), chat=ready_chat()))

    last = steps[-1]
    assert last.name == "delete the vectors"
    assert not last.passed
    assert "smoke-" in last.detail


def test_the_estimate_needs_prices_for_a_cost() -> None:
    unpriced = estimate_smoke(copilot_settings())
    priced = estimate_smoke(
        copilot_settings(
            copilot_price_embed_per_1k=Decimal("0.02"),
            copilot_price_chat_input_per_1k=Decimal("0.003"),
            copilot_price_chat_output_per_1k=Decimal("0.015"),
        )
    )

    assert unpriced.cost_usd is None
    assert unpriced.embedding_tokens > 0
    assert priced.cost_usd is not None
    assert Decimal(0) < priced.cost_usd < Decimal("0.01")


# --- the command ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        (copilot_settings(copilot_enabled=False), "COPILOT_ENABLED"),
        (copilot_settings(), "'fake'"),
        (real_settings(demo_mode=True), "Demo mode"),
    ],
)
def test_the_command_refuses_without_real_services_and_never_prompts_or_builds(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], settings: Settings, message: str
) -> None:
    monkeypatch.setattr(copilot_smoke, "get_settings", lambda: settings)
    monkeypatch.setattr(copilot_smoke, "build_providers", never_build)

    code = copilot_smoke.main([], ask=never_ask)

    assert code == copilot_smoke.EXIT_REFUSED
    assert message in capsys.readouterr().err


def test_the_command_takes_no_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(copilot_smoke, "build_providers", never_build)

    assert copilot_smoke.main(["--yes"], ask=never_ask) == copilot_smoke.EXIT_REFUSED


@pytest.mark.parametrize("answer", ["", "no", "y", "yes please", "YES!"])
def test_anything_but_yes_cancels_before_a_client_is_built(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answer: str
) -> None:
    monkeypatch.setattr(copilot_smoke, "get_settings", real_settings)
    monkeypatch.setattr(copilot_smoke, "build_providers", never_build)

    code = copilot_smoke.main([], ask=lambda _: answer)

    captured = capsys.readouterr()
    assert code == copilot_smoke.EXIT_REFUSED
    assert "Nothing was called" in captured.err
    assert "estimated cost" in captured.out


def priced_settings() -> Settings:
    return real_settings(
        copilot_price_embed_per_1k=Decimal("0.02"),
        copilot_price_chat_input_per_1k=Decimal("0.003"),
        copilot_price_chat_output_per_1k=Decimal("0.015"),
    )


def test_the_estimate_and_the_targets_are_shown_before_the_question(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(copilot_smoke, "get_settings", priced_settings)
    monkeypatch.setattr(copilot_smoke, "build_providers", never_build)
    shown: list[str] = []

    def ask(_prompt: str) -> str:
        shown.append(capsys.readouterr().out)
        return "no"

    copilot_smoke.main([], ask=ask)

    assert "estimated cost $" in shown[0]
    assert "test-index" in shown[0]
    assert "chat-model-for-tests" in shown[0]
    assert "reads none of your documents" in shown[0]


def test_typing_yes_builds_the_providers_once_and_prints_each_step(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = real_settings()
    built: list[object] = []

    def build(received: object) -> Providers:
        built.append(received)
        return fake_providers(chat=ready_chat())

    monkeypatch.setattr(copilot_smoke, "get_settings", lambda: settings)
    monkeypatch.setattr(copilot_smoke, "build_providers", build)

    code = copilot_smoke.main([], ask=lambda _: "yes")

    output = capsys.readouterr().out
    assert code == copilot_smoke.EXIT_OK
    assert built == [settings]
    assert "PASS  ask the chat model" in output
    assert "FAIL" not in output


def test_a_failing_step_gives_a_failing_exit_code(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(copilot_smoke, "get_settings", lambda: real_settings(copilot_embedding_dimension=256))
    monkeypatch.setattr(
        copilot_smoke, "build_providers", lambda _settings: fake_providers(dimension=64, chat=ready_chat())
    )

    code = copilot_smoke.main([], ask=lambda _: "yes")

    assert code == copilot_smoke.EXIT_FAILED
    assert "FAIL  embed two sentences" in capsys.readouterr().out
