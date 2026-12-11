import base64, json, os, sys, tempfile, unittest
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
