"""Связь с Терминалом (админ-панелью): ключ связи и отчёты — состояние и последние строки журнала.

Отправка включается только галочкой в окне (по умолчанию выключена). Ключ связи «<id>.<секрет>» создаётся здесь же и один раз вставляется в Терминал;
Терминал хранит только хеш секрета. В отчёт не попадают ключи аккаунта и коды Telegram: длинные цифры и 32-значные hex-строки закрашиваются."""
import json
import os
import re
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.request

from . import VERSION, store

GATEWAY = os.environ.get('GSR_GATEWAY') or 'https://battle-role-gateway.tioxsit.workers.dev'
INTERVAL = 60                  # секунд между отчётами (Worker принимает не чаще раза в 15 с)
MAX_LINES = 60
LINE_MAX = 280
_STAMP = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} )')
_LONG_NUM = re.compile(r'(?<![\d-])\+?\d[\d ()-]{8,}\d(?!\d)')        # телефон и подобное; отрицательные номера чатов (-100…) не трогаем
_HEX = re.compile(r'\b[0-9a-fA-F]{32,}\b')


def sanitize(line):
    """Одна строка журнала для отправки: дата-время остаются, длинные цифры и hex-строки закрашены, обрезка по длине."""
    line = str(line).replace('\r', ' ').replace('\n', ' ')
    m = _STAMP.match(line)
    head, rest = (m.group(1), line[m.end():]) if m else ('', line)
    rest = _HEX.sub('…', rest)
    rest = _LONG_NUM.sub('…', rest)
    return (head + rest).strip()[:LINE_MAX]


# ---------- ключ связи и настройка ----------
def _path():
    return os.path.join(store.base_dir(), 'terminal.json')


def load_cfg():
    try:
        with open(_path(), encoding='utf-8') as f:
            d = json.load(f)
        if re.fullmatch(r'[0-9a-f]{16}', str(d.get('id'))) and re.fullmatch(r'[0-9a-f]{32,64}', str(d.get('secret'))):
            return {'id': d['id'], 'secret': d['secret'], 'enabled': bool(d.get('enabled'))}
    except Exception:
        pass
    return None


def ensure_cfg():
    cfg = load_cfg()
    if cfg:
        return cfg
    cfg = {'id': secrets.token_hex(8), 'secret': secrets.token_hex(24), 'enabled': False}
    store._write(_path(), json.dumps(cfg))
    return cfg


def key_text():
    c = ensure_cfg()
    return f"{c['id']}.{c['secret']}"


def is_enabled():
    c = load_cfg()
    return bool(c and c['enabled'])


def set_enabled(on):
    c = ensure_cfg()
    c['enabled'] = bool(on)
    store._write(_path(), json.dumps(c))


# ---------- отчёт ----------
def tail_lines(n=MAX_LINES):
    """Последние n строк журнала (из файла, с датой), уже очищенные."""
    try:
        with open(store.journal_path(), 'rb') as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 64 * 1024))
            data = f.read().decode('utf-8', 'replace')
    except OSError:
        return []
    return [sanitize(x) for x in data.splitlines()[-n:] if x.strip()]


def build_payload(state, lines=None):
    c = ensure_cfg()
    return {'id': c['id'], 'secret': c['secret'], 'ver': VERSION, 'state': str(state)[:300], 'lines': tail_lines() if lines is None else lines}


def send(state, timeout=12):
    """Отправляет один отчёт. Возвращает (получилось, понятное сообщение)."""
    body = json.dumps(build_payload(state), ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(GATEWAY.rstrip('/') + '/recorder-report', data=body, method='POST',
                                 headers={'Content-Type': 'application/json', 'User-Agent': f'GhostShellRecorder/{VERSION}'})   # без своего User-Agent Cloudflare отвечает 403
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()):
            return True, 'отчёт отправлен'
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode('utf-8', 'replace')).get('error') or ''
        except Exception:
            msg = ''
        if e.code == 429:
            return True, 'отчёт уже недавно отправлен'
        return False, msg or f'Терминал ответил: HTTP {e.code}'
    except Exception as e:
        return False, f'нет связи с Терминалом: {type(e).__name__}'


class Reporter:
    """Фоновая отправка раз в INTERVAL секунд, пока включена галочка. get_state() — короткая строка про то, что делает программа."""

    def __init__(self, get_state, on_result=None, interval=INTERVAL):
        self.get_state, self.on_result, self.interval = get_state, on_result, interval
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._t = None

    def start(self):
        if self._t is None:
            self._t = threading.Thread(target=self._loop, daemon=True)
            self._t.start()

    def poke(self):
        """Отправить сейчас (включили галочку / что-то изменилось)."""
        self._wake.set()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def _loop(self):
        while not self._stop.is_set():
            if is_enabled():
                ok, msg = send(self.get_state())
                if self.on_result:
                    try:
                        self.on_result(ok, msg)
                    except Exception:
                        pass
            self._wake.wait(self.interval)
            self._wake.clear()
