import hashlib
import mimetypes
from pathlib import Path

from django.db import transaction

from apps.core.storage import FileSystemStorageClient, StorageClient
from apps.sources.models import SourceDocument


def _guess_extension(*, url: str, mime: str) -> str:
    suffix = Path(url).suffix.lower()
    if suffix:
        return suffix

    guessed = mimetypes.guess_extension(mime, strict=False) if mime else None
    return guessed or ".bin"


def _build_storage_key(*, bank_slug: str, url: str, content_hash: str, mime: str) -> str:
    extension = _guess_extension(url=url, mime=mime)
    return f"{bank_slug}/{content_hash[:2]}/{content_hash}{extension}"


def write_source_document(
    *,
    bank,
    url: str,
    content: bytes,
    fetched_at,
    fetch_method: str,
    data_source=None,
    final_url: str = "",
    mime: str = "",
    http_status: int | None = None,
    etag: str = "",
    last_modified_header: str = "",
    effective_date_detected=None,
    page_count: int | None = None,
    storage_client: StorageClient | None = None,
):
    content_hash = hashlib.sha256(content).hexdigest()
    existing_document = (
        SourceDocument.objects.filter(bank=bank, url=url, content_hash=content_hash)
        .order_by("-version", "-created_at")
        .first()
    )
    resolved_final_url = final_url or url

    if existing_document is not None:
        update_fields = []
        field_updates = {"fetch_method": fetch_method, "last_seen_at": fetched_at}

        optional_updates = {
            "data_source": data_source,
            "mime": mime,
            "etag": etag,
            "last_modified_header": last_modified_header,
        }
        for field_name, value in optional_updates.items():
            if value:
                field_updates[field_name] = value

        if final_url:
            field_updates["final_url"] = final_url
        if http_status is not None:
            field_updates["http_status"] = http_status
        if effective_date_detected is not None:
            field_updates["effective_date_detected"] = effective_date_detected
        if page_count is not None:
            field_updates["page_count"] = page_count

        for field_name, value in field_updates.items():
            if getattr(existing_document, field_name) != value:
                setattr(existing_document, field_name, value)
                update_fields.append(field_name)

        if update_fields:
            existing_document.save(update_fields=[*update_fields, "updated_at"])

        return existing_document

    previous_document = (
        SourceDocument.objects.filter(bank=bank, url=url)
        .order_by("-version", "-created_at")
        .first()
    )
    next_version = 1 if previous_document is None else previous_document.version + 1
    storage_key = _build_storage_key(
        bank_slug=bank.slug,
        url=resolved_final_url,
        content_hash=content_hash,
        mime=mime,
    )
    writer = storage_client or FileSystemStorageClient()

    with transaction.atomic():
        writer.write_bytes(storage_key, content)

        if previous_document is not None and previous_document.archived_at != fetched_at:
            previous_document.archived_at = fetched_at
            previous_document.save(update_fields=["archived_at", "updated_at"])

        return SourceDocument.objects.create(
            bank=bank,
            data_source=data_source,
            url=url,
            final_url=resolved_final_url,
            mime=mime,
            http_status=http_status,
            content_hash=content_hash,
            bytes_storage_key=storage_key,
            byte_size=len(content),
            page_count=page_count,
            etag=etag,
            last_modified_header=last_modified_header,
            fetch_method=fetch_method,
            fetched_at=fetched_at,
            last_seen_at=fetched_at,
            effective_date_detected=effective_date_detected,
            version=next_version,
            supersedes=previous_document,
        )
