"""Правила и проверка «скриптов» — чистая логика без сети и окон (её проверяют тесты).

Скрипт — это НАБОР НАСТРОЕК из закрытого списка действий, а не код. Чего программа не делает
(зашито здесь и в engine.py): не собирает списки участников, не пишет в личку людям, не вступает
в чужие чаты и не добавляет людей, не выполняет произвольный код.
"""
import re
import random
from datetime import datetime, timedelta, timezone

MIN_EVERY_MIN = 10          # не чаще раза в 10 минут в один чат
MAX_PER_DAY = 48            # лимит сообщений в сутки на чат (рассылка)
MAX_VARIANTS = 20
MAX_TEXT = 2000
MAX_REPLIES = 30
REPLY_COOLDOWN_S = 60       # ответ по ключевому слову — не чаще раза в минуту в чате
REPLY_MAX_PER_DAY = 30
CHAT_ID_RE = re.compile(r'^-?\d{5,20}$')
NAME_RE = re.compile(r'^[\w .\-]{1,40}$', re.UNICODE)
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f​-‏‪-‮⁦-⁩﻿]')


class ScriptError(ValueError):
    pass


def clean_text(s, limit=MAX_TEXT):
    s = _CTRL.sub('', str(s or '')).replace('\r\n', '\n').strip()
    return s[:limit]


def _int(v, lo, hi, name):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ScriptError(f'«{name}» должно быть целым числом')
    if n < lo or n > hi:
        raise ScriptError(f'«{name}» — от {lo} до {hi}')
    return n


IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.mp4')


def _image(v):
    v = clean_text(v, 260)
    if not v:
        return ''
    if not v.lower().endswith(IMAGE_EXT):
        raise ScriptError('картинка: файл .jpg .png .gif .webp или .mp4')
    return v


def _picture(v):
    """Картинка для видеочата: пусто или base64 с JPEG до 200 КБ (другого не принимаем)."""
    v = str(v or '').strip()
    if not v:
        return ''
    import base64, binascii
    try:
        raw = base64.b64decode(v, validate=True)
    except (binascii.Error, ValueError):
        raise ScriptError('«Картинка для видеочата»: повреждена, выберите её заново')
    if len(raw) > 200000 or not raw.startswith(b'\xff\xd8\xff'):
        raise ScriptError('«Картинка для видеочата»: нужна картинка JPEG до 200 КБ — выберите её заново')
    return v


def default_script():
    return {'name': '', 'account': '', 'chats': [], 'enabled': True,
            'post': {'enabled': False, 'variants': [], 'order': 'random', 'everyMin': 60, 'perDay': 12,
                     'from': 9, 'to': 23, 'tz': 3, 'image': ''},
            'replies': []}


def validate(raw):
    """Возвращает очищенную копию или бросает ScriptError. Лишние поля выбрасываются."""
    if not isinstance(raw, dict):
        raise ScriptError('скрипт должен быть набором настроек')
    s = default_script()
    name = clean_text(raw.get('name'), 40)
    if not NAME_RE.match(name):
        raise ScriptError('название — 1–40 знаков: буквы, цифры, пробел, точка, дефис')
    s['name'] = name
    acc = clean_text(raw.get('account'), 40)
    if not NAME_RE.match(acc):
        raise ScriptError('выберите аккаунт')
    s['account'] = acc
    chats = raw.get('chats')
    if not isinstance(chats, list) or not chats:
        raise ScriptError('выберите хотя бы один чат')
    if len(chats) > 30:
        raise ScriptError('не больше 30 чатов в одном скрипте')
    out = []
    for c in chats:
        c = str(c)
        if not CHAT_ID_RE.match(c):
            raise ScriptError('неверный номер чата')
        if c not in out:
            out.append(c)
    s['chats'] = out
    s['enabled'] = bool(raw.get('enabled', True))

    p = raw.get('post') if isinstance(raw.get('post'), dict) else {}
    if p.get('enabled'):
        v = [clean_text(x) for x in (p.get('variants') or [])]
        v = [x for x in v if x]
        if not v:
            raise ScriptError('в «Рассылке» нужен хотя бы один текст')
        if len(v) > MAX_VARIANTS:
            raise ScriptError(f'не больше {MAX_VARIANTS} вариантов текста')
        s['post'] = {'enabled': True, 'variants': v, 'order': 'cycle' if p.get('order') == 'cycle' else 'random',
                     'everyMin': _int(p.get('everyMin', 60), MIN_EVERY_MIN, 10080, 'интервал, минут'),
                     'perDay': _int(p.get('perDay', 12), 1, MAX_PER_DAY, 'сообщений в сутки'),
                     'from': _int(p.get('from', 9), 0, 23, 'начало часов'),
                     'to': _int(p.get('to', 23), 0, 24, 'конец часов'),
                     'tz': _int(p.get('tz', 3), -12, 14, 'часовой пояс'),
                     'image': _image(p.get('image'))}
    reps = raw.get('replies') or []
    if not isinstance(reps, list):
        raise ScriptError('ответы по ключевым словам — список')
    if len(reps) > MAX_REPLIES:
        raise ScriptError(f'не больше {MAX_REPLIES} правил ответов')
    for r in reps:
        if not isinstance(r, dict):
            raise ScriptError('неверное правило ответа')
        kws = [clean_text(k, 40).lower() for k in (r.get('keywords') or [])]
        kws = [k for k in kws if len(k) >= 2]
        txt = clean_text(r.get('text'))
        if not kws or not txt:
            raise ScriptError('в правиле ответа нужны ключевые слова (от 2 знаков) и текст')
        s['replies'].append({'keywords': kws[:10], 'text': txt})
    if not (s['post']['enabled'] or s['replies']):
        raise ScriptError('включите хотя бы одно действие: сообщения по расписанию или ответы по словам')
    return s


# ---------- расписание ----------
def local_now(now, tz):
    return now.astimezone(timezone(timedelta(hours=tz)))


def in_hours(now, cfg):
    h = local_now(now, cfg['tz']).hour
    a, b = cfg['from'], cfg['to']
    if a == b:
        return True
    return a <= h < b if a < b else (h >= a or h < b)


def day_key(now, tz):
    return local_now(now, tz).strftime('%Y-%m-%d')


def post_due(state, cfg, now):
    """state: {'at': epoch сек, 'day': '...', 'n': число за день}. True — пора отправлять."""
    if not in_hours(now, cfg):
        return False
    n = state.get('n', 0) if state.get('day') == day_key(now, cfg['tz']) else 0
    if n >= cfg['perDay']:
        return False
    return now.timestamp() - float(state.get('at', 0)) >= cfg['everyMin'] * 60


def after_post(state, cfg, now):
    day = day_key(now, cfg['tz'])
    n = (state.get('n', 0) if state.get('day') == day else 0) + 1
    return {**state, 'at': now.timestamp(), 'day': day, 'n': n}


def pick_variant(variants, order, state):
    if order == 'cycle':
        i = int(state.get('i', 0)) % len(variants)
        return variants[i], {**state, 'i': i + 1}
    if len(variants) == 1:
        return variants[0], state
    last = state.get('last')
    choices = [i for i in range(len(variants)) if i != last]
    i = random.choice(choices)
    return variants[i], {**state, 'last': i}


def fill(text, name='', chat=''):
    return text.replace('{name}', clean_text(name, 60) or 'друг').replace('{chat}', clean_text(chat, 80))


def reply_for(replies, message):
    m = (message or '').lower()
    for r in replies:
        if any(k in m for k in r['keywords']):
            return r['text']
    return None


def gate(state, now, gap_s, max_day, tz=0):
    """Общий предохранитель для коротких действий (приветствие/ответ). Возвращает (можно, новое_state)."""
    day = day_key(now, tz)
    n = state.get('n', 0) if state.get('day') == day else 0
    if n >= max_day or now.timestamp() - float(state.get('at', 0)) < gap_s:
        return False, state
    return True, {**state, 'at': now.timestamp(), 'day': day, 'n': n + 1}


# ---------- запись видеочата ----------


_LINK = re.compile(r'^(?:https?://)?(?:www\.)?(?:t|telegram)\.me/(.+?)/?(?:[?#].*)?$', re.I)
_USER = re.compile(r'^[A-Za-z][A-Za-z0-9_]{3,31}$')


def parse_chat_link(text):
    """Ссылка на чат/канал → ('user', 'имя') | ('c', '-100…') | ('invite', 'хеш') | None. Сеть не трогает."""
    t = clean_text(text, 300)
    if t.startswith('@') and _USER.match(t[1:]):
        return 'user', t[1:]
    m = _LINK.match(t)
    if not m:
        return None
    path = m.group(1)
    mm = re.match(r'^c/(\d{5,15})(?:/.*)?$', path)
    if mm:
        return 'c', '-100' + mm.group(1)
    mm = re.match(r'^(?:\+|joinchat/)([A-Za-z0-9_\-]{10,40})$', path)
    if mm:
        return 'invite', mm.group(1)
    first = path.split('/')[0]
    if _USER.match(first) and first.lower() not in ('joinchat', 'addstickers', 'share', 'login', 'proxy', 'socks'):
        return 'user', first
    return None


def jitter(seconds):
    """Случайная добавка к паузе, чтобы действия не шли по линейке."""
    return seconds + random.uniform(0, seconds * 0.3)


# ---------- телефон: код страны + номер ----------
COUNTRY_CODES = [
    ('Россия', '7'), ('Казахстан', '7'), ('Украина', '380'), ('Беларусь', '375'), ('Узбекистан', '998'), ('Киргизия', '996'),
    ('Таджикистан', '992'), ('Туркменистан', '993'), ('Армения', '374'), ('Азербайджан', '994'), ('Грузия', '995'), ('Молдова', '373'),
    ('Литва', '370'), ('Латвия', '371'), ('Эстония', '372'), ('Германия', '49'), ('Австрия', '43'), ('Швейцария', '41'),
    ('Франция', '33'), ('Италия', '39'), ('Испания', '34'), ('Португалия', '351'), ('Нидерланды', '31'), ('Бельгия', '32'),
    ('Великобритания', '44'), ('Ирландия', '353'), ('Польша', '48'), ('Чехия', '420'), ('Словакия', '421'), ('Венгрия', '36'),
    ('Румыния', '40'), ('Болгария', '359'), ('Греция', '30'), ('Турция', '90'), ('Сербия', '381'), ('Хорватия', '385'),
    ('Швеция', '46'), ('Норвегия', '47'), ('Финляндия', '358'), ('Дания', '45'), ('Израиль', '972'), ('ОАЭ', '971'),
    ('Индия', '91'), ('Китай', '86'), ('Япония', '81'), ('Южная Корея', '82'), ('Вьетнам', '84'), ('Таиланд', '66'),
    ('Индонезия', '62'), ('Бразилия', '55'), ('США / Канада', '1'), ('Мексика', '52'), ('Аргентина', '54'), ('Египет', '20'),
]


def build_phone(code, number):
    """Код страны (с плюсом или без) + номер в любом виде → '+<код><цифры>' или ScriptError."""
    c = re.sub(r'\D', '', str(code or ''))
    n = re.sub(r'\D', '', str(number or ''))
    if not (1 <= len(c) <= 3):
        raise ScriptError('код страны: от 1 до 3 цифр')
    if n.startswith(c) and len(n) > len(c) + 6 and c != '1':
        n = n[len(c):]                      # человек ввёл номер уже с кодом страны
    if not (6 <= len(n) <= 12):
        raise ScriptError('номер без кода страны: от 6 до 12 цифр')
    return '+' + c + n


# ---------- разбор того, что вставили из буфера обмена ----------
def extract_code(text):
    """Код входа из текста вида «Login code: 12345» или просто «12345» (5–6 цифр)."""
    m = re.search(r'(?<!\d)(\d{5,6})(?!\d)', str(text or '').replace('-', '').replace(' ', ''))
    return m.group(1) if m else ''


API_ID_MAX = 2147483647


def api_id_problem(v):
    """Пустая строка — api_id годится; иначе понятная причина. Настоящий api_id — число не больше 2 147 483 647
    (обычно 7–8 цифр); длиннее — это, скорее всего, номер телефона или другое поле."""
    t = str(v or '').strip()
    if not t.isdigit():
        return 'api_id — это число (обычно 7–8 цифр) с my.telegram.org.'
    if int(t) > API_ID_MAX:
        return ('В поле api_id слишком длинное число — похоже, вставлен номер телефона или не то поле. '
                'api_id — короткое число (обычно 7–8 цифр) с my.telegram.org → API development tools; номер телефона вводится отдельно.')
    return ''


def extract_api(text):
    """Из вставленного текста достаёт api_id (5–10 цифр) и api_hash (32 hex). Пустая строка — не нашлось."""
    t = str(text or '')
    h = re.search(r'(?<![0-9a-fA-F])([0-9a-fA-F]{32})(?![0-9a-fA-F])', t)
    api_hash = h.group(1).lower() if h else ''
    rest = t.replace(api_hash, ' ') if api_hash else t
    i = re.search(r'(?:api[_ ]?id\D{0,6})?(?<!\d)(\d{5,10})(?!\d)', rest, re.I)
    api_id = i.group(1) if i else ''
    if api_id and int(api_id) > API_ID_MAX:            # 10 цифр бывает и у номера телефона — это не api_id
        api_id = ''
    return api_id, api_hash


def split_phone(text):
    """Вставленный номер ('+4915123456789', '8 912 345-67-89', ...) → (код страны, номер) или ('', цифры)."""
    t = str(text or '').strip()
    digits = re.sub(r'\D', '', t)
    if not digits:
        return '', ''
    if t.startswith('+') or t.startswith('00'):
        if t.startswith('00'):
            digits = digits[2:]
        for n in (3, 2, 1):
            if digits[:n] in {c for _, c in COUNTRY_CODES} and len(digits) - n >= 6:
                return digits[:n], digits[n:]
        return '', digits
    if digits.startswith('8') and len(digits) == 11:
        return '7', digits[1:]
    return '', digits


BIO_MAX = 70            # у обычного аккаунта описание до 70 знаков (у Premium — до 140)
_BIO_VER = re.compile(r'\s*[·|•-]?\s*v\d+(?:\.\d+)+\s*$')


def bio_with_version(about, version, limit=BIO_MAX):
    """Описание аккаунта с версией программы в конце: «Служебный аккаунт… v1.15.0». Старая версия в конце заменяется,
    остальной текст не меняется (если не помещается — обрезается его конец). Пустое описание не придумываем: None."""
    base = _BIO_VER.sub('', str(about or '')).strip()
    if not base:
        return None
    suf = f' v{version}'
    if len(base) + len(suf) > limit:
        base = base[:max(1, limit - len(suf) - 1)].rstrip() + '…'
    return base + suf


# ---------- время ----------
def tz_label(hours):
    """«МСК» для +3, иначе «UTC+5», «UTC-3»."""
    h = int(hours)
    return 'МСК' if h == 3 else ('UTC' if h == 0 else f'UTC{h:+d}')


def fmt_dt(ts, tz=3):
    """Дата, год и время в выбранном часовом поясе: «13.12.2026 10:02»."""
    return datetime.fromtimestamp(float(ts), timezone(timedelta(hours=int(tz)))).strftime('%d.%m.%Y %H:%M')
