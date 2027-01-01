"""Что хранится на компьютере: вход (api_id, api_hash, строка сеанса) и текст скрипта."""
import json
import os
import sys
import time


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


# ---------- записи, сделанные самой программой (список файлов в recordings.json) ----------
# Лежит здесь, а не в отдельном модуле: лаунчеры Linux старых версий скачивают только известный им список файлов.
REC_INDEX = 'recordings.json'
REC_FOLDER = 'own-records'
REC_MAX = 2000


def rec_folder(base=None):
    return os.path.join(base or base_dir(), REC_FOLDER)


def _rec_index_path(base=None):
    return os.path.join(base or base_dir(), REC_INDEX)


def _rec_inside(path, base=None):
    """Файл лежит внутри папки записей (защита от подмены пути в recordings.json)."""
    try:
        root = os.path.realpath(rec_folder(base))
        real = os.path.realpath(path)
        return os.path.commonpath([root, real]) == root and real != root
    except (ValueError, OSError):
        return False


def _rec_load(base=None):
    try:
        with open(_rec_index_path(base), encoding='utf-8') as f:
            data = json.load(f)
        return [d for d in data if isinstance(d, dict) and isinstance(d.get('path'), str)] if isinstance(data, list) else []
    except Exception:
        return []


def _rec_save(items, base=None):
    _write(_rec_index_path(base), json.dumps(items[-REC_MAX:], ensure_ascii=False))


def rec_add(path, start, end, duration, size, title='', published=False, note='', base=None, kind='audio'):
    """Записать файл в список. Тот же файл второй раз не добавляется — обновляется его запись."""
    items = [d for d in _rec_load(base) if d.get('path') != path]
    items.append({'path': path, 'start': int(start), 'end': int(end), 'duration': int(duration), 'size': int(size),
                  'title': str(title)[:120], 'published': bool(published), 'note': str(note)[:200], 'added': int(time.time()),
                  'kind': 'video' if kind == 'video' else 'audio'})
    _rec_save(items, base)


def rec_mark_published(path, base=None):
    items = _rec_load(base)
    for d in items:
        if d.get('path') == path:
            d['published'] = True
    _rec_save(items, base)


def rec_list(base=None):
    """Новые сверху; каждая запись дополнена `exists` (файл ещё на диске) и `size` по факту."""
    out = []
    for d in reversed(_rec_load(base)):
        d = dict(d)
        d['exists'] = os.path.isfile(d['path']) and _rec_inside(d['path'], base)
        if d['exists']:
            try:
                d['size'] = os.path.getsize(d['path'])
            except OSError:
                pass
        out.append(d)
    return out


def rec_total(base=None):
    return sum(d.get('size', 0) for d in rec_list(base) if d['exists'])


def rec_delete(path, base=None):
    """Убрать запись из списка и удалить файл (только из папки записей). Возвращает True, если что-то убрано."""
    items = _rec_load(base)
    left = [d for d in items if d.get('path') != path]
    if len(left) == len(items):
        return False
    if _rec_inside(path, base):
        try:
            os.remove(path)
        except OSError:
            pass
    _rec_save(left, base)
    return True
