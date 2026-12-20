"""Движок с подставным клиентом Telegram: проверяем границы (личка запрещена, мёртвые чаты, лимиты), без сети."""
import asyncio, os, sys, tempfile, unittest
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ['GS_ALLOW_PLAIN'] = '1'
import engine as E, rules, store
from telethon.tl.types import User, Chat
from telethon import errors

class FakeClient:
    def __init__(self, ents): self.ents = ents; self.sent = []; self.fail = None
    async def get_entity(self, i): return self.ents[i]
    async def send_message(self, ent, text, reply_to=None):
        if self.fail: raise self.fail
        self.sent.append((ent, text, reply_to))

def mk():
    store.DIR = tempfile.mkdtemp()
    logs = []
    e = E.Engine(logs.append); e.running = True
    return e, logs

def script():
    return rules.validate({'name': 's', 'account': 'a', 'chats': ['-1001234567', '555555'],
                           'post': {'enabled': True, 'variants': ['hi'], 'everyMin': 10, 'perDay': 5, 'from': 0, 'to': 24, 'tz': 0}})

class T(unittest.TestCase):
    def run_(self, e, coro): return asyncio.run_coroutine_threadsafe(coro, e.loop).result(30)
    def setup_(self, e, fc):
        e.clients['a'] = fc; e.locks['a'] = [asyncio.Lock(), 0.0]
    def test_private_chat_refused(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = FakeClient({555555: User(id=555555, is_self=False)}); self.setup_(e, fc)
        ok = self.run_(e, e._send('a', script(), '555555', 'x'))
        self.assertFalse(ok); self.assertEqual(fc.sent, []); self.assertIn(('s', '555555'), e.dead)
    def test_group_send_ok(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = FakeClient({-1001234567: Chat(id=1234567, title='g', photo=None, participants_count=1, date=None, version=1)}); self.setup_(e, fc)
        self.assertTrue(self.run_(e, e._send('a', script(), '-1001234567', 'hello')))
        self.assertEqual(fc.sent[0][1], 'hello')
    def test_forbidden_disables_chat(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = FakeClient({-1001234567: Chat(id=1234567, title='g', photo=None, participants_count=1, date=None, version=1)}); fc.fail = errors.ChatWriteForbiddenError(request=None)
        self.setup_(e, fc)
        self.assertFalse(self.run_(e, e._send('a', script(), '-1001234567', 'x')))
        self.assertIn(('s', '-1001234567'), e.dead)
        fc.fail = None
        self.assertFalse(self.run_(e, e._send('a', script(), '-1001234567', 'x')))   # больше не пробует
        self.assertEqual(fc.sent, [])
    def test_no_dm_api_in_engine(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'engine.py'), encoding='utf-8').read()
        import re as _re
        for m in _re.finditer(r'get_participants\(', src):      # список участников — только администраторов, не всех людей чата
            self.assertIn('ChannelParticipantsAdmins', src[m.start():m.start() + 200])
        for forbidden in ('GetParticipants', 'iter_participants', 'JoinChannel', 'ImportChatInvite', 'AddChatUser', 'InviteToChannel', 'JoinGroupCall', 'eval(', 'exec('):
            self.assertNotIn(forbidden, src)

# ---------- запись видеочата ----------
from telethon.tl import functions
from telethon.tl.types import Channel, InputGroupCall
import types, time

class ChatInfoTests(unittest.TestCase):
    def test_list_chats_info_marks_admin_and_call_rights(self):
        class Rights:
            def __init__(self, call): self.manage_call = call
        class Ent:
            def __init__(self, creator=False, rights=None, megagroup=False): self.creator = creator; self.admin_rights = rights; self.megagroup = megagroup
        class D:
            def __init__(self, id, title, group, channel, ent): self.id = id; self.title = title; self.is_group = group; self.is_channel = channel; self.entity = ent
        dialogs = [D(-1001, 'Админ с видеочатом\n<b>', True, True, Ent(rights=Rights(True), megagroup=True)),
                   D(-1002, 'Админ без видеочата', True, True, Ent(rights=Rights(False), megagroup=True)),
                   D(-1003, 'Создатель канала', False, True, Ent(creator=True)),
                   D(-1004, 'Обычный участник', True, False, Ent()),
                   D(777, 'Личка', False, False, Ent())]
        class C:
            async def iter_dialogs(self, limit=0):
                for d in dialogs: yield d
        e, _ = mk()
        async def cl(name): return C()
        e._client = cl
        res = asyncio.run(e.list_chats_info('a'))
        by = {r['id']: r for r in res}
        self.assertEqual(sorted(by), ['-1001', '-1002', '-1003', '-1004'])       # личка не попала
        self.assertTrue(by['-1001']['admin'] and by['-1001']['call'] and by['-1001']['kind'] == 'group')
        self.assertTrue(by['-1002']['admin'] and not by['-1002']['call'])
        self.assertTrue(by['-1003']['admin'] and by['-1003']['call'] and by['-1003']['kind'] == 'channel')
        self.assertFalse(by['-1004']['admin'] or by['-1004']['call'])
        self.assertNotIn('\n', by['-1001']['title'])



class ExplainTests(unittest.TestCase):
    def test_dead_session_is_explained(self):
        from telethon import errors
        e = errors.AuthKeyDuplicatedError(request=None)
        txt = E.explain(e)
        self.assertIn('Удалите аккаунт', txt); self.assertIn('двух адресов', txt)


class DropClientTests(T):
    def test_forget_drops_cached_client(self):
        e, logs = mk()
        class C:
            disc = 0
            def is_connected(self): return True
            async def disconnect(self): C.disc += 1
        e.clients['a'] = C(); e.locks['a'] = [None, 0]; e.joined.add(('a', '-100777'))
        self.run_(e, e.drop_client('a'))
        self.assertEqual((e.clients, e.locks, e.joined), ({}, {}, set()))
        self.assertEqual(C.disc, 1)
        self.run_(e, e.drop_client('a'))                      # второй раз — ничего не ломается


class VcParse(unittest.TestCase):
    def test_commands(self):
        P = rules.parse_vc_command
        self.assertEqual(P('/mute @bob 30 флуд'), {'cmd': 'mute', 'target': '@bob', 'sec': 1800, 'reason': 'флуд'})
        self.assertEqual(P('/mute 123456789 2 часа')['sec'], 7200)
        self.assertEqual(P('мут @bob полчаса')['sec'], 1800)
        self.assertEqual(P('/mute@Some_bot @bob 1д')['sec'], 86400)
        self.assertEqual(P('/mute @bob')['sec'], 3600)
        self.assertEqual(P('/mute @bob 999д')['sec'], 7 * 86400)                       # не дольше недели
        self.assertEqual(P('/unmute @bob'), {'cmd': 'unmute', 'target': '@bob'})
        self.assertEqual(P('размут 123456789')['cmd'], 'unmute')
        self.assertEqual(P('/mutes'), {'cmd': 'list'})
        self.assertEqual(P('/mute @bob абв')['cmd'], 'bad')
        for x in ('мут', '/mute', 'мутить всех надо', 'муты', 'привет @bob', '/mute abc', ''): self.assertIsNone(P(x), x)


class TitleText(unittest.TestCase):
    def test_format_and_limits(self):
        self.assertEqual(rules.timer_title('Эфир', 0, 10800), '⏳ До перезапуска 3:00 · Эфир')
        self.assertEqual(rules.timer_title('Эфир', 5400, 10800), '⏳ До перезапуска 1:30 · Эфир')
        self.assertEqual(rules.timer_title('Эфир', 90, 0), '⏱ Идёт 0:01 · Эфир')
        self.assertEqual(rules.timer_title('Эфир', 20000, 10800), '⏳ До перезапуска 0:00 · Эфир')
        self.assertEqual(rules.timer_title('', 60, 10800), '⏳ До перезапуска 2:59')
        for base in ('', 'а' * 30, 'б' * 200):
            for el in (0, 59, 3600, 99999):
                t = rules.timer_title(base, el, 10800)
                self.assertLessEqual(len(t), rules.TITLE_MAX)
                self.assertTrue(t.startswith('⏳ До перезапуска'))     # счётчик спереди — не обрезается
    def test_default_restart_is_three_hours(self):
        s = rules.validate({'name': 'r', 'account': 'a', 'chats': ['-100777'], 'post': {'enabled': False},
                            'record': {'enabled': True, 'target': '-100888', 'manage': True}})
        self.assertEqual(s['record']['restartMin'], 180); self.assertTrue(s['record']['timer'])
