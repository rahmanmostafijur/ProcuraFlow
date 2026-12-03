"""The demo reset empties the database, so the command makes the operator name the database first."""

from collections.abc import Callable

import pytest

from app.cli import demo_reset
from app.core.config import Settings, get_settings
from app.demo.reset import DemoResetRefusedError, database_name, require_confirmation

DEMO_URL = "postgresql+asyncpg://demo:secret-pw@db.internal:5432/pf_demo"


@pytest.fixture
def demo_settings() -> Settings:
    return get_settings().model_copy(update={"database_url": DEMO_URL, "demo_mode": True})


@pytest.fixture
def reset_calls(monkeypatch: pytest.MonkeyPatch, demo_settings: Settings) -> list[Settings]:
    """Stands in for the real reset, which would empty a database; records the settings it was started with."""
    calls: list[Settings] = []

    async def fake_run(settings: Settings) -> None:
        calls.append(settings)

    monkeypatch.setattr(demo_reset, "run", fake_run)
    monkeypatch.setattr(demo_reset, "get_settings", lambda: demo_settings)
    return calls


def _typed(answer: str) -> Callable[[str], str]:
    return lambda _prompt: answer


def test_the_database_name_is_read_from_the_url(demo_settings: Settings) -> None:
    assert database_name(demo_settings) == "pf_demo"


@pytest.mark.parametrize("confirmation", [None, "", "  ", "pf_demo_copy", "PF_DEMO", "procuraflow"])
def test_anything_but_the_exact_database_name_is_refused(demo_settings: Settings, confirmation: str | None) -> None:
    with pytest.raises(DemoResetRefusedError, match="pf_demo"):
        require_confirmation(demo_settings, confirmation)


def test_the_exact_database_name_is_accepted(demo_settings: Settings) -> None:
    require_confirmation(demo_settings, "pf_demo")


def test_the_refusal_never_prints_the_database_password(demo_settings: Settings) -> None:
    with pytest.raises(DemoResetRefusedError) as raised:
        require_confirmation(demo_settings, "nope")

    assert "secret-pw" not in str(raised.value)


def test_the_flag_with_the_right_name_runs_the_reset(reset_calls: list[Settings]) -> None:
    demo_reset.main(["--confirm", "pf_demo"], interactive=False)

    assert len(reset_calls) == 1


def test_the_flag_with_the_wrong_name_refuses_and_resets_nothing(reset_calls: list[Settings]) -> None:
    with pytest.raises(SystemExit, match="pf_demo"):
        demo_reset.main(["--confirm", "other_db"], interactive=False)

    assert reset_calls == []


def test_without_a_terminal_and_without_the_flag_it_refuses_and_says_how_to_confirm(
    reset_calls: list[Settings],
) -> None:
    with pytest.raises(SystemExit, match="--confirm pf_demo"):
        demo_reset.main([], interactive=False)

    assert reset_calls == []


def test_at_a_terminal_it_asks_for_the_database_name(reset_calls: list[Settings]) -> None:
    demo_reset.main([], interactive=True, ask=_typed("pf_demo"))

    assert len(reset_calls) == 1


def test_at_a_terminal_a_wrong_answer_resets_nothing(reset_calls: list[Settings]) -> None:
    with pytest.raises(SystemExit):
        demo_reset.main([], interactive=True, ask=_typed("yes"))

    assert reset_calls == []
