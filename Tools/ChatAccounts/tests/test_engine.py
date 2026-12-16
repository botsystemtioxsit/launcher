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
    import board as _b; _b.N_FRAMES = 2                  # в проверках табло — два кадра, а не минута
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

class RecClient:
    """Подставной клиент: видеочат в канале -100777, «Избранное» с записью, куда пересылаем."""
    def __init__(self):
        self.call = None; self.recording = False; self.toggled = []; self.sent = []; self.saved = []; self.toggle_err = None
        self.ents = {-100777: Channel(id=777, title='Наш чат', photo=None, date=None, megagroup=True, access_hash=1),
                     -100888: Channel(id=888, title='Куда', photo=None, date=None, megagroup=True, access_hash=2)}
    async def get_entity(self, i): return self.ents[i]
    async def get_me(self): return User(id=1, is_self=True, first_name=getattr(self, 'first_name', 'Другое имя'))
    async def upload_file(self, path, **kw):
        self.uploaded = getattr(self, 'uploaded', []) + [path]; return 'f:' + str(path)[:20]
    async def get_input_entity(self, t):
        from telethon.tl.types import InputPeerUser
        if t == '@ghost': raise ValueError('нет такого')
        return InputPeerUser(abs(hash(t)) % 10**8 + 10**6 if isinstance(t, str) else t, 7)
    async def __call__(self, req):
        n = type(req).__name__
        if n == 'GetFullChannelRequest':
            if getattr(self, 'stale', 0) > 0 and self.call is None:        # Telegram ещё показывает завершённый видеочат
                self.stale -= 1; return types.SimpleNamespace(full_chat=types.SimpleNamespace(call=self.stale_call))
            return types.SimpleNamespace(full_chat=types.SimpleNamespace(call=self.call))
        if n == 'GetGroupCallRequest':
            return types.SimpleNamespace(call=types.SimpleNamespace(record_start_date=1 if self.recording else None, title=getattr(self, 'call_title', '')))
        if n == 'CreateGroupCallRequest':
            self.created = getattr(self, 'created', 0) + 1; self.call = InputGroupCall(id=100 + self.created, access_hash=9); self.recording = False; return None
        if n == 'DiscardGroupCallRequest':
            self.discarded = getattr(self, 'discarded', 0) + 1; self.stale = getattr(self, 'stale_reads', 0); self.stale_call = self.call; self.call = None; self.recording = False; return None
        if n == 'EditGroupCallParticipantRequest' and type(req.participant).__name__ == 'InputPeerSelf':
            req._bytes(); self.self_edits = getattr(self, 'self_edits', 0) + 1
            if self.self_edits >= getattr(self, 'show_after', 99): self.board_shown = True       # Telegram включил показ после нужного числа «нажатий»
            return None
        if n == 'EditGroupCallParticipantRequest':
            req._bytes(); self.edits = getattr(self, 'edits', []) + [(req.participant.user_id, req.muted)]
            if getattr(self, 'absent', None) == req.participant.user_id: raise errors.RPCError(request=req, message='GROUPCALL_PARTICIPANT_MISSING', code=400)
            return None
        if n == 'GetParticipantRequest':
            from telethon.tl.types import ChannelParticipantAdmin, ChannelParticipant
            uid = req.participant.user_id
            part = (ChannelParticipantAdmin(user_id=uid, promoted_by=1, date=None, admin_rights=None) if uid in getattr(self, 'admin_ids', ())
                    else ChannelParticipant(user_id=uid, date=None))
            return types.SimpleNamespace(participant=part)
        if n == 'GetFullUserRequest':
            return types.SimpleNamespace(full_user=types.SimpleNamespace(about=getattr(self, 'about', '')))
        if n == 'UpdateProfileRequest':
            req._bytes(); self.profile_calls = getattr(self, 'profile_calls', []) + [(req.first_name, req.about)]
            if req.about is not None: self.about = req.about; self.about_sets = getattr(self, 'about_sets', 0) + 1
            if req.first_name is not None: self.first_name = req.first_name
            return None
        if n == 'UploadProfilePhotoRequest':
            self.photos = getattr(self, 'photos', 0) + 1; return None
        if n == 'GetGroupParticipantsRequest':
            req._bytes()
            if req.ids:                                                      # «я в видеочате?»: участие самого аккаунта
                me = await self.get_me()
                if getattr(self, 'self_absent', False): return types.SimpleNamespace(participants=[], users=[])
                shown = getattr(self, 'board_shown', True)
                return types.SimpleNamespace(participants=[types.SimpleNamespace(peer=types.SimpleNamespace(user_id=me.id), muted=False, source=getattr(self, 'my_source', 111),
                                             presentation=(object() if shown and getattr(self, 'shown_kind', 'screen') == 'screen' else None),
                                             video=(object() if shown and getattr(self, 'shown_kind', 'screen') == 'camera' else None))], users=[])
            people = getattr(self, 'people', [])
            return types.SimpleNamespace(
                participants=[types.SimpleNamespace(peer=types.SimpleNamespace(user_id=i), muted=(i in getattr(self, 'muted_ids', ()))) for i, _ in people],
                users=[types.SimpleNamespace(id=i, first_name=nm, last_name='', access_hash=900 + i, bot=False) for i, nm in people])
        if n == 'SendGroupCallMessageRequest':
            req._bytes(); self.said = getattr(self, 'said', []) + [req.message.text]; return None
        if n == 'EditGroupCallTitleRequest':
            req._bytes(); self.titles = getattr(self, 'titles', []) + [req.title]; return None
        if n == 'CheckChatInviteRequest':
            return self.invite
        if n == 'ToggleGroupCallRecordRequest':
            if self.toggle_err: raise self.toggle_err
            if not req.start:
                self.record_stops = getattr(self, 'record_stops', 0) + 1; self.recording = False; return None
            req._bytes()      # настоящая упаковка запроса: ловит ошибки вроде «video и video_portrait только парой»
            self.toggled.append((req.start, req.video, req.title)); self.recording = True; return None
        raise AssertionError(n)
    invite = None
    def is_connected(self): return True
    def iter_messages(self, who, limit=15):
        assert who == 'me'
        async def g():
            for m in sorted(self.saved, key=lambda m: -m.date.timestamp()): yield m
        return g()
    async def send_file(self, ent, file, caption=None, reply_to=None):
        self.sent.append((ent.id, file, caption))
    async def send_message(self, ent, text, reply_to=None):
        self.messages = getattr(self, 'messages', []) + [text]

def msg(i, ts, media='REC'):
    from datetime import datetime, timezone
    return types.SimpleNamespace(id=i, date=datetime.fromtimestamp(ts, timezone.utc), media=media, audio=True, video=None, voice=None, document=None)

def rscript(**kw):
    return rules.validate({'name': 'r', 'account': 'a', 'chats': ['-100777'], 'post': {'enabled': False},
                           'record': {'enabled': True, 'target': '-100888', 'waitMin': 30, **kw}})

class FakeTgc:
    def __init__(self): self.played = []; self.left = []; self.fail = None
    async def play(self, chat_id, stream, config=None):
        if self.fail: raise self.fail
        self.played.append((chat_id, stream, config))
    async def record(self, chat_id, stream):
        self.recorded = getattr(self, 'recorded', []) + [(chat_id, stream.microphone.path)]
    async def leave_call(self, chat_id): self.left.append(chat_id)

class Rec(T):
    def setUp(self): E.RECORD_CHAT_GAP = (0, 0); E.RESTART_PAUSE_S = 0; E.Engine.SILENCE_SECONDS = 1; E.FIRST_DELIVERY_S = 60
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
        cap = fc.sent[0][2]; self.assertEqual(len(fc.sent), 1)
        self.assertTrue(cap.startswith('🎙 Запись видеочата — Наш чат\n▶️ Начало: ') and '⏹ Конец: ' in cap and cap.count('МСК') == 2, cap)   # дата, год, время по Москве
        self.tick(e, s, t0 + 760); self.assertEqual(len(fc.sent), 1)   # второй раз то же не выкладываем
    def test_all_parts_of_one_recording_are_posted(self):
        """Telegram может прислать длинную запись несколькими файлами: выкладываем все, по порядку, с номером части."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, s, t0)
        fc.call = None; self.tick(e, s, t0 + 3 * 3600)
        parts = [msg(21, t0 + 600), msg(22, t0 + 4000), msg(23, t0 + 3 * 3600 + 20)]
        for m, d in zip(parts, (40, 3000, 7000)):
            m.file = type('F', (), {'duration': d})()
        old = msg(9, t0 + 3 * 3600 + 5 * 3600)                       # файл следующего отрезка (позже окна) — не наш
        fc.saved = [old] + parts
        self.tick(e, s, t0 + 3 * 3600 + 100)
        self.assertEqual(len(fc.sent), 3, fc.sent)
        caps = [x[2] for x in fc.sent]
        self.assertIn('📦 Часть 1 из 3 · 0:40', caps[0]); self.assertIn('📦 Часть 3 из 3', caps[2])
        self.assertNotIn('Всего в файлах', caps[0]); self.assertIn('Всего в файлах: 2:47:20 из', caps[2])
        self.tick(e, s, t0 + 3 * 3600 + 200); self.assertEqual(len(fc.sent), 3)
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
    def test_no_rights_recovers_when_rights_appear(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); fc.call = InputGroupCall(id=5, access_hash=9)
        fc.toggle_err = errors.ChatAdminRequiredError(request=None)
        t0 = 1_800_000_000
        self.tick(e, s, t0)
        self.assertIn(('r', '-100777'), e.rec_dead)
        fc.toggle_err = None
        rights = {'admin': False}
        async def get_permissions(chat, who):
            return types.SimpleNamespace(is_creator=False, is_admin=rights['admin'], manage_call=rights['admin'], participant=None)
        fc.get_permissions = get_permissions
        self.tick(e, s, t0 + 60); self.assertIn(('r', '-100777'), e.rec_dead)       # рано и прав ещё нет — ждём
        rights['admin'] = True
        self.tick(e, s, t0 + 61); self.assertIn(('r', '-100777'), e.rec_dead)       # проверяли меньше 2 минут назад
        self.tick(e, s, t0 + 200)
        self.assertNotIn(('r', '-100777'), e.rec_dead)
        self.assertTrue(any('права' in l and 'продолжаю' in l for l in logs))
        self.assertTrue(fc.toggled)
    def test_delivery_blocked_keeps_recording_and_says_why(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, s, t0)
        fc.call = None; self.tick(e, s, t0 + 300)
        fc.saved = [msg(11, t0 + 350)]
        async def deny(ent, file, caption=None, reply_to=None): raise errors.ChatWriteForbiddenError(request=None)
        ok_send = fc.send_file; fc.send_file = deny
        self.tick(e, s, t0 + 400)
        self.assertNotIn(('r', '-100888'), e.dead)                                     # цель не отключена навсегда
        self.assertTrue(any('выложить её' in l and 'не вышло' in l for l in logs))
        self.assertFalse(any('не появилась' in l for l in logs))                       # запись есть — это не «не появилась»
        self.tick(e, s, t0 + 400 + 31 * 60)                                            # дольше «ждать запись» — но запись не теряем
        self.assertFalse(any('не появилась' in l for l in logs))
        fc.send_file = ok_send                                                         # права выдали
        self.tick(e, s, t0 + 400 + 32 * 60)
        self.assertEqual(len(fc.sent), 1)
    def test_target_rights_messages(self):
        e, logs = mk()
        class C:
            def __init__(self, ent, perm): self.ent = ent; self.perm = perm
            async def get_entity(self, i): return self.ent
            async def get_permissions(self, ent, who):
                if isinstance(self.perm, Exception): raise self.perm
                return self.perm
        P = types.SimpleNamespace
        chan = Channel(id=1, title='Канал', photo=None, date=None, broadcast=True, access_hash=1)
        grp = Channel(id=2, title='Группа', photo=None, date=None, megagroup=True, access_hash=2)
        r = lambda ent, perm: self.run_(e, e._target_rights(C(ent, perm), '-1001'))
        self.assertFalse(r(chan, P(is_creator=False, is_admin=False, post_messages=False, is_banned=False, has_left=False))[0])
        self.assertFalse(r(chan, P(is_creator=False, is_admin=True, post_messages=False, is_banned=False, has_left=False))[0])
        self.assertTrue(r(chan, P(is_creator=False, is_admin=True, post_messages=True, is_banned=False, has_left=False))[0])
        self.assertTrue(r(grp, P(is_creator=False, is_admin=False, post_messages=False, is_banned=False, has_left=False))[0])
        self.assertFalse(r(grp, P(is_creator=False, is_admin=False, post_messages=False, is_banned=True, has_left=False))[0])
        grp.default_banned_rights = P(send_messages=False, send_media=True)
        self.assertFalse(r(grp, P(is_creator=False, is_admin=False, post_messages=False, is_banned=False, has_left=False))[0])
        self.assertTrue(r(grp, P(is_creator=False, is_admin=True, post_messages=False, is_banned=False, has_left=False))[0])
        class NotIn(Exception): pass
        NotIn.__name__ = 'UserNotParticipantError'
        self.assertFalse(r(grp, NotIn())[0])
        self.assertIsNone(r(grp, RuntimeError('x'))[0])
    def test_target_checked_in_advance_once(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); t0 = 1_800_000_000
        self.tick(e, s, t0); self.tick(e, s, t0 + 60); self.tick(e, s, t0 + 700)
        self.assertEqual(sum(1 for l in logs if 'куда выкладывать записи' in l), 1)    # одно и то же не повторяем
    def test_denial_lists_admins_and_same_title_chats(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); fc.call = InputGroupCall(id=5, access_hash=9)
        P = types.SimpleNamespace
        async def get_me(): return P(id=111, first_name='Облако', last_name=None, username=None)
        async def get_participants(ent, limit=None, filter=None):
            return [P(id=222, first_name='D00', last_name=None, username='d00', participant=P(admin_rights=P(manage_call=True))),
                    P(id=333, first_name='Создатель', last_name=None, username=None, participant=type('ChannelParticipantCreator', (), {})())]
        async def iter_dd(limit=None):
            yield P(id=-100999, entity=P(title='Наш чат', admin_rights=P(manage_call=True), creator=False))
            yield P(id=-100777, entity=P(title='Наш чат', admin_rights=None, creator=False))
        fc.get_me = get_me; fc.get_participants = get_participants; fc.iter_dialogs = iter_dd
        fc.toggle_err = errors.ChatAdminRequiredError(request=None)
        self.tick(e, s, 1_800_000_000)
        txt = '\n'.join(logs)
        self.assertIn('Облачного аккаунта НЕТ среди администраторов', txt)
        self.assertIn('id 222', txt); self.assertIn('[создатель]', txt)
        self.assertIn('есть другие чаты с таким же названием', txt); self.assertIn('id -100999', txt)
    def test_denial_says_account_is_admin_when_listed(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); fc.call = InputGroupCall(id=5, access_hash=9)
        P = types.SimpleNamespace
        async def get_me(): return P(id=111, first_name='Облако', last_name=None, username=None)
        async def get_participants(ent, limit=None, filter=None):
            return [P(id=111, first_name='Облако', last_name=None, username=None, participant=P(admin_rights=P(manage_call=False)))]
        fc.get_me = get_me; fc.get_participants = get_participants
        fc.toggle_err = errors.ChatAdminRequiredError(request=None)
        self.tick(e, s, 1_800_000_000)
        self.assertIn('Облачный аккаунт ЕСТЬ среди администраторов', '\n'.join(logs))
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
        self.assertFalse(any('не появилась' in l for l in logs))            # даже при waitMin=5 меньше 15 минут не ждём — Telegram присылает запись не сразу
        self.tick(e, s, t0 + 100 + 16 * 60)
        self.assertTrue(any('не появилась' in l for l in logs)); self.assertEqual(fc.sent, [])
    def test_short_wait_setting_does_not_lose_late_recording(self):
        """Владелец поставил «ждать запись» 1 минуту, а Telegram присылает файл через несколько минут: запись не теряется."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(waitMin=1); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, s, t0)
        fc.call = None; self.tick(e, s, t0 + 100)
        self.tick(e, s, t0 + 100 + 180); self.assertEqual(fc.sent, [])         # файла ещё нет
        fc.saved = [msg(31, t0 + 100 + 200)]
        self.tick(e, s, t0 + 100 + 260)
        self.assertEqual(len(fc.sent), 1); self.assertFalse(any('не появилась' in l for l in logs))
    def test_hard_mode_restarts_every_180_minutes_whatever_the_script_says(self):
        """Жёсткий режим облака: что бы ни стояло в скрипте, видеочат завершается и создаётся заново раз в 180 минут, запись включается, файлы выкладываются."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=False, restartMin=1, timer=True, vcmd=True, audioRec=True); rules.simplify(s); t0 = 1_799_992_800
        r = s['record']
        self.assertEqual((r['restartMin'], r['manage'], r['audioRec'], r['timer'], r['vcmd'], r['reloadCmd']), (180, True, False, False, True, True))
        self.tick(e, s, t0)                                       # видеочата не было — создан и запись включена
        self.assertEqual(fc.created, 1); self.assertEqual(len(fc.toggled), 1)
        self.tick(e, s, t0 + 3600); self.tick(e, s, t0 + 10000)   # ещё рано: даже час или почти три — видеочат цел
        self.assertEqual(getattr(fc, 'discarded', 0), 0)
        self.tick(e, s, t0 + 10800)                               # 180 минут: видеочат завершён
        self.assertEqual(fc.discarded, 1)
        fc.saved = [msg(41, t0 + 10850)]
        self.tick(e, s, t0 + 11100)                               # создан новый, запись №1 выложена, запись №2 включена
        self.assertEqual(fc.created, 2); self.assertEqual(len(fc.toggled), 2)
        self.assertEqual([x[1] for x in fc.sent], ['REC'])
    def test_record_button_is_pressed_once_per_call_in_hard_mode(self):
        """Кнопка записи нажимается один раз на видеочат. Даже если Telegram сам «потерял» запись, сторож её не включает повторно (жёсткий режим)."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); s['record']['noWatch'] = True; t0 = 1_800_000_000   # сторож выключен настройкой noWatch
        self.tick(e, s, t0); self.assertEqual(len(fc.toggled), 1)
        fc.recording = False                                      # Telegram показывает «запись не идёт»
        for dt in (10, 20, 60): self.tick(e, s, t0 + dt)
        self.assertEqual(len(fc.toggled), 1)                      # раньше 2 минут кнопку не трогаем
        self.tick(e, s, t0 + 130)
        self.assertEqual(len(fc.toggled), 2)                      # запись правда остановилась — включена один раз заново
        for k in range(6): fc.recording = False; self.tick(e, s, t0 + 300 + 200 * k)
        self.assertEqual(len(fc.toggled), 4)                      # не больше 3 повторов на видеочат
    def test_recording_is_restored_once_after_cloud_restart(self):
        """Облако перезапустили: видеочат жив, а запись в нём остановилась (аккаунт выходил). В состоянии она «включена» — проверяем и включаем заново, один раз."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        self.tick(e, s, t0); self.assertEqual(len(fc.toggled), 1)
        fc.recording = False                                      # запись в Telegram остановилась, пока облако было выключено
        e.rec_checked.clear()                                     # «новый запуск облака»: проверка один раз на видеочат
        self.tick(e, s, t0 + 600)
        self.assertEqual(len(fc.toggled), 2)                      # включена заново
        self.assertTrue(any('после перезапуска облака' in l for l in logs))
        fc.recording = False
        for dt in (700, 800, 900): self.tick(e, s, t0 + dt)
        self.assertEqual(len(fc.toggled), 3)                      # дальше — только сторож: не раньше чем через 2 минуты после включения
    def test_stop_ends_our_recording_so_telegram_sends_the_file(self):
        """Выключение облака (отмена запуска) сначала останавливает запись: у неостановленной Telegram файл теряет."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        self.tick(e, s, t0)
        self.assertTrue(fc.recording); self.assertEqual(len(e.rec_calls), 1)
        asyncio.run(e.stop())
        self.assertFalse(fc.recording); self.assertEqual(getattr(fc, 'record_stops', 0), 1)
        self.assertTrue(any('перед выключением остановил запись' in l for l in logs))
        asyncio.run(e.stop())                                     # второй раз — тишина, повторно не нажимает
        self.assertEqual(fc.record_stops, 1)
    def test_stop_does_not_touch_foreign_recording(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=555, access_hash=9); fc.recording = True       # запись включил другой админ
        self.tick(e, s, t0)
        asyncio.run(e.stop())
        self.assertTrue(fc.recording); self.assertEqual(getattr(fc, 'record_stops', 0), 0)
    def test_stop_survives_telegram_error(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        self.tick(e, s, t0)
        fc.toggle_err = errors.RPCError(request=None, message='X', code=500)
        asyncio.run(e.stop())
        self.assertTrue(any('не удалось остановить запись' in l for l in logs)); self.assertEqual(e.clients, {})
    def test_stale_timer_title_is_cleared_once(self):
        """Счётчик в названии больше не ведём; «⏳ До перезапуска…» от прежних версий убираем один раз."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        fc.call_title = '⏳ До перезапуска 0:49'
        self.tick(e, s, t0); self.tick(e, s, t0 + 40)
        self.assertEqual(getattr(fc, 'titles', []), [''])
        self.assertTrue(any('убрал старый счётчик' in l for l in logs))
    def test_normal_title_is_left_alone(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        fc.call_title = 'Наша комната'
        self.tick(e, s, t0); self.tick(e, s, t0 + 40)
        self.assertEqual(getattr(fc, 'titles', []), [])
    def test_segments_follow_world_clock(self):
        """Границы отрезков — по мировому времени (каждые 3 часа от 00:00 UTC), а не «через 3 часа после старта»."""
        B = 1_799_992_800                                         # граница по UTC (кратна 3 часам)
        self.assertEqual(B % 10800, 0)
        self.assertEqual(rules.seg_end(B, 180), B + 10800)                      # начался ровно на границе — полные 3 часа
        self.assertEqual(rules.seg_end(B + 4000, 180), B + 10800)               # начался посреди — кончится на ближайшей границе
        self.assertEqual(rules.seg_end(B + 10800 - 300, 180), B + 21600)        # до границы меньше 10 минут — берём следующую
        self.assertEqual(rules.seg_end(B + 10800 - 700, 180), B + 10800)
        self.assertEqual(rules.seg_end(B, 0), 0)
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s)
        t0 = B + 4000                                            # запись началась через 4000 с после границы
        self.tick(e, s, t0)
        self.assertEqual(fc.created, 1); self.assertEqual(len(fc.toggled), 1)
        self.tick(e, s, B + 10799)                               # до границы секунда — видеочат цел
        self.assertEqual(getattr(fc, 'discarded', 0), 0)
        self.tick(e, s, B + 10800 + 5)                           # перешли границу — видеочат пересоздан
        self.assertEqual(fc.discarded, 1); self.assertEqual(fc.created, 2); self.assertEqual(len(fc.toggled), 2)
        self.tick(e, s, B + 10800 + 600); self.tick(e, s, B + 21599)
        self.assertEqual(fc.discarded, 1)                        # второй отрезок — полные 3 часа, до следующей границы не трогаем
        self.tick(e, s, B + 21600 + 5)
        self.assertEqual(fc.discarded, 2)
    def test_running_recording_is_not_touched_between_boundaries(self):
        """Пока запись идёт и граница не пройдена, бот не нажимает ни «включить», ни «выключить» запись."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); B = 1_799_992_800
        self.tick(e, s, B + 100); n = len(fc.toggled)
        for dt in (400, 900, 1800, 3600, 7200, 10000):
            self.tick(e, s, B + dt)
        self.assertEqual(len(fc.toggled), n); self.assertEqual(getattr(fc, 'record_stops', 0), 0)
    def test_foreign_flag_with_dead_recording_is_restored_after_restart(self):
        """В состоянии запись помечена «чужая» (включил другой админ), потом она остановилась: после перезапуска облака бот включает свою."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=555, access_hash=9); fc.recording = True       # видеочат уже идёт, запись включил не бот
        self.tick(e, s, t0); self.assertEqual(len(fc.toggled), 0)
        self.assertTrue(any('другой админ' in l for l in logs))
        fc.recording = False; e.rec_checked.clear()                                  # чужая запись остановлена, облако перезапущено
        self.tick(e, s, t0 + 600)
        self.assertEqual(len(fc.toggled), 1)
        self.assertTrue(any('не идёт — включаю заново' in l for l in logs))
    def test_retry_after_telegram_error_is_our_recording_not_foreign(self):
        """Telegram ответил ошибкой на «включить запись», но запись включилась: повтор не считает её чужой и не нажимает кнопку второй раз."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        fc.toggle_err = errors.RPCError(request=None, message='X', code=500)
        self.tick(e, s, t0)                                       # видеочат создан, «включить запись» вернуло ошибку
        fc.toggle_err = None; fc.recording = True; n = len(fc.toggled)
        self.tick(e, s, t0 + 40)
        self.assertEqual(len(fc.toggled), n)                      # второй раз не нажимали
        self.assertTrue(any('это наша' in l for l in logs)); self.assertFalse(any('другой админ' in l for l in logs))
        self.tick(e, s, t0 + 10800); fc.saved = [msg(51, t0 + 10850)]
        self.tick(e, s, t0 + 11100)
        self.assertEqual([x[1] for x in fc.sent], ['REC'])        # запись этого видеочата выложена, не потеряна как «чужая»
    def test_not_modified_means_recording_already_on(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); rules.simplify(s); t0 = 1_800_000_000
        fc.toggle_err = errors.GroupcallNotModifiedError(request=None)
        self.tick(e, s, t0)
        self.assertTrue(any('уже включена' in l for l in logs))
        fc.toggle_err = None; self.tick(e, s, t0 + 40)
        self.assertEqual(len(fc.toggled), 0)
    def test_manage_creates_and_restarts(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=60); t0 = 1_800_000_000
        self.tick(e, s, t0)                                       # видеочата не было — создан и запись включена
        self.assertEqual(fc.created, 1); self.assertEqual(len(fc.toggled), 1)
        self.tick(e, s, t0 + 1800); self.assertEqual(getattr(fc, 'discarded', 0), 0)   # ещё рано
        self.tick(e, s, t0 + 3600)                                # час прошёл — перезапуск
        self.assertEqual(fc.discarded, 1)
        fc.saved = [msg(21, t0 + 3650)]
        self.tick(e, s, t0 + 3700)                                # создан новый, запись №1 выложена, запись №2 включена
        self.assertEqual(fc.created, 2); self.assertEqual(len(fc.toggled), 2)
        self.assertEqual([x[1] for x in fc.sent], ['REC'])
        self.tick(e, s, t0 + 7300)                                # ещё час: опять перезапуск, запись №2 ждёт
        fc.saved = [msg(21, t0 + 3650), msg(22, t0 + 7350)]
        self.tick(e, s, t0 + 7400)
        self.assertEqual(len(fc.sent), 2); self.assertEqual(fc.created, 3)
    def vc_say(self, e, fc, text, admin=True, sender=77, s=None):
        from telethon.tl.types import UpdateGroupCallMessage, GroupCallMessage, PeerUser, TextWithEntities
        u = UpdateGroupCallMessage(call=fc.call, message=GroupCallMessage(id=1, from_id=PeerUser(sender), date=datetime.now(timezone.utc),
                                   message=TextWithEntities(text=text, entities=[]), from_admin=admin))
        return self.run_(e, e._vc_handler('a', s)(u))
    def test_send_report_command_in_voice_chat_and_in_chat(self):
        """«/сент-репорт» от администратора: отчёт в ответ и строка «ЗАПРОС ПРОВЕРКИ» в журнале; от не-администратора — тишина; не чаще раза в минуту."""
        from telethon.tl.types import UpdateGroupCallMessage, GroupCallMessage, PeerUser, TextWithEntities
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=180); rules.simplify(s); t0 = 1_800_000_000
        self.tick(e, s, t0)
        def say(text, admin=True):
            u = UpdateGroupCallMessage(call=fc.call, message=GroupCallMessage(id=1, from_id=PeerUser(77), date=datetime.now(timezone.utc),
                                       message=TextWithEntities(text=text, entities=[]), from_admin=admin))
            return self.run_(e, e._report_vc_handler('a', s)(u))
        n0 = len(getattr(fc, 'vc_msgs', []))
        say('/сент-репорт')
        self.assertTrue(any('ЗАПРОС ПРОВЕРКИ' in l for l in logs)); self.assertTrue(any('ОТЧЁТ по запросу' in l and 'запись ИДЁТ' in l for l in logs))
        k = len([l for l in logs if 'ЗАПРОС ПРОВЕРКИ' in l])
        say('/sent-report'); self.assertEqual(len([l for l in logs if 'ЗАПРОС ПРОВЕРКИ' in l]), k)      # слишком часто — не повторяем
        clock[0] += 120
        say('/sendreport', admin=False)                                                                  # не администратор — пропущено
        self.assertEqual(len([l for l in logs if 'ЗАПРОС ПРОВЕРКИ' in l]), k)
        say('привет')
        self.assertEqual(len([l for l in logs if 'ЗАПРОС ПРОВЕРКИ' in l]), k)
        # в обычном чате
        class Ev:
            raw_text = '/сент-репорт'; chat_id = -100777; sender_id = 77; id = 5
        fc.admin_ids = {77}; clock[0] += 120
        self.run_(e, e._report_chat_handler('a', s)(Ev()))
        self.assertTrue(any(str(t).startswith('📋 Отчёт') for t in getattr(fc, 'messages', [])), logs[-4:])
        self.assertEqual(len([l for l in logs if 'ЗАПРОС ПРОВЕРКИ' in l]), k + 1)
        fc.admin_ids = set(); clock[0] += 120; n = len(getattr(fc, 'messages', []))
        self.run_(e, e._report_chat_handler('a', s)(Ev()))
        self.assertEqual(len(getattr(fc, 'messages', [])), n)                                                                # не администратор — молчим
    def test_troll_time_toggle_off_keeps_recording_inside_the_window(self):
        """Тумблер Тролль Тайма выключен: время в скрипте остаётся, но аккаунт не выходит из видеочата и запись идёт."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); t0 = 1_800_000_000
        import datetime as _dt
        h = (_dt.datetime.fromtimestamp(t0, _dt.timezone.utc).hour + 3) % 24                         # МСК (tz=3)
        qf, qt = f'{(h - 1) % 24:02d}:00', f'{(h + 1) % 24:02d}:00'                                    # окно, в которое попадает «сейчас»
        s = rscript(manage=True, quietFrom=qf, quietTo=qt, tz=3); s['record']['quietEnabled'] = False
        self.tick(e, s, t0)
        self.assertEqual(len(fc.toggled), 1); self.assertFalse(any('Тролль Тайм' in l for l in logs))
        s2 = rscript(manage=True, quietFrom=qf, quietTo=qt, tz=3)                                     # тумблер включён — окно действует
        e2, logs2 = mk(); E.ACCOUNT_GAP_S = 0; fc2 = RecClient(); self.setup_(e2, fc2)
        self.tick(e2, s2, t0)
        self.assertTrue(any('Тролль Тайм' in l for l in logs2)); self.assertEqual(len(fc2.toggled), 0)
    def test_send_report_allowed_for_script_owners_who_are_not_chat_admins(self):
        """Владелец из списка скрипта (не администратор чата) может прислать /сент-репорт даже в жёстком режиме, где остальные команды выключены."""
        from telethon.tl.types import UpdateGroupCallMessage, GroupCallMessage, PeerUser, TextWithEntities
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; E._now = lambda: 1_800_000_000
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, owners=['7777777']); rules.simplify(s)
        self.assertEqual(s['record']['owners'], ['7777777']); self.assertEqual(s['record']['reportOwners'], ['7777777'])
        self.tick(e, s, 1_800_000_000)
        u = UpdateGroupCallMessage(call=fc.call, message=GroupCallMessage(id=1, from_id=PeerUser(7777777), date=datetime.now(timezone.utc),
                                   message=TextWithEntities(text='/сент-репорт', entities=[]), from_admin=False))
        self.run_(e, e._report_vc_handler('a', s)(u))
        self.assertTrue(any('ЗАПРОС ПРОВЕРКИ' in l for l in logs))
    def test_voice_time_counts_who_sits_in_the_voice_chat(self):
        """Учёт «кто сколько просидел»: раз в минуту список участников видеочата, время идёт тем, кто в нём; хранится по дням."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, tz=0); rules.simplify(s); t0 = 1_800_000_000
        fc.people = [(1001, 'Аня'), (1002, 'Боря')]
        self.tick(e, s, t0)
        for i in range(1, 6):                                                 # 5 минут: Аня и Боря на месте
            clock[0] = t0 + 60 * i; self.tick(e, s, clock[0])
        fc.people = [(1001, 'Аня')]                                           # Боря вышел
        for i in range(6, 11):
            clock[0] = t0 + 60 * i; self.tick(e, s, clock[0])
        vt = e.state['rec|r|-100777']['vt']
        top = rules.vt_top(vt, clock[0], 0, 1)
        self.assertEqual([r['name'] for r in top], ['Аня', 'Боря'])
        self.assertTrue(570 <= top[0]['sec'] <= 600, top)                      # около 10 минут
        self.assertTrue(270 <= top[1]['sec'] <= 360, top)                      # около 5 минут
        self.assertEqual([r['on'] for r in top], [True, False])
        fc.call = None                                                         # видеочата нет — время не идёт и не выдумывается
        before = top[0]['sec']; clock[0] += 3600; self.tick(e, s, clock[0])
        self.assertEqual(rules.vt_top(e.state['rec|r|-100777']['vt'], clock[0], 0, 1)[0]['sec'], before)
    def test_voice_time_week_month_and_pruning(self):
        vt = {}
        base = 1_800_000_000
        for d in range(40):                                                    # 40 дней по минуте у одного человека
            vt = rules.vt_add(vt, {7: 'Лев'}, base + d * 86400, 0)
            vt = rules.vt_add(vt, {7: 'Лев'}, base + d * 86400 + 60, 0)
        self.assertLessEqual(len(vt['days']), rules.VT_KEEP_DAYS)
        now = base + 39 * 86400 + 60
        self.assertEqual(len(rules.vt_top(vt, now, 0, 7)), 1)
        self.assertGreater(rules.vt_top(vt, now, 0, 30)[0]['sec'], rules.vt_top(vt, now, 0, 7)[0]['sec'])
        # долгий разрыв (облако перезапускали) время не выдумывает
        vt = rules.vt_add({}, {1: 'a'}, base, 0); vt = rules.vt_add(vt, {1: 'a'}, base + 1000, 0)
        self.assertEqual(rules.vt_top(vt, base + 1000, 0, 1), [])
    def test_top_command_shows_voice_time_to_everyone(self):
        """«/топ» в чате и в видеочате: любой участник видит, кто сколько просидел; без данных — понятная фраза."""
        from telethon.tl.types import UpdateGroupCallMessage, GroupCallMessage, PeerUser, TextWithEntities
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); self.tick(e, s, clock[0])
        class Ev:
            raw_text = '/топ'; chat_id = -100777; sender_id = 4242; id = 9
        self.run_(e, e._report_chat_handler('a', s)(Ev()))
        self.assertTrue(any('только начался' in str(t) for t in getattr(fc, 'messages', [])), getattr(fc, 'messages', None))
        st = e.state['rec|r|-100777']
        vt = {}
        for dt in (0, 60, 120):
            vt = rules.vt_add(vt, {7: 'Лев', 8: 'Анна'}, clock[0] + dt, 3)
        st['vt'] = vt; clock[0] += 130; fc.messages = []
        self.run_(e, e._report_chat_handler('a', s)(Ev()))
        txt = fc.messages[-1]; self.assertIn('Лев', txt); self.assertIn('Анна', txt); self.assertIn('Кто сколько просидел', txt)
        u = UpdateGroupCallMessage(call=fc.call, message=GroupCallMessage(id=1, from_id=PeerUser(4242), date=datetime.now(timezone.utc),
                                   message=TextWithEntities(text='/top', entities=[]), from_admin=False))
        clock[0] += 60; self.run_(e, e._report_vc_handler('a', s)(u))
        self.assertTrue(any('Топ дня' in x for x in getattr(fc, 'said', [])), getattr(fc, 'said', None))
        self.assertTrue(rules.is_top_text('/Топ@bot')); self.assertFalse(rules.is_top_text('топ'))
    def test_board_stream_is_sent_to_the_call_and_refreshes(self):
        """Табло «кто сколько просидел»: при входе в видеочат идёт видео-поток (экран), по окончании минуты — следующий файл; сбой рисования не мешает зайти."""
        import board
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        s = rscript(join=True, manage=True, boardMode='screen')
        self.assertTrue(s['record']['board']); self.assertEqual(s['record']['boardMode'], 'screen')
        self.tick(e, s, clock[0])
        self.assertTrue(tg.played, logs)
        st = tg.played[0][1]
        self.assertIsNotNone(st.screen); self.assertIsNone(st.camera)
        p0 = st.screen.path
        self.assertTrue(os.path.isfile(p0)); self.assertEqual(os.path.getsize(p0), board.frame_size() * board.N_FRAMES)
        self.assertTrue(any('с табло' in l for l in logs))
        # минута прошла — программа просит продолжить поток: берётся заранее нарисованный файл, а следующий уже рисуется
        key = ('a', '-100777'); self.assertIn(key, e.boards)
        clock[0] += 60
        st2 = self.run_(e, e._board_stream('a', s, '-100777'))
        self.assertNotEqual(st2.screen.path, p0); self.assertTrue(os.path.isfile(st2.screen.path))
        self.assertFalse(os.path.exists(p0))                                              # прежний файл удалён
        # выход из видеочата чистит
        self.run_(e, e._leave_call('a', '-100777'))
        self.assertNotIn(key, e.boards); self.assertNotIn(key, e.board_next)
    def test_board_presses_show_and_falls_back_to_camera(self):
        """Табло не видно: бот просит Telegram показать экран; не помогло за три попытки — переключается на камеру; видно — только пишет в журнал."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        fc.board_shown = False; fc.show_after = 2                                    # Telegram включит показ со второго «нажатия»
        s = rscript(join=True, manage=True, boardMode='screen')
        self.tick(e, s, clock[0])
        for k in range(1, 4):
            clock[0] += 60; self.tick(e, s, clock[0])
        self.assertTrue(any('табло не видно' in l and 'нажимаю' in l for l in logs), logs)
        self.assertTrue(any('табло показывается' in l for l in logs), logs)
        self.assertGreaterEqual(fc.self_edits, 2)
        # экран так и не включается — камера
        e2, logs2 = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc2 = RecClient(); self.setup_(e2, fc2); tg2 = FakeTgc(); e2.tgcs['a'] = tg2
        fc2.board_shown = False; fc2.show_after = 99
        s2 = rscript(join=True, manage=True, boardMode='screen')
        self.tick(e2, s2, clock[0])
        n = len(tg2.played)
        for k in range(1, 5):
            clock[0] += 60; self.tick(e2, s2, clock[0])
        self.assertTrue(any('показываю табло через камеру' in l for l in logs2), logs2)
        self.assertEqual(e2.board_mode.get(('a', '-100777')), 'camera')
        self.assertGreater(len(tg2.played), n)
        self.assertIsNotNone(tg2.played[-1][1].camera); self.assertIsNone(tg2.played[-1][1].screen)
        # отчёт знает про табло
        txt = self.run_(e2, e2._report_lines('a', s2))
        self.assertTrue(any('табло' in x for x in txt), txt)
    def test_companion_only_sits_in_the_call(self):
        """Второй аккаунт-«попутчик»: заходит в видеочат молча и больше ничего не делает — не создаёт видеочат, не включает запись, не отвечает на команды."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        s = rscript(companion=True, join=True, manage=True, board=True); rules.simplify(s)
        r = s['record']
        self.assertTrue(r['companion']); self.assertFalse(r['board'])
        self.tick(e, s, 1_800_000_000)                                       # видеочата нет — попутчик его не создаёт
        self.assertIsNone(fc.call); self.assertEqual(getattr(fc, 'created', 0), 0); self.assertEqual(tg.played, [])
        fc.call = InputGroupCall(id=5, access_hash=9); fc.recording = True
        self.tick(e, s, 1_800_000_060)
        self.assertEqual(len(tg.played), 1); self.assertIsNone(tg.played[0][1].screen); self.assertIsNone(tg.played[0][1].camera)
        self.assertEqual(fc.toggled, []); self.assertEqual(getattr(fc, 'record_stops', 0), 0)
        self.assertEqual(e.rec_calls, {})
        fc.call = None; self.tick(e, s, 1_800_000_120)                       # видеочат закончился — выходит
        self.assertEqual(len(tg.left), 1)
    def test_board_is_camera_by_default(self):
        """По умолчанию табло идёт как камера: оно сразу на главной плитке участника, а не за значком демонстрации экрана."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        s = rscript(join=True, manage=True)
        self.assertEqual(s['record']['boardMode'], 'camera')
        fc.shown_kind = 'camera'
        self.tick(e, s, clock[0])
        st = tg.played[0][1]
        self.assertIsNotNone(st.camera); self.assertIsNone(st.screen)
    def test_board_failure_joins_without_picture(self):
        import board
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        orig = board.write_video; board.write_video = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('нет шрифта'))
        try:
            s = rscript(join=True, manage=True); self.tick(e, s, 1_800_000_000)
        finally:
            board.write_video = orig
        self.assertTrue(tg.played); self.assertIsNone(tg.played[0][1].screen)             # зашли без видео
        self.assertTrue(any('табло для видеочата не собралось' in l for l in logs))
    def test_board_off_by_script(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        s = rscript(join=True, manage=True, board=False); self.tick(e, s, 1_800_000_000)
        self.assertTrue(tg.played); self.assertIsNone(tg.played[0][1].screen); self.assertFalse(e.boards)
    def test_board_renders_odd_data(self):
        import board
        for data in ({'now': 1_800_000_000, 'tz': 3, 'rows': [], 'rec': {}},
                     {'now': 1_800_000_000.37, 'tz': 1, 'rows': [], 'rec': {'on': True, 'started': 1_799_996_000.5, 'restart_min': 180, 'end': 1_800_003_600.9}},   # время дробное, как у time.time()
                     {'now': 1_800_000_000, 'tz': -5, 'online': 99, 'day_total': 500,
                      'rows': [{'id': 'x', 'name': 'Очень-очень длинное имя участника, которое не влезет в строку', 'sec': 10**6, 'on': True}] * 10,
                      'week': [('имя', 0)] * 9, 'month': [], 'rec': {'on': False, 'started': 1, 'restart_min': 0}}):
            b = board.render_base(data); im = board.render_frame(b, data, 59)
            self.assertEqual(im.size, (board.W, board.H)); self.assertEqual(len(board.i420(im)), board.frame_size())
    def test_report_text_recognized(self):
        for t in ('/сент-репорт', '/sent-report', '/sendreport', '/report@bot', '/сент репорт', '/отчёт'):
            self.assertTrue(rules.is_report_text(t), t)
        for t in ('сент-репорт', 'отчёт', '/reportx', '/mute'):
            self.assertFalse(rules.is_report_text(t), t)
    def test_voice_chat_mute_commands(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True); t0 = 1_800_000_000
        self.tick(e, s, t0)                                       # видеочат создан, запись идёт
        uid = 4242424
        self.vc_say(e, fc, '/mute 4242424 5 часов за спам', s=s)
        self.assertEqual(fc.edits[-1], (uid, True))
        self.assertTrue(any('микрофон отключён на 5 ч.' in x for x in fc.said))
        self.assertEqual(e.state['rec|r|-100777']['vm'][str(uid)]['until'], t0 + 18000)
        n = len(fc.edits); clock[0] = t0 + 60; self.tick(e, s, t0 + 60)     # каждую проверку подтверждаем заново
        self.assertEqual(fc.edits[n:], [(uid, True)])
        # перезапуск видеочата: в новом отключение подтверждается, а не теряется
        self.tick(e, s, t0 + 10800 + 5); fc.edits.clear()
        self.tick(e, s, t0 + 10800 + 65)
        self.assertEqual(fc.created, 2)
        self.assertIn((uid, True), fc.edits)                       # в новом видеочате человек снова без микрофона
    def test_voice_chat_mute_expiry_and_unmute(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0); t0 = 1_800_000_000
        self.tick(e, s, t0)
        self.vc_say(e, fc, 'мут 5555555 полчаса', s=s)
        self.assertEqual(fc.edits[-1], (5555555, True))
        clock[0] = t0 + 1900; self.tick(e, s, t0 + 1900)          # срок вышел — микрофон снова можно включить
        self.assertEqual(fc.edits[-1], (5555555, False)); self.assertNotIn('5555555', e.state['rec|r|-100777']['vm'])
        self.vc_say(e, fc, '/mute 6666666 1д', s=s); self.assertEqual(fc.edits[-1], (6666666, True))
        self.vc_say(e, fc, '/unmute 6666666', s=s); self.assertEqual(fc.edits[-1], (6666666, False))
        self.assertEqual(e.state['rec|r|-100777']['vm'], {})
    def test_voice_chat_commands_guards(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0); self.tick(e, s, 1_800_000_000)
        self.vc_say(e, fc, '/mute 4242424 30', admin=False, s=s)             # не администратор — игнор
        self.vc_say(e, fc, '/mute 4242424 30', sender=1, s=s)                # от самого аккаунта — игнор
        self.vc_say(e, fc, 'мут', s=s); self.vc_say(e, fc, 'это мут всем', s=s)   # болтовня без цели
        self.vc_say(e, fc, '/mute 77 30', s=s)                              # админ самого себя не отключает (sender=77)
        self.assertFalse(getattr(fc, 'edits', []))
        self.vc_say(e, fc, '/mute @ghost 30', s=s); self.assertTrue(any('Не нашёл' in x for x in fc.said))
        self.vc_say(e, fc, '/mute 4242424 абв', s=s); self.assertTrue(any('Не понял срок' in x for x in fc.said))
        self.vc_say(e, fc, '/mute 4242424 15', s=s); self.assertEqual(fc.edits[-1], (4242424, True))
        self.vc_say(e, fc, '/mutes', s=s); self.assertTrue(any('ещё 15 мин.' in x for x in fc.said))
    def test_voice_chat_who_and_mute_by_number(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0); t0 = 1_800_000_000
        fc.people = [(1001, 'Вася'), (1002, 'Петя Иванов'), (1003, 'Маша'), (1, 'Сам аккаунт')]; fc.muted_ids = {1003}
        self.tick(e, s, t0)
        self.vc_say(e, fc, '/mute 2 30', s=s)                                  # списка ещё не было
        self.assertTrue(any('Сначала напишите /who' in x for x in fc.said)); self.assertFalse(getattr(fc, 'edits', []))
        self.vc_say(e, fc, '/who', s=s)
        txt = ' | '.join(fc.said)
        self.assertIn('1 Вася', txt); self.assertIn('2 Петя Иванов', txt); self.assertIn('3 Маша 🔇', txt)
        self.assertNotIn('Сам аккаунт', txt)                                   # служебный аккаунт в списке не показываем
        self.vc_say(e, fc, '/mute 2 2 часа', s=s)
        self.assertEqual(fc.edits[-1], (1002, True))
        self.assertEqual(e.state['rec|r|-100777']['vm']['1002']['until'], t0 + 7200)
        self.assertTrue(any('Петя Иванов: микрофон отключён на 2 ч.' in x for x in fc.said))
        self.vc_say(e, fc, '/unmute 2', s=s); self.assertEqual(fc.edits[-1], (1002, False))
        self.vc_say(e, fc, '/mute 9 30', s=s); self.assertTrue(any('Нет номера 9' in x for x in fc.said))
        clock[0] = t0 + 600; self.vc_say(e, fc, '/mute 1 15', s=s); self.assertEqual(fc.edits[-1], (1001, True))
        clock[0] = t0 + 1000; self.vc_say(e, fc, '/mute 1 15', s=s)      # список старше 15 минут — просим обновить
        self.assertTrue(any('Сначала напишите /who' in x for x in fc.said[-2:]))
        rest = {k: {x: y for x, y in v.items() if x != 'vt'} for k, v in e.state.items()}      # имена для табло «кто сколько просидел» лежат только в учёте vt
        self.assertNotIn('Маша', str(rest)); self.assertNotIn('Петя', str(rest))   # список /who на диск не пишется: только имя того, кого заглушили
    def test_bio_version(self):
        e, logs = mk(); fc = RecClient(); self.setup_(e, fc)
        fc.about = 'Служебный аккаунт: запись видеочата. Не отвечаю, это автомат.'
        self.run_(e, e._sync_bio(fc, 'a'))
        self.assertEqual(fc.about, 'Служебный аккаунт: запись видеочата. Не отвечаю, это автомат. v' + E.VERSION)
        self.assertLessEqual(len(fc.about), 70)
        self.run_(e, e._sync_bio(fc, 'a')); self.assertEqual(fc.about_sets, 1)          # то же самое — второй раз не пишем
        fc.about = 'Служебный аккаунт: запись видеочата. Не отвечаю, это автомат. v0.9.1'
        self.run_(e, e._sync_bio(fc, 'a')); self.assertTrue(fc.about.endswith('v' + E.VERSION)); self.assertNotIn('0.9.1', fc.about)
        fc.about = ''; n = fc.about_sets
        self.run_(e, e._sync_bio(fc, 'a')); self.assertEqual(fc.about_sets, n)          # пустое описание не придумываем
    def test_recording_watchdog_restarts_when_telegram_stops_it(self):
        """Запись Telegram остановилась сама (файлы по 7 секунд вместо 3 часов) — бот замечает и включает её снова."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0, timer=True); t0 = 1_800_000_000
        self.tick(e, s, t0); self.assertEqual(len(fc.toggled), 1)
        self.tick(e, s, t0 + 60); self.assertEqual(len(fc.toggled), 1)                    # запись идёт — не трогаем
        fc.recording = False                                                              # Telegram остановил запись
        self.tick(e, s, t0 + 70); self.assertEqual(len(fc.toggled), 2)
        self.assertTrue(any('остановилась сама' in l and 'включаю снова (раз 1)' in l for l in logs), logs)
        fc.recording = False; self.tick(e, s, t0 + 80); self.assertEqual(len(fc.toggled), 2)      # прошло меньше 45 секунд с последнего включения — подождём
        self.tick(e, s, t0 + 130); self.assertEqual(len(fc.toggled), 3)
        for k in range(2, 9):                                                             # останавливается снова и снова
            fc.recording = False; self.tick(e, s, t0 + 130 + 100 * k)
        self.assertEqual(len(fc.toggled), 6)                                              # не больше 5 перезапусков
        self.assertTrue(any('останавливается сама слишком часто' in l for l in logs))
    def test_title_timer_is_switched_off_if_recording_dies_after_title_changes(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0, timer=True); t0 = 1_800_000_000
        self.tick(e, s, t0); self.tick(e, s, t0 + 60)
        for k in (1, 2):
            fc.recording = False; self.tick(e, s, t0 + 60 + 100 * k)
        self.assertTrue(any('счётчик времени в названии для этого видеочата выключаю' in l for l in logs), logs)
        n = len(getattr(fc, 'titles', [])); self.tick(e, s, t0 + 600); self.tick(e, s, t0 + 700)
        self.assertEqual(len(getattr(fc, 'titles', [])), n)                              # дальше название не меняем
    def test_long_run_with_restart_delivers_every_segment_once(self):
        """Сквозная проверка на 9,5 часов: перезапуск видеочата каждые 3 часа, посреди первого отрезка аккаунт перезапускают
        (запись Telegram из-за этого останавливается и выкладывается отдельной частью). Каждый отрезок выложен целиком и один раз."""
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; E.RESTART_PAUSE_S = 0; E.FIRST_DELIVERY_S = 240           # боевое значение: ждём конец пачки файлов
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=180, timer=False, waitMin=30)
        t0 = 1_799_992_800; clk = [t0]; E._now = lambda: clk[0]
        ids = iter(range(100, 200)); pending = []; last_disc = 0; restarted = False
        for t in range(t0, t0 + int(9.5 * 3600), 60):
            clk[0] = t
            if not restarted and t >= t0 + 100 * 60:                          # перезапуск облака на 100-й минуте
                restarted = True
                fc.recording = False
                i_ = next(ids); m = msg(i_, t + 150, media=f'M{i_}'); m.file = type('F', (), {'duration': 100 * 60 - 20})(); pending.append(m)     # Telegram выложил то, что успел
                st = e.state; e = mk()[0]; e.state = st; self.setup_(e, fc)
                for entry in list(e.state.values()): pass
            for m in [x for x in pending if x.date.timestamp() <= t]:
                fc.saved.append(m); pending.remove(m)
            before = fc.discarded if hasattr(fc, 'discarded') else 0
            self.tick(e, s, t)
            if getattr(fc, 'discarded', 0) > last_disc:                       # видеочат завершён — Telegram пришлёт файл через 150 с
                last_disc = fc.discarded
                i_ = next(ids); m = msg(i_, t + 150, media=f'M{i_}'); m.file = type('F', (), {'duration': 3 * 3600 - 15})(); pending.append(m)
        caps = [x[2] for x in fc.sent]
        starts = [c.split('Начало: ')[1].split(' МСК')[0] for c in caps]
        self.assertEqual(len(caps), 4, caps)                                  # отрезок 1: две части (до и после перезапуска), отрезки 2 и 3: по файлу
        self.assertEqual(len(set(x[1] for x in fc.sent)), 4)                  # ни один файл не выложен дважды
        self.assertEqual(len(set(starts)), 3, starts)                         # три разных отрезка
        self.assertIn('Часть 1 из 2', caps[0]); self.assertIn('Часть 2 из 2', caps[1])
        self.assertFalse(any('не появилась' in l for l in logs))
    def test_profile_is_not_touched_without_panel_settings(self):
        """Старого «стандартного оформления» больше нет: пока в панели ничего не задано, имя, описание и аватарка не меняются."""
        e, logs = mk(); fc = RecClient(); self.setup_(e, fc); fc.about = 'моё описание'; fc.first_name = 'Моё имя'
        self.run_(e, e._apply_profile(fc, 'a'))
        self.assertEqual((fc.first_name, fc.about, getattr(fc, 'photos', 0), getattr(fc, 'profile_calls', [])), ('Моё имя', 'моё описание', 0, []))
        self.run_(e, e.apply_profiles(['a'], None))
        self.assertEqual((fc.first_name, fc.about, getattr(fc, 'photos', 0)), ('Моё имя', 'моё описание', 0))
    def test_profile_from_panel_applies_to_all_accounts(self):
        import base64
        e, logs = mk(); fc = RecClient(); self.setup_(e, fc); fc.about = 'старое'
        jpg = b'\xff\xd8\xff' + b'\x01' * 500
        prof = {'name': 'Мой бот', 'about': 'Я автомат', 'showVer': True, 'avatar': base64.b64encode(jpg).decode()}
        self.run_(e, e.apply_profiles(['a'], prof))
        self.assertEqual(fc.first_name, 'Мой бот'); self.assertTrue(fc.about.startswith('Я автомат') and 'v' in fc.about and len(fc.about) <= 70, fc.about)
        self.assertEqual(fc.photos, 1); self.assertEqual(fc.uploaded[-1], jpg)
        n = len(fc.profile_calls); self.run_(e, e.apply_profiles(['a'], prof))                  # то же самое второй раз — ничего не меняем
        self.assertEqual((len(fc.profile_calls), fc.photos), (n, 1))
        prof2 = dict(prof, showVer=False, about='Без версии', avatar=base64.b64encode(jpg + b'2').decode())
        self.run_(e, e.apply_profiles(['a'], prof2))
        self.assertEqual(fc.about, 'Без версии'); self.assertEqual(fc.photos, 2)                 # новая аватарка поставлена
        bad = dict(prof, avatar='AAAA')                                                          # не JPEG — аватарку не трогаем, остальное ставим
        self.run_(e, e.apply_profiles(['a'], dict(bad, name='Ещё')))
        self.assertEqual(fc.first_name, 'Ещё')
        self.run_(e, e.apply_profiles(['a'], None))                                               # в панели оформление убрали — профиль больше не трогаем
        self.assertEqual(fc.first_name, 'Ещё')
    def test_continuous_audio_recording_is_delivered(self):
        """Своя сплошная запись звука (с паузами): включается при заходе в видеочат и выкладывается после записи Telegram."""
        import shutil, os, tempfile
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        tmp = tempfile.mkdtemp(); E.store.DIR = tmp
        saved_which = shutil.which; shutil.which = lambda n, *a, **k: '/usr/bin/ffmpeg'
        try:
            fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
            s = rscript(join=True, manage=True, restartMin=60); t0 = 1_800_000_000
            E._now = lambda: t0
            self.tick(e, s, t0)
            self.assertEqual(len(tg.recorded), 1); path = tg.recorded[0][1].split()[-1]
            self.assertTrue(path.endswith('.mp3') and 'libmp3lame' in tg.recorded[0][1] and '-ac 2' in tg.recorded[0][1])
            with open(path, 'wb') as f: f.write(b'x' * 100000)            # ffmpeg «записал» файл
            E._now = lambda: t0 + 3600
            self.tick(e, s, t0 + 3600)                                     # час прошёл: видеочат завершён, аккаунт вышел
            self.assertEqual(tg.left[0], -100777)
            self.tick(e, s, t0 + 3600 + 100); self.assertEqual(fc.sent, [])      # части Telegram ещё могут прийти — ждём 5 минут
            self.tick(e, s, t0 + 3600 + 320)
            audio = [x for x in fc.sent if x[1] == path]
            self.assertEqual(len(audio), 1, fc.sent)
            self.assertIn('Сплошная запись звука', audio[0][2]); self.assertFalse(os.path.exists(path))
            n = len(fc.sent); self.tick(e, s, t0 + 3600 + 400); self.assertEqual(len(fc.sent), n)   # второй раз не выкладываем
        finally:
            shutil.which = saved_which
    def test_bio_text(self):
        self.assertIsNone(rules.bio_with_version('', '1.0.0'))
        self.assertEqual(rules.bio_with_version('Привет v1.2.3', '2.0.0'), 'Привет v2.0.0')
        long = rules.bio_with_version('а' * 100, '1.15.0')
        self.assertLessEqual(len(long), 70); self.assertTrue(long.endswith('… v1.15.0'))
        self.assertLessEqual(len(rules.bio_with_version('б' * 130, '1.15.0', 140)), 140)
    def test_voice_chat_who_messages_fit_telegram_limit(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0)
        fc.people = [(2000 + i, 'Очень длинное имя номер %d' % i) for i in range(45)]
        self.tick(e, s, 1_800_000_000); self.vc_say(e, fc, '/who', s=s)
        self.assertTrue(fc.said); self.assertTrue(all(len(x) <= 128 for x in fc.said), [len(x) for x in fc.said])
        self.assertTrue(any('1 Очень' in x for x in fc.said)); self.assertTrue(any(x.startswith('👥 В видеочате 45') for x in fc.said))
        self.assertTrue(any('получена команда' in l for l in logs))
    def test_voice_chat_commands_work_without_our_recording(self):
        # запись ведёт не наш аккаунт (cur пусто) — команды всё равно принимаются
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0); self.tick(e, s, 1_800_000_000)
        e.state['rec|r|-100777']['cur'] = {}                                   # как если бы запись шла не от нас
        fc.people = [(1001, 'Вася')]
        self.vc_say(e, fc, '/who', s=s)
        self.assertTrue(any('1 Вася' in x for x in fc.said))
    def test_voice_chat_non_admin_flag_falls_back_to_chat_admin_check(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0); self.tick(e, s, 1_800_000_000)
        fc.people = [(1001, 'Вася')]; fc.admin_ids = {77}
        self.vc_say(e, fc, '/who', admin=False, sender=77, s=s)                # Telegram не отметил, но это администратор чата
        self.assertTrue(any('1 Вася' in x for x in fc.said))
        n = len(fc.said); self.vc_say(e, fc, '/who', admin=False, sender=88, s=s)   # обычный участник — игнор
        self.assertEqual(len(fc.said), n); self.assertTrue(any('не от администратора чата' in l for l in logs))
    def test_voice_chat_owner_without_admin_rights(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0, owners=['424242', 'мусор', '12', 424242]); self.tick(e, s, 1_800_000_000)
        self.assertEqual(s['record']['owners'], ['424242'])                       # мусор и дубли отброшены
        fc.people = [(1001, 'Вася')]; fc.admin_ids = set()
        self.vc_say(e, fc, '/who', admin=False, sender=424242, s=s)               # владелец: не админ ни в Telegram, ни в чате
        self.assertTrue(any('1 Вася' in x for x in fc.said))
        n = len(fc.said); self.vc_say(e, fc, '/who', admin=False, sender=555555, s=s); self.assertEqual(len(fc.said), n)
    def test_voice_chat_owner_is_unmuted_at_once(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0, owners=['424242']); self.tick(e, s, 1_800_000_000)
        from telethon.tl.types import UpdateGroupCallParticipants, GroupCallParticipant, PeerUser
        def upd(uid, muted=True, can_self=False, left=False):
            return UpdateGroupCallParticipants(call=fc.call, participants=[GroupCallParticipant(peer=PeerUser(uid), date=datetime.now(timezone.utc), source=1, muted=muted,
                                               can_self_unmute=can_self, left=left)], version=1)
        h = e._vc_owner_unmute_handler('a', s)
        self.run_(e, h(upd(424242)))                                           # владельца заглушили — возвращаем
        self.assertEqual(fc.edits[-1], (424242, False)); self.assertTrue(any('владельца проекта заглушили' in l for l in logs))
        n = len(fc.edits)
        self.run_(e, h(upd(424242, can_self=True)))                            # сам выключил микрофон — не трогаем
        self.run_(e, h(upd(424242, muted=False))); self.run_(e, h(upd(555555)))   # не заглушён / не владелец
        self.assertEqual(len(fc.edits), n)
        fc.people = []; self.vc_say(e, fc, '/mute 424242 30', s=s)               # владельца командой заглушить нельзя
        self.assertTrue(any('Владельца проекта заглушить нельзя' in x for x in fc.said)); self.assertEqual(len(fc.edits), n)
    def test_recording_caption_has_dates_and_timezone(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(tz=5); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, s, t0)
        fc.call = None; self.tick(e, s, t0 + 3600); fc.saved = [msg(11, t0 + 3700)]; self.tick(e, s, t0 + 3800)
        cap = fc.sent[0][2]
        self.assertIn('Начало: 15.01.2027 13:00 UTC+5', cap); self.assertIn('Конец: 15.01.2027 14:00 UTC+5', cap)
    def test_manual_end_notifies_channel_and_starts_new_call(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0); t0 = 1_800_000_000
        self.tick(e, s, t0); self.assertEqual(fc.created, 1)
        fc.call = None                                                         # кто-то завершил видеочат вручную
        fc.messages = []
        self.tick(e, s, t0 + 600)
        self.assertEqual(fc.created, 2)                                        # сразу начат новый
        notes = [m for m in getattr(fc, 'messages', []) if '👋' not in m and 'вручную' in m]
        self.assertEqual(len(notes), 1); self.assertIn('не по таймеру', notes[0]); self.assertIn('Начинаю новый видеочат', notes[0])
        fc.saved = [msg(31, t0 + 700)]; self.tick(e, s, t0 + 800)
        self.assertIn('завершён вручную, не по таймеру', fc.sent[-1][2])         # запись помечена
    def test_own_restart_is_not_manual_end(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=60); t0 = 1_800_000_000
        fc.messages = []; self.tick(e, s, t0); self.tick(e, s, t0 + 3600)
        self.assertFalse([m for m in fc.messages if 'вручную' in m])
    def test_quiet_hours(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        # 1_800_000_000 = 11:00 МСК; Тролль Тайм 10:30–12:00
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0, quietFrom='10:30', quietTo='12:00'); t0 = 1_800_000_000
        self.tick(e, s, t0); self.assertEqual(getattr(fc, 'created', 0), 0)    # Тролль Тайм: видеочат не создаём
        self.tick(e, s, t0 + 60); self.assertFalse(fc.toggled)
        t_after = t0 + 3600                                                    # 12:00 — окно кончилось
        self.tick(e, s, t_after); self.assertEqual(fc.created, 1); self.assertEqual(len(fc.toggled), 1)
    def test_troll_time_stops_recording_and_leaves(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg; t0 = 1_800_000_000          # 11:00 МСК
        s = rscript(manage=True, join=True, restartMin=0, quietFrom='11:30', quietTo='12:00')
        self.tick(e, s, t0); self.assertEqual(fc.created, 1); self.assertEqual(len(tg.played), 1)
        self.tick(e, s, t0 + 2000)                                             # 11:33 — Тролль Тайм
        self.assertEqual(getattr(fc, 'record_stops', 0), 1)                    # запись остановлена
        self.assertEqual(getattr(fc, 'discarded', 0), 0)                       # видеочат для людей остаётся
        self.assertEqual(tg.left, [-100777])                                   # аккаунт вышел
        n = len(fc.toggled); self.tick(e, s, t0 + 2100); self.assertEqual((len(fc.toggled), len(tg.played)), (n, 1))   # в Тролль Тайм ничего не включает
        fc.saved = [msg(41, t0 + 2150)]; self.tick(e, s, t0 + 2200)
        self.assertIn('Тролль Тайм', fc.sent[-1][2])                           # запись выложена с пометкой
        self.tick(e, s, t0 + 4000)                                             # 12:06 — окно кончилось: зашёл и включил запись в том же видеочате
        self.assertEqual(fc.created, 1); self.assertEqual(len(fc.toggled), n + 1); self.assertEqual(len(tg.played), 2)
    def test_rejoin_when_kicked_or_other_device(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg; s = rscript(join=True, manage=True, restartMin=0); t0 = 1_800_000_000
        self.tick(e, s, t0); self.assertEqual(len(tg.played), 1)
        self.tick(e, s, t0 + 60); self.assertEqual(len(tg.played), 1)           # всё в порядке — не перезаходим
        fc.my_source = 222                                                     # зашли с телефона: source сменился
        self.tick(e, s, t0 + 120); self.assertEqual(len(tg.played), 2)
        self.assertTrue(any('зашли с другого устройства' in l for l in logs))
        fc.self_absent = True                                                  # аккаунта нет среди участников
        self.tick(e, s, t0 + 180); self.assertEqual(len(tg.played), 3)
    def test_reload_word_from_any_participant(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0); self.tick(e, s, 1_800_000_000)
        self.assertEqual(fc.created, 1)
        self.vc_say(e, fc, 'перезагрузить', admin=False, sender=9999999, s=s)   # обычный участник
        self.assertEqual(fc.discarded, 1); self.assertEqual(fc.created, 2)     # видеочат завершён и начат заново
        self.assertTrue(any('Перезагружаю' in x for x in fc.said))
        self.vc_say(e, fc, 'reloaded', admin=False, sender=9999998, s=s)      # слишком рано — отказ
        self.assertEqual(fc.created, 2); self.assertTrue(any('только что перезагружали' in x for x in fc.said))
        clock[0] += 400; self.vc_say(e, fc, 'Reload', admin=False, sender=9999997, s=s); self.assertEqual(fc.created, 3)
    def test_reload_word_off_and_unmanaged(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=0, reloadCmd=False); self.tick(e, s, 1_800_000_000)
        self.vc_say(e, fc, 'перезагрузить', admin=False, sender=9999999, s=s); self.assertEqual(getattr(fc, 'discarded', 0), 0)
    def test_voice_chat_who_command_words(self):
        P = rules.parse_vc_command
        self.assertEqual(P('/who'), {'cmd': 'who'}); self.assertEqual(P('/кто'), {'cmd': 'who'}); self.assertIsNone(P('кто'))
        self.assertEqual(P('/mute 3 2 часа')['target'], '3'); self.assertEqual(P('/unmute 12'), {'cmd': 'unmute', 'target': '12'})
        self.assertEqual(P('/mute 4242424 30')['target'], '4242424')
    def test_voice_chat_mute_person_not_in_call_yet(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0; clock = [1_800_000_000]; E._now = lambda: clock[0]
        fc = RecClient(); fc.absent = 3333333; self.setup_(e, fc); s = rscript(manage=True, restartMin=0); self.tick(e, s, 1_800_000_000)
        self.vc_say(e, fc, '/mute 3333333 30', s=s)
        self.assertTrue(any('как только человек зайдёт' in x for x in fc.said))
        self.assertIn('3333333', e.state['rec|r|-100777']['vm'])        # запомнено
        fc.absent = None; self.tick(e, s, 1_800_000_060)                # зашёл — отключаем
        self.assertEqual(fc.edits[-1], (3333333, True))
    def test_title_timer(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(manage=True, restartMin=180); t0 = 1_799_992_800
        self.tick(e, s, t0)                                       # создан: в названии «идёт 0:00»
        self.assertEqual(fc.titles, ['⏳ До перезапуска 3:00'])
        self.tick(e, s, t0 + 30); self.assertEqual(len(fc.titles), 1)       # то же самое — второй раз не пишем
        self.tick(e, s, t0 + 3700)
        self.assertEqual(fc.titles[-1], '⏳ До перезапуска 1:59')
        n = len(fc.titles); self.tick(e, s, t0 + 3710); self.assertEqual(len(fc.titles), n)   # не чаще раза в минуту
    def test_title_timer_keeps_own_title(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); self.tick(e, rscript(manage=True, title='Эфир'), 1_799_992_800)
        self.assertEqual(fc.titles, ['⏳ До перезапуска 3:00 · Эфир'])
    def test_title_timer_off_and_failure(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); t0 = 1_800_000_000
        self.tick(e, rscript(manage=True, timer=False), t0); self.assertFalse(getattr(fc, 'titles', []))
        e2, logs2 = mk(); fc2 = RecClient(); self.setup_(e2, fc2)
        async def boom(req, _o=fc2.__call__):
            if type(req).__name__ == 'EditGroupCallTitleRequest': raise RuntimeError('нет')
            return await _o(req)
        class W:
            def __getattr__(self, k): return getattr(fc2, k)
            async def __call__(self, req): return await boom(req)
        e2.clients['a'] = W()
        self.tick(e2, rscript(manage=True), t0)                   # сбой названия не ломает запись
        self.assertEqual(len(fc2.toggled), 1); self.assertTrue(any('название видеочата' in l for l in logs2))
    def test_restart_starts_new_call_in_same_tick(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        s = rscript(join=True, manage=True, restartMin=60); t0 = 1_800_000_000
        self.tick(e, s, t0)
        self.assertEqual((fc.created, len(fc.toggled), len(tg.played)), (1, 1, 1))
        self.tick(e, s, t0 + 3600)                                # час прошёл: старый завершён, новый создан сразу
        self.assertEqual((fc.discarded, fc.created), (1, 2))
        self.assertEqual(len(fc.toggled), 2)                      # запись нового включена в этот же проход
        self.assertEqual(len(tg.played), 2)                       # аккаунт зашёл в новый
    def test_restart_with_stale_old_call(self):
        # Telegram после завершения какое-то время всё ещё показывает старый видеочат: к нему не лезем и новый всё равно появляется
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); fc.stale_reads = 6; self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        s = rscript(join=True, manage=True, restartMin=60); t0 = 1_800_000_000
        self.tick(e, s, t0)
        self.tick(e, s, t0 + 3600)
        self.assertEqual(fc.created, 2); self.assertEqual(len(fc.toggled), 2)
        self.assertFalse(any('управлять видеочатом нельзя' in l for l in logs))
        self.assertEqual(len(e.state['rec|r|-100777']['pend']), 1)
    def test_join_silently_and_leave(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        s = rscript(join=True, manage=True, restartMin=60); t0 = 1_800_000_000
        self.tick(e, s, t0)                                       # видеочата нет — создан, аккаунт зашёл
        self.assertEqual(len(tg.played), 1); self.assertEqual(tg.played[0][0], -100777)
        self.assertFalse(tg.played[0][2].auto_start)              # сам видеочат при заходе не создаём — это делает управление
        self.tick(e, s, t0 + 60); self.assertEqual(len(tg.played), 1)       # второй раз не заходит
        self.tick(e, s, t0 + 3600)                                # час прошёл: вышли, видеочат завершён
        self.assertEqual(tg.left, [-100777])
        self.tick(e, s, t0 + 3660)                                # новый видеочат — снова зашли
        self.assertEqual(len(tg.played), 2)
    def test_join_off_by_default(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); e.tgcs['a'] = tg
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, rscript(), 1_800_000_000)
        self.assertEqual(tg.played, [])
    def test_join_failure_gives_up_after_three(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); tg = FakeTgc(); tg.fail = RuntimeError('нет'); e.tgcs['a'] = tg
        s = rscript(join=True); fc.call = InputGroupCall(id=5, access_hash=9)
        clk = [1_800_000_000]; E._now = lambda: clk[0]
        for i in range(5): clk[0] = 1_800_000_000 + i * 60; self.tick(e, s, clk[0])
        self.assertEqual(e.join_fail[('r', '-100777')], 3)        # дальше не долбим
        self.assertTrue(any('следующая попытка через 5 минут' in l for l in logs)); self.assertEqual(len(fc.toggled), 1)   # запись при этом идёт
        tg.fail = None; clk[0] = 1_800_000_000 + 4 * 60 + 400                                   # через 5 минут пробуем снова — и заходим
        self.tick(e, s, clk[0])
        self.assertEqual(len(tg.played), 1); self.assertNotIn(('r', '-100777'), e.join_fail)
    def test_silence_stream_is_valid(self):
        e, logs = mk(); import os
        st = e._silence_stream(); p = st.microphone.path
        self.assertTrue(os.path.isfile(p)); self.assertEqual(os.path.getsize(p), e.SILENCE_RATE * 2 * e.SILENCE_SECONDS)
        self.assertEqual(open(p, 'rb').read(64), bytes(64))
    def test_no_manage_does_not_create(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); self.setup_(e, fc); s = rscript(); self.tick(e, s, 1_800_000_000)
        self.assertEqual(getattr(fc, 'created', 0), 0)
    def test_resolve_link(self):
        e, logs = mk(); fc = RecClient(); e.clients['a'] = fc; e.locks['a'] = [asyncio.Lock(), 0.0]
        fc.ents['name_chat'] = fc.ents[-100777]
        r = self.run_(e, e.resolve_link('a', 'https://t.me/name_chat'))
        self.assertEqual(r[1], 'Наш чат')
        for bad in ('https://example.com/x', 'привет', ''):
            with self.assertRaises(RuntimeError): self.run_(e, e.resolve_link('a', bad))
        fc.invite = types.SimpleNamespace()                       # аккаунт не состоит в чате по приглашению
        with self.assertRaises(RuntimeError) as cm: self.run_(e, e.resolve_link('a', 'https://t.me/+AbCdEfGhIjKl'))
        self.assertIn('никуда не вступает', str(cm.exception))
        fc.ents['name_user'] = User(id=777777, is_self=False)
        with self.assertRaises(RuntimeError): self.run_(e, e.resolve_link('a', '@name_user'))
    def test_private_target_refused(self):
        e, logs = mk(); E.ACCOUNT_GAP_S = 0
        fc = RecClient(); fc.ents[-100888] = User(id=5555555, is_self=False); self.setup_(e, fc); s = rscript(); t0 = 1_800_000_000
        fc.call = InputGroupCall(id=5, access_hash=9); self.tick(e, s, t0)
        fc.call = None; fc.saved = [msg(2, t0 + 10)]; self.tick(e, s, t0 + 100)
        self.assertEqual(fc.sent, [])                              # целью не может быть человек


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


class RightsTests(unittest.TestCase):
    def _rights(self, perm, boom=False):
        class P:
            def __init__(self, **kw): self.__dict__.update(kw)
        class C:
            async def get_permissions(self, chat, who):
                if boom: raise RuntimeError('нет связи')
                return perm
        e, _ = mk()
        return asyncio.run(e._my_rights(C(), '-1001234567'))
    def test_my_rights_texts(self):
        class P:
            def __init__(self, **kw): self.is_creator = False; self.is_admin = False; self.manage_call = False; self.__dict__.update(kw)
        self.assertIn('создатель', self._rights(P(is_creator=True, is_admin=True)))
        self.assertIn('НЕ администратор', self._rights(P()))
        self.assertIn('НЕТ', self._rights(P(is_admin=True)))
        self.assertIn('ЕСТЬ', self._rights(P(is_admin=True, manage_call=True)))
        self.assertIn('узнать не удалось', self._rights(None, boom=True))
    def test_who_names_account(self):
        class Me:
            first_name = 'GS.C'; last_name = 'запись'; username = 'gsc_acc'; id = 777001
        class C:
            async def get_me(self): return Me()
        e, _ = mk()
        async def cl(name): return C()
        e._client = cl
        out = asyncio.run(e.who_all(['main']))
        self.assertEqual(out, ['main: «GS.C запись» @gsc_acc id 777001'])
    def test_denied_log_names_step_and_rights(self):
        e, logs = mk()
        class Req: pass
        Req.__name__ = 'CreateGroupCallRequest'
        err = errors.ChatAdminRequiredError(request=Req())
        self.assertEqual(E.STEP_NAMES.get(type(err.request).__name__), 'создать видеочат')

if __name__ == '__main__': unittest.main()


class PictureTests(unittest.TestCase):
    def test_picture_roundtrip_and_stream(self):
        import base64, io, tempfile, asyncio
        from PIL import Image
        import picture, store, engine
        src = tempfile.mktemp(suffix='.png'); Image.new('RGB', (900, 300), (200, 40, 40)).save(src)
        b64 = picture.prepare(src)
        self.assertLessEqual(len(base64.b64decode(b64)), picture.MAX_BYTES)
        self.assertEqual(len(picture.frame_i420(b64)), picture.W * picture.H * 3 // 2)
        store.DIR = tempfile.mkdtemp()
        e = engine.Engine(lambda _t: None)
        path = e._picture_path(b64)
        self.assertEqual(os.path.getsize(path), picture.W * picture.H * 3 // 2 * picture.FRAMES)
        self.assertEqual(e._picture_path(b64), path)                 # второй раз файл не пересоздаётся
        st = e._silence_stream(b64, 'screen'); self.assertIsNotNone(st.screen); self.assertIsNone(st.camera)
        st = e._silence_stream(b64, 'camera'); self.assertIsNotNone(st.camera); self.assertIsNone(st.screen)
        st = e._silence_stream(); self.assertIsNone(st.camera); self.assertIsNone(st.screen)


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
        e.clients['a'] = C(); e.locks['a'] = [None, 0]; e.tgcs['a'] = object(); e.joined.add(('a', '-100777')); e.pics[('a', '-100777')] = ('', 'camera')
        self.run_(e, e.drop_client('a'))
        self.assertEqual((e.clients, e.locks, e.tgcs, e.joined, e.pics), ({}, {}, {}, set(), {}))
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
