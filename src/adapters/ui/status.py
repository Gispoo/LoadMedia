import time
from dataclasses import dataclass


@dataclass
class Counters:
    total: int
    ok: int = 0
    too_big_500: int = 0
    tg_limit: int = 0
    timeout: int = 0
    not_media: int = 0
    errors: int = 0


class Status:
    def __init__(self, bot, chat_id: int, message_id: int):
        self.bot = bot
        self.chat_id = chat_id
        self.message_id = message_id
        self._last_edit = 0.0

    @staticmethod
    async def create(bot, source_message, total: int):
        m = await source_message.answer(f"⏳ Загрузка: 0/{total}")
        return Status(bot, m.chat.id, m.message_id)

    def _render(self, c: Counters, done: bool = False) -> str:
        lines = []
        if done:
            lines.append(f"✅ Готово: {c.ok}/{c.total}")
        else:
            lines.append(f"⏳ Загрузка: {c.ok}/{c.total}")

        # показываем только если > 0
        if c.too_big_500 > 0:
            lines.append(f"⏭️ >500MB: {c.too_big_500}")
        if c.tg_limit > 0:
            lines.append(f"⏭️ лимит TG: {c.tg_limit}")
        if c.timeout > 0:
            lines.append(f"⏭️ таймаут: {c.timeout}")
        if c.not_media > 0:
            lines.append(f"⏭️ не медиа: {c.not_media}")
        if c.errors > 0:
            lines.append(f"❌ ошибки: {c.errors}")

        return "\n".join(lines)

    async def update(self, c: Counters, force: bool = False):
        now = time.time()
        if not force and (now - self._last_edit) < 1.2:
            return
        self._last_edit = now

        text = self._render(c, done=False)
        try:
            await self.bot.edit_message_text(text, chat_id=self.chat_id, message_id=self.message_id)
        except Exception:
            pass

    async def finish(self, c: Counters):
        text = self._render(c, done=True)
        try:
            await self.bot.edit_message_text(text, chat_id=self.chat_id, message_id=self.message_id)
        except Exception:
            pass
