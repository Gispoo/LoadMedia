from adapters.yandex.storage import YandexDiskStorage, normalize_disk_path
from adapters.metadata.editor import apply_datetime_to_jpeg
from pathlib import Path


async def save_file(
    local_path: Path,
    filename: str,
    disk_token: str,
    folder: str,
    dt=None
):
    if dt and local_path.suffix.lower() in (".jpg", ".jpeg"):
        apply_datetime_to_jpeg(local_path, dt)

    storage = YandexDiskStorage(disk_token)

    folder_norm = normalize_disk_path(folder)
    await storage.ensure_folder(folder_norm)

    remote = folder_norm.rstrip("/") + "/" + filename
    await storage.upload(local_path, remote)
