"""Связь с Терминалом: ключ связи, очистка строк, отправка отчёта (на настоящем локальном сервере) и фоновая отправка."""
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from ghostrec import report, store  # noqa: E402


class Srv(http.server.BaseHTTPRequestHandler):
    seen = []
    reply = (200, {'ok': True})

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        Srv.seen.append({'path': self.path, 'ua': self.headers.get('User-Agent'), 'body': json.loads(self.rfile.read(n))})
        code, body = Srv.reply
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Srv)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = 'http://127.0.0.1:%d' % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.environ['GSR_DIR'] = self.d
        report.GATEWAY = self.url
        Srv.seen.clear()
        Srv.reply = (200, {'ok': True})

    def tearDown(self):
        os.environ.pop('GSR_DIR', None)

    def test_key_is_created_once_and_has_the_right_shape(self):
        k1 = report.key_text()
        self.assertRegex(k1, r'^[0-9a-f]{16}\.[0-9a-f]{48}$')
        self.assertEqual(report.key_text(), k1)                          # тот же ключ при следующем запуске
        self.assertFalse(report.is_enabled())                            # по умолчанию выключено
        if os.name == 'posix':
            self.assertEqual(os.stat(os.path.join(self.d, 'terminal.json')).st_mode & 0o077, 0)   # файл с секретом — только для владельца

    def test_enable_flag_persists_and_bad_file_is_ignored(self):
        report.set_enabled(True)
        self.assertTrue(report.is_enabled())
        report.set_enabled(False)
        self.assertFalse(report.is_enabled())
        with open(os.path.join(self.d, 'terminal.json'), 'w', encoding='utf-8') as f:
            f.write('не json')
        self.assertIsNone(report.load_cfg())
        self.assertRegex(report.key_text(), r'^[0-9a-f]{16}\.')         # испорченный файл не мешает: ключ заводится заново

    def test_sanitize_hides_secrets_but_keeps_time_and_chat_ids(self):
        s = report.sanitize
        self.assertEqual(s('2026-12-30 18:00:00 вход выполнен'), '2026-12-30 18:00:00 вход выполнен')      # дата не закрашивается
        self.assertNotIn('4915112345678', s('2026-12-30 18:00:00 телефон +4915112345678 принят'))
        self.assertNotIn('4915112345678', s('номер 4915112345678'))
        self.assertNotIn('+49 151 123 45 678', s('позвонить +49 151 123 45 678'))
        self.assertNotIn('f' * 32, s('api_hash ' + 'f' * 32))
        self.assertIn('-1001234567890', s('чат -1001234567890 найден'))                                  # номер чата — не секрет
        self.assertIn('отрезок 2 из 8', s('отрезок 2 из 8'))
        self.assertIn('12:05', s('запись с 12:05 UTC'))
        self.assertEqual(len(s('x' * 1000)), report.LINE_MAX)
        self.assertNotIn('\n', s('а\nб\rв'))

    def test_tail_lines_takes_last_lines_and_sanitizes(self):
        for i in range(200):
            store.append_journal(f'2026-12-30 18:00:00 строка {i}')
        store.append_journal('2026-12-30 18:01:00 код 12345678901 принят')
        lines = report.tail_lines()
        self.assertEqual(len(lines), report.MAX_LINES)
        self.assertNotIn('12345678901', lines[-1])
        self.assertIn('строка 199', lines[-2])
        self.assertEqual(report.tail_lines(), lines)
        os.remove(store.journal_path())
        self.assertEqual(report.tail_lines(), [])                        # нет журнала — пустой список, не ошибка

    def test_send_posts_key_state_and_lines_with_own_user_agent(self):
        store.append_journal('2026-12-30 18:00:00 запись включена')
        ok, msg = report.send('запущено')
        self.assertTrue(ok, msg)
        r = Srv.seen[0]
        c = report.load_cfg()
        self.assertEqual(r['path'], '/recorder-report')
        self.assertTrue(r['ua'].startswith('GhostShellRecorder/'))       # без него Cloudflare отвечает 403
        self.assertEqual((r['body']['id'], r['body']['secret']), (c['id'], c['secret']))
        self.assertEqual(r['body']['state'], 'запущено'); self.assertEqual(r['body']['ver'], report.VERSION)
        self.assertIn('запись включена', r['body']['lines'][-1])

    def test_send_explains_refusals(self):
        Srv.reply = (401, {'error': 'ключ связи не принят — подключите программу в Терминале заново'})
        ok, msg = report.send('x')
        self.assertFalse(ok); self.assertIn('ключ связи не принят', msg)
        Srv.reply = (429, {'error': 'слишком часто'})
        self.assertTrue(report.send('x')[0])                             # «уже недавно отправлен» — не ошибка
        Srv.reply = (500, 'не json')
        ok, msg = report.send('x')
        self.assertFalse(ok); self.assertIn('HTTP 500', msg)
        report.GATEWAY = 'http://127.0.0.1:1'                            # никто не слушает
        ok, msg = report.send('x', timeout=2)
        self.assertFalse(ok); self.assertIn('нет связи', msg)

    def test_reporter_sends_only_when_enabled_and_stops(self):
        got = []
        rep = report.Reporter(lambda: 'состояние', lambda ok, msg: got.append((ok, msg)), interval=0.2)
        rep.start()
        time.sleep(0.5)
        self.assertEqual(Srv.seen, [])                                   # выключено — ничего не уходит
        report.set_enabled(True)
        rep.poke()
        for _ in range(40):
            if Srv.seen:
                break
            time.sleep(0.05)
        self.assertTrue(Srv.seen); self.assertTrue(got and got[0][0])
        rep.stop()
        n = len(Srv.seen)
        time.sleep(0.6)
        self.assertLessEqual(len(Srv.seen), n + 1)                       # после остановки новых отчётов нет


if __name__ == '__main__':
    unittest.main()
