import aiohttp
import asyncio
from pathlib import Path


def normalize_disk_path(p: str) -> str:
    p = p.strip()
    if not p:
        return "disk:/Telegram"
    if p.startswith("disk:"):
        return p
    if p.startswith("/"):
        return "disk:" + p
    return "disk:/" + p


class YandexDiskStorage:
    def __init__(self, token: str):
        self.token = token
        self.base_url = "https://cloud-api.yandex.net/v1/disk/resources"

    async def ensure_folder(self, path: str):
        path = normalize_disk_path(path)
        headers = {"Authorization": f"OAuth {self.token}"}

        parts = path[len("disk:/"):].strip("/").split("/")
        current = "disk:/"

        async with aiohttp.ClientSession(headers=headers) as s:
            for part in parts:
                if not part:
                    continue
                current = current.rstrip("/") + "/" + part
                async with s.put(self.base_url, params={"path": current}) as r:
                    if r.status not in (201, 409):
                        text = await r.text()
                        raise RuntimeError(f"Yandex ensure_folder failed: {r.status} {text}")

    async def upload(self, local: Path, remote_path: str):
        remote_path = normalize_disk_path(remote_path)
        headers = {"Authorization": f"OAuth {self.token}"}

        timeout = aiohttp.ClientTimeout(total=3600)  # на большие файлы
        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as s:
            async with s.get(
                f"{self.base_url}/upload",
                params={"path": remote_path, "overwrite": "true"}
            ) as r:
                data = await r.json(content_type=None)
                if r.status != 200 or "href" not in data:
                    raise RuntimeError(f"Yandex upload-url failed: {r.status} {data}")
                href = data["href"]


            with local.open("rb") as f:
                for attempt in range(5):
                    try:
                        f.seek(0)
                        async with s.put(href, data=f) as r2:
                            if r2.status not in (201, 202):
                                text = await r2.text()
                                raise RuntimeError(f"Yandex upload PUT failed: {r2.status} {text}")
                        break
                    except (aiohttp.ClientOSError, aiohttp.ServerDisconnectedError, aiohttp.ClientConnectorError) as e:
                        if attempt == 4:
                            raise
                        await asyncio.sleep(2 + attempt * 2)

