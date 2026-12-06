"""Reading uploaded PDFs and text into chunks, and recognising the file kinds the Copilot accepts."""

import pytest

from app.copilot import loaders
from app.copilot.ingest_types import IngestionError
from app.copilot.loaders import parse_document, split_documents
from app.core.file_types import ATTACHMENT_KINDS, COPILOT_KINDS, KINDS, PDF, TXT, detect_file_type
from tests.copilot_helpers import ACME_CONTRACT_PAGES, make_pdf

PDF_TYPE = KINDS[PDF][0]
TEXT_TYPE = KINDS[TXT][0]
MAX_PAGES = 50


def test_a_pdf_gives_one_document_per_page_with_its_page_number() -> None:
    documents = parse_document(make_pdf(ACME_CONTRACT_PAGES), PDF_TYPE, max_pages=MAX_PAGES)

    assert [d.metadata["page"] for d in documents] == [1, 2, 3]
    assert "net 45 days" in documents[1].page_content


def test_a_page_without_text_is_skipped_but_later_pages_keep_their_numbers() -> None:
    documents = parse_document(make_pdf(["First page text.", "", "Third page text."]), PDF_TYPE, max_pages=MAX_PAGES)

    assert [d.metadata["page"] for d in documents] == [1, 3]


def test_a_pdf_with_no_text_layer_is_refused_with_an_explanation() -> None:
    with pytest.raises(IngestionError, match="no text layer"):
        parse_document(make_pdf(["", ""]), PDF_TYPE, max_pages=MAX_PAGES)


def test_a_password_protected_pdf_is_refused() -> None:
    with pytest.raises(IngestionError, match="password"):
        parse_document(make_pdf(["secret text"], password="s3cret-pass"), PDF_TYPE, max_pages=MAX_PAGES)


def test_a_damaged_pdf_is_refused_without_leaking_parser_details() -> None:
    with pytest.raises(IngestionError, match="could not be read") as error:
        parse_document(b"%PDF-1.7\nthis is not really a pdf \x00\x01", PDF_TYPE, max_pages=MAX_PAGES)

    assert "Traceback" not in str(error.value)


def test_a_pdf_over_the_page_limit_is_refused() -> None:
    with pytest.raises(IngestionError, match="limit is 2"):
        parse_document(make_pdf(["a", "b", "c"]), PDF_TYPE, max_pages=2)


def test_a_pdf_with_more_text_than_the_cap_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loaders, "MAX_EXTRACTED_CHARACTERS", 50)

    with pytest.raises(IngestionError, match="too much text"):
        parse_document(make_pdf(ACME_CONTRACT_PAGES), PDF_TYPE, max_pages=MAX_PAGES)


def test_a_text_file_is_one_document_without_a_page_number() -> None:
    documents = parse_document(b"Payment terms: net 30.\n", TEXT_TYPE, max_pages=MAX_PAGES)

    assert len(documents) == 1
    assert documents[0].metadata["page"] is None
    assert documents[0].page_content == "Payment terms: net 30."


def test_control_characters_are_stripped_from_text_files() -> None:
    documents = parse_document(b"net 30 days" + bytes([7]) + b" ok", TEXT_TYPE, max_pages=MAX_PAGES)

    assert documents[0].page_content == "net 30 days ok"


def test_an_empty_text_file_and_an_unsupported_type_are_refused() -> None:
    with pytest.raises(IngestionError, match="no text"):
        parse_document(b"   \n ", TEXT_TYPE, max_pages=MAX_PAGES)
    with pytest.raises(IngestionError, match="Only PDF"):
        parse_document(b"data", "image/png", max_pages=MAX_PAGES)


def test_chunks_respect_the_size_keep_their_page_and_are_numbered_in_order() -> None:
    long_page = " ".join(f"sentence number {n} about delivery terms." for n in range(120))
    documents = parse_document(make_pdf([long_page, "Short second page."]), PDF_TYPE, max_pages=MAX_PAGES)

    chunks = split_documents(documents, chunk_size=300, chunk_overlap=50)

    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert all(len(c.text) <= 300 for c in chunks)
    assert chunks[0].page == 1
    assert chunks[-1].page == 2
    assert len(chunks) > 3


def test_plain_text_chunks_have_no_page() -> None:
    documents = parse_document(("word " * 400).encode(), TEXT_TYPE, max_pages=MAX_PAGES)

    assert {c.page for c in split_documents(documents, chunk_size=200, chunk_overlap=20)} == {None}


def test_the_copilot_accepts_pdf_and_plain_text_including_text_that_looks_like_a_csv() -> None:
    assert detect_file_type(make_pdf(["x"]), COPILOT_KINDS) == KINDS[PDF]
    assert detect_file_type(b"Payment terms: net 45 days.", COPILOT_KINDS) == KINDS[TXT]
    assert detect_file_type(b"item,price\nbolt,0.12\n", COPILOT_KINDS) == KINDS[TXT]


@pytest.mark.parametrize(
    "data",
    [
        b"\x89PNG\r\n\x1a\n" + b"0" * 20,
        b"<html><body>hi</body></html>",
        bytes([0, 1, 2, 3, 255, 254]),
        b"   ",
        b"PK\x03\x04junk",
    ],
)
def test_the_copilot_refuses_images_markup_binary_and_zip_files(data: bytes) -> None:
    assert detect_file_type(data, COPILOT_KINDS) is None


def test_existing_callers_see_no_change_plain_text_is_still_not_an_attachment_and_csv_is_still_csv() -> None:
    assert TXT not in ATTACHMENT_KINDS
    assert detect_file_type(b"Payment terms: net 45 days.", ATTACHMENT_KINDS) is None
    assert detect_file_type(b"item,price\nbolt,0.12\n", ATTACHMENT_KINDS) == KINDS["csv"]
