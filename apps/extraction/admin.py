from django.contrib import admin

from .models import (
    ExtractedFact,
    ExtractionPrompt,
    ExtractionRun,
    FieldSchema,
    ReviewDecision,
    ReviewTask,
)

for model in [
    FieldSchema,
    ExtractionPrompt,
    ExtractionRun,
    ExtractedFact,
    ReviewTask,
    ReviewDecision,
]:
    admin.site.register(model)
