"""Вход аккаунта в видеочат (тишина в микрофон). К записи отношения не имеет: ничего не включает и не выключает."""
import os
import time

RATE = 16000
SECONDS = 600


class Joiner:
    def __init__(self, client, log, base_dir, get_peer_id):
        self.client, self.log, self.dir, self.peer_id = client, log, base_dir, get_peer_id
        self.t = None
        self.joined = False
        self.last_try = 0
        self.fails = 0
        self._last = None

    def _silence(self):
        path = os.path.join(self.dir, f'silence-{RATE}.pcm')
        need = RATE * 2 * SECONDS
        if not (os.path.isfile(path) and os.path.getsize(path) == need):
            os.makedirs(self.dir, exist_ok=True)
            with open(path, 'wb') as f:
                chunk = bytes(1 << 20)
                left = need
                while left > 0:
                    f.write(chunk[:left])
                    left -= len(chunk)
        return path

    def _stream(self):
        from ntgcalls import MediaSource
        from pytgcalls.types.raw import AudioParameters, AudioStream, Stream
        return Stream(microphone=AudioStream(MediaSource.FILE, self._silence(), AudioParameters(RATE, 1)))

    async def _tgc(self):
        if self.t is None:
            from pytgcalls import PyTgCalls, filters
            self.t = PyTgCalls(self.client)

            @self.t.on_update(filters.stream_end)
            async def _again(_c, update):           # 10 минут тишины кончились — включаем те же 10 минут снова
                try:
                    from pytgcalls.types import GroupCallConfig
                    await self.t.play(update.chat_id, self._stream(), GroupCallConfig(auto_start=False))
                except Exception as ex:
                    self.log(f'Тишина не продлилась: {type(ex).__name__}: {ex}')
            await self.t.start()
        return self.t

    async def ensure(self, entity):
        self._last = self.peer_id(entity)
        now = time.time()
        if self.joined:
            try:
                await (await self._tgc()).played_time(self.peer_id(entity))
                return
            except Exception:
                self.joined = False
                self.log('Аккаунт выпал из видеочата — захожу снова.')
        wait = min(60 * (self.fails + 1), 600)
        if now - self.last_try < wait:
            return
        self.last_try = now
        try:
            from pytgcalls.types import GroupCallConfig
            t = await self._tgc()
            await t.play(self.peer_id(entity), self._stream(), GroupCallConfig(auto_start=False))
            self.joined, self.fails = True, 0
            self.log('Аккаунт в видеочате.')
        except Exception as ex:
            self.fails += 1
            self.log(f'Не получилось зайти в видеочат: {type(ex).__name__}: {ex}')

    async def leave(self):
        if self.t is not None and self.joined:
            try:
                await self.t.leave_call(self._last)
            except Exception:
                pass
        self.joined = False
