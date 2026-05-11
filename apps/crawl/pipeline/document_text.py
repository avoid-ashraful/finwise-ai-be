from __future__ import annotations

import io
import re
from dataclasses import dataclass

from apps.core.storage import FileSystemStorageClient


@dataclass
class ParsedDocument:
    text: str
    page_count: int | None
    table_chunks: list[dict]


def extract_parsed_text(*, content: bytes, mime_type: str, source_url: str) -> ParsedDocument:
    normalized_mime = (mime_type or "").split(";")[0].strip().lower()
    source_url = source_url.lower()

    if normalized_mime in {"text/html", "text/plain"} or source_url.endswith((".html", ".htm")):
        text = _html_to_text(content.decode("utf-8", errors="ignore"))
        return ParsedDocument(text=text, page_count=1, table_chunks=[])

    if normalized_mime == "application/pdf" or source_url.endswith(".pdf"):
        text, page_count = _extract_pdf_text(content)
        return ParsedDocument(text=text, page_count=page_count, table_chunks=[])

    text = content.decode("utf-8", errors="ignore")
    return ParsedDocument(text=text.strip(), page_count=None, table_chunks=[])


def run_ocr_on_document_bytes(*, content: bytes, mime_type: str) -> str:
    try:
        from pdf2image import convert_from_bytes
        import pytesseract
    except ImportError:
        return ""

    normalized_mime = (mime_type or "").split(";")[0].strip().lower()
    if normalized_mime != "application/pdf":
        return ""

    texts: list[str] = []
    for image in convert_from_bytes(content):
        text = pytesseract.image_to_string(image).strip()
        if text:
            texts.append(text)
    return "\n\n".join(texts)


def persist_parsed_outputs(*, document, parsed: ParsedDocument, ocr_text: str = "") -> None:
    storage = FileSystemStorageClient()
    update_fields: list[str] = ["page_count", "updated_at"]
    document.page_count = parsed.page_count

    if parsed.text.strip():
        document.parsed_text_storage_key = f"processed/{document.id}/parsed.txt"
        storage.write_bytes(document.parsed_text_storage_key, parsed.text.encode("utf-8"))
        update_fields.append("parsed_text_storage_key")

    if ocr_text.strip():
        document.ocr_text_storage_key = f"processed/{document.id}/ocr.txt"
        storage.write_bytes(document.ocr_text_storage_key, ocr_text.encode("utf-8"))
        update_fields.append("ocr_text_storage_key")

    document.save(update_fields=update_fields)


def _html_to_text(value: str) -> str:
    without_scripts = re.sub(r"<(script|style).*?>.*?</\1>", " ", value, flags=re.I | re.S)
    without_tags = re.sub(r"<[^>]+>", " ", without_scripts)
    return re.sub(r"\s+", " ", without_tags).strip()


def _extract_pdf_text(content: bytes) -> tuple[str, int | None]:
    try:
        from pypdf import PdfReader
    except ImportError:
        return content.decode("utf-8", errors="ignore").strip(), None

    try:
        reader = PdfReader(io.BytesIO(content))
        page_texts: list[str] = []
        for page in reader.pages:
            text = (page.extract_text() or "").strip()
            if text:
                page_texts.append(text)
        return "\n\n".join(page_texts).strip(), len(reader.pages)
    except Exception:
        return content.decode("utf-8", errors="ignore").strip(), None
