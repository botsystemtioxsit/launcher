"""Скрипт — это JSON в поле окна. Один объект или список объектов (или {"jobs": [...]})."""
import json

DEFAULT_TEXT = '''{
  "chat": "https://t.me/ссылка_на_чат_или_@имя",
  "publish": "https://t.me/ссылка_на_канал_или_чат_куда_выкладывать",
  "segmentMinutes": 180,
  "join": true,
  "mode": "own",
  "video": true,
  "saved": true,
  "title": "Запись видеочата",
  "tz": "Europe/Moscow"
}
'''

KEYS = {'chat', 'publish', 'segmentMinutes', 'join', 'title', 'tz', 'minPartMinutes', 'mode', 'video', 'saved'}
MODES = ('telegram', 'own', 'both')


class ScriptError(ValueError):
    pass


def _one(d, n):
    if not isinstance(d, dict):
        raise ScriptError(f'Скрипт {n}: ожидался объект в фигурных скобках.')
    extra = sorted(set(d) - KEYS)
    if extra:
        raise ScriptError(f'Скрипт {n}: лишние поля: {", ".join(extra)}. Допустимы: {", ".join(sorted(KEYS))}.')
    chat = str(d.get('chat') or '').strip()
    pub = str(d.get('publish') or '').strip()
    for name, val in (('chat', chat), ('publish', pub)):
        if not val or 'ссылка_на' in val:
            raise ScriptError(f'Скрипт {n}: заполните поле "{name}" (ссылка на чат/канал, @имя или номер -100…).')
    try:
        seg = int(d.get('segmentMinutes', 180))
    except (TypeError, ValueError):
        raise ScriptError(f'Скрипт {n}: "segmentMinutes" должно быть числом.')
    if not 1 <= seg <= 1440:
        raise ScriptError(f'Скрипт {n}: "segmentMinutes" — от 1 до 1440 минут.')
    title = ' '.join(str(d.get('title') or '').split())[:100]
    tz = str(d.get('tz') or 'Europe/Moscow').strip()[:40]
    join = d.get('join', True) is not False
    mode = str(d.get('mode') or ('own' if join else 'telegram')).strip().lower()
    if mode not in MODES:
        raise ScriptError(f'Скрипт {n}: "mode" — одно из: {", ".join(MODES)} '
                          '(own — программа пишет звук сама, telegram — запись Telegram, both — обе).')
    if mode != 'telegram' and not join:
        raise ScriptError(f'Скрипт {n}: для "mode": "{mode}" аккаунт должен заходить в видеочат — уберите "join": false.')
    return {'chat': chat, 'publish': pub, 'segmentMinutes': seg, 'join': join, 'mode': mode,
            'video': d.get('video', True) is not False, 'saved': d.get('saved', True) is not False,
            'title': title, 'tz': tz, 'minPartMinutes': max(0, min(60, int(d.get('minPartMinutes', 10) or 0)))}


def parse(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as ex:
        raise ScriptError(f'Скрипт записан неверно: {ex.msg} (строка {ex.lineno}, символ {ex.colno}). '
                          'Проверьте кавычки и запятые.')
    if isinstance(data, dict) and 'jobs' in data:
        data = data['jobs']
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not data:
        raise ScriptError('Скрипт пустой.')
    if len(data) > 20:
        raise ScriptError('Не больше 20 скриптов за раз.')
    return [_one(d, i + 1) for i, d in enumerate(data)]
