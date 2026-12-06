"""The Copilot's documentation stays in step with its settings: a new setting that nobody documented fails here."""

import re
from pathlib import Path

from app.copilot.eval_corpus import REPO_ROOT
from app.core.config import Settings

ENV_EXAMPLE = REPO_ROOT / ".env.example"
SETUP = REPO_ROOT / "docs" / "copilot" / "SETUP.md"
REQUIRED_FOR_AWS = (
    "COPILOT_CHAT_MODEL_ID",
    "COPILOT_EMBEDDING_MODEL_ID",
    "COPILOT_PINECONE_API_KEY",
    "COPILOT_PINECONE_INDEX_NAME",
)


def copilot_settings_names() -> set[str]:
    return {name.upper() for name in Settings.model_fields if name.startswith("copilot_")}


def test_every_copilot_setting_is_listed_in_the_env_example() -> None:
    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    listed = set(re.findall(r"^#? ?(COPILOT_[A-Z0-9_]+)=", text, re.MULTILINE))

    assert copilot_settings_names() - listed == set()
    assert listed - copilot_settings_names() == set()


def test_the_env_example_ships_the_copilot_switched_off() -> None:
    text = ENV_EXAMPLE.read_text(encoding="utf-8")

    assert re.search(r"^# COPILOT_ENABLED=false$", text, re.MULTILINE)
    assert not re.search(r"^COPILOT_[A-Z_]+=", text, re.MULTILINE), "Copilot settings must ship commented out"


def test_the_setup_guide_names_every_setting_the_application_requires() -> None:
    text = SETUP.read_text(encoding="utf-8")

    for name in REQUIRED_FOR_AWS:
        assert name in text


def test_the_setup_guide_sets_the_budget_alert_before_anything_that_spends_money() -> None:
    text = SETUP.read_text(encoding="utf-8")

    budget = text.index("## 1. Put a budget alert")
    assert budget < text.index("## 3. Choose the Bedrock models")
    assert budget < text.index("## 6. Run the smoke check")


def test_the_relative_links_in_the_setup_guide_point_at_files_that_exist() -> None:
    text = SETUP.read_text(encoding="utf-8")

    for target in re.findall(r"\]\((?!https?:|#)([^)#]+)", text):
        assert (SETUP.parent / target).resolve().exists(), target


def test_the_documented_commands_exist() -> None:
    text = SETUP.read_text(encoding="utf-8")

    for module in re.findall(r"python -m (app\.cli\.[a-z_]+)", text):
        assert (REPO_ROOT / "backend" / Path(*module.split(".")).with_suffix(".py")).exists(), module
