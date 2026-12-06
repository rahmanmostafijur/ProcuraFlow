"""The small types of ingestion, kept apart from ``loaders`` so importing them does not import pypdf and LangChain."""

from dataclasses import dataclass


class IngestionError(Exception):
    """A file that cannot be indexed. The message is written for the person who uploaded it."""


@dataclass(frozen=True)
class Chunk:
    text: str
    page: int | None
    index: int
