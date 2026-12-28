"""Забрать файлы записи из «Избранного» и выложить в канал/чат."""
import asyncio
import datetime
import time


def hms(sec):
    sec = int(max(0, sec))
    return f'{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}'


def _tz(name):
    try:
        import zoneinfo
        return zoneinfo.ZoneInfo(name)
    except Exception:
        return datetime.timezone(datetime.timedelta(hours=3 if name == 'Europe/Moscow' else 0))


def stamp(ts, tz):
    z = _tz(tz)
    d = datetime.datetime.fromtimestamp(ts, z)
    label = 'МСК' if tz == 'Europe/Moscow' else (d.tzname() or tz)
    return d.strftime('%d.%m.%Y %H:%M') + ' ' + label


def caption(title, start, end, idx, n, total, planned, tz, unplanned=False):
    lines = [f'🎙 Запись видеочата — {title}' if title else '🎙 Запись видеочата',
             f'▶️ Начало: {stamp(start, tz)}', f'⏹ Конец: {stamp(end, tz)}']
    if n > 1:
        lines.append(f'📦 Часть {idx} из {n}')
    if idx == n:
        lines.append(f'⏱ Всего в файлах: {hms(total)} из {hms(planned)}' if (n > 1 or total < planned * 0.9)
                     else f'⏱ Длительность: {hms(total)}')
        if total < planned * 0.9:
            lines.append('⚠️ Запись короче отрезка: Telegram записал только часть.')
        if unplanned:
            lines.append('⚠️ Запись остановилась не по таймеру (причина записана в журнал программы).')
    return '\n'.join(lines)


async def collect(api, since_ts, claimed, wait=180, quiet=25, clock=time.time, sleep=asyncio.sleep, poll=5):
    """Ждём, пока Telegram пришлёт файлы. Возвращает новые (ещё не взятые) в порядке времени."""
    t0 = clock()
    last_new = None
    got = []
    while True:
        fresh = [x for x in await api.saved_media(since_ts) if x[0] not in claimed and x[0] not in {g[0] for g in got}]
        if fresh:
            got.extend(fresh)
            last_new = clock()
        now = clock()
        if got and now - last_new >= quiet:
            break
        if now - t0 >= wait:
            break
        await sleep(poll)
    got.sort(key=lambda x: (x[1], x[0]))
    return got


async def publish(api, target, files, title, start, end, planned, tz, unplanned=False):
    total = sum(f[2] for f in files)
    n = len(files)
    for i, f in enumerate(files, 1):
        await api.send_media(target, f, caption(title, start, end, i, n, total, planned, tz, unplanned))
    return total
