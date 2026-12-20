"""Запись видеочата (recorder.py, версия 2): подставной Telegram и подставные звонки, без сети."""
import asyncio, os, sys, tempfile, time, types, unittest
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ['GS_ALLOW_PLAIN'] = '1'
import engine as E, recorder as R, rules, store
R.PAUSE_S = 0
from telethon import errors
from telethon.tl.types import Channel, InputGroupCall, User

CHAT = '-100777'
R_ = None
R_ = None
T0 = 1_800_000_000 - (1_800_000_000 % (180 * 60))     # граница отрезка


class Client:
    def __init__(self):
        self.call = None; self.rec = False; self.toggles = []; self.sent = []; self.saved = []; self.created = 0; self.discarded = 0
        self.in_call = True; self.toggle_err = None
        self.ents = {-100777: Channel(id=777, title='Наш чат', photo=None, date=None, megagroup=True, access_hash=1),
                     -100888: Channel(id=888, title='Куда', photo=None, date=None, megagroup=True, access_hash=2)}
    async def get_entity(self, i): return self.ents[i]
    async def __call__(self, req):
        n = type(req).__name__
        if n == 'GetFullChannelRequest': return types.SimpleNamespace(full_chat=types.SimpleNamespace(call=self.call))
        if n == 'GetGroupCallRequest': return types.SimpleNamespace(call=types.SimpleNamespace(record_start_date=1 if self.rec else None))
        if n == 'CreateGroupCallRequest':
            self.created += 1; self.call = InputGroupCall(id=100 + self.created, access_hash=9); self.rec = False; return None
        if n == 'DiscardGroupCallRequest':
            self.discarded += 1; self.call = None; self.rec = False; return None
        if n == 'ToggleGroupCallRecordRequest':
            if self.toggle_err: raise self.toggle_err
            req._bytes(); self.toggles.append(bool(req.start)); self.rec = bool(req.start); return None
        if n == 'GetGroupParticipantsRequest':
            return types.SimpleNamespace(participants=[object()] if self.in_call else [])
        raise AssertionError(n)
    def iter_messages(self, who, limit=15):
        assert who == 'me'
        async def g():
            for m in sorted(self.saved, key=lambda m: -m.date.timestamp()): yield m
        return g()
    async def send_file(self, target, file, caption=None):
        self.sent.append((target, file, caption))


def msg(i, ts, dur=60):
    return types.SimpleNamespace(id=i, date=datetime.fromtimestamp(ts, timezone.utc), media=f'M{i}', audio=True, video=None, voice=None,
                                 document=None, file=types.SimpleNamespace(duration=dur))


class Tgc:
    def __init__(self): self.played = []; self.left = []; self.fail = None
    async def play(self, chat, stream, cfg=None):
        if self.fail: raise self.fail
        self.played.append(chat)
    async def record(self, chat, stream): self.rec = chat
    async def leave_call(self, chat): self.left.append(chat)


def make(**rec):
    store.DIR = tempfile.mkdtemp()
    logs = []
    e = E.Engine(logs.append); e.running = True
    c = Client(); e.clients['a'] = c
    async def cl(name): return c
    e._client = cl
    s = rules.validate({'name': 'r', 'account': 'a', 'chats': [CHAT], 'post': {'enabled': False},
                        'record': {'enabled': True, 'target': '-100888', 'manage': True, 'audioRec': False, 'join': True, **rec}})
    r = R.Recorder(e); t = Tgc()
    async def tgc(name): return t
    r._tgc = tgc
    return e, logs, c, s, r, t


def run(coro): return asyncio.run(coro)


class RecorderTests(unittest.TestCase):
    def test_creates_call_joins_and_presses_record_once(self):
        e, logs, c, s, r, t = make()
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            await r.tick('a', s, CHAT, T0 + 130)
            await r.tick('a', s, CHAT, T0 + 160)
        run(go())
        self.assertEqual((c.created, c.toggles), (1, [True]))
        self.assertEqual(t.played, [-100777]); self.assertIn(('a', CHAT), e.joined)

    def test_no_manage_does_not_create(self):
        e, logs, c, s, r, t = make(manage=False)
        run(r.tick('a', s, CHAT, T0 + 100))
        self.assertEqual(c.created, 0)

    def test_restart_adopts_running_call_and_does_not_press_again(self):
        e, logs, c, s, r, t = make()
        c.call = InputGroupCall(id=5, access_hash=1); c.rec = True
        run(r.tick('a', s, CHAT, T0 + 100))
        self.assertEqual((c.created, c.toggles), (0, []))
        # новый запуск облака: состояние то же, запись не нажимается
        r2 = R.Recorder(e); r2._tgc = r._tgc
        run(r2.tick('a', s, CHAT, T0 + 200)); self.assertEqual(c.toggles, [])

    def test_telegram_stopped_recording_pressed_again_but_not_more_than_twice(self):
        e, logs, c, s, r, t = make()
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            for k in range(1, 6):
                c.rec = False
                await r.tick('a', s, CHAT, T0 + 100 + 200 * k)
        run(go())
        self.assertEqual(c.toggles, [True, True])

    def test_not_modified_is_not_an_error(self):
        e, logs, c, s, r, t = make()
        c.toggle_err = errors.GroupcallNotModifiedError(request=None)
        run(r.tick('a', s, CHAT, T0 + 100))
        self.assertEqual(e.state['rec2|r|' + CHAT]['cur']['presses'], 1)

    def test_boundary_stops_record_discards_and_starts_new_call(self):
        e, logs, c, s, r, t = make()
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 5)
        run(go())
        self.assertEqual((c.created, c.discarded), (2, 1))
        self.assertEqual(c.toggles, [True, False, True])            # запись остановлена ДО завершения видеочата, потом новая
        st = e.state['rec2|r|' + CHAT]
        self.assertEqual(len(st['pend']), 1); self.assertEqual(st['cur']['call'], 102)

    def test_delivery_posts_every_part_once_with_late_window(self):
        e, logs, c, s, r, t = make()
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 5)
            c.saved = [msg(1, T0 + 180 * 60 + 6, 10800), msg(2, T0 + 180 * 60 + 8, 7)]
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 5 + 600)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 5 + 700)
        run(go())
        self.assertEqual([x[1] for x in c.sent], ['M1', 'M2'])
        self.assertEqual(c.sent[0][0], -100888)

    def test_file_arriving_one_hour_after_the_end_is_delivered(self):
        e, logs, c, s, r, t = make()
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 5)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 600)
            self.assertEqual(c.sent, [])
            c.saved = [msg(9, T0 + 180 * 60 + 3600, 10800)]
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 3700)
        run(go())
        self.assertEqual([x[1] for x in c.sent], ['M9'])

    def test_old_saved_files_are_not_posted(self):
        e, logs, c, s, r, t = make()
        c.saved = [msg(1, T0 - 7200)]
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 5)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 600)
        run(go())
        self.assertEqual(c.sent, [])

    def test_quiet_window_stops_and_leaves_then_resumes(self):
        e, logs, c, s, r, t = make(quietEnabled=True, quietFrom='00:00', quietTo='23:59', tz=0)
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)             # T0 по UTC — полночь: тихое окно
        run(go())
        self.assertEqual((c.created, c.toggles), (0, []))
        s2 = rules.validate({**s, 'record': {**s['record'], 'quietEnabled': False}})
        run(r.tick('a', s2, CHAT, T0 + 200))
        self.assertEqual(c.created, 1)

    def test_join_failure_backs_off_after_three(self):
        e, logs, c, s, r, t = make()
        t.fail = RuntimeError('нет')
        async def go():
            for k in range(6): await r.tick('a', s, CHAT, T0 + 100 + 30 * k)
        run(go())
        self.assertEqual(len([l for l in logs if 'не удалось зайти' in l]), 3)
        self.assertEqual(c.toggles, [True])                  # запись Telegram идёт и без захода

    def test_account_not_in_call_rejoins(self):
        e, logs, c, s, r, t = make()
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            c.in_call = False
            await r.tick('a', s, CHAT, T0 + 100 + R.CHECK_IN_CALL_S + 5)
        run(go())
        self.assertEqual(len(t.played), 2)

    def test_manual_end_closes_segment_and_creates_new_call(self):
        e, logs, c, s, r, t = make()
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            c.call = None; c.rec = False                     # завершили вручную
            await r.tick('a', s, CHAT, T0 + 400)
        run(go())
        self.assertEqual(c.created, 2)
        self.assertEqual(len(e.state['rec2|r|' + CHAT]['pend']), 1)

    def test_old_pending_segments_are_migrated(self):
        e, logs, c, s, r, t = make()
        e.state['rec|r|' + CHAT] = {'pend': [{'started': T0 - 20000, 'ended': T0 - 9000}], 'sent': [5]}
        c.saved = [msg(1, T0 - 9000 + 30, 10800)]
        c.call = InputGroupCall(id=5, access_hash=1); c.rec = True
        run(r.tick('a', s, CHAT, T0 + 100))
        self.assertEqual([x[1] for x in c.sent], ['M1'])

    def test_stop_leaves_calls(self):
        e, logs, c, s, r, t = make()
        run(r.tick('a', s, CHAT, T0 + 100))
        run(r.stop())
        self.assertEqual(t.left, [-100777])
        self.assertEqual(c.discarded, 0); self.assertEqual(c.toggles, [True])      # запись не трогаем

    def test_own_audio_is_posted_as_second_file(self):
        e, logs, c, s, r, t = make(audioRec=True)
        import shutil
        if not shutil.which('ffmpeg'): self.skipTest('нет ffmpeg')
        async def go():
            await r.tick('a', s, CHAT, T0 + 100)
            path = r.own[('a', CHAT)]
            open(path, 'wb').write(b'x' * 8000)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 5)
            await r.tick('a', s, CHAT, T0 + 180 * 60 + 400)
        run(go())
        self.assertTrue(any(str(x[1]).endswith('.mp3') for x in c.sent))


if __name__ == '__main__':
    unittest.main()
