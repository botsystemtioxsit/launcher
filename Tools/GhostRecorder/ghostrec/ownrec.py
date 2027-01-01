"""Собственная запись звука видеочата (режим mode: "own" или "both").

Зачем: запись самого Telegram может обрываться и приходить кусочками, и повлиять на это нельзя. Здесь аккаунт,
который сидит в звонке, сам пишет входящий звук в файл (py-tgcalls + ffmpeg) и выкладывает его в канал.
Telegram в этой записи не участвует. Нужен ffmpeg в системе (в PATH)."""
import asyncio
import bisect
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
SAMPLE_EVERY = 4                # как часто спрашиваем, кто в звонке и кто говорит (для картинки видео)
MAX_SAMPLES = 20000
SPEAK_WINDOW = 3                # «говорит», если Telegram отметил активность не раньше, чем N секунд назад
VID_W, VID_H, VID_FPS = 480, 270, 2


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


# ---------------- видео: картинка «кто в звонке и кто говорит» + записанный звук ----------------
_PIL_TRIED = False
PALETTE = [(139, 92, 246), (0, 191, 99), (245, 197, 66), (255, 49, 49), (56, 189, 248), (244, 114, 182), (251, 146, 60)]


def load_pil():
    """Pillow нужен только для картинки. Нет его — один раз пробуем поставить (в своём окружении), иначе пишем только звук."""
    global _PIL_TRIED
    try:
        from PIL import Image, ImageDraw, ImageFont
        return Image, ImageDraw, ImageFont
    except Exception:
        pass
    if _PIL_TRIED or getattr(sys, 'frozen', False):
        return None
    _PIL_TRIED = True
    try:
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', 'pillow'],
                       capture_output=True, timeout=240)
        from PIL import Image, ImageDraw, ImageFont
        return Image, ImageDraw, ImageFont
    except Exception:
        return None


def _font(ImageFont, size):
    for p in ('C:\\Windows\\Fonts\\segoeui.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
              '/usr/share/fonts/dejavu/DejaVuSans.ttf', '/usr/share/fonts/TTF/DejaVuSans.ttf',
              '/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf', '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf'):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def _fit(draw, font, text, width):
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + '…', font=font) > width:
        text = text[:-1]
    return text + '…'


def speaking_now(person, t):
    a = int(person.get('active') or 0)
    return bool(a) and 0 <= t - a <= SPEAK_WINDOW and not person.get('muted')


def render_frame(pil, title, clock_text, people, t, when_text):
    """Один кадр. people — список участников из опроса; t — время кадра (для «говорит»)."""
    Image, ImageDraw, ImageFont = pil
    W, H = VID_W, VID_H
    img = Image.new('RGB', (W, H), (18, 7, 31))
    d = ImageDraw.Draw(img)
    f_big, f_mid, f_small = _font(ImageFont, 15), _font(ImageFont, 12), _font(ImageFont, 10)
    d.rectangle([0, 0, W, 30], fill=(30, 16, 51))
    d.ellipse([10, 10, 20, 20], fill=(255, 49, 49))
    d.text((27, 7), _fit(d, f_big, title or 'Видеочат', W - 190), fill=(245, 197, 66), font=f_big)
    cw = d.textlength(clock_text, font=f_mid)
    d.text((W - cw - 10, 9), clock_text, fill=(234, 228, 245), font=f_mid)
    shown = sorted(people, key=lambda p: (not speaking_now(p, t), p.get('name', '').lower()))[:24]
    extra = len(people) - len(shown)
    body_top, body_bot = 38, H - 22
    if not shown:
        msg = 'В звонке пока никого, кроме записи'
        d.text(((W - d.textlength(msg, font=f_mid)) / 2, (body_top + body_bot) / 2 - 8), msg, fill=(140, 125, 170), font=f_mid)
    else:
        n = len(shown)
        cols = 1 if n == 1 else 2 if n <= 4 else 3 if n <= 9 else 4 if n <= 16 else 6
        rows = -(-n // cols)
        gap = 8
        tw = (W - gap * (cols + 1)) / cols
        th = min((body_bot - body_top - gap * (rows + 1)) / rows, 120)
        for i, p in enumerate(shown):
            r, c = divmod(i, cols)
            x0 = gap + c * (tw + gap)
            y0 = body_top + gap + r * (th + gap)
            talk = speaking_now(p, t)
            d.rounded_rectangle([x0, y0, x0 + tw, y0 + th], radius=10, fill=(45, 24, 77) if talk else (30, 16, 51),
                                outline=(245, 197, 66) if talk else (58, 36, 92), width=3 if talk else 1)
            rad = max(8, min(th / 2 - 14, tw / 2 - 8, 34))
            cx, cy = x0 + tw / 2, y0 + th / 2 - 7
            col = PALETTE[int(p.get('id', 0)) % len(PALETTE)]
            if talk:
                d.ellipse([cx - rad - 4, cy - rad - 4, cx + rad + 4, cy + rad + 4], outline=(245, 197, 66), width=3)
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=col)
            ini = (p.get('name') or '?').strip()[:1].upper() or '?'
            fi = _font(ImageFont, int(rad * 1.1))
            d.text((cx - d.textlength(ini, font=fi) / 2, cy - rad * 0.68), ini, fill=(18, 7, 31), font=fi)
            nm = _fit(d, f_small, p.get('name', ''), tw - 10)
            d.text((x0 + (tw - d.textlength(nm, font=f_small)) / 2, y0 + th - 16), nm,
                   fill=(245, 241, 255) if talk else (180, 168, 205), font=f_small)
            if p.get('muted'):
                d.ellipse([x0 + tw - 16, y0 + 6, x0 + tw - 8, y0 + 14], fill=(110, 90, 140))
    foot = f'{when_text}   ·   в звонке: {len(people)}' + (f'   ·   ещё {extra}' if extra > 0 else '') + '   ·   Ghost Shell Recorder'
    d.text((10, H - 17), _fit(d, f_small, foot, W - 20), fill=(140, 125, 170), font=f_small)
    return img


def _people_at(samples, times, t):
    i = bisect.bisect_right(times, t) - 1
    return samples[i][1] if i >= 0 else []


def compose_video(ffmpeg, audio, out, start, end, samples, title, tz, log, dur=None):
    """Собрать mp4: наша картинка (кто в звонке и кто говорит) + записанный звук. True — получилось."""
    pil = load_pil()
    if pil is None:
        log('Для видео нужна библиотека Pillow, а поставить её не вышло — выкладываю только звук.')
        return False
    seconds = int(dur or (end - start)) or 1
    times = [s[0] for s in samples]
    cmd = [ffmpeg, '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{VID_W}x{VID_H}',
           '-framerate', str(VID_FPS), '-i', 'pipe:0', '-i', audio, '-c:v', 'libx264', '-preset', 'ultrafast',
           '-tune', 'stillimage', '-crf', '34', '-pix_fmt', 'yuv420p', '-g', str(VID_FPS * 5), '-c:a', 'aac', '-b:a', '48k',
           '-shortest', '-movflags', '+faststart', out]
    when = deliver.stamp(start, tz).split(' ')[0]
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception as ex:
        log(f'Не получилось запустить сборку видео: {type(ex).__name__}: {ex}')
        return False
    last_key, last_raw = None, b''
    try:
        for sec in range(seconds):
            t = start + sec
            people = _people_at(samples, times, t)
            clock = deliver.stamp(t, tz)
            key = (clock, tuple((p['id'], speaking_now(p, t), p.get('muted')) for p in people))
            if key != last_key:
                last_raw = render_frame(pil, title, clock, people, t, when).tobytes()
                last_key = key
            for _ in range(VID_FPS):
                proc.stdin.write(last_raw)
        proc.stdin.close()
        err = proc.stderr.read().decode('utf-8', 'replace')
        proc.stderr.close()
        code = proc.wait(timeout=600)
    except Exception as ex:
        try:
            proc.kill()
        except Exception:
            pass
        log(f'Сборка видео оборвалась: {type(ex).__name__}: {ex}')
        return False
    if code != 0 or not os.path.isfile(out) or os.path.getsize(out) < MIN_BYTES:
        log(f'ffmpeg не собрал видео (код {code}): {err.strip()[-300:]}')
        return False
    return True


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

    async def _sample(self, call, now):
        """Раз в несколько секунд спрашиваем, кто в звонке и кто говорит (нужно только для картинки видео)."""
        cur = self.cur
        if cur is None or call is None or not self.cfg.get('video', True) or not hasattr(self.api, 'people'):
            return
        if now - cur.get('last_sample', 0) < SAMPLE_EVERY:
            return
        cur['last_sample'] = now
        try:
            people = await self.api.people(call)
        except Exception as ex:
            if not cur.get('sample_err'):
                cur['sample_err'] = True
                self.log(f'Не получилось узнать, кто в звонке (картинка будет без участников): {type(ex).__name__}: {ex}')
            return
        if len(cur['samples']) < MAX_SAMPLES:
            cur['samples'].append((now, people))

    async def tick(self, entity, target, call=None):
        self.target = target
        now = int(self.clock())
        if not self.joiner.joined:
            if self.cur is not None:
                await self.finish(now, unplanned=True, reason='аккаунт вышел из видеочата')
            return
        await self._sample(call, now)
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
        self.cur = {'start': now, 'end': end, 'path': path, 'samples': []}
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
            kind, note = 'audio', ''
            if self.cfg.get('video', True):
                vid = os.path.splitext(path)[0] + '.mp4'
                self.log(f'Собираю видео за {when} (картинка «кто в звонке и кто говорит» + записанный звук)…')
                ok = await loop.run_in_executor(None, compose_video, self.ffmpeg, path, vid, seg['start'], end,
                                                seg.get('samples') or [], self.cfg.get('title', ''), self.cfg['tz'], self.log, dur)
                if ok:
                    try:
                        os.remove(path)                     # звук уже внутри видео
                    except OSError:
                        pass
                    path, kind, size = vid, 'video', _size(vid)
                else:
                    note = 'видео не собралось, выложен только звук'
            what = '🎬 Видео записано самой программой (кто в звонке и кто говорит — по данным Telegram), не запись Telegram.' \
                if kind == 'video' else '🎧 Записано самой программой, не Telegram.'
            cap = deliver.caption(self.cfg.get('title', ''), seg['start'], end, 1, 1, dur, max(60, end - seg['start']),
                                  self.cfg['tz'], unplanned) + '\n' + what
            await self.api.send_path(self.target, path, cap)
            saved_note = await self._to_saved(path, cap)
            self.log(f'Выложено: {when}, {deliver.hms(dur)}, {size // 1024} КБ{saved_note}. Копия осталась в списке «Записи».')
            self._keep(path, seg, end, dur, size, True, note, kind)
        except Exception as ex:
            self._keep(path, seg, end, 0, _size(path), False, f'{type(ex).__name__}: {ex}',
                       'video' if str(path).endswith('.mp4') else 'audio')
            self.log(f'Не получилось выложить свою запись ({path}): {type(ex).__name__}: {ex}. Файл оставлен в списке «Записи».')

    async def _to_saved(self, path, cap):
        """Копия себе в «Избранное» (если не отключено в скрипте и канал — не само «Избранное»)."""
        if not self.cfg.get('saved', True) or str(self.cfg.get('publish', '')).strip().lower() in ('me', 'self', 'saved'):
            return ''
        try:
            await self.api.send_path('me', path, cap)
            return ' · копия в «Избранном»'
        except Exception as ex:
            self.log(f'В «Избранное» копия не ушла: {type(ex).__name__}: {ex}')
            return ''

    def _keep(self, path, seg, end, dur, size, published, note='', kind='audio'):
        try:
            store.rec_add(path, seg['start'], end, dur or max(0, end - seg['start']), size, self.cfg.get('title', ''),
                        published, note, base=self.base, kind=kind)
        except Exception as ex:
            self.log(f'Не получилось внести запись в список: {type(ex).__name__}: {ex}')
