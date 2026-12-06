"""Turning an uploaded PDF or text file into LangChain documents and then into chunks.

PDFs are read page by page with ``pypdf`` (the same parser LangChain's PDF loaders use) and each page becomes a
``Document`` carrying its page number, so an answer can cite document and page. A PDF with no text layer (a scan) is
refused with a clear message: there is no OCR. Anything unreadable, encrypted or absurdly large is refused rather than
risked, and every refusal is an ``IngestionError`` whose message is safe to show the uploader.
"""

import io
import logging
from dataclasses import dataclass

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.copilot.text import clean_untrusted
from app.core.file_types import KINDS, PDF, TXT

logger = logging.getLogger(__name__)

# More text than this from one file is treated as a decompression or content bomb, not a contract.
MAX_EXTRACTED_CHARACTERS = 3_000_000


class IngestionError(Exception):
    """A file that cannot be indexed. The message is written for the person who uploaded it."""


@dataclass(frozen=True)
class Chunk:
    text: str
    page: int | None
    index: int


def parse_document(data: bytes, content_type: str, *, max_pages: int) -> list[Document]:
    """The file's text as documents, one per PDF page (page numbers from 1) or one for a text file."""
    if content_type == KINDS[PDF][0]:
        return _parse_pdf(data, max_pages)
    if content_type == KINDS[TXT][0]:
        return _parse_text(data)
    raise IngestionError("Only PDF and plain text files can be indexed.")


def _parse_text(data: bytes) -> list[Document]:
    text = clean_untrusted(data.decode("utf-8-sig", errors="replace"))
    if not text:
        raise IngestionError("The file has no text to index.")
    if len(text) > MAX_EXTRACTED_CHARACTERS:
        raise IngestionError("The file has too much text to index.")
    return [Document(page_content=text, metadata={"page": None})]


def _parse_pdf(data: bytes, max_pages: int) -> list[Document]:
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise IngestionError("The PDF is password-protected. Remove the password and upload it again.")
        page_total = len(reader.pages)
        if page_total > max_pages:
            raise IngestionError(f"The PDF has {page_total} pages; the limit is {max_pages}.")
        documents: list[Document] = []
        characters = 0
        for number, page in enumerate(reader.pages, start=1):
            text = clean_untrusted(page.extract_text() or "")
            characters += len(text)
            if characters > MAX_EXTRACTED_CHARACTERS:
                raise IngestionError("The PDF has too much text to index.")
            if text:
                documents.append(Document(page_content=text, metadata={"page": number}))
    except IngestionError:
        raise
    except Exception as error:
        # A damaged or hostile PDF can fail in many ways inside the parser; none of them is worth a stack trace to
        # the user, and the error text may quote the file, so only its type is logged.
        logger.warning("pdf could not be read: %s", type(error).__name__)
        raise IngestionError("The PDF could not be read. It may be damaged.") from error
    if not documents:
        raise IngestionError("The PDF has no text layer (it may be a scan), so it cannot be searched.")
    return documents


def split_documents(documents: list[Document], *, chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    chunks: list[Chunk] = []
    for document in splitter.split_documents(documents):
        text = document.page_content.strip()
        if text:
            page = document.metadata.get("page")
            chunks.append(Chunk(text=text, page=int(page) if page else None, index=len(chunks)))
    if not chunks:
        raise IngestionError("The file has no text to index.")
    return chunks
