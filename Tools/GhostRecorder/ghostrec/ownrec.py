"""Собственная запись звука видеочата (режим mode: "own" или "both").

Зачем: запись самого Telegram может обрываться и приходить кусочками, и повлиять на это нельзя. Здесь аккаунт,
который сидит в звонке, сам пишет входящий звук в файл (py-tgcalls + ffmpeg) и выкладывает его в канал.
Telegram в этой записи не участвует. Нужен ffmpeg в системе (в PATH)."""
import asyncio
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

from . import deliver, store, timegrid

RATE = 48000
BITRATE = '48k'                 # моно, речь: ~65 МБ за 3 часа
SETTLE_POLL = 2                 # как часто смотрим, дописан ли файл
SETTLE_MAX = 60                 # дольше этого файл не ждём
MIN_BYTES = 4000                # меньше — файл пустой (ничего не записалось)
RETRY = 30                      # пауза после неудачного запуска записи


# ffmpeg для записи берём из готовых колёс пакета imageio-ffmpeg (PyPI): адрес и сумма зашиты, скачивается один раз.
FFMPEG_WHEELS = {
    ('win32', 'amd64'): ('https://files.pythonhosted.org/packages/d9/07/73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl',
                         'c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7'),
    ('linux', 'x86_64'): ('https://files.pythonhosted.org/packages/5d/14/3b70aad546d18016d41ab45f41046ea0ab857a9b353fdf12f3f07a7a6f15/imageio_ffmpeg-0.8.2-py3-none-manylinux_2_28_x86_64.whl',
                          '4749aa8d7c46c0c194373e97d0dba0b8cee66cd1c4fcea84a91ac37d46f79dc1'),
    ('linux', 'aarch64'): ('https://files.pythonhosted.org/packages/1f/bb/215ed2738b3bc7ecfd2021d6017fcecfdd596615ff2ee4316e04ddd34868/imageio_ffmpeg-0.8.2-py3-none-manylinux_2_28_aarch64.whl',
                           'adc2265a001ea60b92b11898c01e47a4d1f3ff8443d7d5992c8e907dbfe8da92'),
}


def _exe_name():
    return 'ffmpeg.exe' if sys.platform == 'win32' else 'ffmpeg'


def find_ffmpeg(base_dir):
    """Путь к ffmpeg: в системе, иначе скачанный нами раньше, иначе None."""
    found = shutil.which('ffmpeg')
    if found:
        return found
    mine = os.path.join(base_dir, 'ffmpeg', _exe_name())
    return mine if os.path.isfile(mine) and os.path.getsize(mine) > 1_000_000 else None


def fetch_ffmpeg(base_dir, log, url=None, sha256=None):
    """Скачать ffmpeg из колеса PyPI (сумма проверяется), положить в <данные>/ffmpeg. Возвращает путь или None."""
    if url is None:
        key = (sys.platform, platform.machine().lower().replace('x86-64', 'x86_64'))
        if key[1] in ('amd64', 'x86_64') and sys.platform == 'win32':
            key = ('win32', 'amd64')
        if key[1] == 'arm64':
            key = (key[0], 'aarch64')
        if key not in FFMPEG_WHEELS:
            log(f'Для системы {key[0]}/{key[1]} готового ffmpeg нет — поставьте его сам.')
            return None
        url, sha256 = FFMPEG_WHEELS[key]
    dst_dir = os.path.join(base_dir, 'ffmpeg')
    os.makedirs(dst_dir, exist_ok=True)
    tmp = os.path.join(dst_dir, 'download.tmp')
    try:
        log('Скачиваю ffmpeg для своей записи (один раз, 40–70 МБ)…')
        h = hashlib.sha256()
        req = urllib.request.Request(url, headers={'User-Agent': 'GhostShellRecorder'})
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, 'wb') as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                h.update(chunk)
                f.write(chunk)
        if h.hexdigest() != sha256:
            log('Скачанный ffmpeg не прошёл проверку суммы — не использую.')
            return None
        with zipfile.ZipFile(tmp) as z:
            names = [n for n in z.namelist() if '/binaries/ffmpeg' in n and not n.endswith('/')]
            if not names:
                log('В скачанном файле не нашёл ffmpeg.')
                return None
            out = os.path.join(dst_dir, _exe_name())
            with z.open(names[0]) as src, open(out + '.part', 'wb') as dst:
                shutil.copyfileobj(src, dst)
        os.replace(out + '.part', out)
        if sys.platform != 'win32':
            os.chmod(out, 0o755)
        log('ffmpeg скачан и проверен.')
        return out
    except Exception as ex:
        log(f'Не получилось скачать ffmpeg: {type(ex).__name__}: {ex}')
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def ensure_ffmpeg(base_dir, log):
    return find_ffmpeg(base_dir) or fetch_ffmpeg(base_dir, log)


def record_cmd(path, exe='ffmpeg'):
    """Команда ffmpeg: принимает сырой звук (s16le, моно) и пишет mp3."""
    return [exe, '-y', '-loglevel', 'quiet', '-f', 's16le', '-ar', str(RATE), '-ac', '1', '-i', 'pipe:0',
            '-codec:a', 'libmp3lame', '-b:a', BITRATE, '-f', 'mp3', '-flush_packets', '1', path]


def probe_duration(path, exe=None):
    """Длительность файла в секундах (0, если не прочиталась). Берём ffprobe, а без него — вывод самого ffmpeg."""
    try:
        probe = shutil.which('ffprobe')
        if probe:
            out = subprocess.run([probe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                                 capture_output=True, text=True, timeout=30).stdout.strip()
            return int(float(out))
        if exe:
            err = subprocess.run([exe, '-hide_banner', '-i', path], capture_output=True, text=True, timeout=30).stderr
            for line in err.splitlines():
                if 'Duration:' in line:
                    h, m, sec = line.split('Duration:')[1].split(',')[0].strip().split(':')
                    return int(float(h) * 3600 + float(m) * 60 + float(sec))
    except Exception:
        pass
    return 0


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


class OwnRec:
    def __init__(self, cfg, joiner, api, log, base_dir, clock=time.time, sleep=asyncio.sleep, ffmpeg='ffmpeg'):
        self.cfg, self.joiner, self.api, self._log = cfg, joiner, api, log
        self.ffmpeg = ffmpeg
        self.base = base_dir
        self.dir = os.path.join(base_dir, store.REC_FOLDER)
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
            await self.joiner.start_record(entity, path, self.ffmpeg)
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
            dur = await loop.run_in_executor(None, probe_duration, path, self.ffmpeg) or max(0, end - seg['start'])
            cap = deliver.caption(self.cfg.get('title', ''), seg['start'], end, 1, 1, dur, max(60, end - seg['start']),
                                  self.cfg['tz'], unplanned) + '\n🎧 Записано самой программой, не Telegram.'
            await self.api.send_path(self.target, path, cap)
            self.log(f'Выложено: {when}, {deliver.hms(dur)}, {size // 1024} КБ. Копия осталась в списке «Записи».')
            self._keep(path, seg, end, dur, size, True)
        except Exception as ex:
            self._keep(path, seg, end, 0, _size(path), False, f'{type(ex).__name__}: {ex}')
            self.log(f'Не получилось выложить свою запись ({path}): {type(ex).__name__}: {ex}. Файл оставлен в списке «Записи».')

    def _keep(self, path, seg, end, dur, size, published, note=''):
        try:
            store.rec_add(path, seg['start'], end, dur or max(0, end - seg['start']), size, self.cfg.get('title', ''),
                        published, note, base=self.base)
        except Exception as ex:
            self.log(f'Не получилось внести запись в список: {type(ex).__name__}: {ex}')
