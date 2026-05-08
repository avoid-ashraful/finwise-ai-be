import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finwise.settings.dev")

app = Celery("finwise")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
