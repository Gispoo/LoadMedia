import asyncio
from collections import defaultdict
from typing import Callable


class MediaGroupCollector:
    def __init__(self, timeout=30.0):
        # timeout = сколько хранить альбом в памяти, чтобы потом его можно было сохранить командой
        self.timeout = timeout
        self.groups = defaultdict(list)      # gid -> [Message]
        self.timers = {}                     # gid -> Task

    def add_incoming(self, message):
        gid = message.media_group_id
        if not gid:
            return

        self.groups[gid].append(message)

        # обновляем таймер очистки
        task = self.timers.get(gid)
        if task:
            task.cancel()
        self.timers[gid] = asyncio.create_task(self._expire(gid))

    async def _expire(self, gid):
        await asyncio.sleep(self.timeout)
        self.groups.pop(gid, None)
        self.timers.pop(gid, None)

    def get_group(self, gid):
        msgs = self.groups.get(gid, [])
        msgs = sorted(msgs, key=lambda m: m.message_id)
        return msgs
