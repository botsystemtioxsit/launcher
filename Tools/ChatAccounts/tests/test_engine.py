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
        for forbidden in ('GetParticipants', 'iter_participants', 'JoinChannel', 'ImportChatInvite', 'AddChatUser', 'InviteToChannel', 'JoinGroupCall', 'eval(', 'exec('):
            self.assertNotIn(forbidden, src)

# ---------- запись видеочата ----------
from telethon.tl import functions
from telethon.tl.types import Channel, InputGroupCall
import types, time

class RecClient:
    """Подставной клиент: видеочат в канале -100777, «Избранное» с записью, куда пересылаем."""
    def __init__(self):
        self.call = None; self.recording = False; self.toggled = []; self.sent = []; self.saved = []; self.toggle_err = None
        self.ents = {-100777: Channel(id=777, title='Наш чат', photo=None, date=None, megagroup=True, access_hash=1),
                     -100888: Channel(id=888, title='Куда', photo=None, date=None, megagroup=True, access_hash=2)}
    async def get_entity(self, i): return self.ents[i]
    async def __call__(self, req):
        n = type(req).__name__
        if n == 'GetFullChannelRequest':
            return types.SimpleNamespace(full_chat=types.SimpleNamespace(call=self.call))
        if n == 'GetGroupCallRequest':
            return types.SimpleNamespace(call=types.SimpleNamespace(record_start_date=1 if self.recording else None))
        if n == 'ToggleGroupCallRecordRequest':
            if self.toggle_err: raise self.toggle_err
            self.toggled.append((req.start, req.video, req.title)); self.recording = True; return None
        raise AssertionError(n)
    def iter_messages(self, who, limit=15):
        assert who == 'me'
        async def g():
            for m in self.saved: yield m
        return g()
    async def send_file(self, ent, file, caption=None, reply_to=None):
        self.sent.append((ent.id, file, caption))

def msg(i, ts, media='REC'):
    from datetime import datetime, timezone
    return types.SimpleNamespace(id=i, date=datetime.fromtimestamp(ts, timezone.utc), media=media, audio=True, video=None, voice=None, document=None)

def rscript(**kw):
    return rules.validate({'name': 'r', 'account': 'a', 'chats': ['-100777'], 'post': {'enabled': False},
                           'record': {'enabled': True, 'target': '-100888', 'waitMin': 30, **kw}})

class Rec(T):
    def setUp(self): E.RECORD_CHAT_GAP = (0, 0)
    def tick(self, e, s, ts): return self.run_(e, e._record_tick('a', s, ts))
    def test_full_cycle(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(video=True, title='Эфир')
        t0 = 1_800_000_000
        self.tick(e, s, t0)                                       # видеочата нет — ничего
        self.assertEqual(fc.toggled, [])
        fc.call = InputGroupCall(id=5, access_hash=9)
        self.tick(e, s, t0 + 60)                                  # пошёл — включаем запись
        self.assertEqual(fc.toggled, [(True, True, 'Эфир')])
        self.tick(e, s, t0 + 120)                                 # идёт — второй раз не включаем
        self.assertEqual(len(fc.toggled), 1)
        fc.call = None
        self.tick(e, s, t0 + 600)                                 # закончился, записи ещё нет — ждём
        self.assertEqual(fc.sent, [])
        fc.saved = [msg(11, t0 + 650)]
        self.tick(e, s, t0 + 700)                                 # запись пришла — выкладываем в целевой чат
        self.assertEqual(fc.sent, [(888, 'REC', '🎙 Запись видеочата — Наш чат')])
        self.tick(e, s, t0 + 760); self.assertEqual(len(fc.sent), 1)   # второй раз то же не выкладываем
    def test_old_saved_message_not_posted(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); t0 = 1_800_000_000
        fc.saved = [msg(1, t0 - 5000)]                            # старое видео в «Избранном» до начала записи
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, s, t0)
        fc.call = None; self.tick(e, s, t0 + 300); self.tick(e, s, t0 + 360)
        self.assertEqual(fc.sent, [])
    def test_no_rights_disables_chat(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); fc.call = InputGroupCall(id=5, access_hash=9)
        fc.toggle_err = errors.ChatAdminRequiredError(request=None)
        self.tick(e, s, 1_800_000_000)
        self.assertIn(('r', '-100777'), e.rec_dead); self.assertTrue(any('Управление видеочатами' in l for l in logs))
        fc.toggle_err = None; self.tick(e, s, 1_800_000_100); self.assertEqual(fc.toggled, [])   # не долбим снова
    def test_foreign_recording_not_touched(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); fc.call = InputGroupCall(id=5, access_hash=9); fc.recording = True
        self.tick(e, s, 1_800_000_000)
        self.assertEqual(fc.toggled, []); self.assertTrue(any('другой админ' in l for l in logs))
    def test_gives_up(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(waitMin=5); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, s, t0)
        fc.call = None; self.tick(e, s, t0 + 100); self.tick(e, s, t0 + 100 + 6 * 60)
        self.assertTrue(any('не появилась' in l for l in logs)); self.assertEqual(fc.sent, [])
    def test_private_target_refused(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); fc.ents[-100888] = User(id=5555555, is_self=False); self.setup_(e, fc); s = rscript(); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, s, t0)
        fc.call = None; fc.saved = [msg(2, t0 + 10)]; self.tick(e, s, t0 + 100)
        self.assertEqual(fc.sent, [])                              # целью не может быть человек

if __name__ == '__main__': unittest.main()
