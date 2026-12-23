"""Табло «кто сколько просидел»: картинка для показа в видеочате (рейтинговая карточка: топ-10 за сегодня, топ недели и месяца, блок записи).

Рисуется в 1280×720 и сжимается до 960×540 (так чётче края). Кадр в секунду: часы, время у тех, кто сейчас в видеочате, и отсчёт до перезапуска
идут по-настоящему. Один файл — минута кадров сырого видео I420; дальше программа делает следующий."""
import os
import sys
from datetime import datetime, timezone, timedelta

W, H = 960, 540                    # размер потока
BW, BH = 1280, 720                 # размер, в котором рисуем
FPS = 1
N_FRAMES = 60                      # минута на файл

# цвета владельца: тёмный #12071F, жёлтый #F5C542, фиолетовый #8B5CF6, красный #FF3131, зелёный #00BF63
BG = (18, 7, 31); CARD = (27, 15, 46); CARD2 = (38, 22, 64); LINE = (59, 42, 92)
INK = (247, 242, 255); MUTE = (184, 168, 216); DIM = (123, 105, 165)
YELLOW = (245, 197, 66); GREEN = (0, 191, 99); ICE = (139, 92, 246); RED = (255, 49, 49)
TG = [((255, 136, 94), (255, 81, 106)), ((255, 205, 106), (255, 168, 92)), ((130, 177, 255), (102, 95, 255)),
      ((160, 222, 126), (84, 203, 104)), ((83, 237, 214), (40, 201, 183)), ((114, 213, 253), (42, 158, 241)), ((224, 162, 243), (214, 105, 237))]
FONT_DIRS = ['/usr/share/fonts/truetype/dejavu', '/usr/share/fonts/dejavu', '/usr/share/fonts/TTF', '/Library/Fonts', 'C:/Windows/Fonts']
HERE = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.abspath(__file__))     # в собранной программе картинки лежат рядом с ней
_fonts = {}
_assets = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        from PIL import ImageFont
        names = ['DejaVuSans-Bold.ttf', 'arialbd.ttf'] if bold else ['DejaVuSans.ttf', 'arial.ttf']
        f = None
        for d in FONT_DIRS:
            for n in names:
                p = os.path.join(d, n)
                if os.path.isfile(p):
                    f = ImageFont.truetype(p, size); break
            if f:
                break
        _fonts[key] = f or ImageFont.load_default()
    return _fonts[key]


def asset(name, height):
    key = (name, height)
    if key not in _assets:
        from PIL import Image
        im = Image.open(os.path.join(HERE, 'assets', name)).convert('RGBA')
        _assets[key] = im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS)
    return _assets[key]


def hms(sec):
    sec = max(0, int(sec))
    return f'{sec // 3600}ч {sec % 3600 // 60:02d}м {sec % 60:02d}с'


def hm(sec):
    sec = max(0, int(sec))
    return f'{sec // 3600}ч {sec % 3600 // 60:02d}м'


def fit(draw, text, fnt, width):
    """Обрезает текст многоточием, чтобы он влез в width."""
    text = str(text)
    if draw.textlength(text, font=fnt) <= width:
        return text
    while len(text) > 1 and draw.textlength(text + '…', font=fnt) > width:
        text = text[:-1]
    return text + '…'


def _tg_color(key):
    try:
        return TG[int(key) % len(TG)]
    except (TypeError, ValueError):
        return TG[sum(ord(c) for c in str(key)) % len(TG)]


def _avatar(draw, cx, cy, r, name, key, on):
    c0, c1 = _tg_color(key)
    mix = tuple((a + b) // 2 for a, b in zip(c0, c1))
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=mix)
    ch = (str(name).strip()[:1] or '?').upper()
    draw.text((cx, cy + 1), ch, font=font(int(r * 0.95), True), fill=(255, 255, 255), anchor='mm')
    px, py, d = cx + r * 0.72, cy + r * 0.72, 6
    draw.ellipse((px - d - 2, py - d - 2, px + d + 2, py + d + 2), fill=CARD)
    draw.ellipse((px - d, py - d, px + d, py + d), fill=GREEN if on else (91, 75, 125))


def _clock(ts, tz):
    d = datetime.fromtimestamp(ts, timezone.utc) + timedelta(hours=tz)
    return d.strftime('%H:%M:%S'), d


DAYS = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье']
MON = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']


def tz_label(tz):
    return 'МСК' if tz == 3 else ('UTC' if tz == 0 else f'UTC{tz:+d}')


def render_base(data):
    """Всё, что не меняется в течение минуты. Возвращает картинку 1280×720."""
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (BW, BH), BG)
    d = ImageDraw.Draw(img)
    rows = list(data.get('rows') or [])[:10]
    top_sec = max([r['sec'] for r in rows] + [1])
    # шапка: логотип
    g = asset('ghost.png', 82); t = asset('wordmark.png', 58)
    img.paste(g, (40, 30 + (88 - g.height) // 2), g)
    img.paste(t, (40 + g.width + 18, 30 + (88 - t.height) // 2), t)
    lx = 40 + g.width + 18 + t.width + 28
    d.line((lx, 36, lx, 128), fill=LINE, width=1)
    # правый заголовок
    d.text((BW - 40, 48), 'ТОП 10 В ГЧ', font=font(28, True), fill=INK, anchor='ra')
    d.text((BW - 40, 84), 'кто сейчас в гч · вышедшие заморожены', font=font(15), fill=MUTE, anchor='ra')
    d.text((BW - 40, 110), f'в гч сейчас: {int(data.get("online", 0))} · за день: {int(data.get("day_total", 0))}', font=font(17, True), fill=GREEN, anchor='ra')
    # список
    x0, y0, wl = 40, 148, 816
    rh, gap = 51, 4
    for i in range(10):
        y = y0 + i * (rh + gap)
        d.rounded_rectangle((x0, y, x0 + wl, y + rh), radius=6, fill=CARD)
        if i >= len(rows):
            continue
        r = rows[i]
        d.rounded_rectangle((x0, y, x0 + 58, y + rh), radius=6, fill=YELLOW if i == 0 else CARD2)
        d.rectangle((x0 + 40, y, x0 + 58, y + rh), fill=YELLOW if i == 0 else CARD2)
        d.text((x0 + 29, y + rh // 2), str(i + 1), font=font(22, True), fill=(18, 7, 31) if i == 0 else MUTE, anchor='mm')
        _avatar(d, x0 + 58 + 14 + 21, y + rh // 2 - 1, 21, r['name'], r.get('id', i), r.get('on'))
        d.text((x0 + 58 + 14 + 42 + 14, y + rh // 2 - 1), fit(d, r['name'], font(22, True), 400), font=font(22, True), fill=INK, anchor='lm')
        bar_w = max(4, int((wl - 58) * r['sec'] / top_sec))
        d.rectangle((x0 + 58, y + rh - 4, x0 + 58 + bar_w, y + rh - 1), fill=GREEN if r.get('on') else (59, 42, 92))
    # правая колонка: неделя и месяц
    xr, wr = 880, 360

    def box(y, h, title, sub, items):
        d.rounded_rectangle((xr, y, xr + wr, y + h), radius=6, fill=CARD)
        d.text((xr + 16, y + 11), title, font=font(16, True), fill=YELLOW)
        d.text((xr + wr - 16, y + 12), sub, font=font(13), fill=DIM, anchor='ra')
        for k in range(5):
            yy = y + 40 + k * 29
            d.line((xr + 16, yy, xr + wr - 16, yy), fill=LINE, width=1)
            if k < len(items):
                nm, sec = items[k]
                d.text((xr + 16, yy + 14), str(k + 1), font=font(17, True), fill=DIM, anchor='lm')
                d.text((xr + 42, yy + 14), fit(d, nm, font(18, True), 190), font=font(18, True), fill=INK, anchor='lm')
                d.text((xr + wr - 16, yy + 14), hm(sec), font=font(17), fill=MUTE, anchor='rm')
    box(148, 190, 'ТОП НЕДЕЛИ', '7 дней', data.get('week') or [])
    box(346, 190, 'ТОП МЕСЯЦА', '30 дней', data.get('month') or [])
    return img


def render_frame(base, data, i):
    """Кадр i (секунда от начала файла): часы, время у «в гч сейчас» и блок записи. Возвращает картинку W×H."""
    from PIL import Image, ImageDraw
    img = base.copy()
    d = ImageDraw.Draw(img)
    now = int(data['now']) + i                      # время приходит дробным (time.time()); в f-строках с :d нужны целые
    tz = data.get('tz', 3)
    txt, dt = _clock(now, tz)
    g = asset('ghost.png', 82); t = asset('wordmark.png', 58)
    lx = 40 + g.width + 18 + t.width + 28
    d.text((lx + 26, 34), txt, font=font(58, True), fill=INK)
    wclk = d.textlength(txt, font=font(58, True))
    d.text((lx + 26 + wclk + 8, 74), tz_label(tz), font=font(20, True), fill=MUTE)
    d.text((lx + 28, 108), f'{DAYS[dt.weekday()]}, {dt.day} {MON[dt.month - 1]} {dt.year}', font=font(17), fill=MUTE)
    # время у тех, кто в гч сейчас
    rows = list(data.get('rows') or [])[:10]
    x0, y0, wl, rh, gap = 40, 148, 816, 51, 4
    for k, r in enumerate(rows):
        y = y0 + k * (rh + gap)
        sec = r['sec'] + (i if r.get('on') else 0)
        d.text((x0 + wl - 16 - (28 if not r.get('on') else 0), y + rh // 2 - 1), hms(sec), font=font(21, True),
               fill=GREEN if r.get('on') else MUTE, anchor='rm')
        if not r.get('on'):
            d.text((x0 + wl - 14, y + rh // 2 - 1), '❄', font=font(20), fill=ICE, anchor='rm')
    # блок записи
    xr, wr, y = 880, 360, 544
    rec = data.get('rec') or {}
    d.rounded_rectangle((xr, y, xr + wr, y + 152), radius=6, fill=CARD)
    d.rectangle((xr, y + 4, xr + 3, y + 148), fill=GREEN if rec.get('on') else DIM)
    if rec.get('on'):
        d.ellipse((xr + 16, y + 15, xr + 27, y + 26), fill=RED if i % 2 == 0 else (130, 30, 40))
        d.text((xr + 36, y + 11), 'ЗАПИСЬ ИДЁТ', font=font(16, True), fill=GREEN)
    else:
        d.text((xr + 16, y + 11), 'ЗАПИСИ НЕТ', font=font(16, True), fill=MUTE)
    started = int(rec.get('started') or now)
    end = int(rec.get('end') or 0)
    s0, _ = _clock(started, tz)
    if end:
        total = max(1, end - started)
        left = max(0, end - now)
        d.text((xr + 16, y + 38), 'до перезапуска', font=font(14), fill=MUTE)
        d.text((xr + 16, y + 56), f'{left // 3600}:{left % 3600 // 60:02d}:{left % 60:02d}', font=font(32, True), fill=INK)
        done = min(1.0, max(0.0, 1 - left / total))
        d.rounded_rectangle((xr + 16, y + 102, xr + wr - 16, y + 107), radius=3, fill=(42, 39, 64))
        d.rounded_rectangle((xr + 16, y + 102, xr + 16 + int((wr - 32) * done), y + 107), radius=3, fill=GREEN)
        s1, _ = _clock(end, tz)
        d.text((xr + wr - 16, y + 126), f'перезапуск в {s1[:5]}', font=font(14), fill=MUTE, anchor='rm')
    else:
        run = max(0, now - started)
        d.text((xr + 16, y + 38), 'идёт уже', font=font(14), fill=MUTE)
        d.text((xr + 16, y + 56), f'{run // 3600}:{run % 3600 // 60:02d}:{run % 60:02d}', font=font(32, True), fill=INK)
    d.text((xr + 16, y + 126), f'отрезок {s0[:5]}', font=font(14), fill=MUTE, anchor='lm')
    return img.resize((W, H), Image.LANCZOS)


def i420(img):
    y, u, v = img.convert('YCbCr').split()
    return y.tobytes() + u.reduce(2).tobytes() + v.reduce(2).tobytes()


def write_video(path, data, n=None):
    """Пишет минуту кадров сырого видео. Возвращает путь. Рисует в обычной нити, поэтому из программы вызывается через executor."""
    n = n or N_FRAMES
    base = render_base(data)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        for i in range(n):
            f.write(i420(render_frame(base, data, i)))
    os.replace(tmp, path)
    return path


def frame_size():
    return W * H * 3 // 2
