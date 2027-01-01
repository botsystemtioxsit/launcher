import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from ghostrec.model import CallState  # noqa: E402


class Clock:
    def __init__(self, t=1_800_000_000):
        self.t = t

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.t += s
        await asyncio.sleep(0)


class FakeApi:
    """Сервер Telegram в миниатюре: хранит, идёт ли запись, и «присылает» файлы в Избранное."""

    def __init__(self, clock, call=True):
        self.clock = clock
        self.call = call
        self.recording = False
        self.rec_start = 0
        self.toggles = []                    # (время, 'start'|'stop')
        self.saved = []                      # (id, ts, длительность, сообщение)
        self.sent = []                       # (адресат, id, подпись)
        self.said = []
        self.sent_paths = []                 # (адресат, путь, подпись, размер) — файлы своей записи
        self.next_id = 1
        self.fail_start = None               # исключение, которое выбросит включение записи
        self.race_recording_on_start = False  # «кто-то включил запись между проверкой и нашим включением»
        self.kill_after_start = False         # сервер сам гасит запись сразу после включения
        self.record_seconds = None            # сколько Telegram «реально записал» (по умолчанию — всё время)
        self.parts = 1
        self.created = 0

    async def resolve(self, ref):
        return ref

    async def get_call(self, ent):
        if not self.call:
            return None
        if self.race_recording_on_start and not self.recording:
            self.race_recording_on_start = False
            self.recording, self.rec_start = True, int(self.clock()) - 5
            # первый ответ уже «не записывает» (устарел), следующие — записывает
            return CallState(1, 2, False, 0, False, 3)
        return CallState(1, 2, self.recording, self.rec_start if self.recording else 0, False, 3)

    async def create_call(self, ent, title=''):
        self.created += 1
        self.call = True

    async def record(self, st, start, title=''):
        now = int(self.clock())
        if start:
            if self.fail_start:
                raise self.fail_start
            self.toggles.append((now, 'start'))
            self.recording, self.rec_start = True, now
            if self.kill_after_start:
                self.recording = False
        else:
            self.toggles.append((now, 'stop'))
            self.stop_server(now)

    def stop_server(self, now):
        if self.recording:
            self.recording = False
            dur = self.record_seconds if self.record_seconds is not None else now - self.rec_start
            for i in range(self.parts):
                self.saved.append((self.next_id, now + 1 + i, dur // self.parts, f'файл{self.next_id}'))
                self.next_id += 1

    async def saved_media(self, since):
        return [(i, ts, d, m) for (i, ts, d, m) in self.saved if ts >= since]

    async def send_media(self, target, item, caption):
        self.sent.append((target, item[0], caption))

    async def send_path(self, target, path, caption):
        self.sent_paths.append((target, path, caption, __import__('os').path.getsize(path)))

    async def people(self, st):
        return [dict(p) for p in getattr(self, 'crowd', [])]

    async def say(self, target, text):
        self.said.append((target, text))
