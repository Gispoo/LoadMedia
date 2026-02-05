import aiohttp
import aiofiles
from pathlib import Path


class TelegramFileDownloader:
    def __init__(self, bot_token: str):
        self.bot_token = bot_token

    async def download_by_file_path(self, file_path: str, dest: Path, timeout_sec: int = 600):
        url = f"https://api.telegram.org/file/bot{self.bot_token}/{file_path}"

        timeout = aiohttp.ClientTimeout(total=timeout_sec)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                resp.raise_for_status()
                dest.parent.mkdir(parents=True, exist_ok=True)

                async with aiofiles.open(dest, "wb") as f:
                    async for chunk in resp.content.iter_chunked(1024 * 1024):
                        await f.write(chunk)
