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
import secrets
import sys
import time
import urllib.error
import urllib.request

import rules
import store

MAX_BUNDLE = 600_000
VERSION = 1
# Настройки скриптов облако берёт не из секрета, а отсюда (Worker role-gateway, закрытый узел): по длинному случайному
# номеру, который лежит в секрете CA_BUNDLE и в программе. Так секрет меняют только при новом входе в аккаунт.
API = 'https://battle-role-gateway.tioxsit.workers.dev/ca-cloud'
ID_RE = re.compile(r'^[0-9a-f]{32}$')
SYNC_EVERY_S = 60


class BundleError(ValueError):
    pass


def ensure_id():
    """Номер облака этой программы: создаётся один раз и хранится рядом с настройками."""
    d = store.load_json('cloud.json', {})
    cid = d.get('id') if isinstance(d, dict) else None
    if not (isinstance(cid, str) and ID_RE.match(cid)):
        cid = secrets.token_hex(16)
        store.save_json('cloud.json', {'id': cid})
    return cid


def current_id():
    d = store.load_json('cloud.json', {})
    cid = d.get('id') if isinstance(d, dict) else None
    return cid if isinstance(cid, str) and ID_RE.match(cid) else None


def build_bundle(account_names, scripts, cloud_id=None):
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
    payload = {'v': VERSION, 'accounts': accounts, 'scripts': used}
    if cloud_id:
        if not ID_RE.match(cloud_id):
            raise BundleError('неверный номер облака')
        payload['cloudId'] = cloud_id
    raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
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


def parse_cloud_id(text):
    """Номер облака из секрета (или None, если пакет старый)."""
    try:
        d = json.loads(base64.b64decode(re.sub(r'\s+', '', str(text or '')), validate=True).decode('utf-8'))
        cid = d.get('cloudId')
        return cid if isinstance(cid, str) and ID_RE.match(cid) else None
    except Exception:
        return None


def push_scripts(cloud_id, scripts, api=None):
    """Программа → облако: отправляет проверенные скрипты. (True, '') или (False, причина)."""
    if not ID_RE.match(str(cloud_id or '')):
        return False, 'нет номера облака'
    try:
        used = [rules.validate(s) for s in scripts]
    except rules.ScriptError as e:
        return False, str(e)
    body = json.dumps({'id': cloud_id, 'data': json.dumps({'v': 1, 'scripts': used}, ensure_ascii=False)}, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(api or API, data=body, headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            ok = json.loads(r.read().decode('utf-8')).get('ok') is True
        return (True, '') if ok else (False, 'сервер не принял')
    except urllib.error.HTTPError as e:
        return False, f'сервер ответил {e.code}'
    except Exception as e:
        return False, type(e).__name__


def fetch_scripts(cloud_id, accounts, api=None):
    """Облако → задача: свежие скрипты или None (нет связи, пусто, мусор). Всё проходит rules.validate."""
    if not ID_RE.match(str(cloud_id or '')):
        return None
    try:
        with urllib.request.urlopen((api or API) + '?id=' + cloud_id, timeout=20) as r:
            d = json.loads(r.read().decode('utf-8'))
        data = json.loads(d['data']) if d.get('ok') and isinstance(d.get('data'), str) else None
    except Exception:
        return None
    if not isinstance(data, dict) or data.get('v') != 1 or not isinstance(data.get('scripts'), list):
        return None
    out = []
    for s in data['scripts']:
        try:
            v = rules.validate(s)
        except Exception:
            continue
        if v['account'] in accounts:
            out.append(v)
    return out or None


RUN_API = 'https://battle-role-gateway.tioxsit.workers.dev/ca-run'
OIDC_AUDIENCE = 'ghost-shell-worker'


def oidc_token():
    """Токен GitHub, которым задача подтверждает себя Worker'у (никаких секретов). Вне GitHub его нет."""
    url = os.environ.get('ACTIONS_ID_TOKEN_REQUEST_URL')
    tok = os.environ.get('ACTIONS_ID_TOKEN_REQUEST_TOKEN')
    if not url or not tok:
        raise RuntimeError('нет токена GitHub')
    r = urllib.request.Request(url + '&audience=' + OIDC_AUDIENCE, headers={'Authorization': 'Bearer ' + tok, 'User-Agent': 'chat-accounts-cloud'})
    with urllib.request.urlopen(r, timeout=20) as f:
        return json.loads(f.read().decode('utf-8'))['value']


def worker_call(op, token_fn=None, opener=None):
    body = json.dumps({'kind': 'cloud', 'op': op}).encode('utf-8')
    r = urllib.request.Request(RUN_API, data=body, method='POST', headers={
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + (token_fn or oidc_token)(), 'User-Agent': 'chat-accounts-cloud'})
    with (opener or urllib.request.urlopen)(r, timeout=20) as f:
        return json.loads(f.read().decode('utf-8'))


def fetch_worker(token_fn=None, opener=None):
    """Облако → задача: входы аккаунтов и скрипты, которые человек подготовил в панели (Worker, токен GitHub).
    Всё проходит ту же проверку, что и пакет. Бросает BundleError, если пока нечего запускать."""
    a = worker_call('accounts', token_fn, opener)
    accounts = {}
    for it in a.get('accounts') or []:
        n = str(it.get('name', ''))
        if not store.ACC_RE.match(n):
            continue
        try:
            acc = {'apiId': int(it['apiId']), 'phone': str(it.get('phone', ''))[:20], 'apiHash': str(it['apiHash']), 'session': str(it['session'])}
        except (KeyError, ValueError, TypeError):
            continue
        if re.fullmatch(r'[0-9a-fA-F]{32}', acc['apiHash']) and len(acc['session']) >= 20:
            accounts[n] = acc
    if not accounts:
        raise BundleError('в панели нет подключённых аккаунтов')
    sc = worker_call('scripts', token_fn, opener)
    scripts = []
    try:
        data = json.loads(sc['data']) if isinstance(sc.get('data'), str) else None
    except Exception:
        data = None
    if isinstance(data, dict) and data.get('v') == 1 and isinstance(data.get('scripts'), list):
        for s in data['scripts']:
            try:
                v = rules.validate(s)
            except Exception:
                continue
            if v['account'] in accounts:
                scripts.append(v)
    if not scripts:
        raise BundleError('в панели нет скриптов для подключённых аккаунтов')
    return accounts, scripts


def state_key(accounts, scripts):
    """Что должно заставить облако перезапуститься: скрипты или входы аккаунтов изменились."""
    h = {n: a['session'][-16:] + str(a['apiId']) for n, a in accounts.items()}
    return scripts_key(scripts) + json.dumps(h, sort_keys=True)


def scripts_key(scripts):
    return json.dumps(scripts, sort_keys=True, ensure_ascii=False)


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
    loop0 = asyncio.get_running_loop()
    mode = 'bundle'
    accounts = scripts = None
    try:                                              # сначала — то, что человек подготовил в панели (без секретов)
        accounts, scripts = await loop0.run_in_executor(None, fetch_worker)
        mode = 'worker'
        print('входы и скрипты взяты из панели (секрет GitHub не нужен)', flush=True)
    except BundleError as ex:
        print('панель: ' + str(ex), flush=True)
    except Exception as ex:
        print('панель недоступна (' + type(ex).__name__ + ')', flush=True)
    if mode == 'bundle':
        if not str(bundle_text or '').strip():
            print('Нет ни подключённых в панели аккаунтов, ни секрета CA_BUNDLE — нечего запускать.', flush=True)
            return 0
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
    cid = parse_cloud_id(bundle_text) if mode == 'bundle' else None
    cur = state_key(accounts, scripts) if mode == 'worker' else scripts_key(scripts)
    if cid:
        print('настройки скриптов берутся из облака (секрет менять при их правке не нужно)', flush=True)
    end = time.time() + seconds
    bad = 0
    while time.time() < end and e.running and not stop.is_set():
        await _wait(e, min(SYNC_EVERY_S, max(1, end - time.time())), stop)
        if stop.is_set() or not e.running or not (cid or mode == 'worker'):
            continue
        if mode == 'worker':
            try:
                accounts, new = await loop.run_in_executor(None, fetch_worker)
                key = state_key(accounts, new)
            except Exception:
                new, key = None, None
            if new is not None and key != cur:
                print('настройки или входы изменились — перезапускаю', flush=True)
                install(accounts)
                await asyncio.wrap_future(e.submit(e.stop()))
                await asyncio.wrap_future(e.submit(e.start(new)))
                cur = key
                if not e.running or not e.clients:
                    print('после обновления ничего не запустилось — проверьте скрипты и входы', flush=True)
                    return 3
                bad = 0
                continue
        else:
            new = await loop.run_in_executor(None, fetch_scripts, cid, accounts)
        if new is None:
            bad += 1
            if bad == 3:
                print('облако настроек не отвечает — работаю по последним', flush=True)
            continue
        bad = 0
        if mode == 'bundle' and scripts_key(new) != cur:
            print('настройки скриптов изменились — перезапускаю', flush=True)
            await asyncio.wrap_future(e.submit(e.stop()))
            await asyncio.wrap_future(e.submit(e.start(new)))
            cur = scripts_key(new)
            if not e.running or not e.clients:
                print('после обновления настроек ничего не запустилось — проверьте скрипты', flush=True)
                return 3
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
