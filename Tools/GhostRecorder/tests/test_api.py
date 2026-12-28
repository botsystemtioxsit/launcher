"""TgApi против настоящих типов Telethon (сеть подставная): ловит ошибки в именах полей и вызовов."""
import asyncio
import datetime
import unittest

import fakes  # noqa: F401  (путь к пакету)
from telethon.tl import functions, types

from ghostrec.api import TgApi, invite_hash, parse_chat_ref


class Client:
    def __init__(self, chan_call=True, recording=True, discarded=False):
        self.calls = []
        self.chan_call = chan_call
        self.recording = recording
        self.discarded = discarded
        self.handlers = []
        self.invite_result = None
        self.invite_error = None

    async def __call__(self, req):
        self.calls.append(req)
        if isinstance(req, functions.channels.GetFullChannelRequest):
            full = types.ChannelFull.__new__(types.ChannelFull)
            full.call = types.InputGroupCall(id=11, access_hash=22) if self.chan_call else None
            return _Wrap(full)
        if isinstance(req, functions.phone.GetGroupCallRequest):
            if self.discarded:
                return _Wrap2(types.GroupCallDiscarded(id=11, access_hash=22, duration=5))
            gc = types.GroupCall.__new__(types.GroupCall)
            gc.id, gc.access_hash, gc.participants_count = 11, 22, 7
            gc.record_video_active = False
            gc.record_start_date = datetime.datetime.fromtimestamp(1_800_000_123, datetime.timezone.utc) if self.recording else None
            return _Wrap2(gc)
        if isinstance(req, functions.messages.CheckChatInviteRequest):
            if self.invite_error:
                raise self.invite_error
            return self.invite_result
        return None

    def add_event_handler(self, *a, **k):
        self.handlers.append(a)

    def remove_event_handler(self, h):
        pass

    async def get_input_entity(self, e):
        return types.InputPeerChannel(channel_id=1, access_hash=2)


class _Wrap:
    def __init__(self, full):
        self.full_chat = full


class _Wrap2:
    def __init__(self, call):
        self.call = call


def run(c):
    return asyncio.new_event_loop().run_until_complete(c)


def channel():
    ch = types.Channel.__new__(types.Channel)
    ch.id = 1
    return ch


class ApiTest(unittest.TestCase):
    def test_get_call_reads_server_recording(self):
        api = TgApi(Client())
        st = run(api.get_call(channel()))
        self.assertTrue(st.recording)
        self.assertEqual((st.call_id, st.access_hash, st.record_start, st.participants), (11, 22, 1_800_000_123, 7))

    def test_not_recording_and_no_call_and_discarded(self):
        self.assertFalse(run(TgApi(Client(recording=False)).get_call(channel())).recording)
        self.assertIsNone(run(TgApi(Client(chan_call=False)).get_call(channel())))
        self.assertIsNone(run(TgApi(Client(discarded=True)).get_call(channel())))

    def test_record_requests(self):
        c = Client()
        api = TgApi(c)
        st = run(api.get_call(channel()))
        run(api.record(st, True, 'Т'))
        run(api.record(st, False))
        a, b = c.calls[-2], c.calls[-1]
        self.assertTrue(isinstance(a, functions.phone.ToggleGroupCallRecordRequest) and a.start and a.video is False)
        self.assertEqual((a.call.id, a.call.access_hash, a.title), (11, 22, 'Т'))
        self.assertFalse(b.start)

    def test_invite_hash_parsing(self):
        self.assertEqual(invite_hash('https://t.me/+84xCiT62xuQyN2Zi'), '84xCiT62xuQyN2Zi')
        self.assertEqual(invite_hash('t.me/joinchat/AbC-d_1'), 'AbC-d_1')
        self.assertIsNone(invite_hash('https://t.me/opg_vibe_zone_chat'))
        self.assertIsNone(invite_hash('-1001234567890'))
        self.assertTrue(parse_chat_ref('https://t.me/+84xCiT62xuQyN2Zi').startswith('https://'))

    def test_invite_link_of_joined_chat_is_resolved(self):
        c = Client()
        ch = channel()
        c.invite_result = types.ChatInviteAlready(chat=ch)
        got = run(TgApi(c).resolve('https://t.me/+84xCiT62xuQyN2Zi'))
        self.assertIs(got, ch)
        req = c.calls[-1]
        self.assertIsInstance(req, functions.messages.CheckChatInviteRequest)
        self.assertEqual(req.hash, '84xCiT62xuQyN2Zi')

    def test_invite_link_not_joined_gives_plain_message_and_never_joins(self):
        c = Client()
        c.invite_result = types.ChatInvite.__new__(types.ChatInvite)
        with self.assertRaises(ValueError) as e:
            run(TgApi(c).resolve('t.me/+AAAAAAAAAAAA'))
        self.assertIn('не состоит', str(e.exception))
        self.assertFalse(any(isinstance(x, functions.messages.ImportChatInviteRequest) for x in c.calls))

    def test_invite_link_expired_gives_plain_message(self):
        from telethon import errors
        c = Client()
        c.invite_error = errors.InviteHashExpiredError(request=None)
        with self.assertRaises(ValueError) as e:
            run(TgApi(c).resolve('https://t.me/+AAAAAAAAAAAA'))
        self.assertIn('не действует', str(e.exception))

    def test_watch_registers_two_handlers(self):
        c = Client()
        h = TgApi(c).watch(__import__('ghostrec.model', fromlist=['Timeline']).Timeline())
        self.assertEqual(len(h), 2)
        self.assertEqual(len(c.handlers), 2)


if __name__ == '__main__':
    unittest.main()
