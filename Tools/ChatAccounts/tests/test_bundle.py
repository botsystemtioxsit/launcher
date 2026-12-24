import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
os.environ.setdefault('GS_ALLOW_PLAIN', '1')
import bundle, rules, server, store

PW = 'длинный-пароль-1'


def fresh():
    store.DIR = tempfile.mkdtemp()


def seed():
    store.save_account('основной', 1234567, 'a' * 32, '+4915112345678', '1' + 'B' * 300)
    store.save_json('scripts.json', [rules.validate({'name': 's', 'account': 'основной', 'chats': ['-100777'], 'post': {'enabled': False},
                                                    'record': {'enabled': True, 'target': '-100888', 'waitMin': 30}})])


class Bundle(unittest.TestCase):
    def test_roundtrip_to_another_device(self):
        fresh(); seed(); data = bundle.pack(PW)
        self.assertTrue(bundle.is_bundle(data)); self.assertNotIn(b'BBBB', data); self.assertNotIn('основной'.encode(), data)   # внутри всё зашифровано
        fresh()                                                  # «другое устройство»: пусто
        n_acc, n_scr, skipped = bundle.install(bundle.unpack(data, PW))
        self.assertEqual((n_acc, n_scr, skipped), (1, 1, []))
        self.assertEqual(store.load_secret('основной')['session'], '1' + 'B' * 300)
        self.assertEqual(store.list_accounts()['основной']['apiId'], 1234567)
        self.assertEqual(store.load_json('scripts.json', [])[0]['name'], 's')

    def test_wrong_password_and_tampering(self):
        fresh(); seed(); data = bundle.pack(PW)
        with self.assertRaises(bundle.BundleError): bundle.unpack(data, 'другой-пароль-2')
        bad = bytearray(data); bad[len(data) // 2] ^= 1
        with self.assertRaises(bundle.BundleError): bundle.unpack(bytes(bad), PW)
        with self.assertRaises(bundle.BundleError): bundle.unpack(data[:-1], PW)
        with self.assertRaises(bundle.BundleError): bundle.unpack(b'{"accounts": {}}', PW)          # обычный json — не файл переноса

    def test_short_password_refused(self):
        fresh(); seed()
        with self.assertRaises(bundle.BundleError): bundle.pack('коротко')

    def test_hostile_file_is_cleaned(self):
        """Файл от чужого: плохие имена, api_id, скрипты и пути не попадают на диск; хорошее — переносится."""
        fresh()
        payload = {'v': 1, 'accounts': {
            '../../evil': {'apiId': 1, 'phone': '+1', 'apiHash': 'a' * 32, 'session': 'x' * 50},
            'телефон': {'apiId': 79151234567, 'phone': '+7', 'apiHash': 'a' * 32, 'session': 'x' * 50},     # api_id = номер телефона
            'пустой': {'apiId': 1234567, 'phone': '+1', 'apiHash': '', 'session': ''},
            'хороший': {'apiId': 1234567, 'phone': '+4915', 'apiHash': 'b' * 32, 'session': 'y' * 50}},
            'scripts': [{'name': '', 'account': 'x'}, 'мусор', {'name': 'ok', 'account': 'хороший', 'chats': ['-100777'], 'post': {'enabled': False},
                                                              'record': {'enabled': True, 'target': '-100888', 'waitMin': 30}}]}
        n_acc, n_scr, skipped = bundle.install(bundle.unpack(bundle.pack(PW, payload), PW))
        self.assertEqual((n_acc, n_scr), (1, 1)); self.assertGreaterEqual(len(skipped), 4)
        self.assertEqual(list(store.list_accounts()), ['хороший'])
        self.assertFalse(any('evil' in f for _r, _d, fs in os.walk(store.DIR) for f in fs))

    def test_install_replaces_same_name_script(self):
        fresh(); seed(); data = bundle.pack(PW)
        bundle.install(bundle.unpack(data, PW)); bundle.install(bundle.unpack(data, PW))
        self.assertEqual(len(store.load_json('scripts.json', [])), 1)

    def test_server_export_and_import_commands(self):
        fresh(); seed(); p = os.path.join(tempfile.mkdtemp(), 'x' + bundle.EXT)
        self.assertEqual(server.cmd_export(p, getpass=lambda _t: PW), 0)
        self.assertEqual(server.cmd_export(p, getpass=(lambda it: lambda _t: next(it))(iter([PW, 'иначе-12345']))), 2)       # пароли не совпали
        fresh()
        self.assertEqual(server.cmd_import(p, getpass=lambda _t: 'не-тот-пароль-3'), 1)
        self.assertEqual(server.cmd_import(p, getpass=lambda _t: PW), 0)                           # import сам узнаёт файл переноса
        self.assertIn('основной', store.list_accounts()); self.assertEqual(len(store.load_json('scripts.json', [])), 1)


class VoiceTime(unittest.TestCase):
    def test_keys_default_and_clean(self):
        s = rules.validate({'name': 's', 'account': 'a', 'chats': ['-100111'], 'post': {'enabled': False},
                            'record': {'enabled': True, 'target': '-100222', 'waitMin': 30}})
        r = s['record']; self.assertFalse(r['board']); self.assertEqual(r['boardMode'], 'screen'); self.assertTrue(r['voiceTime'])   # 2.8.0: табло по умолчанию выключено
        s = rules.validate({'name': 's', 'account': 'a', 'chats': ['-100111'], 'post': {'enabled': False},
                            'record': {'enabled': True, 'target': '-100222', 'waitMin': 30, 'v28': True, 'board': 0, 'boardMode': 'зачем', 'voiceTime': 0}})
        r = s['record']; self.assertFalse(r['board']); self.assertEqual(r['boardMode'], 'screen'); self.assertFalse(r['voiceTime'])

    def test_vt_gap_and_top(self):
        t0 = 1_800_000_000
        vt = rules.vt_add({}, {1: 'А', 2: 'Б'}, t0, 3)
        vt = rules.vt_add(vt, {1: 'А', 2: 'Б'}, t0 + 60, 3)
        vt = rules.vt_add(vt, {1: 'А'}, t0 + 120, 3)                          # Б вышел между замерами: половина промежутка
        top = rules.vt_top(vt, t0 + 120, 3)
        self.assertEqual([(r['name'], r['sec'], r['on']) for r in top], [('А', 120, True), ('Б', 90, False)])
        vt = rules.vt_add(vt, {1: 'А'}, t0 + 120 + 1000, 3)                   # большой провал (перезапуск) — выдуманное время не добавляем
        self.assertEqual(rules.vt_top(vt, t0 + 1120, 3)[0]['sec'], 120)

    def test_top_text(self):
        self.assertTrue(all(rules.is_top_text(x) for x in ('/топ', '/top', '/топ@bot', ' /Рейтинг. ')))
        self.assertFalse(rules.is_top_text('топ'))
        self.assertIn('только начался', rules.vt_text({}, 1_800_000_000, 3))


if __name__ == '__main__':
    unittest.main()
