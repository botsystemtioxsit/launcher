"""Записи, сделанные самой программой, хранятся здесь же: файл остаётся на диске, а список — в recordings.json.

Файлы лежат в `<данные>/own-records/`; в списке — когда начато и закончено, сколько идёт, размер и выложено ли в канал.
Удалить запись можно только из этого списка (кнопка в окне) и только если файл лежит в папке записей.
"""
import json
import os
import time

from . import store

INDEX = 'recordings.json'
FOLDER = 'own-records'
MAX_ITEMS = 2000


def folder(base=None):
    return os.path.join(base or store.base_dir(), FOLDER)


def _index_path(base=None):
    return os.path.join(base or store.base_dir(), INDEX)


def _inside(path, base=None):
    """Файл лежит внутри папки записей (защита от подмены пути в recordings.json)."""
    try:
        root = os.path.realpath(folder(base))
        real = os.path.realpath(path)
        return os.path.commonpath([root, real]) == root and real != root
    except (ValueError, OSError):
        return False


def _load(base=None):
    try:
        with open(_index_path(base), encoding='utf-8') as f:
            data = json.load(f)
        return [d for d in data if isinstance(d, dict) and isinstance(d.get('path'), str)] if isinstance(data, list) else []
    except Exception:
        return []


def _save(items, base=None):
    store._write(_index_path(base), json.dumps(items[-MAX_ITEMS:], ensure_ascii=False))


def add(path, start, end, duration, size, title='', published=False, note='', base=None):
    """Записать файл в список. Тот же файл второй раз не добавляется — обновляется его запись."""
    items = [d for d in _load(base) if d.get('path') != path]
    items.append({'path': path, 'start': int(start), 'end': int(end), 'duration': int(duration), 'size': int(size),
                  'title': str(title)[:120], 'published': bool(published), 'note': str(note)[:200], 'added': int(time.time())})
    _save(items, base)


def mark_published(path, base=None):
    items = _load(base)
    for d in items:
        if d.get('path') == path:
            d['published'] = True
    _save(items, base)


def list_items(base=None):
    """Новые сверху; каждая запись дополнена `exists` (файл ещё на диске) и `size` по факту."""
    out = []
    for d in reversed(_load(base)):
        d = dict(d)
        d['exists'] = os.path.isfile(d['path']) and _inside(d['path'], base)
        if d['exists']:
            try:
                d['size'] = os.path.getsize(d['path'])
            except OSError:
                pass
        out.append(d)
    return out


def total_size(base=None):
    return sum(d.get('size', 0) for d in list_items(base) if d['exists'])


def delete(path, base=None):
    """Убрать запись из списка и удалить файл (только из папки записей). Возвращает True, если что-то убрано."""
    items = _load(base)
    left = [d for d in items if d.get('path') != path]
    if len(left) == len(items):
        return False
    if _inside(path, base):
        try:
            os.remove(path)
        except OSError:
            pass
    _save(left, base)
    return True
