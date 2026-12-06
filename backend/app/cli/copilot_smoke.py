"""Check the real Bedrock and Pinecone setup once: ``python -m app.cli.copilot_smoke``.

This calls real services and costs real (small) money, so it refuses unless the Copilot is configured for them, shows
what it will send and an estimated cost, and does nothing until the person types ``yes``. It is never run by the tests
or by the build; ``docs/copilot/SETUP.md`` tells the owner when to run it.
"""

import asyncio
import sys
from collections.abc import Callable, Sequence

from app.cli.copilot_guard import confirm_spend, refusal_reason
from app.copilot.providers import build_providers
from app.copilot.smoke import estimate_smoke, run_smoke
from app.core.config import get_settings

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2


def main(argv: Sequence[str] | None = None, *, ask: Callable[[str], str] = input) -> int:
    if argv:
        print("This command takes no arguments.", file=sys.stderr)
        return EXIT_REFUSED
    settings = get_settings()
    reason = refusal_reason(settings)
    if reason:
        print(reason, file=sys.stderr)
        return EXIT_REFUSED

    estimate = estimate_smoke(settings)
    cost = (
        f"${estimate.cost_usd}"
        if estimate.cost_usd is not None
        else "unknown (the COPILOT_PRICE_* settings are not set)"
    )
    lines = [
        "calls: 2 embeddings, 1 vector write, up to 8 vector queries, 1 chat completion, 1 vector delete",
        f"about {estimate.embedding_tokens} embedding tokens and {estimate.chat_input_tokens} chat input tokens, "
        f"at most {estimate.chat_output_tokens_at_most} chat output tokens",
        f"estimated cost {cost}",
        "it sends two invented sentences and reads none of your documents; what it writes is deleted afterwards",
    ]
    if not confirm_spend(settings, lines, ask):
        print("Cancelled. Nothing was called.", file=sys.stderr)
        return EXIT_REFUSED

    # Real clients are built only here, after the confirmation.
    steps = asyncio.run(run_smoke(build_providers(settings), settings))
    for step in steps:
        print(f"{'PASS' if step.passed else 'FAIL'}  {step.name} ({step.elapsed_ms} ms): {step.detail}")
    return EXIT_OK if all(step.passed for step in steps) else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
