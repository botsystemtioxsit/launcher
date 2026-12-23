import os, sys, unittest
from datetime import datetime, timezone, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ['GS_ALLOW_PLAIN'] = '1'
import rules, store

def base(**kw):
    s = {'name': 'тест', 'account': 'main', 'chats': ['-1001234567890'],
         'post': {'enabled': True, 'variants': ['а', 'б'], 'everyMin': 60, 'perDay': 5, 'from': 9, 'to': 23, 'tz': 3}}
    s.update(kw); return s

class T(unittest.TestCase):
    def test_valid(self):
        s = rules.validate(base()); self.assertEqual(s['post']['everyMin'], 60)
    def test_limits(self):
        for bad in ({'everyMin': 5}, {'perDay': 500}, {'everyMin': 'x'}):
            b = base(); b['post'] = {**b['post'], **bad}
            with self.assertRaises(rules.ScriptError): rules.validate(b)
    def test_chat_ids(self):
        for c in (['@user'], ['12'], ['abc'], []):
            with self.assertRaises(rules.ScriptError): rules.validate(base(chats=c))
    def test_no_action(self):
        with self.assertRaises(rules.ScriptError): rules.validate(base(post={'enabled': False}))
    def test_extra_fields_dropped(self):
        s = rules.validate(base(code='import os', exec='x', users=['1']))
        self.assertNotIn('code', s); self.assertNotIn('exec', s); self.assertNotIn('users', s)
    def test_text_cleaned(self):
        b = base(); b['post']['variants'] = ['‮привет\x00']
        self.assertEqual(rules.validate(b)['post']['variants'], ['привет'])
    def test_hours_midnight(self):
        c = {'from': 22, 'to': 6, 'tz': 0}
        self.assertTrue(rules.in_hours(datetime(2026,1,1,23,0,tzinfo=timezone.utc), c))
        self.assertTrue(rules.in_hours(datetime(2026,1,1,3,0,tzinfo=timezone.utc), c))
        self.assertFalse(rules.in_hours(datetime(2026,1,1,12,0,tzinfo=timezone.utc), c))
    def test_post_due_and_cap(self):
        cfg = rules.validate(base())['post']; cfg['perDay'] = 2
        t = datetime(2026,1,1,12,0,tzinfo=timezone.utc); st = {}
        self.assertTrue(rules.post_due(st, cfg, t)); st = rules.after_post(st, cfg, t)
        self.assertFalse(rules.post_due(st, cfg, t + timedelta(minutes=30)))
        t2 = t + timedelta(minutes=61); self.assertTrue(rules.post_due(st, cfg, t2)); st = rules.after_post(st, cfg, t2)
        self.assertFalse(rules.post_due(st, cfg, t2 + timedelta(hours=3)))          # лимит в сутки
        self.assertTrue(rules.post_due(st, cfg, t + timedelta(days=1)))             # новые сутки
        self.assertFalse(rules.post_due({}, cfg, datetime(2026,1,1,1,0,tzinfo=timezone.utc)))  # тихие часы
    def test_variants_no_repeat_and_cycle(self):
        st = {}; seq = []
        for _ in range(30):
            v, st = rules.pick_variant(['а','б','в'], 'random', st); seq.append(v)
        self.assertTrue(all(a != b for a, b in zip(seq, seq[1:])))
        st = {}; seq = []
        for _ in range(4):
            v, st = rules.pick_variant(['а','б','в'], 'cycle', st); seq.append(v)
        self.assertEqual(seq, ['а','б','в','а'])
    def test_gate(self):
        t = datetime(2026,1,1,12,0,tzinfo=timezone.utc)
        ok, st = rules.gate({}, t, 60, 2); self.assertTrue(ok)
        ok, st2 = rules.gate(st, t + timedelta(seconds=10), 60, 2); self.assertFalse(ok)
        ok, st = rules.gate(st, t + timedelta(seconds=70), 60, 2); self.assertTrue(ok)
        ok, _ = rules.gate(st, t + timedelta(seconds=200), 60, 2); self.assertFalse(ok)
    def test_replies(self):
        s = rules.validate(base(replies=[{'keywords': ['Цена', 'x'], 'text': 'ответ'}]))
        self.assertEqual(s['replies'][0]['keywords'], ['цена'])
        self.assertEqual(rules.reply_for(s['replies'], 'А какая ЦЕНА?'), 'ответ')
        self.assertIsNone(rules.reply_for(s['replies'], 'привет'))
    def test_image_and_welcome(self):
        b = base(); b['post']['image'] = 'C:/pics/a.PNG'
        self.assertEqual(rules.validate(b)['post']['image'], 'C:/pics/a.PNG')
        b['post']['image'] = 'run.exe'
        with self.assertRaises(rules.ScriptError): rules.validate(b)
        self.assertNotIn('welcome', rules.validate(base(welcome={'enabled': True, 'text': 'x'})))
    def test_phone(self):
        self.assertEqual(rules.build_phone('7', '(912) 345-67-89'), '+79123456789')
        self.assertEqual(rules.build_phone('+49', '151 2345 6789'), '+4915123456789')
        self.assertEqual(rules.build_phone('380', '380501234567'), '+380501234567')   # код уже в номере
        self.assertEqual(rules.build_phone('1', '2025550123'), '+12025550123')
        for c, n in (('', '123456789'), ('7', '12'), ('abcd', '123456789')):
            with self.assertRaises(rules.ScriptError): rules.build_phone(c, n)
    def test_paste_parsers(self):
        self.assertEqual(rules.extract_code('Login code: 12345. Do not give this code'), '12345')
        self.assertEqual(rules.extract_code(' 123 456 '), '123456')
        self.assertEqual(rules.extract_code('нет кода'), '')
        self.assertEqual(rules.extract_api('api_id: 1234567\napi_hash: 0123456789abcdef0123456789ABCDEF'), ('1234567', '0123456789abcdef0123456789abcdef'))
        self.assertEqual(rules.extract_api('12345678 0123456789abcdef0123456789abcdef'), ('12345678', '0123456789abcdef0123456789abcdef'))
        self.assertEqual(rules.extract_api('ничего'), ('', ''))
        self.assertEqual(rules.split_phone('+4915123456789'), ('49', '15123456789'))
        self.assertEqual(rules.split_phone('+7 (912) 345-67-89'), ('7', '9123456789'))
        self.assertEqual(rules.split_phone('8 912 345-67-89'), ('7', '9123456789'))
        self.assertEqual(rules.split_phone('0049 151 2345678'), ('49', '1512345678'))
        self.assertEqual(rules.split_phone('151 2345678'), ('', '1512345678'))
    def test_fill(self):
        self.assertEqual(rules.fill('Привет, {name}!', 'Аня‮'), 'Привет, Аня!')
    def test_store_roundtrip(self):
        import tempfile
        store.DIR = tempfile.mkdtemp()
        store.save_account('main', 123, 'hash', '+10000000000', 'SESSION')
        self.assertEqual(store.load_secret('main')['session'], 'SESSION')
        self.assertIn('main', store.list_accounts())
        with open(os.path.join(store.DIR, 'accounts', 'main.dat'), 'rb') as f:
            self.assertNotIn(b'hash', f.read()) if os.name == 'nt' else None
        with self.assertRaises(ValueError): store.load_secret('../x')
        store.forget_account('main'); self.assertNotIn('main', store.list_accounts())

class Rec(unittest.TestCase):
    def rec(self, **kw):
        return base(post={'enabled': False}, record={'enabled': True, 'target': '-1009999999', **kw})
    def test_record_only_script_ok(self):
        s = rules.validate(self.rec(video=True, title='Эфир\nтест'))
        self.assertTrue(s['record']['enabled']); self.assertTrue(s['record']['video']); self.assertNotIn('\n', s['record']['title'])
        self.assertEqual(s['record']['waitMin'], 30)
    def test_record_needs_target(self):
        for bad in ('', '@user', 'abc', '12'):
            with self.assertRaises(rules.ScriptError): rules.validate(self.rec(target=bad))
    def test_record_wait_limits(self):
        for bad in (0, 500, 'x'):
            with self.assertRaises(rules.ScriptError): rules.validate(self.rec(waitMin=bad))
    def test_record_off_is_not_an_action(self):
        with self.assertRaises(rules.ScriptError): rules.validate(base(post={'enabled': False}, record={'enabled': False}))
    def test_join_flag(self):
        self.assertTrue(rules.validate(self.rec(join=True))['record']['join'])
        self.assertFalse(rules.validate(self.rec())['record']['join'])
    def test_picture_field(self):
        import base64
        jpg = base64.b64encode(b'\xff\xd8\xff\xe0' + b'x' * 100).decode()
        r = rules.validate(self.rec(picture=jpg, picMode='screen'))['record']
        self.assertEqual(r['picture'], jpg); self.assertEqual(r['picMode'], 'screen')
        self.assertEqual(rules.validate(self.rec(picture=jpg, picMode='что-то'))['record']['picMode'], 'camera')
        self.assertEqual(rules.validate(self.rec())['record']['picture'], '')
        for bad in ('!!!', base64.b64encode(b'not a jpeg').decode(), base64.b64encode(b'\xff\xd8\xff' + b'x' * 250000).decode()):
            with self.assertRaises(rules.ScriptError): rules.validate(self.rec(picture=bad))
    def test_manage_fields(self):
        s = rules.validate(self.rec(manage=True, restartMin=60)); self.assertTrue(s['record']['manage']); self.assertEqual(s['record']['restartMin'], 60)
        self.assertEqual(rules.validate(self.rec(restartMin=60))['record']['restartMin'], 0)     # без управления перезапуска нет
        for bad in (-1, 999, 'x'):
            with self.assertRaises(rules.ScriptError): rules.validate(self.rec(manage=True, restartMin=bad))
        self.assertEqual(rules.validate(self.rec(manage=True, restartMin=0))['record']['restartMin'], 0)
        self.assertEqual(rules.validate(self.rec(manage=True, restartMin=1))['record']['restartMin'], 1)      # 1 минута разрешена
        self.assertEqual(rules.validate(self.rec(waitMin=1))['record']['waitMin'], 1)
    def test_parse_links(self):
        P = rules.parse_chat_link
        self.assertEqual(P('https://t.me/my_chat'), ('user', 'my_chat'))
        self.assertEqual(P('t.me/my_chat/123?single'), ('user', 'my_chat'))
        self.assertEqual(P('@my_chat'), ('user', 'my_chat'))
        self.assertEqual(P('https://t.me/c/1234567890/5'), ('c', '-1001234567890'))
        self.assertEqual(P('https://t.me/+AbCdEfGhIjKlMn'), ('invite', 'AbCdEfGhIjKlMn'))
        self.assertEqual(P('https://t.me/joinchat/AbCdEfGhIjKlMn'), ('invite', 'AbCdEfGhIjKlMn'))
        for bad in ('', 'привет', 'https://evil.com/my_chat', 'https://t.me/addstickers/pack', 'https://t.me/', 'https://t.me/ab'):
            self.assertIsNone(P(bad), bad)
    def test_steps(self):
        a, st = rules.rec_step({}, 7, 100, 30); self.assertEqual(a, 'start'); self.assertEqual(st, {'call': 7, 'started': 100})
        a, st2 = rules.rec_step(st, 7, 160, 30); self.assertEqual(a, 'idle')          # тот же видеочат — второй раз не включаем
        a, st3 = rules.rec_step(st2, None, 400, 30); self.assertEqual(a, 'wait'); self.assertEqual(st3['ended'], 400)
        a, st4 = rules.rec_step(st3, None, 400 + 31 * 60, 30); self.assertEqual(a, 'give_up'); self.assertEqual(st4, {})
        a, st5 = rules.rec_step(st2, 8, 500, 30); self.assertEqual(a, 'start')         # новый видеочат — новая запись
        a, _ = rules.rec_step({}, None, 10, 30); self.assertEqual(a, 'idle')

class ApiIdTests(unittest.TestCase):
    def test_phone_number_is_not_api_id(self):
        self.assertTrue(rules.api_id_problem('4915112345678'))
        self.assertEqual(rules.api_id_problem('12345678'), '')
        self.assertTrue(rules.api_id_problem('2147483648'))

    def test_extract_api_ignores_too_long_numbers(self):
        self.assertEqual(rules.extract_api('+4915112345678 ' + 'a' * 32), ('', 'a' * 32))


if __name__ == '__main__': unittest.main()


class RecLenTest(unittest.TestCase):
    def test_caption_length_and_warning(self):
        import rules
        c = rules.rec_caption('Чат', 1000, 1000 + 3 * 3600, 3, '', 40)
        self.assertIn('⏱ В файле: 0:40 из 3:00:00', c)
        self.assertIn('Telegram записал только часть', c)
        ok = rules.rec_caption('Чат', 1000, 1000 + 3600, 3, '', 3590)
        self.assertIn('⏱ В файле: 59:50 из 1:00:00', ok)
        self.assertNotIn('только часть', ok)
        self.assertNotIn('⏱', rules.rec_caption('Чат', 1000, 2000, 3, '', 0))
