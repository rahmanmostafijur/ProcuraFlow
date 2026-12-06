"""What every command that can reach the real AWS and Pinecone services checks first: that it is allowed to, and that a
person has seen what it will cost and typed ``yes``. Nothing here builds a client."""

from collections.abc import Callable, Sequence

from app.core.config import Settings

CONFIRMATION = "yes"


def refusal_reason(settings: Settings) -> str | None:
    """Why a run against the configured services cannot start, or None when it may."""
    if settings.demo_mode:
        return "Demo mode is on: the Copilot never calls real services there."
    if not settings.copilot_enabled:
        return "COPILOT_ENABLED is not true, so no services are configured."
    if settings.copilot_provider == "fake":
        return "COPILOT_PROVIDER is 'fake', so there are no real services to use."
    return None


def confirm_spend(settings: Settings, estimate_lines: Sequence[str], ask: Callable[[str], str]) -> bool:
    """Show where the calls go and what they will cost, then ask. Only the exact word ``yes`` counts."""
    print("This run calls real services and is billed to the configured AWS and Pinecone accounts.")
    print(f"  chat model:      {settings.copilot_chat_model_id}, region {settings.copilot_aws_region}")
    print(f"  embedding model: {settings.copilot_embedding_model_id}")
    print(f"  vector index:    {settings.copilot_pinecone_index_name}")
    for line in estimate_lines:
        print(f"  {line}")
    return ask(f"Type '{CONFIRMATION}' to continue, anything else cancels: ").strip().lower() == CONFIRMATION
