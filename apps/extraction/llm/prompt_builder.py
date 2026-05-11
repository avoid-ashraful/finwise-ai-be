from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RenderedExtractionPrompt:
    body: str
    expected_schema: dict


def build_typed_extraction_prompt(*, prompt, field_schemas) -> RenderedExtractionPrompt:
    ordered_fields = list(field_schemas)
    field_lines = []
    for field in ordered_fields:
        description = field.description or "No description provided."
        enum_suffix = f" Allowed values: {', '.join(field.enum_values)}." if field.enum_values else ""
        risk_suffix = " High risk: yes." if field.is_high_risk else " High risk: no."
        field_lines.append(
            f"- {field.field_path} | type={field.data_type} | {description}{enum_suffix}{risk_suffix}"
        )

    body = (
        f"{prompt.body.strip()}\n\n"
        "Return JSON with a top-level `facts` array. Each fact must use one of the allowed field_path values and a typed value that matches the schema.\n\n"
        "Field schema contract:\n"
        + "\n".join(field_lines)
    )

    expected_schema = {
        "type": "object",
        "properties": {
            "facts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "field_path": {
                            "type": "string",
                            "enum": [field.field_path for field in ordered_fields],
                        },
                        "value": {
                            "description": "Typed value aligned to the field schema for the selected field_path.",
                        },
                        "page_no": {"type": ["integer", "null"]},
                        "confidence": {"type": ["number", "null"]},
                    },
                    "required": ["field_path", "value"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["facts"],
        "additionalProperties": False,
    }

    return RenderedExtractionPrompt(body=body, expected_schema=expected_schema)
