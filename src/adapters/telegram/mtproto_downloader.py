import os
import asyncio
from pathlib import Path
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError, AuthRestartError, FloodWaitError, RPCError


class MtprotoDownloader:
    def __init__(self):
        api_id = int(os.getenv("TG_API_ID"))
        api_hash = os.getenv("TG_API_HASH")
        phone = os.getenv("TG_PHONE")
        password = os.getenv("TG_PASSWORD", "")

        self.phone = phone
        self.password = password

        session_path = Path("data") / "telethon"
        session_path.parent.mkdir(parents=True, exist_ok=True)
        self.client = TelegramClient(str(session_path), api_id, api_hash)

    async def ensure_login(self):
        # бесконечно пытаемся залогиниться, пока сеть/телега не оживёт
        await self.client.connect()

        if await self.client.is_user_authorized():
            return

        for attempt in range(30):
            try:
                await self.client.send_code_request(self.phone)
                code = input("Введи код из Telegram: ").strip()

                try:
                    await self.client.sign_in(self.phone, code)
                except SessionPasswordNeededError:
                    pw = self.password or input("Введи пароль 2FA Telegram: ").strip()
                    await self.client.sign_in(password=pw)

                # успех
                return

            except AuthRestartError:
                # Telegram попросил перезапустить авторизацию
                await asyncio.sleep(3)

            except FloodWaitError as e:
                # Telegram попросил подождать
                await asyncio.sleep(int(e.seconds) + 1)

            except (RPCError, OSError) as e:
                # сетевые/телеграмные ошибки — подождём и попробуем снова
                await asyncio.sleep(3)

        raise RuntimeError("Не удалось авторизоваться в MTProto после множества попыток")

    async def download_message_media(self, chat_id: int, message_id: int, dest: Path):
        msg = await self.client.get_messages(chat_id, ids=message_id)
        if not msg:
            return False

        dest.parent.mkdir(parents=True, exist_ok=True)
        out = await self.client.download_media(msg, file=str(dest))
        return out is not None
