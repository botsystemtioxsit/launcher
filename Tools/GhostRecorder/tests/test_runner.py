import asyncio
import unittest

from fakes import Clock, FakeApi
from ghostrec import deliver, runner, script, timegrid
from ghostrec.api import parse_chat_ref

STEP = 180 * 60
BASE = (1_800_000_000 // STEP + 1) * STEP          # граница сетки


def cfg(**kw):
    c = {'chat': '@chat', 'publish': '@chan', 'segmentMinutes': 180, 'join': False, 'title': 'ЧАТ',
         'tz': 'Europe/Moscow', 'minPartMinutes': 10}
    c.update(kw)
    return c


def make(start=BASE + 100, **kw):
    clock = Clock(start)
    api = FakeApi(clock, **kw)
    logs = []
    job = runner.Job(cfg(), api, logs.append, clock=clock, sleep=clock.sleep)
    job.entity, job.target = '@chat', '@chan'
    return clock, api, job, logs


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class Grid(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(timegrid.next_boundary(BASE + 5, 180), BASE + STEP)
        self.assertEqual(timegrid.segment_end(BASE + 100, 180), BASE + STEP)
        # до границы меньше 10 минут — берём следующую
        self.assertEqual(timegrid.segment_end(BASE + STEP - 300, 180), BASE + 2 * STEP)
        # короткие отрезки (тест на 1 минуту) не растягиваются
        self.assertEqual(timegrid.segment_end(BASE + 10, 1), BASE + 60)
        # границы — по UTC, 00:00 тоже граница
        self.assertEqual(timegrid.next_boundary(86400 * 5 - 1, 180), 86400 * 5)


class Flow(unittest.TestCase):
    def test_starts_once_and_never_touches_running_recording(self):
        async def go():
            clock, api, job, _ = make()
            for _i in range(30):
                await job.tick()
                await clock.sleep(5)
            self.assertEqual([k for _t, k in api.toggles], ['start'])
        run(go())

    def test_adopts_foreign_recording_without_toggle(self):
        async def go():
            clock, api, job, _ = make()
            api.recording, api.rec_start = True, BASE + 50
            await job.tick()
            self.assertEqual(api.toggles, [])
            self.assertEqual(job.seg['start'], BASE + 50)
        run(go())

    def test_race_somebody_started_between_check_and_start(self):
        async def go():
            clock, api, job, _ = make()
            api.race_recording_on_start = True
            await job.tick()          # первое чтение «не пишет», но к включению сервер уже пишет
            self.assertEqual(api.toggles, [])
        run(go())

    def test_stops_only_at_grid_boundary_by_server_time(self):
        async def go():
            clock, api, job, logs = make(start=BASE + 100)
            await job.tick()                        # включили
            await job.tick()                        # увидели запись
            clock.t = BASE + STEP - 1
            await job.tick()
            self.assertEqual([k for _t, k in api.toggles], ['start'])        # рано — не трогаем
            clock.t = BASE + STEP
            await job.tick()
            self.assertEqual([k for _t, k in api.toggles], ['start', 'stop'])
            await job.drain()
            self.assertEqual(len(api.sent), 1)
        run(go())

    def test_no_restart_for_tiny_tail(self):
        async def go():
            clock, api, job, _ = make(start=BASE + STEP - 300)    # до границы 5 минут
            await job.tick(); await job.tick()
            clock.t = BASE + STEP + 1
            await job.tick()
            self.assertEqual([k for _t, k in api.toggles], ['start'])    # не стоп на границе: слишком короткий кусок
        run(go())

    def test_foreign_stop_is_logged_and_delivered_and_restarted_slowly(self):
        async def go():
            clock, api, job, logs = make()
            job.timeline.add('участник 5: вышел')
            await job.tick(); await job.tick()
            clock.t += 600
            api.stop_server(int(clock()))           # кто-то остановил запись руками
            await job.tick()
            self.assertTrue(any('остановилась' in l for l in logs))
            self.assertTrue(any('участник 5: вышел' in l for l in logs))
            self.assertEqual([k for _t, k in api.toggles], ['start'])    # сами ничего не выключали
            await job.drain()
            self.assertIn('остановилась не по таймеру', api.sent[0][2])
            await clock.sleep(30)
            await job.tick()
            self.assertEqual([k for _t, k in api.toggles], ['start', 'start'])
        run(go())

    def test_no_toggle_storm(self):
        async def go():
            clock, api, job, logs = make()
            api.kill_after_start = True             # сервер гасит запись сразу после каждого включения
            for _i in range(600):
                await job.tick()
                await clock.sleep(5)
            starts = [t for t, k in api.toggles if k == 'start']
            self.assertLessEqual(len(starts), 10)    # за 50 минут — только несколько попыток, а не сотни
            self.assertTrue(any('не держится' in l for l in logs))
        run(go())

    def test_start_error_waits_and_does_not_spin(self):
        async def go():
            class Flood(Exception):
                seconds = 120
            clock, api, job, logs = make()
            api.fail_start = Flood('flood')
            for _i in range(20):
                await job.tick()
                await clock.sleep(5)
            self.assertEqual(api.toggles, [])
            self.assertEqual(sum('Не получилось включить' in l for l in logs), 1)
        run(go())

    def test_creates_call_when_missing_once_a_minute(self):
        async def go():
            clock, api, job, _ = make(call=False)
            for _i in range(10):
                await job.tick()
                await clock.sleep(5)
            self.assertEqual(api.created, 1)
        run(go())

    def test_close_finishes_our_recording(self):
        async def go():
            clock, api, job, _ = make()
            await job.tick(); await job.tick()
            clock.t += 900
            await job.close()
            self.assertEqual([k for _t, k in api.toggles], ['start', 'stop'])
            self.assertEqual(len(api.sent), 1)
        run(go())


class Delivery(unittest.TestCase):
    def test_two_parts_and_short_warning(self):
        async def go():
            clock, api, job, _ = make()
            api.parts = 2
            api.record_seconds = 16                 # Telegram записал 16 секунд вместо трёх часов
            await job.tick(); await job.tick()
            clock.t = BASE + STEP
            await job.tick()
            await job.drain()
            self.assertEqual(len(api.sent), 2)
            self.assertIn('Часть 1 из 2', api.sent[0][2])
            self.assertIn('Часть 2 из 2', api.sent[1][2])
            self.assertIn('Запись короче отрезка', api.sent[1][2])
            self.assertIn('МСК', api.sent[0][2])
        run(go())

    def test_no_duplicates_and_missing_file_message(self):
        async def go():
            clock, api, job, _ = make()
            api.record_seconds = 0
            api.saved = []
            await job.tick(); await job.tick()
            clock.t = BASE + STEP
            api.stop_server = lambda now: setattr(api, 'recording', False)   # файла не будет
            await job.tick()
            await job.drain()
            self.assertEqual(len(api.sent), 0)
            self.assertEqual(len(api.said), 1)
            self.assertIn('не пришёл', api.said[0][1])
        run(go())

    def test_caption_ok_case(self):
        c = deliver.caption('ЧАТ', BASE, BASE + 3 * 3600, 1, 1, 3 * 3600 - 2, 3 * 3600, 'Europe/Moscow')
        self.assertIn('Длительность: 2:59:58', c)
        self.assertNotIn('⚠️', c)


class Parsing(unittest.TestCase):
    def test_script(self):
        ok = script.parse('{"chat":"@a_chat","publish":"@b_chan","segmentMinutes":1}')
        self.assertEqual(ok[0]['segmentMinutes'], 1)
        self.assertEqual(len(script.parse('{"jobs":[{"chat":"@a_chat","publish":"@b_chan"}]}')), 1)
        for bad in ('{"chat":', '[]', '{"chat":"@x_x_x","publish":"@y_y_y","segmentMinutes":0}',
                    '{"chat":"@x_x_x","publish":"@y_y_y","wat":1}', script.DEFAULT_TEXT):
            with self.assertRaises(script.ScriptError):
                script.parse(bad)

    def test_chat_ref(self):
        self.assertEqual(parse_chat_ref('https://t.me/c/1234567890/55'), -1001234567890)
        self.assertEqual(parse_chat_ref('-1001234567890'), -1001234567890)
        self.assertEqual(parse_chat_ref('https://t.me/vibe_zone_chat'), 'vibe_zone_chat')
        self.assertEqual(parse_chat_ref('@vibe_zone_chat'), 'vibe_zone_chat')
        with self.assertRaises(ValueError):
            parse_chat_ref('привет')


if __name__ == '__main__':
    unittest.main()
