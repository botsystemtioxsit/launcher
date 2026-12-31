"""Собственная запись звука видеочата (режим mode: "own" или "both").

Зачем: запись самого Telegram может обрываться и приходить кусочками, и повлиять на это нельзя. Здесь аккаунт,
который сидит в звонке, сам пишет входящий звук в файл (py-tgcalls + ffmpeg) и выкладывает его в канал.
Telegram в этой записи не участвует. Нужен ffmpeg в системе (в PATH)."""
import asyncio
import os
import shutil
import subprocess
import time

from . import deliver, timegrid

RATE = 48000
BITRATE = '48k'                 # моно, речь: ~65 МБ за 3 часа
SETTLE_POLL = 2                 # как часто смотрим, дописан ли файл
SETTLE_MAX = 60                 # дольше этого файл не ждём
MIN_BYTES = 4000                # меньше — файл пустой (ничего не записалось)
RETRY = 30                      # пауза после неудачного запуска записи


def ffmpeg_ok():
    return shutil.which('ffmpeg') is not None


def record_cmd(path):
    """Команда ffmpeg: принимает сырой звук (s16le, моно) и пишет mp3."""
    return ['ffmpeg', '-y', '-loglevel', 'quiet', '-f', 's16le', '-ar', str(RATE), '-ac', '1', '-i', 'pipe:0',
            '-codec:a', 'libmp3lame', '-b:a', BITRATE, '-f', 'mp3', '-flush_packets', '1', path]


def probe_duration(path):
    """Длительность файла в секундах (0, если ffprobe не нашёл или не прочитал)."""
    exe = shutil.which('ffprobe')
    if not exe:
        return 0
    try:
        out = subprocess.run([exe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        return int(float(out))
    except Exception:
        return 0


class OwnRec:
    def __init__(self, cfg, joiner, api, log, base_dir, clock=time.time, sleep=asyncio.sleep):
        self.cfg, self.joiner, self.api, self._log = cfg, joiner, api, log
        self.dir = os.path.join(base_dir, 'own-records')
        self.clock, self.sleep = clock, sleep
        self.cur = None                    # {'start', 'end', 'path'}
        self.n = 0
        self.retry_at = 0
        self.tasks = set()
        self.target = None

    def log(self, text):
        self._log(f'[своя запись] {text}')

    async def tick(self, entity, target):
        self.target = target
        now = int(self.clock())
        if not self.joiner.joined:
            if self.cur is not None:
                await self.finish(now, unplanned=True, reason='аккаунт вышел из видеочата')
            return
        if self.cur is not None and now < self.cur['end']:
            return
        old = self.cur
        if now < self.retry_at:
            return
        started = await self._start(entity, now)
        if old is not None and started:
            self.cur_old_done(old, now)
        elif old is not None:
            self.cur = None
            self.cur_old_done(old, now)

    def cur_old_done(self, old, now):
        self._later(self._publish(old, now, unplanned=False))

    async def _start(self, entity, now):
        os.makedirs(self.dir, exist_ok=True)
        self.n += 1
        path = os.path.join(self.dir, f'own-{now}-{self.n}.mp3')
        try:
            await self.joiner.start_record(entity, path)
        except Exception as ex:
            self.retry_at = now + RETRY
            self.log(f'Не получилось включить запись звука: {type(ex).__name__}: {ex}. Повторю через {RETRY} с.')
            return False
        end = timegrid.segment_end(now, self.cfg['segmentMinutes'], self.cfg.get('minPartMinutes', 10))
        self.cur = {'start': now, 'end': end, 'path': path}
        self.log(f'Пишу звук с {time.strftime("%H:%M:%S", time.gmtime(now))} UTC до '
                 f'{time.strftime("%H:%M:%S", time.gmtime(end))} UTC.')
        return True

    async def finish(self, now, unplanned, reason, before_publish=None):
        """Закончить текущий отрезок (аккаунт вышел или программа закрывается) и выложить файл."""
        old, self.cur = self.cur, None
        if before_publish is not None:
            await before_publish()
        if old is not None:
            self.log(f'Отрезок закончен ({reason}).')
            await self._publish(old, now, unplanned)

    def _later(self, coro):
        t = asyncio.ensure_future(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def drain(self, timeout=240):
        if self.tasks:
            await asyncio.wait(list(self.tasks), timeout=timeout)

    async def _settle(self, path):
        """Ждём, пока файл перестанет расти (ffmpeg дописал)."""
        last, same, waited = -1, 0, 0
        while waited < SETTLE_MAX:
            size = os.path.getsize(path) if os.path.isfile(path) else 0
            same = same + 1 if size == last else 0
            if same >= 2:
                return size
            last = size
            await self.sleep(SETTLE_POLL)
            waited += SETTLE_POLL
        return os.path.getsize(path) if os.path.isfile(path) else 0

    async def _publish(self, seg, end, unplanned):
        path = seg['path']
        try:
            size = await self._settle(path)
            when = f'{deliver.stamp(seg["start"], self.cfg["tz"])} — {deliver.stamp(end, self.cfg["tz"])}'
            if size < MIN_BYTES:
                self.log(f'Файл своей записи за {when} пустой ({size} байт): звук не пришёл.')
                await self.api.say(self.target, f'⚠️ Своя запись {when}: звук не записался.')
                return
            loop = asyncio.get_event_loop()
            dur = await loop.run_in_executor(None, probe_duration, path) or max(0, end - seg['start'])
            cap = deliver.caption(self.cfg.get('title', ''), seg['start'], end, 1, 1, dur, max(60, end - seg['start']),
                                  self.cfg['tz'], unplanned) + '\n🎧 Записано самой программой, не Telegram.'
            await self.api.send_path(self.target, path, cap)
            self.log(f'Выложено: {when}, {deliver.hms(dur)}, {size // 1024} КБ.')
            try:
                os.remove(path)
            except OSError:
                pass
        except Exception as ex:
            self.log(f'Не получилось выложить свою запись ({path}): {type(ex).__name__}: {ex}. Файл оставлен на диске.')
