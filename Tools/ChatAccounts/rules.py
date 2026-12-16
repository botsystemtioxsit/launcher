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
            'replies': [],
            'record': {'enabled': False, 'target': '', 'video': False, 'title': '', 'waitMin': 30,
                       'manage': False, 'restartMin': 180, 'timer': True, 'bioVersion': True, 'vcmd': True, 'owners': [], 'audioRec': True, 'tz': 3, 'quietFrom': '', 'quietTo': '', 'reloadCmd': True, 'join': True, 'picture': '', 'picMode': 'camera'}}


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
    rec = raw.get('record') if isinstance(raw.get('record'), dict) else {}
    if rec.get('enabled'):
        target = str(rec.get('target') or '').strip()
        if not CHAT_ID_RE.match(target):
            raise ScriptError('«Запись видеочата»: выберите чат, куда выкладывать запись')
        s['record'] = {'enabled': True, 'target': target, 'video': bool(rec.get('video')),
                       'title': clean_text(rec.get('title'), 64).replace('\n', ' '),
                       'waitMin': _int(rec.get('waitMin', 30), 1, 180, 'ждать запись, минут'),
                       'manage': bool(rec.get('manage')),
                       'join': bool(rec.get('join', False)),
                       'picture': _picture(rec.get('picture')),
                       'picMode': 'screen' if rec.get('picMode') == 'screen' else 'camera',
                       'timer': bool(rec.get('timer', True)),
                       'bioVersion': bool(rec.get('bioVersion', True)),
                       'vcmd': bool(rec.get('vcmd', True)),
                       'owners': _owner_ids(rec.get('owners')),
                       'audioRec': bool(rec.get('audioRec', True)),
                       'tz': _int(rec.get('tz', 3), -12, 14, 'часовой пояс (часов от UTC)'),
                       'quietFrom': _hhmm(rec.get('quietFrom')), 'quietTo': _hhmm(rec.get('quietTo')), 'quietEnabled': rec.get('quietEnabled') is not False,
                       'reloadCmd': bool(rec.get('reloadCmd', True)),
                       'companion': bool(rec.get('companion')), 'board': rec.get('board') is not False and not rec.get('companion'), 'boardMode': 'screen' if rec.get('boardMode') == 'screen' else 'camera',   # по умолчанию — камера: табло видно сразу на главной плитке, а демонстрация экрана прячется за значком
                       'restartMin': 0}
        rm = _int(rec.get('restartMin', 180), 0, 720, 'перезапуск видеочата, минут')
        if rm and rm < RESTART_MIN:
            raise ScriptError(f'«перезапуск видеочата»: впишите 0 (не перезапускать) или число от {RESTART_MIN} до 720 минут')
        if s['record']['manage']:
            s['record']['restartMin'] = rm
    if not (s['post']['enabled'] or s['replies'] or s['record']['enabled']):
        raise ScriptError('включите хотя бы одно действие: сообщения по расписанию, ответы по словам или запись видеочата')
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
RESTART_MIN = 1            # минимум для перезапуска видеочата (решение владельца; проверка идёт раз в минуту, Telegram может просить подождать)
REC_POLL_S = 60            # как часто смотрим, идёт ли в чате видеочат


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


WAIT_FLOOR_S = 900            # Telegram присылает запись через 2–5 минут после конца: меньше 15 минут ждать нельзя, иначе запись потеряется


def wait_seconds(wait_min):
    """Сколько ждать запись в «Избранном»: то, что задано в скрипте, но не меньше 15 минут."""
    return max(int(wait_min) * 60, WAIT_FLOOR_S)


def rec_step(state, call_id, now_ts, wait_min):
    """Один шаг записи для одного чата. call_id — номер идущего видеочата или None.
    state: {'call': id, 'started': ts, 'ended': ts}. Возвращает (действие, новое_state):
    'start' — включить запись; 'wait' — ждать запись в «Избранном»; 'give_up' — не дождались; 'idle' — ничего."""
    st = dict(state or {})
    if call_id is not None:
        if st.get('call') == call_id and st.get('started'):
            return 'idle', st                       # запись уже включали в этом видеочате
        return 'start', {'call': call_id, 'started': now_ts}
    if st.get('started') and not st.get('ended'):
        st['ended'] = now_ts
    if st.get('ended'):
        if now_ts - st['ended'] > wait_seconds(wait_min):
            return 'give_up', {}
        return 'wait', st
    return 'idle', st


SEG_MIN_S = 600                       # отрезок короче 10 минут не делаем: такой край границы пропускаем и берём следующую


def seg_end(started, restart_min):
    """Когда кончается отрезок записи. Отрезки привязаны к мировому времени (UTC): при 180 минутах границы 00:00, 03:00, 06:00… UTC,
    сколько бы ни работало облако и когда бы ни началась запись. Первый отрезок после запуска может быть короче; если до границы меньше
    10 минут — берём следующую, чтобы не получить файл на секунды. 0 — перезапуска нет."""
    step = int(restart_min or 0) * 60
    if step <= 0 or not started:
        return 0
    end = (int(started) // step + 1) * step
    if end - int(started) < SEG_MIN_S:
        end += step
    return end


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


def extract_api(text):
    """Из вставленного текста достаёт api_id (5–10 цифр) и api_hash (32 hex). Пустая строка — не нашлось."""
    t = str(text or '')
    h = re.search(r'(?<![0-9a-fA-F])([0-9a-fA-F]{32})(?![0-9a-fA-F])', t)
    api_hash = h.group(1).lower() if h else ''
    rest = t.replace(api_hash, ' ') if api_hash else t
    i = re.search(r'(?:api[_ ]?id\D{0,6})?(?<!\d)(\d{5,10})(?!\d)', rest, re.I)
    return (i.group(1) if i else ''), api_hash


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


TITLE_MAX = 64          # длина названия видеочата в Telegram


def _hm(seconds):
    m = max(0, int(seconds)) // 60
    return f'{m // 60}:{m % 60:02d}'


def timer_title(base, elapsed_s, total_s):
    """Название видеочата: счётчик СПЕРЕДИ, чтобы он был виден, даже когда Telegram обрезает длинное название:
    «⏳ До перезапуска 2:41 · Название» (не длиннее TITLE_MAX)."""
    base = ' '.join(str(base or '').split())
    if total_s and total_s > 0:
        left = max(0, total_s - max(0, int(elapsed_s)))
        pre = f'⏳ До перезапуска {_hm(left + 59)}'
    else:
        pre = f'⏱ Идёт {_hm(elapsed_s)}'
    if not base:
        return pre
    room = TITLE_MAX - len(pre) - 3
    if len(base) <= room:
        return f'{pre} · {base}'
    if room >= 4:
        return f'{pre} · {base[:room - 1].rstrip()}…'
    return pre


# ---------- команды в сообщениях видеочата («Сообщение» внизу экрана видеочата) ----------
VC_MUTE_MAX_DAYS = 7
VC_MAX_MUTES = 20
_UNIT = (r'(минут(?:у|ы|ах)?|мин|м|час(?:а|ов)?|ч|дн(?:я|ей)?|день|сут(?:ки|ок)?|д|нед(?:ели|елю|ель)?|н|'
         r'minutes?|min|m|hours?|h|days?|d|weeks?|w)')
_SPAN_RE = re.compile(r'^(\d{1,6})\s*(?:' + _UNIT + r'(?![a-zа-яё]))?', re.I)
_SPAN_WORDS = ((re.compile(r'^полтора\s+часа(?![a-zа-яё])', re.I), 5400), (re.compile(r'^пол-?часа(?![a-zа-яё])', re.I), 1800),
               (re.compile(r'^час(?![a-zа-яё])', re.I), 3600), (re.compile(r'^(?:сутки|день)(?![a-zа-яё])', re.I), 86400),
               (re.compile(r'^недел[юя](?![a-zа-яё])', re.I), 7 * 86400))


def parse_span(text, default_min=60):
    """Срок в начале строки: «30», «2 часа», «полчаса», «1д», «сутки». Возвращает (секунды, остаток) или None.
    Не меньше минуты, не больше VC_MUTE_MAX_DAYS суток."""
    t = (text or '').strip()
    cap = lambda sec: max(60, min(int(sec), VC_MUTE_MAX_DAYS * 86400))
    if not t:
        return cap(default_min * 60), ''
    for rx, sec in _SPAN_WORDS:
        m = rx.match(t)
        if m:
            return cap(sec), t[m.end():].strip()
    m = _SPAN_RE.match(t)
    if not m:
        return None
    u = (m.group(2) or 'м').lower()
    mult = 3600 if re.match(r'^(ч|час|h|hour)', u) else 86400 if re.match(r'^(д|дн|день|сут|d|day)', u) else 7 * 86400 if re.match(r'^(н|нед|w|week)', u) else 60
    return cap(int(m.group(1)) * mult), t[m.end():].strip()


_VC_CMD = re.compile(r'^\s*(/?)(mute|unmute|mutes|who|мут|замутить|размут|размутить|муты|кто|список)(?:@\w+)?(?:\s+([\s\S]*))?$', re.I)
_VC_TARGET = re.compile(r'^(@[A-Za-z0-9_]{3,32}|\d{5,15}|\d{1,3})(?=\s|$)')    # @ник, номер Telegram (5–15 цифр) или номер из списка /who (1–3 цифры)


def parse_vc_command(text):
    """Команда из сообщения видеочата → {'cmd': 'mute'|'unmute'|'list', 'target', 'sec', 'reason'} или None (обычная болтовня).
    /mute @ник 30 · /mute 123456789 2 часа за спам · мут @ник полчаса · /unmute @ник · /mutes · /who (список с номерами) → /mute 3 2 часа.
    Без косой черты команда принимается только вместе с ником или номером — чтобы слово «мут» в разговоре ничего не включало."""
    m = _VC_CMD.match(str(text or '')[:400])
    if not m:
        return None
    slash, word, rest = m.group(1), m.group(2).lower(), (m.group(3) or '').strip()
    if word in ('mutes', 'муты'):
        return {'cmd': 'list'} if slash else None
    if word in ('who', 'кто', 'список'):
        return {'cmd': 'who'} if slash else None
    tm = _VC_TARGET.match(rest)
    if not tm:
        return None
    target = tm.group(1)
    rest = rest[tm.end():].strip()
    if word in ('unmute', 'размут', 'размутить'):
        return {'cmd': 'unmute', 'target': target}
    sp = parse_span(rest, 60)
    if sp is None:
        return {'cmd': 'bad', 'target': target}
    return {'cmd': 'mute', 'target': target, 'sec': sp[0], 'reason': clean_text(sp[1], 100)}


def _owner_ids(v):
    """Кому разрешены команды в сообщениях видеочата, даже без прав администратора: до 10 номеров Telegram (только цифры)."""
    out = []
    for x in (v if isinstance(v, list) else []):
        t = str(x).strip()
        if re.match(r'^\d{5,15}$', t) and t not in out:
            out.append(t)
    return out[:10]


# ---------- версия программы в описании аккаунта ----------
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


# ---------- время в подписях записей, «Тролль Тайм», перезагрузка словом ----------
def tz_label(hours):
    """«МСК» для +3, иначе «UTC+5», «UTC-3»."""
    h = int(hours)
    return 'МСК' if h == 3 else ('UTC' if h == 0 else f'UTC{h:+d}')


def fmt_dt(ts, tz=3):
    """Дата, год и время в выбранном часовом поясе: «13.12.2026 10:02»."""
    return datetime.fromtimestamp(float(ts), timezone(timedelta(hours=int(tz)))).strftime('%d.%m.%Y %H:%M')


REC_WHY = {'manual': '⚠️ Видеочат был завершён вручную, не по таймеру.', 'reload': '🔄 Видеочат перезагружен по просьбе участника.',
           'quiet': '🌙 Тролль Тайм: запись остановлена, аккаунт вышел из видеочата.', 'timer': ''}


def rec_caption(title, started, ended, tz=3, why='', dur=None, part=None):
    """Подпись записи: название, начало и конец (дата, год, время, пояс) и причина завершения."""
    lab = tz_label(tz)
    lines = [f'🎙 Запись видеочата — {title}']
    if started:
        lines.append(f'▶️ Начало: {fmt_dt(started, tz)} {lab}')
    if ended:
        lines.append(f'⏹ Конец: {fmt_dt(ended, tz)} {lab}')
    if REC_WHY.get(why):
        lines.append(REC_WHY[why])
    if part:
        lines.append(f'📦 Часть {part[0]} из {part[1]}' + (f' · {fmt_len(part[2])}' if len(part) > 2 and part[2] else ''))
    if dur and started and ended and ended > started:
        span = int(ended - started)
        lines.append(f'⏱ {"Всего в файлах" if part else "В файле"}: {fmt_len(dur)} из {fmt_len(span)}')
        if dur < span * 0.5 and span - dur > 120:
            lines.append('⚠️ Запись короче отрезка: Telegram записал только часть.')
    return clean_text('\n'.join(lines), 600)


def fmt_len(sec):
    sec = max(0, int(sec))
    h, r = divmod(sec, 3600)
    m, x = divmod(r, 60)
    return f'{h}:{m:02d}:{x:02d}' if h else f'{m}:{x:02d}'


def _hhmm(v):
    t = str(v or '').strip()
    if not t:
        return ''
    m = re.match(r'^(\d{1,2}):(\d{2})$', t)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ScriptError('«Тролль Тайм»: время пишется как 03:30 (часы:минуты)')
    return f'{int(m.group(1)):02d}:{m.group(2)}'


def in_quiet(now_ts, tz, q_from, q_to):
    """Сейчас «Тролль Тайм» (запись не ведётся, аккаунт вне видеочата)? Окно по часам выбранного пояса; может переходить через полночь."""
    if not q_from or not q_to or q_from == q_to:
        return False
    cur = datetime.fromtimestamp(float(now_ts), timezone(timedelta(hours=int(tz)))).strftime('%H:%M')
    return (q_from <= cur < q_to) if q_from < q_to else (cur >= q_from or cur < q_to)


_RELOAD = re.compile(r'^\s*/?(перезагруз\w*|reload\w*|restart)(\s+(видеочат\w*|чат))?\s*[.!]*\s*$', re.I)


def is_reload_text(text):
    """Сообщение «перезагрузить» / «reload» / «reloaded» (с косой чертой или без)."""
    return bool(_RELOAD.match(str(text or '')[:60]))


_REPORT = re.compile(r'^\s*/(sendreport|send_report|send-report|sentreport|sent_report|sent-report|report|сент[-_ ]?репорт|сенд[-_ ]?репорт|отч[её]т)(@\w+)?\s*[.!]*\s*$', re.I)


def is_report_text(text):
    """Команда админа «/сент-репорт» (или /sentreport, /sendreport, /report, /отчёт): прислать отчёт о записи и попросить проверку."""
    return bool(_REPORT.match(str(text or '')[:60]))


# ---------- учёт времени в видеочате (кто сколько просидел) ----------
VT_KEEP_DAYS = 35            # сколько дней хранить (хватает на «неделю» и «месяц»)
VT_MAX_GAP = 150             # если между замерами больше (облако перезапускали) — выдуманное время не добавляем


def vt_day(ts, tz):
    """Дата (ГГГГ-ММ-ДД) в часовом поясе скрипта."""
    return (datetime.fromtimestamp(ts, timezone.utc) + timedelta(hours=tz)).strftime('%Y-%m-%d')


def vt_add(vt, present, ts, tz):
    """Один замер: present — {id: имя} тех, кто в видеочате сейчас. Время между замерами идёт тем, кто был и тогда, и сейчас;
    вошедшему и вышедшему между замерами — по половине промежутка. Возвращает обновлённое состояние учёта."""
    vt = dict(vt or {})
    days = {k: dict(v) for k, v in (vt.get('days') or {}).items()}
    names = dict(vt.get('names') or {})
    last = float(vt.get('at') or 0)
    gap = ts - last if last else 0
    if gap < 0 or gap > VT_MAX_GAP:
        gap = 0
    prev = set(str(x) for x in (vt.get('on') or []))
    day = days.setdefault(vt_day(ts, tz), {})
    now_on = set()
    for uid, nm in present.items():
        k = str(uid); now_on.add(k); names[k] = nm
        add = gap if k in prev else gap / 2
        if add:
            day[k] = round(day.get(k, 0) + add, 1)
    for k in prev - now_on:                                    # вышел между замерами
        if gap:
            day[k] = round(day.get(k, 0) + gap / 2, 1)
    for old in sorted(days)[:-VT_KEEP_DAYS]:
        days.pop(old, None)
    keep = {u for d in days.values() for u in d}
    return {'at': ts, 'days': days, 'names': {k: v for k, v in names.items() if k in keep or k in now_on},
            'on': sorted(now_on)}


def vt_top(vt, ts, tz, days=1, limit=10):
    """Рейтинг за последние N дней (1 — сегодня): [{'id', 'name', 'sec', 'on'}], по убыванию времени."""
    vt = vt or {}
    today = vt_day(ts, tz)
    want = {vt_day(ts - i * 86400, tz) for i in range(days)}
    tot = {}
    for day, users in (vt.get('days') or {}).items():
        if day in want:
            for k, v in users.items():
                tot[k] = tot.get(k, 0) + v
    on = set(str(x) for x in (vt.get('on') or []))
    rows = [{'id': k, 'name': (vt.get('names') or {}).get(k, 'без имени'), 'sec': int(v), 'on': k in on} for k, v in tot.items() if v >= 1]
    rows.sort(key=lambda r: (-r['sec'], r['name']))
    return rows[:limit]


_TOP = re.compile(r'^\s*/(top|топ|rating|рейтинг)(@\w+)?\s*[.!]*\s*$', re.I)


def is_top_text(text):
    """Команда «/топ» (или /top, /рейтинг): показать, кто сколько просидел в видеочате."""
    return bool(_TOP.match(str(text or '')[:40]))


def vt_hm(sec):
    sec = int(sec)
    return f'{sec // 3600}ч {sec % 3600 // 60:02d}м'


def vt_text(vt, ts, tz, short=False):
    """Текст рейтинга для ответа на «/топ»: сегодня топ-10, неделя и месяц — по 3 (short — одна строка для сообщений видеочата, до ~120 знаков)."""
    day = vt_top(vt, ts, tz, 1, 10)
    if not day:
        return 'Учёт времени в видеочате только начался: пока данных нет.'
    if short:
        return ('Топ дня: ' + ' · '.join(f'{i + 1} {r["name"][:12]} {vt_hm(r["sec"])}' for i, r in enumerate(day[:3])))[:120]
    lines = ['🏆 Кто сколько просидел в видеочате']
    lines += [f'{i + 1}. {r["name"]} — {vt_hm(r["sec"])}' + (' 🟢' if r['on'] else '') for i, r in enumerate(day)]
    for label, n in (('Неделя', 7), ('Месяц', 30)):
        top = vt_top(vt, ts, tz, n, 3)
        if top:
            lines.append(f'{label}: ' + ' · '.join(f'{r["name"]} {vt_hm(r["sec"])}' for r in top))
    return '\n'.join(lines)


SIMPLE_RESTART_MIN = 180


def simplify(script):
    """Режим облака: аккаунт сидит в видеочате, включает запись, раз в 180 минут сам завершает видеочат, создаёт новый и снова включает запись;
    всё, что прислал Telegram, выкладывается в канал записей. Интервал не настраивается (владелец решил), всё остальное — как в скрипте:
    Тролль Тайм, команды в видеочате, «перезагрузить», версия в описании, сплошная запись звука, сторож записи. Название видеочата не меняется никогда."""
    rec = script.get('record')
    if isinstance(rec, dict) and not rec.get('companion'):        # «попутчик» (второй аккаунт) только сидит в видеочате — его не превращаем в управляющего
        rec['reportOwners'] = list(rec.get('owners') or [])          # «/сент-репорт» разрешён им, даже если они не администраторы чата
        rec['manage'] = True; rec['restartMin'] = SIMPLE_RESTART_MIN
        rec['timer'] = False                                         # название видеочата не трогаем: время до перезапуска теперь на экране-табло
        rec['audioRec'] = False          # «сплошная запись звука» (t.record) выключена: пока она работала, запись Telegram получалась в минуты вместо 3 часов;
                                         # когда её не было (1.30–1.32), файлы шли по 3:00:55. Свою запись ведёт только Telegram.
    return script
