"""Turning an uploaded PDF or text file into LangChain documents and then into chunks.

PDFs are read page by page with ``pypdf`` (the same parser LangChain's PDF loaders use), in a child process with a time
limit when the server does it (``pdf_isolation``), and each page becomes a ``Document`` carrying its page number, so an
answer can cite document and page. A PDF with no text layer (a scan) is
refused with a clear message: there is no OCR. Anything unreadable, encrypted or absurdly large is refused rather than
risked, and every refusal is an ``IngestionError`` whose message is safe to show the uploader.
"""

import logging

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.copilot.ingest_types import Chunk, IngestionError
from app.copilot.pdf_isolation import read_pdf_pages_isolated, refusal_message
from app.copilot.pdf_worker import UNREADABLE, PdfRefusedError, read_pdf_pages
from app.copilot.text import clean_untrusted
from app.core.file_types import KINDS, PDF, TXT

logger = logging.getLogger(__name__)

# More text than this from one file is treated as a decompression or content bomb, not a contract.
MAX_EXTRACTED_CHARACTERS = 3_000_000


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


def _page_documents(pages: list[tuple[int, str]]) -> list[Document]:
    documents = [
        Document(page_content=cleaned, metadata={"page": number})
        for number, text in pages
        if (cleaned := clean_untrusted(text))
    ]
    if not documents:
        raise IngestionError("The PDF has no text layer (it may be a scan), so it cannot be searched.")
    return documents


def _parse_pdf(data: bytes, max_pages: int) -> list[Document]:
    """Read a PDF in this process. The server uses ``parse_document_isolated`` instead; this is for tools and tests
    that read files they made themselves."""
    try:
        pages = read_pdf_pages(data, max_pages, MAX_EXTRACTED_CHARACTERS)
    except PdfRefusedError as refusal:
        if refusal.code == UNREADABLE:
            logger.warning("pdf could not be read")
        raise IngestionError(refusal_message(refusal.code, refusal.detail, max_pages)) from None
    return _page_documents(pages)


async def parse_document_isolated(
    data: bytes, content_type: str, *, max_pages: int, max_bytes: int, timeout_seconds: int
) -> list[Document]:
    """Like ``parse_document``, but a PDF is read in a child process that is killed after ``timeout_seconds``, and a
    file over ``max_bytes`` is refused without being read. Raises IngestionError."""
    if content_type != KINDS[PDF][0]:
        return parse_document(data, content_type, max_pages=max_pages)
    pages = await read_pdf_pages_isolated(
        data,
        max_pages=max_pages,
        max_characters=MAX_EXTRACTED_CHARACTERS,
        max_bytes=max_bytes,
        timeout_seconds=timeout_seconds,
    )
    return _page_documents(pages)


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
