from pathlib import Path

from django.conf import settings


class StorageClient:
    def write_bytes(self, key: str, content: bytes) -> None:
        raise NotImplementedError("Storage client is not implemented yet.")


class FileSystemStorageClient(StorageClient):
    def __init__(self, root: Path | None = None):
        self.root = Path(root or settings.SOURCE_ARCHIVE_ROOT)

    def write_bytes(self, key: str, content: bytes) -> None:
        target_path = self.root / key
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if target_path.exists():
            return
        target_path.write_bytes(content)
