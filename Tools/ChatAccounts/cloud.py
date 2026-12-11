"""Облачный запуск Chat Accounts без компьютера (GitHub Actions).

Окно программы собирает «пакет» (build_bundle): выбранные входы аккаунтов + скрипты, одной строкой. Человек один раз
кладёт её секретом CA_BUNDLE в репозиторий; задача .github/workflows/chat-accounts-cloud.yml запускает тот же движок
(engine.py) на сервере GitHub: python cloud.py. Все ограничения скриптов (rules.py) действуют так же — скрипты
при запуске проверяются заново. Журнал публичный (репозиторий открыт): номера чатов и названия скриптов вычищаются.
"""
import asyncio
import base64
import json
import os
import signal
import re
import sys
import time

import rules
import store

MAX_BUNDLE = 600_000
VERSION = 1


class BundleError(ValueError):
    pass


def build_bundle(account_names, scripts):
    """Окно → строка для секрета. Берутся только выбранные аккаунты и скрипты, которые их используют."""
    accounts = {}
    for n in account_names:
        meta = store.list_accounts().get(n)
        if not meta:
            raise BundleError(f'аккаунт «{n}» не найден')
        sec = store.load_secret(n)
        accounts[n] = {'apiId': int(meta['apiId']), 'phone': meta.get('phone', ''), 'apiHash': sec['apiHash'], 'session': sec['session']}
    used = []
    for s in scripts:
        if s.get('account') in accounts:
            used.append(rules.validate(s))
    if not used:
        raise BundleError('нет ни одного скрипта для выбранных аккаунтов')
    raw = json.dumps({'v': VERSION, 'accounts': accounts, 'scripts': used}, ensure_ascii=False).encode('utf-8')
    return base64.b64encode(raw).decode('ascii')


def parse_bundle(text):
    """Секрет → (аккаунты, проверенные скрипты). Всё чужое проходит ту же проверку, что скрипты в окне."""
    t = re.sub(r'\s+', '', str(text or ''))
    if not t or len(t) > MAX_BUNDLE:
        raise BundleError('пакет пустой или слишком большой')
    try:
        d = json.loads(base64.b64decode(t, validate=True).decode('utf-8'))
    except Exception:
        raise BundleError('пакет повреждён: скопируйте его заново из программы целиком')
    if not isinstance(d, dict) or d.get('v') != VERSION:
        raise BundleError('неизвестная версия пакета — обновите программу и скопируйте пакет заново')
    accounts = {}
    for n, a in (d.get('accounts') or {}).items():
        if not store.ACC_RE.match(str(n)) or not isinstance(a, dict):
            raise BundleError('в пакете неверный аккаунт')
        try:
            accounts[n] = {'apiId': int(a['apiId']), 'phone': str(a.get('phone', ''))[:20],
                           'apiHash': str(a['apiHash']), 'session': str(a['session'])}
        except (KeyError, ValueError, TypeError):
            raise BundleError('в пакете неполный аккаунт')
        if not re.fullmatch(r'[0-9a-fA-F]{32}', accounts[n]['apiHash']) or len(accounts[n]['session']) < 20:
            raise BundleError('в пакете неверные данные входа')
    scripts = []
    for s in d.get('scripts') or []:
        s = rules.validate(s)
        if s['account'] not in accounts:
            raise BundleError(f'скрипт «{s["name"]}» использует аккаунт, которого нет в пакете')
        scripts.append(s)
    if not accounts or not scripts:
        raise BundleError('в пакете нет аккаунтов или скриптов')
    return accounts, scripts


def install(accounts):
    for n, a in accounts.items():
        store.save_account(n, a['apiId'], a['apiHash'], a['phone'], a['session'])


_ID = re.compile(r'-?\d{5,}')
_NAME = re.compile(r'«[^»]*»')


def safe_line(line):
    """Строка журнала для публичного репозитория: без номеров чатов, названий скриптов и длинных хвостов."""
    s = _NAME.sub('«…»', str(line))
    s = _ID.sub('#', s)
    return s[:200]


async def _wait(e, seconds, stop):
    """Ждём окончания времени, остановки движка или сигнала «заканчивай» (отмена запуска на GitHub)."""
    end = time.time() + seconds
    while time.time() < end and e.running and not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), 30)
        except asyncio.TimeoutError:
            pass


async def _main(bundle_text, seconds):
    from engine import Engine
    accounts, scripts = parse_bundle(bundle_text)
    install(accounts)
    sha = (os.environ.get('GITHUB_SHA') or '')[:7]
    e = Engine(lambda t: print(time.strftime('%H:%M:%S'), safe_line(t), flush=True))
    print('Chat Accounts в облаке: версия кода ' + (sha or 'локальная'), flush=True)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):          # GitHub при отмене запуска шлёт сигнал: успеваем выйти из видеочата
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError, ValueError):
            pass
    await asyncio.wrap_future(e.submit(e.start(scripts)))
    if not e.running or not e.clients:
        print('ничего не запущено — проверьте пакет (аккаунт разлогинен или нет включённых скриптов)')
        return 3
    await _wait(e, seconds, stop)
    if stop.is_set():
        print('получен сигнал остановки (новый запуск или отмена) — выхожу из видеочатов', flush=True)
    await asyncio.wrap_future(e.submit(e.stop()))
    return 0


def main():
    os.environ.setdefault('GS_ALLOW_PLAIN', '1')            # на сервере GitHub нет DPAPI; временная папка исчезает после запуска
    d = os.environ.get('CA_DATA_DIR')
    if d:
        store.DIR = d
    try:
        return asyncio.run(_main(os.environ.get('CA_BUNDLE', ''), int(os.environ.get('RUN_SECONDS', str(5 * 3600 + 40 * 60)))))
    except BundleError as ex:
        print(f'Пакет не принят: {ex}')
        return 2


if __name__ == '__main__':
    sys.exit(main())
