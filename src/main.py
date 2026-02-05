import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))

import asyncio
import os
import logging
import time
from logging.handlers import RotatingFileHandler
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message
from aiogram.exceptions import TelegramBadRequest
from dotenv import load_dotenv
from datetime import datetime

from persistence.settings import SettingsRepository
from application.save_media import save_file
from adapters.telegram.media_group import MediaGroupCollector
from adapters.telegram.command_parser import parse_save_command
from adapters.telegram.downloader import TelegramFileDownloader
from adapters.telegram.mtproto_downloader import MtprotoDownloader
from adapters.ui.status import Status, Counters



load_dotenv()

LOG_DIR = Path("data") / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger("loadmedia")
logger.setLevel(logging.INFO)

handler = RotatingFileHandler(
    LOG_DIR / "bot.log",
    maxBytes=2_000_000,
    backupCount=5,
    encoding="utf-8"
)
formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
handler.setFormatter(formatter)

logger.addHandler(handler)


bot = Bot(os.getenv("BOT_TOKEN"))
downloader = TelegramFileDownloader(os.getenv("BOT_TOKEN"))
MAX_SIZE_BYTES = 500 * 1024 * 1024  # 500MB

dp = Dispatcher()
settings = SettingsRepository()
collector = MediaGroupCollector()
TMP_DIR = Path("data") / "tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)

mt = MtprotoDownloader()


@dp.message(F.text.startswith("/disk_add"))
async def add_disk(message: Message):
    parts = message.text.split(maxsplit=2)
    if len(parts) < 3:
        await message.answer("Используй так:\n/disk_add ALIAS OAUTH_TOKEN")
        return
    _, alias, token = parts
    settings.add_disk(message.chat.id, alias, token)
    await message.answer(f"Диск `{alias}` добавлен для этой группы")


@dp.message(F.text.startswith("/disk_default"))
async def set_default(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Используй так:\n/disk_default ALIAS")
        return
    _, alias = parts
    settings.set_default(message.chat.id, alias)
    await message.answer(f"Диск `{alias}` установлен по умолчанию для этой группы")


@dp.message(F.text.startswith("/disk_list"))
async def disk_list(message: Message):
    rows = settings.list_disks(message.chat.id)
    if not rows:
        await message.answer("В этой группе нет дисков. Добавь: /disk_add alias token")
        return
    lines = []
    for alias, is_def in rows:
        lines.append(f"{'⭐ ' if is_def else ''}{alias}")
    await message.answer("Диски в этой группе:\n" + "\n".join(lines))

@dp.message(F.media_group_id)
async def track_media_group(message: Message):
    # логируем, что бот реально получает элементы альбома
    kind = "unknown"
    if message.photo:
        kind = "photo"
    elif message.video:
        kind = "video"
    elif message.document:
        kind = "document"

    logger.info(f"media_group incoming gid={message.media_group_id} chat={message.chat.id} msg={message.message_id} kind={kind}")
    collector.add_incoming(message)


@dp.message(F.text.startswith("save"), F.reply_to_message)
async def save_handler(message: Message):
    reply = message.reply_to_message

    # определяем список сообщений для обработки: альбом или одиночное
    if reply.media_group_id:
        group = collector.get_group(reply.media_group_id)
        items = group if group else [reply]
    else:
        items = [reply]

    status = await Status.create(bot, message, total=len(items))

    # запускаем в фоне, чтобы можно было ставить несколько save подряд
    asyncio.create_task(run_save_job(message, items, status))

JOB_SEM = asyncio.Semaphore(2)  # сколько загрузок одновременно

async def run_save_job(command_msg: Message, items: list[Message], status: Status):
    async with JOB_SEM:
        c = Counters(total=len(items))
        await status.update(c, force=True)

        for msg in items:
            done, reason = await process_single(command_msg, msg)
            if done:
                c.ok += 1
            else:
                if reason == "too_big_500mb":
                    c.too_big_500 += 1
                elif reason == "tg_too_big":
                    c.tg_limit += 1
                elif reason == "timeout":
                    c.timeout += 1
                elif reason == "not_media":
                    c.not_media += 1
                else:
                    c.errors += 1

            await status.update(c)

        await status.finish(c)


async def process_group(command_msg: Message, messages: list[Message]):
    total = len(messages)
    ok = 0
    skipped_big = 0
    skipped_tg_limit = 0
    skipped_not_media = 0
    timeouts = 0
    errors = 0

    progress = await command_msg.answer(f"⏳ Загрузка: 0/{total} ...")
    last_edit = 0.0

    async def update_progress(force: bool = False):
        nonlocal last_edit
        now = time.time()
        if not force and (now - last_edit) < 1.5:
            return
        last_edit = now
        text = (
            f"⏳ Загрузка: {ok}/{total}\n"
            f"⏭️ >500MB: {skipped_big}\n"
            f"⏭️ лимит Telegram: {skipped_tg_limit}\n"
            f"⏭️ не медиа: {skipped_not_media}\n"
            f"⏭️ таймаут: {timeouts}\n"
            f"❌ ошибки: {errors}"
        )
        try:
            await bot.edit_message_text(text, chat_id=progress.chat.id, message_id=progress.message_id)
        except Exception:
            pass

    for msg in messages:
        done, reason = await process_single(command_msg, msg, silent=True)
        if done:
            ok += 1
        else:
            if reason == "too_big_500mb":
                skipped_big += 1
            elif reason == "tg_too_big":
                skipped_tg_limit += 1
            elif reason == "timeout":
                timeouts += 1
            elif reason == "not_media":
                skipped_not_media += 1
            else:
                errors += 1

        await update_progress()

    await update_progress(force=True)

    await command_msg.answer(
        f"Готово.\n"
        f"✅ Загружено: {ok}/{total}\n"
        f"⏭️ Пропущено >500MB: {skipped_big}\n"
        f"⏭️ Пропущено (лимит Telegram): {skipped_tg_limit}\n"
        f"⏭️ Таймауты: {timeouts}\n"
        f"❌ Ошибки: {errors}\n"
        f"Лог: data/logs/bot.log"
    )


async def process_single(command_msg: Message, msg: Message):
    cmd = parse_save_command(command_msg.text)
    alias = cmd.alias
    folder = cmd.folder or "/Telegram"

    token = settings.get_disk(command_msg.chat.id, alias)
    if not token:
        logger.info("no disk for this chat")
        return (False, "no_disk")

    file = None
    filename = None
    size = None

    if msg.photo:
        file = msg.photo[-1]
        filename = f"{file.file_unique_id}.jpg"

    elif msg.video:
        file = msg.video
        filename = file.file_name or f"{file.file_unique_id}.mp4"
        size = getattr(file, "file_size", None)

    elif msg.document:
        file = msg.document
        filename = file.file_name
        size = getattr(file, "file_size", None)

    else:
        return (False, "not_media")

    if size is not None and size > MAX_SIZE_BYTES:
        logger.info(f"skip >500MB chat={command_msg.chat.id} msg={msg.message_id} size={size} name={filename}")
        return (False, "too_big_500mb")

    local = TMP_DIR / filename

    try:
        tg_file = await bot.get_file(file.file_id)

        # сначала пробуем прямое скачивание по Bot API file-url
        for attempt in range(3):
            try:
                await downloader.download_by_file_path(tg_file.file_path, local, timeout_sec=900)
                break
            except asyncio.TimeoutError:
                if attempt == 2:
                    raise
                await asyncio.sleep(2)

        await save_file(local, local.name, token, folder)
        return (True, "ok")

    except TelegramBadRequest as e:
        # если Telegram не даёт скачать через Bot API — fallback MTProto
        if "file is too big" in str(e).lower():
            logger.info(f"fallback mtproto chat={command_msg.chat.id} msg={msg.message_id} name={filename}")

            try:
                ok = await mt.download_message_media(command_msg.chat.id, msg.message_id, local)
                if ok:
                    await save_file(local, local.name, token, folder)
                    return (True, "ok")
            except Exception as ex:
                logger.exception(f"mtproto download failed: {ex}")

            return (False, "tg_too_big")

        logger.exception(f"telegram bad request: {e}")
        return (False, "tg_error")

    except asyncio.TimeoutError:
        logger.info(f"skip timeout chat={command_msg.chat.id} msg={msg.message_id} name={filename}")
        return (False, "timeout")

    except Exception as e:
        logger.exception(f"upload failed chat={command_msg.chat.id} msg={msg.message_id}: {e}")
        return (False, "error")

    finally:
        local.unlink(missing_ok=True)


async def main():
    # Логиним MTProto, но если телега/сеть глючит — не роняем весь бот
    try:
        await mt.ensure_login()
        logger.info("MTProto login OK")
    except Exception as e:
        logger.exception(f"MTProto login failed, continue without fallback: {e}")

    # Polling держим в цикле, чтобы бот сам восстанавливался после обрывов сети
    while True:
        try:
            await dp.start_polling(bot)
        except Exception as e:
            logger.exception(f"Polling crashed, restart in 5s: {e}")
            await asyncio.sleep(5)



if __name__ == "__main__":
    asyncio.run(main())
