"""Retrieval evaluation of the Copilot: ``python -m app.cli.copilot_eval``.

By default it uses the fake providers: nothing leaves the machine and nothing costs money, and the figures only prove
the script works. ``--provider configured`` uses the services named in the environment (Bedrock and Pinecone); it
prints an estimate of what it will embed and what that costs, and does nothing until the person types ``yes``.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from app.copilot.eval_corpus import DEFAULT_EVAL_DIR, CorpusError, load_documents, load_questions
from app.copilot.evaluation import estimate_run, run_evaluation
from app.copilot.providers import build_providers
from app.core.config import Settings, get_settings

CONFIRMATION = "yes"
EXIT_OK = 0
EXIT_REFUSED = 2


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="copilot_eval", description=__doc__)
    parser.add_argument(
        "--provider",
        choices=("fake", "configured"),
        default="fake",
        help="fake (default, free, offline) or configured (the real services named in the environment)",
    )
    parser.add_argument("--corpus", type=Path, default=DEFAULT_EVAL_DIR / "corpus.json")
    parser.add_argument("--questions", type=Path, default=DEFAULT_EVAL_DIR / "questions.json")
    parser.add_argument("--output", type=Path, help="also write the full report here as JSON")
    return parser.parse_args(argv)


def _fake_settings() -> Settings:
    return get_settings().model_copy(update={"copilot_enabled": True, "copilot_provider": "fake"})


def _refusal(settings: Settings) -> str | None:
    """Why a run against the configured services cannot start, or None when it may."""
    if settings.demo_mode:
        return "Demo mode is on: the Copilot never calls real services there."
    if not settings.copilot_enabled:
        return "COPILOT_ENABLED is not true, so no services are configured. Use --provider fake for an offline run."
    if settings.copilot_provider == "fake":
        return "COPILOT_PROVIDER is 'fake'. Use --provider fake for an offline run."
    return None


def _confirm(settings: Settings, estimate_lines: Sequence[str], ask: Callable[[str], str]) -> bool:
    print("This run calls real services and is billed to the configured AWS and Pinecone accounts.")
    print(f"  embedding model: {settings.copilot_embedding_model_id}, region {settings.copilot_aws_region}")
    print(f"  vector index:    {settings.copilot_pinecone_index_name}")
    for line in estimate_lines:
        print(f"  {line}")
    return ask(f"Type '{CONFIRMATION}' to continue, anything else cancels: ").strip().lower() == CONFIRMATION


def main(argv: Sequence[str] | None = None, *, ask: Callable[[str], str] = input) -> int:
    args = parse_args(argv)
    try:
        documents = load_documents(args.corpus)
        questions = load_questions(args.questions, documents)
    except CorpusError as error:
        print(f"Cannot run: {error}", file=sys.stderr)
        return EXIT_REFUSED

    if args.provider == "fake":
        settings = _fake_settings()
    else:
        settings = get_settings()
        reason = _refusal(settings)
        if reason:
            print(reason, file=sys.stderr)
            return EXIT_REFUSED
        estimate = estimate_run(documents, questions, settings)
        cost = f"${estimate.cost_usd}" if estimate.cost_usd is not None else "unknown (no COPILOT_PRICE_EMBED_PER_1K)"
        lines = [
            f"{estimate.documents} documents, {estimate.chunks} chunks, {estimate.questions} questions",
            f"about {estimate.embedding_tokens} embedding tokens, estimated cost {cost}",
            "no chat model is called; the temporary vectors are deleted afterwards",
        ]
        if not _confirm(settings, lines, ask):
            print("Cancelled. Nothing was called.", file=sys.stderr)
            return EXIT_REFUSED

    # Real clients are built only here, after the confirmation.
    providers = build_providers(settings)
    report = asyncio.run(run_evaluation(providers, settings, documents, questions, provider_name=args.provider))
    print(report.summary_text())
    if args.output:
        args.output.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
