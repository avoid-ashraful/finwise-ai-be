from django.contrib import admin

from .models import BankDataSource, ScheduleChargeURLCandidate, SourceDocument

for model in [BankDataSource, SourceDocument, ScheduleChargeURLCandidate]:
    admin.site.register(model)
