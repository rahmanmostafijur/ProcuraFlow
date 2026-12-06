"""The evaluation's invented contracts and its questions, read from ``docs/copilot/eval``.

``corpus.json`` lists documents as plain page text; the evaluation turns them into PDFs and runs them through the same
parser and splitter as an upload. ``questions.json`` lists questions with the document and page that answer each one,
or an empty ``expected`` for a question the documents cannot answer (the Copilot should say it does not know).
"""

import json
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_EVAL_DIR = REPO_ROOT / "docs" / "copilot" / "eval"


class CorpusError(ValueError):
    """The corpus or the question list is malformed. The message says what and where."""


@dataclass(frozen=True)
class EvalDocument:
    file: str
    title: str
    pages: tuple[str, ...]


@dataclass(frozen=True)
class ExpectedSource:
    file: str
    page: int


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    question: str
    expected: tuple[ExpectedSource, ...]

    @property
    def is_answerable(self) -> bool:
        return bool(self.expected)


def _read_json(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise CorpusError(f"{path} could not be read: {error.strerror or type(error).__name__}") from error
    except ValueError as error:
        raise CorpusError(f"{path} is not valid JSON") from error
    if not isinstance(data, dict):
        raise CorpusError(f"{path} must hold a JSON object")
    return data


def _entries(data: dict[str, object], key: str, path: Path) -> list[dict[str, object]]:
    entries = data.get(key)
    if not isinstance(entries, list) or not entries or not all(isinstance(entry, dict) for entry in entries):
        raise CorpusError(f"{path} needs a non-empty list called '{key}'")
    return entries


def load_documents(path: Path) -> list[EvalDocument]:
    documents = []
    for entry in _entries(_read_json(path), "documents", path):
        file, title, pages = entry.get("file"), entry.get("title"), entry.get("pages")
        if not isinstance(file, str) or not file or not isinstance(title, str) or not title:
            raise CorpusError(f"{path}: every document needs a 'file' and a 'title'")
        if (
            not isinstance(pages, list)
            or not pages
            or not all(isinstance(page, str) and page.strip() for page in pages)
        ):
            raise CorpusError(f"{path}: document '{file}' needs a non-empty list of page texts")
        documents.append(EvalDocument(file=file, title=title, pages=tuple(pages)))
    names = [document.file for document in documents]
    if len(set(names)) != len(names):
        raise CorpusError(f"{path}: document file names must be unique")
    return documents


def _expected_source(raw: object, by_file: dict[str, EvalDocument], question_id: str) -> ExpectedSource:
    if not isinstance(raw, dict):
        raise CorpusError(f"question {question_id}: each expected source must be an object")
    file, page = raw.get("file"), raw.get("page")
    document = by_file.get(file) if isinstance(file, str) else None
    if document is None:
        raise CorpusError(f"question {question_id}: expected file {file!r} is not in the corpus")
    if not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= len(document.pages):
        raise CorpusError(f"question {question_id}: page {page!r} is not a page of {document.file}")
    return ExpectedSource(file=document.file, page=page)


def load_questions(path: Path, documents: list[EvalDocument]) -> list[EvalQuestion]:
    by_file = {document.file: document for document in documents}
    questions = []
    for entry in _entries(_read_json(path), "questions", path):
        question_id, text, expected = entry.get("id"), entry.get("question"), entry.get("expected")
        if not isinstance(question_id, str) or not question_id or not isinstance(text, str) or not text.strip():
            raise CorpusError(f"{path}: every question needs an 'id' and a 'question'")
        if not isinstance(expected, list):
            raise CorpusError(f"question {question_id}: 'expected' must be a list (empty when unanswerable)")
        questions.append(
            EvalQuestion(
                id=question_id,
                question=text.strip(),
                expected=tuple(_expected_source(raw, by_file, question_id) for raw in expected),
            )
        )
    ids = [question.id for question in questions]
    if len(set(ids)) != len(ids):
        raise CorpusError(f"{path}: question ids must be unique")
    return questions
