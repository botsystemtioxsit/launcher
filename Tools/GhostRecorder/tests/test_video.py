import unittest.mock
import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from fakes import Clock, FakeApi
from ghostrec import ownrec, script, store, runner, timegrid
from test_ownrec import FakeJoiner, cfg, BASE, STEP, run

PIL = ownrec.load_pil()
FF = shutil.which('ffmpeg')


def crowd(now):
    return [{'id': 1, 'name': 'Анна', 'active': now - 1, 'muted': False},       # говорит
            {'id': 2, 'name': 'Борис', 'active': now - 60, 'muted': False},
            {'id': 3, 'name': 'Вика', 'active': 0, 'muted': True}]


def make(**kw):
    clock = Clock(BASE + 100)
    api = FakeApi(clock)
    logs = []
    tmp = tempfile.mkdtemp()
    joiner = FakeJoiner()
    job = runner.Job(cfg(**kw), api, logs.append, clock=clock, sleep=clock.sleep, joiner=joiner)
    job.entity, job.target = '@chat', '@chan'
    job.own = ownrec.OwnRec(job.cfg, joiner, api, logs.append, tmp, clock=clock, sleep=clock.sleep, ffmpeg=FF or 'ffmpeg')
    return clock, api, job, joiner, logs, tmp


class Script(unittest.TestCase):
    def test_defaults_and_switches(self):
        base = {'chat': '@c', 'publish': '@p'}
        one = script.parse(json.dumps(base))[0]
        self.assertTrue(one['video'] and one['saved'])
        two = script.parse(json.dumps({**base, 'video': False, 'saved': False}))[0]
        self.assertFalse(two['video'] or two['saved'])


@unittest.skipUnless(PIL, 'нет Pillow')
class Render(unittest.TestCase):
    def test_frame_size_and_speaker_is_highlighted(self):
        t = 1_800_000_000
        talking = ownrec.render_frame(PIL, 'ЧАТ', '01.01.2027 12:00', crowd(t), t, '01.01.2027')
        quiet = ownrec.render_frame(PIL, 'ЧАТ', '01.01.2027 12:00', crowd(t), t + 600, '01.01.2027')
        self.assertEqual(talking.size, (ownrec.VID_W, ownrec.VID_H))
        self.assertNotEqual(talking.tobytes(), quiet.tobytes())             # кто говорит — видно на картинке
        yellow = lambda im: sum(1 for px in (getattr(im, 'get_flattened_data', None) or im.getdata)() if px == (245, 197, 66))
        self.assertGreater(yellow(talking), yellow(quiet))

    def test_many_people_and_nobody(self):
        t = 1_800_000_000
        many = [{'id': i, 'name': f'Человек {i}', 'active': 0, 'muted': i % 2 == 0} for i in range(60)]
        ownrec.render_frame(PIL, 'ЧАТ', 'x', many, t, 'y')
        ownrec.render_frame(PIL, '', 'x', [], t, 'y')

    def test_speaking_rule(self):
        self.assertTrue(ownrec.speaking_now({'active': 100}, 102))
        self.assertFalse(ownrec.speaking_now({'active': 100}, 110))
        self.assertFalse(ownrec.speaking_now({'active': 100, 'muted': True}, 101))
        self.assertFalse(ownrec.speaking_now({'active': 0}, 5))


@unittest.skipUnless(PIL and FF, 'нет Pillow или ffmpeg')
class Compose(unittest.TestCase):
    def test_real_mp4_from_real_audio(self):
        d = tempfile.mkdtemp()
        audio, out = os.path.join(d, 'a.mp3'), os.path.join(d, 'a.mp4')
        subprocess.run([FF, '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=mono', '-t', '4',
                        '-codec:a', 'libmp3lame', audio], check=True)
        t0 = 1_800_000_000
        samples = [(t0, crowd(t0)), (t0 + 2, crowd(t0 + 2))]
        logs = []
        ok = ownrec.compose_video(FF, audio, out, t0, t0 + 4, samples, 'ЧАТ', 'Europe/Moscow', logs.append, dur=4)
        self.assertTrue(ok, logs)
        self.assertGreater(os.path.getsize(out), 4000)
        info = subprocess.run([FF, '-hide_banner', '-i', out], capture_output=True, text=True).stderr
        self.assertIn('Video: h264', info)
        self.assertIn('Audio: aac', info)
        self.assertIn('480x270', info)
        self.assertEqual(ownrec.probe_duration(out, FF), 4)

    def test_broken_audio_gives_false_not_crash(self):
        d = tempfile.mkdtemp()
        audio = os.path.join(d, 'a.mp3')
        open(audio, 'wb').write(b'x' * 5000)
        logs = []
        self.assertFalse(ownrec.compose_video(FF, audio, os.path.join(d, 'o.mp4'), 0, 3, [], '', 'UTC', logs.append, dur=3))
        self.assertTrue(logs)


class Flow(unittest.TestCase):
    def test_people_are_sampled_every_few_seconds(self):
        clock, api, job, joiner, logs, tmp = make(video=True)
        api.crowd = crowd(BASE)

        async def go():
            st = await api.get_call('@chat')
            for _ in range(8):
                await job.own.tick('@chat', '@chan', call=st)
                await clock.sleep(2)
        run(go())
        n = len(job.own.cur['samples'])
        self.assertTrue(2 <= n <= 5, n)                       # раз в SAMPLE_EVERY секунд, а не на каждый тик

    def test_no_sampling_when_video_off(self):
        clock, api, job, joiner, logs, tmp = make(video=False)
        api.crowd = crowd(BASE)

        async def go():
            st = await api.get_call('@chat')
            await job.own.tick('@chat', '@chan', call=st)
        run(go())
        self.assertEqual(job.own.cur['samples'], [])

    def test_failed_sampling_is_logged_once_and_recording_goes_on(self):
        clock, api, job, joiner, logs, tmp = make(video=True)

        async def boom(st):
            raise RuntimeError('нет доступа')
        api.people = boom

        async def go():
            st = await api.get_call('@chat')
            for _ in range(6):
                await job.own.tick('@chat', '@chan', call=st)
                await clock.sleep(5)
        run(go())
        self.assertEqual(sum('Не получилось узнать, кто в звонке' in l for l in logs), 1)
        self.assertIsNotNone(job.own.cur)

    def test_video_is_sent_to_channel_and_saved_and_listed(self):
        clock, api, job, joiner, logs, tmp = make(video=True, saved=True)
        api.crowd = crowd(BASE)
        made = {}

        def fake_compose(ffmpeg, audio, out, start, end, samples, title, tz, log, dur=None):
            made['samples'] = len(samples)
            with open(out, 'wb') as f:
                f.write(b'v' * 9000)
            return True

        async def go():
            st = await api.get_call('@chat')
            await job.own.tick('@chat', '@chan', call=st)
            clock.t = BASE + STEP + 2
            await job.own.tick('@chat', '@chan', call=st)
            await job.own.drain()
        with unittest.mock.patch.object(ownrec, 'compose_video', fake_compose):
            run(go())
        targets = [(t, p.rsplit('.', 1)[-1]) for t, p, c, s in api.sent_paths]
        self.assertEqual(targets, [('@chan', 'mp4'), ('me', 'mp4')])
        self.assertIn('Видео записано самой программой', api.sent_paths[0][2])
        items = store.rec_list(tmp)
        self.assertEqual([(i['kind'], i['published'], i['exists']) for i in items], [('video', True, True)])
        self.assertFalse(os.path.exists(os.path.join(tmp, 'own-records', f'own-{BASE + 100}-1.mp3')))   # звук внутри видео

    def test_video_failure_falls_back_to_audio(self):
        clock, api, job, joiner, logs, tmp = make(video=True, saved=False)

        async def go():
            st = await api.get_call('@chat')
            await job.own.tick('@chat', '@chan', call=st)
            clock.t = BASE + STEP + 2
            await job.own.tick('@chat', '@chan', call=st)
            await job.own.drain()
        with unittest.mock.patch.object(ownrec, 'compose_video', lambda *a, **k: False):
            run(go())
        self.assertEqual([p.rsplit('.', 1)[-1] for t, p, c, s in api.sent_paths], ['mp3'])
        self.assertEqual(store.rec_list(tmp)[0]['kind'], 'audio')
        self.assertIn('видео не собралось', store.rec_list(tmp)[0]['note'])

    def test_saved_failure_does_not_spoil_channel_publish(self):
        clock, api, job, joiner, logs, tmp = make(video=False, saved=True)
        orig = api.send_path

        async def flaky(target, path, caption):
            if target == 'me':
                raise RuntimeError('нет места')
            return await orig(target, path, caption)
        api.send_path = flaky

        async def go():
            st = await api.get_call('@chat')
            await job.own.tick('@chat', '@chan', call=st)
            clock.t = BASE + STEP + 2
            await job.own.tick('@chat', '@chan', call=st)
            await job.own.drain()
        run(go())
        self.assertEqual(len(api.sent_paths), 1)
        self.assertTrue(store.rec_list(tmp)[0]['published'])
        self.assertTrue(any('В «Избранное» копия не ушла' in l for l in logs))

    def test_saved_is_skipped_when_channel_is_saved_messages(self):
        clock, api, job, joiner, logs, tmp = make(video=False, saved=True, publish='me')

        async def go():
            st = await api.get_call('@chat')
            await job.own.tick('@chat', '@chan', call=st)
            clock.t = BASE + STEP + 2
            await job.own.tick('@chat', '@chan', call=st)
            await job.own.drain()
        run(go())
        self.assertEqual(len(api.sent_paths), 1)


if __name__ == '__main__':
    unittest.main()
