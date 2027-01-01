import asyncio
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from fakes import Clock, FakeApi
from ghostrec import ownrec, store as library, runner, script, timegrid

STEP = 180 * 60
BASE = (1_800_000_000 // STEP + 1) * STEP


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class FakeJoiner:
    """Аккаунт в звонке: «запись» — это просто файл, в который что-то дописано."""

    def __init__(self, size=50_000):
        self.joined = True
        self.size = size
        self.paths = []
        self.left = 0
        self.fail = None

    def peer_id(self, e):
        return e

    async def ensure(self, entity):
        return

    async def start_record(self, entity, path, ffmpeg='ffmpeg'):
        if self.fail:
            raise self.fail
        self.paths.append(path)
        with open(path, 'wb') as f:
            f.write(b'x' * self.size)

    async def leave(self):
        self.left += 1
        self.joined = False


def cfg(**kw):
    c = {'chat': '@chat', 'publish': '@chan', 'segmentMinutes': 180, 'join': True, 'title': 'ЧАТ',
         'tz': 'Europe/Moscow', 'minPartMinutes': 10, 'mode': 'own', 'video': False, 'saved': False}
    c.update(kw)
    return c


def make(start=BASE + 100, mode='own', **jk):
    clock = Clock(start)
    api = FakeApi(clock)
    logs = []
    tmp = tempfile.mkdtemp()
    joiner = FakeJoiner(**jk)
    job = runner.Job(cfg(mode=mode), api, logs.append, clock=clock, sleep=clock.sleep, joiner=joiner)
    job.entity, job.target = '@chat', '@chan'
    job.own = ownrec.OwnRec(job.cfg, joiner, api, logs.append, tmp, clock=clock, sleep=clock.sleep)
    return clock, api, job, joiner, logs, tmp


class Script(unittest.TestCase):
    def test_mode_validation(self):
        base = {'chat': '@c', 'publish': '@p'}
        self.assertEqual(script.parse(__import__('json').dumps(base))[0]['mode'], 'own')          # по умолчанию пишем сами
        self.assertEqual(script.parse(__import__('json').dumps({**base, 'join': False}))[0]['mode'], 'telegram')
        self.assertEqual(script.parse(__import__('json').dumps({**base, 'mode': 'OWN'}))[0]['mode'], 'own')
        with self.assertRaises(script.ScriptError):
            script.parse(__import__('json').dumps({**base, 'mode': 'wow'}))
        with self.assertRaises(script.ScriptError):               # своя запись без захода в звонок невозможна
            script.parse(__import__('json').dumps({**base, 'mode': 'both', 'join': False}))


class Own(unittest.TestCase):
    def test_own_mode_never_touches_telegram_recording(self):
        clock, api, job, joiner, logs, tmp = make(mode='own')

        async def go():
            for _ in range(40):
                await job.tick()
                await clock.sleep(5)
        run(go())
        self.assertEqual(api.toggles, [])                         # ни одного нажатия на запись Telegram
        self.assertEqual(len(joiner.paths), 1)                    # а своя запись включилась ровно один раз

    def test_segments_follow_world_grid_and_publish(self):
        clock, api, job, joiner, logs, tmp = make(start=BASE + 100)

        async def go():
            await job.tick()                                      # старт
            self.assertEqual(job.own.cur['end'], BASE + STEP)     # конец — граница сетки UTC
            clock.t = BASE + STEP + 2
            await job.tick()                                      # граница: новый файл, старый уходит в канал
            await job.own.drain()
        run(go())
        self.assertEqual(len(joiner.paths), 2)
        self.assertEqual(len(api.sent_paths), 1)
        tgt, path, cap, size = api.sent_paths[0]
        self.assertEqual(tgt, '@chan')
        self.assertIn('Записано самой программой', cap)
        self.assertIn('Начало', cap)
        self.assertTrue(os.path.exists(path))                     # выложенный файл остался на диске
        items = library.rec_list(tmp)                           # и записан в список «Записи»
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]['published'] and items[0]['exists'])
        self.assertEqual(items[0]['path'], path)

    def test_account_drops_out_publishes_with_warning(self):
        clock, api, job, joiner, logs, tmp = make()

        async def go():
            await job.tick()
            await clock.sleep(600)
            joiner.joined = False
            await job.tick()
            await job.own.drain()
        run(go())
        self.assertEqual(len(api.sent_paths), 1)
        self.assertIn('остановилась не по таймеру', api.sent_paths[0][2])
        self.assertIsNone(job.own.cur)

    def test_empty_file_is_reported_not_published(self):
        clock, api, job, joiner, logs, tmp = make(size=10)

        async def go():
            await job.tick()
            clock.t = BASE + STEP + 2
            await job.tick()
            await job.own.drain()
        run(go())
        self.assertEqual(api.sent_paths, [])
        self.assertTrue(any('звук не записался' in t[1] for t in api.said))

    def test_failed_upload_keeps_file_in_library(self):
        clock, api, job, joiner, logs, tmp = make()

        async def boom(*a):
            raise RuntimeError('нет связи')
        api.send_path = boom

        async def go():
            await job.tick()
            clock.t = BASE + STEP + 2
            await job.tick()
            await job.own.drain()
        run(go())
        items = library.rec_list(tmp)
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0]['published'])
        self.assertTrue(items[0]['exists'])
        self.assertIn('нет связи', items[0]['note'])

    def test_start_failure_retries_later_not_every_tick(self):
        clock, api, job, joiner, logs, tmp = make()
        joiner.fail = RuntimeError('нет звонка')

        async def go():
            for _ in range(5):
                await job.tick()
                await clock.sleep(5)
        run(go())
        self.assertEqual(sum('Не получилось включить запись звука' in t for t in logs), 1)

    def test_close_leaves_call_first_then_publishes(self):
        clock, api, job, joiner, logs, tmp = make()
        order = []
        orig = joiner.leave

        async def leave():
            order.append('leave')
            await orig()
        joiner.leave = leave
        orig_send = api.send_path

        async def send(*a):
            order.append('send')
            await orig_send(*a)
        api.send_path = send

        async def go():
            await job.tick()
            await clock.sleep(300)
            await job.close()
        run(go())
        self.assertEqual(order[:2], ['leave', 'send'])            # файл дописан только после выхода из звонка

    def test_both_mode_still_uses_telegram_recording(self):
        clock, api, job, joiner, logs, tmp = make(mode='both')

        async def go():
            for _ in range(6):
                await job.tick()
                await clock.sleep(5)
        run(go())
        self.assertIn('start', [t[1] for t in api.toggles])
        self.assertEqual(len(joiner.paths), 1)


class Fetch(unittest.TestCase):
    def _wheel(self, d, payload=b'#!/bin/sh\necho hi\n' + b'x' * 1_100_000):
        import zipfile
        path = os.path.join(d, 'fake.whl')
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('imageio_ffmpeg/binaries/ffmpeg-fake', payload)
            z.writestr('imageio_ffmpeg/__init__.py', '')
        import hashlib
        return __import__('pathlib').Path(path).as_uri(), hashlib.sha256(open(path, 'rb').read()).hexdigest()

    def test_download_checks_sum_and_unpacks(self):
        d = tempfile.mkdtemp()
        url, sha = self._wheel(d)
        logs = []
        base = os.path.join(d, 'data')
        out = ownrec.fetch_ffmpeg(base, logs.append, url=url, sha256=sha)
        self.assertTrue(out and os.path.isfile(out))
        self.assertEqual(ownrec.find_ffmpeg(base) if not shutil.which('ffmpeg') else out, out)
        self.assertFalse(os.path.exists(os.path.join(base, 'ffmpeg', 'download.tmp')))

    def test_wrong_sum_is_refused(self):
        d = tempfile.mkdtemp()
        url, sha = self._wheel(d)
        logs = []
        self.assertIsNone(ownrec.fetch_ffmpeg(os.path.join(d, 'data'), logs.append, url=url, sha256='0' * 64))
        self.assertFalse(os.path.exists(os.path.join(d, 'data', 'ffmpeg', ownrec._exe_name())))
        self.assertTrue(any('сумм' in t for t in logs))

    def test_wheel_table_has_pinned_sums(self):
        for (plat, arch), (url, sha) in ownrec.FFMPEG_WHEELS.items():
            self.assertTrue(url.startswith('https://files.pythonhosted.org/'))
            self.assertEqual(len(sha), 64)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'нет ffmpeg')
class RealFfmpeg(unittest.TestCase):
    def test_command_makes_a_real_mp3(self):
        d = tempfile.mkdtemp()
        out = os.path.join(d, 'a.mp3')
        pcm = bytes(ownrec.RATE * 2 * 3)                          # 3 секунды тишины, s16le моно
        r = subprocess.run(ownrec.record_cmd(out), input=pcm, capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0)
        self.assertGreater(os.path.getsize(out), 1000)
        self.assertAlmostEqual(ownrec.probe_duration(out, shutil.which('ffmpeg')), 3, delta=1)


class RealLib(unittest.TestCase):
    def test_pytgcalls_accepts_the_stream(self):
        try:
            from ntgcalls import MediaSource
            from pytgcalls.list_to_cmd import list_to_cmd
            from pytgcalls.methods.utilities.stream_params import StreamParams
            from pytgcalls.types.raw import AudioParameters, AudioStream, Stream
        except Exception as ex:
            self.skipTest(f'py-tgcalls не установлен: {ex}')
        st = Stream(microphone=AudioStream(MediaSource.SHELL, list_to_cmd(ownrec.record_cmd('/tmp/x.mp3')),
                                           AudioParameters(ownrec.RATE, 1)), speaker=None, camera=None, screen=None)
        desc = run(StreamParams.get_record_params(st))
        self.assertIsNotNone(desc)


if __name__ == '__main__':
    unittest.main()
