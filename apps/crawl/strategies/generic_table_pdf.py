from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class GenericTablePdfStrategy:
    min_text_length_for_ocr_skip: int = 24

    def discover_urls(self, data_source):
        return [data_source.discovery_url]

    def filter_documents(self, candidates):
        return list(dict.fromkeys(candidates))

    def classify_document(self, document):
        mime = getattr(document, "mime", "") or ""
        url = getattr(document, "url", "") or ""
        if mime == "application/pdf" or url.lower().endswith(".pdf"):
            return "pdf"
        return "web"

    def extract_text(self, document):
        return getattr(document, "parsed_text", "")

    def should_run_ocr(self, document, parsed_text):
        if getattr(document, "mime", "") != "application/pdf":
            return False
        normalized = re.sub(r"\s+", " ", parsed_text or "").strip()
        return len(normalized) < self.min_text_length_for_ocr_skip

    def build_chunks(self, text, kind):
        cleaned = re.sub(r"\s+", " ", text or "").strip()
        if not cleaned:
            return []
        return [{"kind": kind, "text": cleaned}]
