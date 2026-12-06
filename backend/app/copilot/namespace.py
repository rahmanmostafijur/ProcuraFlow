"""The one place that names the vector namespace.

ProcuraFlow serves a single organisation today, so every vector lives in one namespace. When per-tenant namespaces are
added, this function is the only thing that changes: callers already pass what they have (nothing, for now).
"""

from app.core.config import Settings, get_settings

DEFAULT_ORGANISATION = "default"


def vector_namespace(organisation: str | None = None, *, settings: Settings | None = None) -> str:
    """The namespace for an organisation's vectors, for example ``procuraflow-default``."""
    config = settings or get_settings()
    return f"{config.copilot_namespace_prefix}-{organisation or DEFAULT_ORGANISATION}"
