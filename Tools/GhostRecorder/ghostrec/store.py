"""Что хранится на компьютере: вход (api_id, api_hash, строка сеанса) и текст скрипта."""
import json
import os
import sys


def base_dir():
    d = os.environ.get('GSR_DIR')
    if d:
        return d
    if sys.platform == 'win32':
        return os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'GhostShellRecorder')
    return os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'ghost-shell-recorder')


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)


def load_login():
    try:
        with open(os.path.join(base_dir(), 'login.json'), encoding='utf-8') as f:
            d = json.load(f)
        return {'api_id': int(d['api_id']), 'api_hash': str(d['api_hash']), 'session': str(d['session']),
                'name': str(d.get('name', ''))}
    except Exception:
        return None


def save_login(api_id, api_hash, session, name=''):
    _write(os.path.join(base_dir(), 'login.json'),
           json.dumps({'api_id': int(api_id), 'api_hash': api_hash, 'session': session, 'name': name}))


def forget_login():
    try:
        os.remove(os.path.join(base_dir(), 'login.json'))
    except OSError:
        pass


def load_script(default=''):
    try:
        with open(os.path.join(base_dir(), 'script.json'), encoding='utf-8') as f:
            return f.read()
    except OSError:
        return default


def save_script(text):
    _write(os.path.join(base_dir(), 'script.json'), text)


# ---------- журнал в файле (в окне видны последние строки, а в файле — всё) ----------
_LOG_MAX = 5 * 1024 * 1024


def journal_path():
    return os.path.join(base_dir(), 'journal.txt')


def append_journal(line):
    """Дописывает строку (с датой) в journal.txt; когда файл вырос до 5 МБ — старый уходит в journal.old.txt."""
    try:
        path = journal_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.isfile(path) and os.path.getsize(path) > _LOG_MAX:
            os.replace(path, os.path.join(os.path.dirname(path), 'journal.old.txt'))
        with open(path, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


def read_journal():
    """Весь журнал: прошлый файл и текущий (текст), для «Сохранить журнал»."""
    out = []
    for name in ('journal.old.txt', 'journal.txt'):
        try:
            with open(os.path.join(base_dir(), name), encoding='utf-8', errors='replace') as f:
                out.append(f.read())
        except Exception:
            pass
    return ''.join(out)
