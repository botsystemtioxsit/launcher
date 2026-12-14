import base64, json, os, sys, tempfile, types, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ['GS_ALLOW_PLAIN'] = '1'
import cloud, rules, store

HASH = 'a' * 32
SESSION = 'S' * 40

def mkstore():
    store.DIR = tempfile.mkdtemp()
    store.save_account('main', 12345, HASH, '+49123456789', SESSION)
    store.save_account('other', 999, 'b' * 32, '+49111111111', 'T' * 40)

def script(acc='main', **kw):
    return {'name': 's', 'account': acc, 'chats': ['-100777777'], 'post': {'enabled': False},
            'record': {'enabled': True, 'target': '-100888888', 'manage': True, 'restartMin': 60, 'join': True}, **kw}

class T(unittest.TestCase):
    def test_round_trip(self):
        mkstore()
        b = cloud.build_bundle(['main'], [script(), script('other', name='x')])
        store.DIR = tempfile.mkdtemp()                         # «сервер»: чистая папка
        accs, scs = cloud.parse_bundle(b)
        self.assertEqual(list(accs), ['main']); self.assertEqual(len(scs), 1)       # скрипт чужого аккаунта не попал
        self.assertTrue(scs[0]['record']['join'] and scs[0]['record']['manage'])
        cloud.install(accs)
        sec = store.load_secret('main'); self.assertEqual((sec['apiHash'], sec['session']), (HASH, SESSION))
    def test_whitespace_in_secret_is_ok(self):
        mkstore(); b = cloud.build_bundle(['main'], [script()])
        cloud.parse_bundle('\n'.join(b[i:i + 60] for i in range(0, len(b), 60)) + '\n')
    def test_no_script_for_account(self):
        mkstore()
        with self.assertRaises(cloud.BundleError): cloud.build_bundle(['other'], [script()])
    def test_bad_bundles(self):
        for bad in ('', 'не base64', base64.b64encode(b'{"v":2}').decode(), base64.b64encode(b'[]').decode(),
                    base64.b64encode(json.dumps({'v': 1, 'accounts': {}, 'scripts': []}).encode()).decode()):
            with self.assertRaises(cloud.BundleError): cloud.parse_bundle(bad)
    def test_script_is_revalidated_and_limits_apply(self):
        mkstore(); b = cloud.build_bundle(['main'], [script()])
        d = json.loads(base64.b64decode(b)); d['scripts'][0]['record']['restartMin'] = 999          # выше предела
        with self.assertRaises(rules.ScriptError): cloud.parse_bundle(base64.b64encode(json.dumps(d).encode()).decode())
        d = json.loads(base64.b64decode(b)); d['scripts'][0]['account'] = 'ghost'
        with self.assertRaises(cloud.BundleError): cloud.parse_bundle(base64.b64encode(json.dumps(d).encode()).decode())
        d = json.loads(base64.b64decode(b)); d['accounts']['main']['apiHash'] = 'zz'
        with self.assertRaises(cloud.BundleError): cloud.parse_bundle(base64.b64encode(json.dumps(d).encode()).decode())
    def test_log_is_scrubbed(self):
        s = cloud.safe_line('«Секретный скрипт»: в чате -1001234567890 запись включена; id 5555555')
        self.assertNotIn('Секретный', s); self.assertNotIn('1234567890', s); self.assertNotIn('5555555', s)
        self.assertLessEqual(len(cloud.safe_line('x' * 1000)), 200)
        self.assertNotIn('@nick_name', cloud.safe_line('аккаунт @nick_name в чате'))


class OwnRepo(unittest.TestCase):
    def tearDown(self): os.environ.pop('GITHUB_REPOSITORY', None)
    def test_is_home_repo(self):
        os.environ.pop('GITHUB_REPOSITORY', None); self.assertTrue(cloud.is_home_repo())             # локально
        os.environ['GITHUB_REPOSITORY'] = 'botsystemtioxsit/Launcher'; self.assertTrue(cloud.is_home_repo())
        os.environ['GITHUB_REPOSITORY'] = 'someone/launcher'; self.assertFalse(cloud.is_home_repo())
    def test_fork_never_talks_to_shared_worker(self):
        os.environ['GITHUB_REPOSITORY'] = 'someone/launcher'
        calls = []
        old = cloud.post_status; cloud.post_status = lambda info, *a, **k: calls.append(info)
        try:
            r = cloud.Reporter(types.SimpleNamespace(running=True, joined=set()), [], 'bundle'); r.send({}, [], True)
            self.assertEqual(calls, [])                                                       # состояние форка никуда не уходит
            os.environ['GITHUB_REPOSITORY'] = 'botsystemtioxsit/launcher'; r.send({}, [], True); self.assertEqual(len(calls), 1)
        finally:
            cloud.post_status = old
    def test_bundle_without_cloud_id_holds_scripts(self):
        mkstore()
        b = cloud.build_bundle(['main'], [script()], None)
        self.assertIsNone(cloud.parse_cloud_id(b))                                           # без номера облака — общий сервер не нужен
        accounts, scripts = cloud.parse_bundle(b)
        self.assertEqual(list(accounts), ['main']); self.assertEqual(len(scripts), 1)        # скрипты лежат внутри пакета


class FakeResp:
    def __init__(self, obj): self.b = json.dumps(obj).encode()
    def read(self): return self.b
    def __enter__(self): return self
    def __exit__(self, *a): return False


class WorkerMode(unittest.TestCase):
    def opener(self, accounts, data, seen=None):
        def op(req, timeout=0):
            body = json.loads(req.data.decode())
            if seen is not None: seen.append((req.get_header('Authorization'), body))
            if body['op'] == 'accounts': return FakeResp({'ok': True, 'accounts': accounts})
            r = {'ok': True, 'data': data, 'owners': getattr(self, 'owners', [])}
            if hasattr(self, 'simple'): r['simple'] = self.simple
            return FakeResp(r)
        return op
    def test_accounts_and_scripts_from_worker(self):
        acc = {'name': 'main', 'apiId': 12345, 'apiHash': HASH, 'phone': '+7999', 'session': SESSION}
        seen = []
        a, sc = cloud.fetch_worker(lambda: 'JWT', self.opener([acc], json.dumps({'v': 1, 'scripts': [script(), script('other', name='x')]}), seen))
        self.assertEqual(list(a), ['main']); self.assertEqual(len(sc), 1)                    # чужого аккаунта скрипт отброшен
        self.assertEqual(seen[0][0], 'Bearer JWT'); self.assertEqual(seen[0][1]['kind'], 'cloud')
    def test_project_owners_added_to_script_commands(self):
        acc = {'name': 'main', 'apiId': 12345, 'apiHash': HASH, 'phone': '+7999', 'session': SESSION}
        self.owners = ['7881642231', 'мусор']; self.simple = False
        a, sc = cloud.fetch_worker(lambda: 'JWT', self.opener([acc], json.dumps({'v': 1, 'scripts': [script()]})))
        self.assertEqual(sc[0]['record']['owners'], ['7881642231'])
        self.owners = []
        a, sc = cloud.fetch_worker(lambda: 'JWT', self.opener([acc], json.dumps({'v': 1, 'scripts': [script()]})))
        self.assertEqual(sc[0]['record']['owners'], [])
    def test_simple_mode_is_default_and_strips_extras(self):
        """Простой режим (по умолчанию): остаются заход, запись и перезапуск; остальные функции выключены."""
        acc = {'name': 'main', 'apiId': 12345, 'apiHash': HASH, 'phone': '+7999', 'session': SESSION}
        sc_in = script(); sc_in['record'].update(timer=True, vcmd=True, reloadCmd=True, quietFrom='03:00', quietTo='08:00', bioVersion=True, owners=['7881642231'], manage=True, restartMin=180)
        self.owners = ['7881642231']
        a, sc = cloud.fetch_worker(lambda: 'JWT', self.opener([acc], json.dumps({'v': 1, 'scripts': [sc_in]})))
        r = sc[0]['record']
        self.assertEqual((r['timer'], r['vcmd'], r['reloadCmd'], r['quietFrom'], r['quietTo'], r['bioVersion'], r['owners']), (False, False, False, '', '', False, []))
        self.assertEqual((r['manage'], r['restartMin'], r['join']), (True, 180, True))     # главное сохранено
        self.simple = False                                                                  # владелец выключил простой режим — всё как в скрипте
        a, sc = cloud.fetch_worker(lambda: 'JWT', self.opener([acc], json.dumps({'v': 1, 'scripts': [sc_in]})))
        r = sc[0]['record']; self.assertEqual((r['timer'], r['vcmd'], r['quietFrom']), (True, True, '03:00'))
    def test_nothing_to_run(self):
        acc = {'name': 'main', 'apiId': 1, 'apiHash': HASH, 'session': SESSION}
        with self.assertRaises(cloud.BundleError): cloud.fetch_worker(lambda: 't', self.opener([], None))                    # нет аккаунтов
        for data in (None, 'мусор', json.dumps({'v': 1, 'scripts': [{'name': 'x'}]})):                                      # скриптов нет — не ошибка
            a, sc = cloud.fetch_worker(lambda: 't', self.opener([acc], data))
            self.assertEqual((list(a), sc), (['main'], []))
    def test_bad_accounts_skipped(self):
        good = {'name': 'main', 'apiId': 1, 'apiHash': HASH, 'session': SESSION}
        bad = [{'name': '../x', 'apiId': 1, 'apiHash': HASH, 'session': SESSION}, {'name': 'a', 'apiId': 'x', 'apiHash': HASH, 'session': SESSION},
               {'name': 'b', 'apiId': 1, 'apiHash': 'zz', 'session': SESSION}, {'name': 'c', 'apiId': 1, 'apiHash': HASH, 'session': 'short'}]
        a, _ = cloud.fetch_worker(lambda: 't', self.opener(bad + [good], json.dumps({'v': 1, 'scripts': [script()]})))
        self.assertEqual(list(a), ['main'])
    def test_no_github_token_outside_actions(self):
        for k in ('ACTIONS_ID_TOKEN_REQUEST_URL', 'ACTIONS_ID_TOKEN_REQUEST_TOKEN'): os.environ.pop(k, None)
        with self.assertRaises(RuntimeError): cloud.oidc_token()
    def test_state_key_changes_on_relogin_or_script_change(self):
        a = {'main': {'apiId': 1, 'session': 'A' * 40}}
        s = [script()]
        k = cloud.state_key(a, s)
        self.assertEqual(k, cloud.state_key({'main': {'apiId': 1, 'session': 'A' * 40}}, [script()]))
        self.assertNotEqual(k, cloud.state_key({'main': {'apiId': 1, 'session': 'B' * 40}}, s))   # заново вошли в аккаунт
        self.assertNotEqual(k, cloud.state_key(a, [script(name='другое')]))

if __name__ == '__main__': unittest.main()


class WaitTests(unittest.TestCase):
    def test_wait_returns_on_stop_signal(self):
        import asyncio, time, types
        import cloud
        async def go():
            stop = asyncio.Event(); asyncio.get_running_loop().call_later(0.05, stop.set)
            t = time.time(); await cloud._wait(types.SimpleNamespace(running=True), 600, stop)
            return time.time() - t
        self.assertLess(asyncio.run(go()), 5)
    def test_wait_returns_when_engine_stops(self):
        import asyncio, types
        import cloud
        asyncio.run(cloud._wait(types.SimpleNamespace(running=False), 600, asyncio.Event()))


class SyncTests(unittest.TestCase):
    def test_cloud_id_roundtrip_and_remote_scripts(self):
        import http.server, threading
        mkstore()
        cid = cloud.ensure_id(); self.assertEqual(cid, cloud.ensure_id()); self.assertTrue(cloud.ID_RE.match(cid))
        b = cloud.build_bundle(['main'], [script()], cid)
        self.assertEqual(cloud.parse_cloud_id(b), cid)
        self.assertIsNone(cloud.parse_cloud_id(cloud.build_bundle(['main'], [script()])))   # старый пакет без номера
        box = {}
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _send(self, o):
                d = json.dumps(o).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(d)
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length']))); box[body['id']] = body['data']; self._send({'ok': True})
            def do_GET(self):
                i = self.path.split('id=')[1]; self._send({'ok': True, 'data': box.get(i)})
        srv = http.server.HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        api = f'http://127.0.0.1:{srv.server_port}/ca-cloud'
        try:
            self.assertEqual(cloud.push_scripts(cid, [script(name='новый')], api), (True, ''))
            got = cloud.fetch_scripts(cid, {'main': {}}, api)
            self.assertEqual([s['name'] for s in got], ['новый'])
            self.assertIsNone(cloud.fetch_scripts(cid, {'другой': {}}, api))        # скрипт чужого аккаунта не принимается
            self.assertIsNone(cloud.fetch_scripts('0' * 32, {'main': {}}, api))     # пусто
            box[cid] = '{"v":1,"scripts":[{"name":"x"}]}'                           # мусор вместо скрипта
            self.assertIsNone(cloud.fetch_scripts(cid, {'main': {}}, api))
            self.assertFalse(cloud.push_scripts('bad', [script()], api)[0])
        finally:
            srv.shutdown()

import asyncio, threading


class FakeEngine:
    """Подставной движок со своим потоком событий — как настоящий Engine.submit."""
    def __init__(self, chats=None, fail=None):
        self.loop = asyncio.new_event_loop(); threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.running = False; self.clients = {}; self.calls = []; self.chats = chats or []; self.fail = fail
    def submit(self, coro): return asyncio.run_coroutine_threadsafe(coro, self.loop)
    async def start(self, scripts):
        self.calls.append(('start', len(scripts))); self.running = bool(scripts); self.clients = {'main': 1} if scripts else {}
    async def stop(self):
        self.calls.append(('stop',)); self.running = False; self.clients = {}
    async def list_chats_info(self, name):
        self.calls.append(('list', name))
        if self.fail: raise self.fail
        return self.chats


class WorkerLoop(unittest.TestCase):
    def setUp(self):
        self.saved = {k: getattr(cloud, k) for k in ('chat_requests', 'post_chats', 'fetch_worker', 'install', 'POLL_S')}
        cloud.POLL_S = 0.05; cloud.install = lambda a: None
        self.posts = []
        cloud.post_chats = lambda name, chats, err='', **kw: self.posts.append((name, chats, err))
    def tearDown(self):
        for k, v in self.saved.items(): setattr(cloud, k, v)
    def run_loop(self, e, accounts, scripts, seconds=0.6):
        async def go():
            stop = asyncio.Event()
            return await cloud._worker_loop(e, accounts, scripts, __import__('time').time() + seconds, stop, asyncio.get_running_loop())
        return asyncio.run(go())
    def test_idle_without_scripts_answers_chat_requests(self):
        e = FakeEngine(chats=[{'id': '-1001234567', 'title': 'Чат', 'kind': 'group', 'admin': True, 'call': True}])
        reqs = [['main'], [], []]
        cloud.chat_requests = lambda **kw: {'names': reqs.pop(0) if reqs else [], 'restartAt': 0}
        acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
        cloud.fetch_worker = lambda **kw: (acc, [])
        rc = self.run_loop(e, acc, [])
        self.assertEqual(rc, 0)
        self.assertNotIn(('start', 1), e.calls)                                  # скриптов нет — видеочаты не запускались
        self.assertIn(('list', 'main'), e.calls)
        self.assertEqual(self.posts[0][0], 'main'); self.assertEqual(self.posts[0][1][0]['title'], 'Чат')
    def test_list_error_is_reported_plainly(self):
        e = FakeEngine(fail=RuntimeError('аккаунт разлогинен'))
        reqs = [['main']]
        cloud.chat_requests = lambda **kw: {'names': reqs.pop(0) if reqs else [], 'restartAt': 0}
        acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
        cloud.fetch_worker = lambda **kw: (acc, [])
        self.run_loop(e, acc, [], 0.3)
        self.assertTrue(self.posts and self.posts[0][2])                         # ошибка ушла в панель
    def test_scripts_appear_later_start_engine(self):
        e = FakeEngine()
        cloud.chat_requests = lambda **kw: {'names': [], 'restartAt': 0}
        acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
        n = {'i': 0}
        def fw(**kw):
            n['i'] += 1
            return (acc, [script()] if n['i'] > 2 else [])
        cloud.fetch_worker = fw
        self.run_loop(e, acc, [], 0.8)
        self.assertIn(('start', 1), e.calls)
    def test_status_is_posted_with_safe_data(self):
        e = FakeEngine(); e.joined = {('main', '-100')}
        posted = []
        saved = cloud.post_status; cloud.post_status = lambda info, **kw: posted.append(info)
        try:
            cloud.chat_requests = lambda **kw: {'names': [], 'restartAt': 0}
            acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
            cloud.fetch_worker = lambda **kw: (acc, [])
            rep = cloud.Reporter(e, ['10:00 запущено'], 'worker')
            self.run_loop(e, acc, [], 0.3) if False else None
            async def go():
                return await cloud._worker_loop(e, acc, [], __import__('time').time() + 0.3, asyncio.Event(), asyncio.get_running_loop(), rep)
            asyncio.run(go())
        finally:
            cloud.post_status = saved
        self.assertTrue(posted)
        i = posted[0]
        self.assertEqual((i['mode'], i['accounts'], i['scripts'], i['joined']), ('worker', 1, 0, 1)); self.assertEqual(i['lines'], ['10:00 запущено'])
        self.assertNotIn('session', json.dumps(i)); self.assertNotIn(SESSION, json.dumps(i)); self.assertNotIn(HASH, json.dumps(i))
    def test_status_failure_is_ignored(self):
        e = FakeEngine(); rep = cloud.Reporter(e, [], 'bundle')
        saved = cloud.post_status
        def boom(*a, **k): raise RuntimeError('сеть')
        cloud.post_status = boom
        try: rep.send({}, [], True)                       # не должно бросать
        finally: cloud.post_status = saved
    def test_soft_restart_when_panel_asks(self):
        e = FakeEngine()
        acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
        marks = [100, 100, 200, 200]                                           # первая метка была ещё до запуска, потом нажали «Перезапустить»
        cloud.chat_requests = lambda **kw: {'names': [], 'restartAt': marks.pop(0) if marks else 200}
        cloud.fetch_worker = lambda **kw: (acc, [script()])
        self.run_loop(e, acc, [script()], 0.8)
        self.assertEqual([c for c in e.calls if c[0] in ('start', 'stop')], [('start', 1), ('stop',), ('start', 1), ('stop',)])   # старт, мягкий перезапуск, финальная остановка
    def test_bot_off_in_panel_stops_and_ends(self):
        """Кнопка «Отключить бота»: облако выходит из видеочатов и само завершает работу."""
        e = FakeEngine()
        acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
        flags = [False, False, True]
        cloud.chat_requests = lambda **kw: {'names': [], 'restartAt': 0, 'off': flags.pop(0) if flags else True}
        cloud.fetch_worker = lambda **kw: (acc, [script()])
        import time as _t
        t0 = _t.time()
        rc = self.run_loop(e, acc, [script()], 5)
        self.assertEqual(rc, 0); self.assertLess(_t.time() - t0, 2)                # не ждёт конца отведённого времени
        self.assertEqual([c for c in e.calls if c[0] in ('start', 'stop')], [('start', 1), ('stop',)])
    def test_profile_from_panel_is_applied_and_removed(self):
        e = FakeEngine(); e.profiles = []
        async def apply_profiles(names, prof): e.profiles.append((list(names), (prof or {}).get('name')))
        e.apply_profiles = apply_profiles
        acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
        seq = [0, 5, 5, 0, None]                      # нет оформления → задали → без изменений → сбросили → панель не ответила
        def cr(**kw):
            v = seq.pop(0) if seq else 0
            return {'names': [], 'restartAt': 0} if v is None else {'names': [], 'restartAt': 0, 'off': False, 'profileAt': v}
        cloud.chat_requests = cr
        cloud.fetch_worker = lambda **kw: (acc, [script()])
        saved = cloud.profile_get; cloud.profile_get = lambda **kw: {'name': 'Мой бот', 'about': 'x'}
        try: self.run_loop(e, acc, [script()], 0.8)
        finally: cloud.profile_get = saved
        self.assertEqual(e.profiles, [(['main'], 'Мой бот'), (['main'], None)])        # поставили, потом сбросили; сбой связи ничего не сбросил
    def test_old_restart_mark_does_not_restart(self):
        e = FakeEngine()
        acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
        cloud.chat_requests = lambda **kw: {'names': [], 'restartAt': 100}
        cloud.fetch_worker = lambda **kw: (acc, [script()])
        self.run_loop(e, acc, [script()], 0.5)
        self.assertEqual([c for c in e.calls if c[0] in ('start', 'stop')], [('start', 1), ('stop',)])
    def test_request_for_unknown_account_ignored(self):
        e = FakeEngine()
        reqs = [['чужой']]
        cloud.chat_requests = lambda **kw: {'names': reqs.pop(0) if reqs else [], 'restartAt': 0}
        acc = {'main': {'apiId': 1, 'apiHash': HASH, 'phone': '', 'session': SESSION}}
        cloud.fetch_worker = lambda **kw: (acc, [])
        self.run_loop(e, acc, [], 0.3)
        self.assertEqual(e.calls.count(('list', 'чужой')), 0); self.assertEqual(self.posts, [])


if __name__ == '__main__':
    unittest.main()
