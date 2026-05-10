from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError

from apps.core.enums import ExtractedFactStatusChoices, FieldDataTypeChoices
from apps.core.validators import validate_currency_code
from apps.extraction.models import ExtractedFact, ExtractionRun, FieldSchema

LOW_CONFIDENCE_THRESHOLD = Decimal("0.8500")
VALIDATORS = {
    "currency_code": validate_currency_code,
}


def persist_extracted_fact(
    *,
    run: ExtractionRun,
    field_path: str,
    raw_value: Any,
    page_no: int | None,
    bbox: dict[str, Any] | None,
    confidence: Decimal | None,
) -> ExtractedFact:
    field_schema = FieldSchema.objects.get(field_path=field_path)
    normalized_value = _normalize_value(field_schema=field_schema, raw_value=raw_value)
    _run_validator(field_schema=field_schema, normalized_value=normalized_value)

    fact = ExtractedFact.objects.create(
        extraction_run=run,
        source_document=run.source_document,
        field_schema=field_schema,
        page_no=page_no,
        bbox_json=bbox or {},
        value_text="" if raw_value is None else str(raw_value),
        value_normalized={"value": normalized_value},
        confidence=confidence,
        status=_resolve_status(field_schema=field_schema, confidence=confidence),
    )
    return fact


def _normalize_value(*, field_schema: FieldSchema, raw_value: Any) -> Any:
    data_type = field_schema.data_type

    if data_type == FieldDataTypeChoices.STRING:
        return "" if raw_value is None else str(raw_value)

    if data_type == FieldDataTypeChoices.DECIMAL:
        if raw_value is None:
            raise ValidationError("Decimal value is required.")
        try:
            return str(Decimal(str(raw_value).replace(",", "")).quantize(Decimal("0.01")))
        except InvalidOperation as exc:
            raise ValidationError("Invalid decimal value.") from exc

    if data_type == FieldDataTypeChoices.INTEGER:
        try:
            return int(str(raw_value).replace(",", ""))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Invalid integer value.") from exc

    if data_type == FieldDataTypeChoices.BOOLEAN:
        if isinstance(raw_value, bool):
            return raw_value
        normalized = str(raw_value).strip().lower()
        if normalized in {"true", "1", "yes"}:
            return True
        if normalized in {"false", "0", "no"}:
            return False
        raise ValidationError("Invalid boolean value.")

    if data_type == FieldDataTypeChoices.ENUM:
        normalized = "" if raw_value is None else str(raw_value)
        if normalized not in field_schema.enum_values:
            raise ValidationError(f"Value must be one of: {', '.join(field_schema.enum_values)}")
        return normalized

    if data_type == FieldDataTypeChoices.JSON:
        if not isinstance(raw_value, (dict, list)):
            raise ValidationError("Invalid JSON value.")
        return raw_value

    if data_type == FieldDataTypeChoices.DATE:
        if hasattr(raw_value, "isoformat"):
            return raw_value.isoformat()
        raise ValidationError("Invalid date value.")

    raise ValidationError(f"Unsupported field data type: {data_type}")


def _run_validator(*, field_schema: FieldSchema, normalized_value: Any) -> None:
    if not field_schema.validator_key:
        return

    validator = VALIDATORS.get(field_schema.validator_key)
    if validator is None:
        raise ValidationError(f"Unknown validator key: {field_schema.validator_key}")

    validator(normalized_value)


def _resolve_status(*, field_schema: FieldSchema, confidence: Decimal | None) -> str:
    if field_schema.is_high_risk:
        return ExtractedFactStatusChoices.PENDING

    if confidence is None or confidence < LOW_CONFIDENCE_THRESHOLD:
        return ExtractedFactStatusChoices.PENDING

    return ExtractedFactStatusChoices.AUTO_APPROVED
