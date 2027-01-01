"""Вход аккаунта в видеочат (тишина в микрофон) и, по желанию, запись входящего звука в файл (start_record). Запись Telegram здесь не трогаем."""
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
        self.fails = 0                     # подряд неудачных заходов
        self.flaps = 0                     # сколько раз подряд зашёл и почти сразу выпал
        self.joined_at = 0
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

    @staticmethod
    async def _alive(t, chat):
        """Проверка «аккаунт ещё в звонке»: в py-tgcalls 3.x метод называется `time` (в 2.x был `played_time`)."""
        fn = getattr(t, 'time', None) or getattr(t, 'played_time')
        await fn(chat)

    async def ensure(self, entity):
        self._last = self.peer_id(entity)
        now = time.time()
        if self.joined:
            try:
                await self._alive(await self._tgc(), self.peer_id(entity))
                if self.flaps and now - self.joined_at > 300:
                    self.flaps = 0                 # продержался 5 минут — всё в порядке
                return
            except Exception as ex:
                self.joined = False
                up = int(now - self.joined_at)
                self.log(f'Аккаунт выпал из видеочата (был там {up} с): {type(ex).__name__}: {ex} — захожу снова.')
                if up < 120:                       # зашёл и сразу выпал — не долбим заход каждую минуту
                    self.flaps += 1
        wait = min(60 * (self.fails + self.flaps + 1), 600)
        if now - self.last_try < wait:
            return
        self.last_try = now
        try:
            from pytgcalls.types import GroupCallConfig
            t = await self._tgc()
            await t.play(self.peer_id(entity), self._stream(), GroupCallConfig(auto_start=False))
            self.joined, self.joined_at, self.fails = True, time.time(), 0
            self.log('Аккаунт в видеочате.')
        except Exception as ex:
            self.fails += 1
            self.log(f'Не получилось зайти в видеочат: {type(ex).__name__}: {ex}')

    async def start_record(self, entity, path, ffmpeg='ffmpeg'):
        """Начать писать входящий звук звонка в файл (py-tgcalls record + ffmpeg). Прежний файл перестаёт расти."""
        from ntgcalls import MediaSource
        from pytgcalls.list_to_cmd import list_to_cmd
        from pytgcalls.types.raw import AudioParameters, AudioStream, Stream
        from . import ownrec
        stream = Stream(microphone=AudioStream(MediaSource.SHELL, list_to_cmd(ownrec.record_cmd(path, ffmpeg)),
                                               AudioParameters(ownrec.RATE, 1)), speaker=None, camera=None, screen=None)
        await (await self._tgc()).record(self.peer_id(entity), stream)

    async def leave(self):
        if self.t is not None and self.joined:
            try:
                await self.t.leave_call(self._last)
            except Exception:
                pass
        self.joined = False
