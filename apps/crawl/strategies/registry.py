from __future__ import annotations

from apps.crawl.strategies.generic_table_pdf import GenericTablePdfStrategy

STRATEGIES = {
    "generic_table_pdf": GenericTablePdfStrategy(),
}


def get_strategy(key: str):
    try:
        return STRATEGIES[key]
    except KeyError as exc:
        raise KeyError(f"Unsupported strategy: {key}") from exc
