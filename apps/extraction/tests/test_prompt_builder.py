import pytest

from apps.core.enums import FieldDataTypeChoices
from apps.extraction.llm.prompt_builder import build_typed_extraction_prompt
from apps.extraction.models import ExtractionPrompt, FieldSchema


@pytest.mark.django_db
class TestPromptBuilder:
    def test_build_typed_extraction_prompt_includes_field_schema_contract(self):
        prompt = ExtractionPrompt.objects.create(
            key="card-facts",
            version=1,
            model_id="claude-4",
            body="Extract the product facts from the provided source.",
            expected_schema={"type": "array"},
        )
        annual_fee = FieldSchema.objects.create(
            field_path="fees.annual",
            data_type=FieldDataTypeChoices.DECIMAL,
            validator_key="",
            description="Annual fee in BDT",
        )
        network = FieldSchema.objects.create(
            field_path="card.network",
            data_type=FieldDataTypeChoices.ENUM,
            enum_values=["VISA", "MASTERCARD"],
            validator_key="",
            description="Card network",
        )

        rendered = build_typed_extraction_prompt(
            prompt=prompt,
            field_schemas=[annual_fee, network],
        )

        assert "fees.annual" in rendered.body
        assert "DECIMAL" in rendered.body
        assert "card.network" in rendered.body
        assert rendered.expected_schema["properties"]["facts"]["items"]["properties"]["field_path"]["enum"] == [
            "fees.annual",
            "card.network",
        ]
        assert rendered.expected_schema["properties"]["facts"]["items"]["properties"]["value"]["description"] == "Typed value aligned to the field schema for the selected field_path."
