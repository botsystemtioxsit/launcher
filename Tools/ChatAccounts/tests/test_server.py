import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import store
import server


class FakeEngine:
    def __init__(self, log):
        self.log = log
        self.started = []
        self.stops = 0

    def submit(self, coro):
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            res = loop.run_until_complete(coro)
        finally:
            loop.close()

        class F:
            def result(self, t=None):
                return res
        return F()

    async def start(self, scripts):
        self.started.append([s['name'] for s in scripts])

    async def stop(self):
        self.stops += 1


def script(name='s1', account='acc'):
    return {'name': name, 'account': account, 'chats': ['-1001234567'], 'enabled': True,
            'post': {'enabled': True, 'variants': ['привет'], 'order': 'random', 'everyMin': 60, 'perDay': 12, 'from': 0, 'to': 24, 'tz': 3, 'image': ''},
            'replies': []}


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        store.DIR = self.tmp
        self.lines = []
        self.log = lambda t: self.lines.append(t)

    def _accounts(self, *names):
        store.save_json('accounts.json', {n: {'apiId': 1, 'phone': '+1'} for n in names})

    def test_valid_scripts_only_and_missing_account_reported(self):
        self._accounts('acc')
        store.save_json('scripts.json', [script('ok'), script('no-acc', 'нет'), {'name': 'плохой'}])
        v = server.load_valid(self.log)
        self.assertEqual([x['name'] for x in v], ['ok'])
        text = '\n'.join(self.lines)
        self.assertIn('аккаунта «нет» нет', text)
        self.assertIn('пропущен', text)

    def test_runner_starts_reloads_on_change_and_stops(self):
        self._accounts('acc')
        store.save_json('scripts.json', [script('a')])
        engines = []

        def factory(log):
            e = FakeEngine(log); engines.append(e); return e
        n = {'i': 0}

        def fake_sleep(_):
            n['i'] += 1
            if n['i'] == 2:        # между проверками файл меняется
                store.save_json('scripts.json', [script('a'), script('b')])
        r = server.Runner(self.log, engine_factory=factory, sleep=fake_sleep)
        r.run(ticks=4)
        e = engines[0]
        self.assertEqual(e.started[0], ['a'])
        self.assertIn(['a', 'b'], e.started)
        self.assertGreaterEqual(e.stops, 2)          # перезапуск + остановка в конце

    def test_garbage_scripts_file_does_not_crash(self):
        self._accounts('acc')
        with open(os.path.join(self.tmp, 'scripts.json'), 'w', encoding='utf-8') as f:
            f.write('{"это": "не список"}')
        self.assertEqual(server.load_valid(self.log), [])

    def test_import_replaces_by_name_and_rejects_bad(self):
        self._accounts('acc')
        p = os.path.join(self.tmp, 'in.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump([script('x'), {'name': 'y'}], f)
        self.assertEqual(server.cmd_import(p), 0)
        self.assertEqual([s['name'] for s in store.load_json('scripts.json', [])], ['x'])
        self.assertEqual(server.cmd_import(p), 0)             # повтор не плодит копии
        self.assertEqual(len(store.load_json('scripts.json', [])), 1)

    def _json_session(self, lines, engine):
        import io, contextlib
        it = iter(lines)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = server.cmd_add_json('acc', self.log, readline=lambda: next(it, ''), engine_factory=lambda log: engine)
        return code, [json.loads(l) for l in out.getvalue().splitlines() if l.strip()]

    def _login_engine(self, results, fail=None):
        class E(FakeEngine):
            def __init__(s, log=None):
                s.log = log; s.calls = []; s.res = list(results)

            async def login_send_code(s, name, api_id, api_hash, phone):
                if fail:
                    raise RuntimeError(fail)
                s.calls.append(('send', name, api_id, phone)); return 'SentCodeTypeApp'

            async def login_confirm(s, name, code, password=None):
                s.calls.append(('confirm', code, password)); return s.res.pop(0)
        return E()

    GOOD = json.dumps({'api_id': '12345', 'api_hash': 'a' * 32, 'phone': '+491511234567'})

    def test_add_json_happy_path(self):
        e = self._login_engine(['ok:Вася'])
        code, ev = self._json_session([self.GOOD, json.dumps({'code': 'Код: 1 2 3 4 5'})], e)
        self.assertEqual(code, 0)
        self.assertEqual([x['event'] for x in ev], ['code_sent', 'done'])
        self.assertEqual(ev[1]['result'], 'ok:Вася')
        self.assertEqual(e.calls[1][1], '12345')       # цифры из текста выбраны

    def test_add_json_asks_for_password(self):
        e = self._login_engine(['password', 'ok:Петя'])
        code, ev = self._json_session([self.GOOD, json.dumps({'code': '11111'}), json.dumps({'password': 'секрет'})], e)
        self.assertEqual(code, 0)
        self.assertEqual([x['event'] for x in ev], ['code_sent', 'need_password', 'done'])
        self.assertEqual(e.calls[-1], ('confirm', '', 'секрет'))

    def test_add_json_bad_input_and_errors(self):
        e = self._login_engine([])
        code, ev = self._json_session([json.dumps({'api_id': '1', 'api_hash': 'коротко', 'phone': '123'})], e)
        self.assertEqual((code, ev[0]['event']), (2, 'error'))
        self.assertEqual(e.calls, [])                  # до Telegram даже не дошли
        code, ev = self._json_session([self.GOOD], self._login_engine([], fail='нет связи'))
        self.assertEqual((code, ev[-1]['event']), (1, 'error'))
        code, ev = self._json_session(['не json'], self._login_engine([]))
        self.assertEqual(ev[0]['event'], 'error')

    @unittest.skipIf(sys.platform == 'win32', 'права файлов — только Linux')
    def test_linux_store_files_are_private(self):
        store.save_account('acc', 1, 'a' * 32, '+1', 'сессия')
        mode = os.stat(os.path.join(self.tmp, 'accounts', 'acc.dat')).st_mode & 0o777
        self.assertEqual(mode, 0o600)
        self.assertEqual(store.load_secret('acc')['session'], 'сессия')

    def test_log_file_is_capped(self):
        lg = server.Logger(path=os.path.join(self.tmp, 'l.log'), echo=False)
        for _ in range(3000):
            lg('x' * 400)
        self.assertLess(os.path.getsize(lg.path), server.LOG_MAX + 1000)


if __name__ == '__main__':
    unittest.main()
