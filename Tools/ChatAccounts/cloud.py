"""Облачный запуск Chat Accounts без компьютера (GitHub Actions).

Окно программы собирает «пакет» (build_bundle): выбранные входы аккаунтов + скрипты, одной строкой. Человек один раз
кладёт её секретом CA_BUNDLE в репозиторий; задача .github/workflows/chat-accounts-cloud.yml запускает тот же движок
(engine.py) на сервере GitHub: python cloud.py. Все ограничения скриптов (rules.py) действуют так же — скрипты
при запуске проверяются заново. Журнал публичный (репозиторий открыт): номера чатов и названия скриптов вычищаются.
"""
import asyncio
import base64
import collections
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

for _st in (sys.stdout, sys.stderr):                  # журнал по-русски и на консолях с узкой кодировкой (Windows)
    try:
        _st.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

MAX_BUNDLE = 600_000
VERSION = 1
# Настройки скриптов облако берёт не из секрета, а отсюда (Worker role-gateway, закрытый узел): по длинному случайному
# номеру, который лежит в секрете CA_BUNDLE и в программе. Так секрет меняют только при новом входе в аккаунт.
HOME_REPO = 'botsystemtioxsit/launcher'      # репозиторий владельца проекта: только он ходит на общий Worker; чужие копии (форки) работают целиком сами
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


def is_home_repo():
    """Запущено в репозитории владельца проекта (или локально)? В чужом форке к общему Worker не обращаемся вообще."""
    repo = os.environ.get('GITHUB_REPOSITORY', '').strip().lower()
    return (not repo) or repo == HOME_REPO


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


_LAST_SIMPLE = None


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
    # «Простой режим» (включён по умолчанию): только заход в чат, запись и перезапуск раз в N минут, без остальных функций
    is_simple = sc.get('simple') is not False
    global _LAST_SIMPLE
    if _LAST_SIMPLE != is_simple:                         # в журнале видно, какой режим на самом деле работает (кнопка в панели, «Облако»)
        _LAST_SIMPLE = is_simple
        print('Простой режим: ' + ('ВКЛЮЧЁН (запись по таймеру, видеочат не завершается, без счётчика, команд и сплошной записи звука)' if is_simple
                                    else 'ВЫКЛЮЧЕН (работают перезапуск видеочата, счётчик в названии, команды и остальное) — включается кнопкой в панели'), flush=True)
    if is_simple:
        for v in scripts:
            rules.simplify(v)
        return accounts, scripts
    # Владельцы проекта (OWNER_IDS Worker'а) могут давать команды в сообщениях видеочата, даже не будучи администраторами чата
    own = rules._owner_ids(sc.get('owners'))
    for v in scripts:
        rec = v.get('record') or {}
        if rec.get('enabled') and own:
            rec['owners'] = rules._owner_ids(list(rec.get('owners') or []) + own)
    return accounts, scripts          # скриптов может ещё не быть: облако тогда ждёт и отвечает на запросы списка чатов


def chat_requests(token_fn=None, opener=None):
    """Какие аккаунты просят обновить список чатов (панель, окно выбора)."""
    r = worker_call('chat-requests', token_fn, opener)
    names = [n for n in (r.get('names') or []) if isinstance(n, str) and store.ACC_RE.match(n)][:5]
    try:
        restart = int(r.get('restartAt') or 0)
    except (TypeError, ValueError):
        restart = 0
    try:
        prof_at = int(r.get('profileAt') or 0)
    except (TypeError, ValueError):
        prof_at = 0
    return {'names': names, 'restartAt': restart, 'off': bool(r.get('off')), 'profileAt': prof_at}


def profile_get(token_fn=None, opener=None):
    """Оформление всех аккаунтов, заданное в панели (название, описание, аватарка), или None."""
    r = worker_call('profile', token_fn, opener)
    p = r.get('profile') if isinstance(r, dict) else None
    return p if isinstance(p, dict) and str(p.get('name') or '').strip() else None


def post_chats(name, chats, err='', token_fn=None, opener=None):
    body = {'kind': 'cloud', 'op': 'chats-result', 'name': name}
    if err:
        body['err'] = err
    else:
        body['list'] = chats
    req = urllib.request.Request(RUN_API, data=json.dumps(body, ensure_ascii=False).encode('utf-8'), method='POST', headers={
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + (token_fn or oidc_token)(), 'User-Agent': 'chat-accounts-cloud'})
    with (opener or urllib.request.urlopen)(req, timeout=30) as f:
        return json.loads(f.read().decode('utf-8'))


def post_status(info, token_fn=None, opener=None):
    """Облако → панель: что сейчас происходит (панель показывает это в карточке «Облако»). Ошибки молча игнорируются."""
    body = dict(info, kind='cloud', op='status')
    req = urllib.request.Request(RUN_API, data=json.dumps(body, ensure_ascii=False).encode('utf-8'), method='POST', headers={
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + (token_fn or oidc_token)(), 'User-Agent': 'chat-accounts-cloud'})
    with (opener or urllib.request.urlopen)(req, timeout=20) as f:
        return json.loads(f.read().decode('utf-8'))


class Reporter:
    """Раз в минуту (и по требованию) отправляет панели короткое состояние облака. Только числа и безопасные строки журнала."""
    def __init__(self, e, recent, mode):
        self.e, self.recent, self.mode, self.at = e, recent, mode, 0.0
        self.who = []

    def info(self, accounts, scripts):
        return {'mode': self.mode, 'accounts': len(accounts or {}), 'scripts': len(scripts or []),
                'joined': len(getattr(self.e, 'joined', ()) or ()), 'running': bool(self.e.running), 'lines': list(self.recent), 'who': list(self.who)}

    def send(self, accounts, scripts, force=False):
        if not is_home_repo():
            return                                   # чужой форк: состояние никуда не отправляем
        if not force and time.time() - self.at < 60:
            return
        self.at = time.time()
        try:
            post_status(self.info(accounts, scripts))
        except Exception:
            pass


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
_USER = re.compile(r'@[A-Za-z0-9_]{3,}')


def safe_line(line):
    """Строка журнала для публичного репозитория: без номеров чатов, названий скриптов и длинных хвостов."""
    s = _NAME.sub('«…»', str(line))
    s = _ID.sub('#', s)
    s = _USER.sub('@…', s)
    return s[:200]


async def _wait(e, seconds, stop):
    """Ждём окончания времени, остановки движка или сигнала «заканчивай» (отмена запуска на GitHub)."""
    end = time.time() + seconds
    while time.time() < end and e.running and not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), 30)
        except asyncio.TimeoutError:
            pass


POLL_S = 20


async def _worker_loop(e, accounts, scripts, end, stop, loop, rep=None):
    """Режим «панель»: каждые 20 секунд — запросы списка чатов (окно выбора в панели) и проверка изменений.
    Скриптов может ещё не быть: тогда облако просто ждёт и отвечает на запросы. Один вход = один процесс,
    поэтому список чатов отдаёт тот же клиент, что держит видеочаты."""
    from engine import explain

    def wrap(f):
        return asyncio.wrap_future(f)

    cur = state_key(accounts, scripts)
    cur_scripts = scripts
    handled = None
    if scripts:
        await wrap(e.submit(e.start(scripts)))
        if not e.running or not e.clients:
            print('ничего не запущено — проверьте скрипты и входы (аккаунт разлогинен или нет включённых скриптов)', flush=True)
            return 3
    else:
        print('скриптов в панели пока нет — жду; список чатов отдаю по запросу', flush=True)
    bad = 0
    if rep:
        try:
            rep.who = await wrap(e.submit(e.who_all(list(accounts))))
        except Exception:
            rep.who = []
        await loop.run_in_executor(None, rep.send, accounts, scripts, True)
    prof_applied = -1                                            # метка оформления, которое уже поставлено на аккаунты (-1 — ещё не ставили)
    while time.time() < end and not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), min(POLL_S, max(1, end - time.time())))
        except asyncio.TimeoutError:
            pass
        if stop.is_set():
            break
        try:
            r = await loop.run_in_executor(None, chat_requests)
        except Exception:
            r = {'names': [], 'restartAt': handled}
        pat = int(r.get('profileAt') or 0) if isinstance(r, dict) else 0
        if isinstance(r, dict) and 'profileAt' in r and not r.get('off') and pat != prof_applied:
            try:
                prof = await loop.run_in_executor(None, profile_get) if pat else None
                if pat or prof_applied > 0:                      # оформления нет и не было — стандартное ставит сам движок при запуске
                    await wrap(e.submit(e.apply_profiles(list(accounts), prof)))
                    print('оформление аккаунтов из панели применено' if prof else 'оформление в панели не задано — профили аккаунтов не трогаю', flush=True)
                prof_applied = pat
            except Exception as ex:
                print('оформление аккаунтов не применено (' + type(ex).__name__ + ')', flush=True)
                prof_applied = pat
        if isinstance(r, dict) and r.get('off'):
            print('бот отключён в панели — выхожу из видеочатов и завершаю работу', flush=True)
            await wrap(e.submit(e.stop()))
            return 0
        names = r['names'] if isinstance(r, dict) else r
        restart = int(r.get('restartAt') or 0) if isinstance(r, dict) else 0
        if handled is None:
            handled = restart                                    # метка, которая была до запуска, перезапуска не вызывает
        elif restart > handled:
            handled = restart
            print('просили перезапустить облако — перезапускаю видеочаты', flush=True)
            await wrap(e.submit(e.stop()))
            if cur_scripts:
                await wrap(e.submit(e.start(cur_scripts)))
        for n in names:
            if n not in accounts:
                continue
            try:
                chats = await wrap(e.submit(e.list_chats_info(n)))
                await loop.run_in_executor(None, post_chats, n, chats)
                print('список чатов отдан: ' + str(len(chats)), flush=True)
            except Exception as ex:
                print('список чатов не получен: ' + type(ex).__name__, flush=True)
                try:
                    await loop.run_in_executor(None, post_chats, n, None, explain(ex)[:200])
                except Exception:
                    pass
        try:
            acc2, new = await loop.run_in_executor(None, fetch_worker)
            key = state_key(acc2, new)
        except Exception:
            bad += 1
            if bad == 3:
                print('панель не отвечает — работаю по последним настройкам', flush=True)
            continue
        bad = 0
        if rep:
            await loop.run_in_executor(None, rep.send, acc2, new)
        if key != cur:
            print('настройки или входы изменились — перезапускаю', flush=True)
            install(acc2)
            accounts = acc2
            await wrap(e.submit(e.stop()))
            cur = key
            cur_scripts = new
            if rep:
                try:
                    rep.who = await wrap(e.submit(e.who_all(list(accounts))))
                except Exception:
                    pass
            if new:
                await wrap(e.submit(e.start(new)))
                if not e.running or not e.clients:
                    print('после обновления ничего не запустилось — проверьте скрипты и входы', flush=True)
                    return 3
    if stop.is_set():
        print('получен сигнал остановки (новый запуск или отмена) — выхожу из видеочатов', flush=True)
    await wrap(e.submit(e.stop()))
    return 0


async def _main(bundle_text, seconds):
    from engine import Engine
    loop0 = asyncio.get_running_loop()
    mode = 'bundle'
    accounts = scripts = None
    own_repo = not is_home_repo()
    if own_repo:
        print('свой GitHub: входы и скрипты берутся только из вашего секрета CA_BUNDLE, общий сервер не используется', flush=True)
    try:                                              # сначала — то, что человек подготовил в панели (без секретов)
        if own_repo:
            raise BundleError('режим своего GitHub')
        accounts, scripts = await loop0.run_in_executor(None, fetch_worker)
        mode = 'worker'
        print('входы и скрипты взяты из панели (секрет GitHub не нужен)', flush=True)
    except BundleError as ex:
        if not own_repo:
            print('панель: ' + str(ex), flush=True)
    except Exception as ex:
        print('панель недоступна (' + type(ex).__name__ + ')', flush=True)
    if mode == 'bundle':
        if not str(bundle_text or '').strip():
            print('Нет ни подключённых в панели аккаунтов, ни секрета CA_BUNDLE — нечего запускать.', flush=True)
            return 0
        accounts, scripts = parse_bundle(bundle_text)
    if mode == 'worker':
        try:
            if chat_requests().get('off'):
                print('Бот отключён в панели (кнопка «Включить бота»). Ничего не запускаю.', flush=True)
                return 0
        except Exception:
            pass                                          # панель не ответила — работаем как обычно
    install(accounts)
    sha = (os.environ.get('GITHUB_SHA') or '')[:7]
    recent = collections.deque(maxlen=10)

    def _log(t):
        line = safe_line(t)
        recent.append(time.strftime('%H:%M') + ' ' + ' '.join(str(t).split())[:480])   # в панель — как есть (видит только владелец)
        print(time.strftime('%H:%M:%S'), line, flush=True)                              # в публичный журнал GitHub — без номеров и названий

    e = Engine(_log)
    rep = Reporter(e, recent, mode)
    print('Chat Accounts в облаке: версия кода ' + (sha or 'локальная'), flush=True)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):          # GitHub при отмене запуска шлёт сигнал: успеваем выйти из видеочата
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError, ValueError):
            pass
    if mode == 'worker':
        return await _worker_loop(e, accounts, scripts, time.time() + seconds, stop, loop, rep)
    await asyncio.wrap_future(e.submit(e.start(scripts)))
    if not e.running or not e.clients:
        print('ничего не запущено — проверьте пакет (аккаунт разлогинен или нет включённых скриптов)')
        return 3
    cid = None if own_repo else parse_cloud_id(bundle_text)
    cur = scripts_key(scripts)
    if cid:
        print('настройки скриптов берутся из облака (секрет менять при их правке не нужно)', flush=True)
    end = time.time() + seconds
    bad = 0
    await loop.run_in_executor(None, rep.send, accounts, scripts, True)
    while time.time() < end and e.running and not stop.is_set():
        await _wait(e, min(SYNC_EVERY_S, max(1, end - time.time())), stop)
        await loop.run_in_executor(None, rep.send, accounts, scripts)
        if stop.is_set() or not e.running or not cid:
            continue
        new = await loop.run_in_executor(None, fetch_scripts, cid, accounts)
        if new is None:
            bad += 1
            if bad == 3:
                print('облако настроек не отвечает — работаю по последним', flush=True)
            continue
        bad = 0
        if scripts_key(new) != cur:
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
