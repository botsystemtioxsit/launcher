"""Один скрипт = одна задача (Job). Здесь ЕДИНСТВЕННОЕ место, где включается и выключается запись."""
import asyncio
import collections
import time

from . import deliver, ownrec, timegrid
from .model import Timeline

TICK = 5                 # как часто спрашиваем у Telegram, что со звонком
START_COOLDOWN = 15      # не включать запись чаще, чем раз в столько секунд
LOST_COOLDOWN = 20       # пауза после того, как запись остановил кто-то другой
MAX_STARTS = 3           # …и не больше стольких включений…
START_WINDOW = 600       # …за столько секунд; иначе пауза STORM_PAUSE (защита от «тыканья» по кругу)
STORM_PAUSE = 600        # первая пауза; каждая следующая вдвое длиннее (до часа), пока запись не продержится 5 минут


def _hh(ts):
    return time.strftime('%H:%M:%S', time.gmtime(ts))


class Job:
    def __init__(self, cfg, api, log, clock=time.time, sleep=asyncio.sleep, joiner=None):
        self.cfg, self.api, self._log = cfg, api, log
        self.clock, self.sleep, self.joiner = clock, sleep, joiner
        self.timeline = Timeline()
        self.seg = None                        # {'start': серверное время начала, 'ours': включили мы}
        self.cool_until = 0
        self.starts = collections.deque()
        self.claimed = set()
        self.tasks = set()
        self.last_create = 0
        self.entity = self.target = None
        self.stopping = False
        self._handlers = ()
        self.pending_ours = False
        self.storms = 0
        self.own = None

    def log(self, text):
        self._log(f'[{self.cfg["chat"][:40]}] {text}')

    # ---------------- запуск и остановка ----------------
    async def open(self):
        self.entity = await self.api.resolve(self.cfg['chat'])
        self.target = await self.api.resolve(self.cfg['publish'])
        if hasattr(self.api, 'watch'):
            self._handlers = self.api.watch(self.timeline)
        mode = self.cfg.get('mode', 'telegram')
        if mode != 'telegram':
            if self.joiner is None:
                raise RuntimeError('Для своей записи аккаунт должен заходить в видеочат («join»: true).')
            from . import store
            exe = await asyncio.get_event_loop().run_in_executor(None, ownrec.ensure_ffmpeg, store.base_dir(), self.log)
            if not exe:
                msg = ('Для своей записи нужен ffmpeg, а скачать его не вышло. Поставьте сам: '
                       'Linux: sudo apt install -y ffmpeg · Windows: winget install ffmpeg (и перезапустите программу).')
                if mode == 'own':
                    raise RuntimeError(msg)
                self.log(f'{msg} Пока работаю только с записью Telegram.')
            else:
                self.own = ownrec.OwnRec(self.cfg, self.joiner, self.api, self.log, store.base_dir(),
                                         clock=self.clock, sleep=self.sleep, ffmpeg=exe)
        self.log(f'Работаю (режим записи: {mode}). Отрезок {self.cfg["segmentMinutes"]} мин по мировому времени (UTC).')

    async def run(self):
        await self.open()
        try:
            while not self.stopping:
                try:
                    await self.tick()
                except asyncio.CancelledError:
                    raise
                except Exception as ex:
                    self.log(f'Ошибка: {type(ex).__name__}: {ex}. Повторю через 15 секунд.')
                    await self.sleep(15)
                await self.sleep(TICK)
        finally:
            await self.close()

    async def close(self):
        try:
            if self.seg is not None:
                st = await self.api.get_call(self.entity)
                if st is not None and st.recording:
                    await self._finish(st, int(self.clock()), unplanned=False, reason='остановка программы')
            if self.own is not None:                         # сначала выходим из звонка — тогда файл дописан
                await self.own.finish(int(self.clock()), unplanned=False, reason='остановка программы',
                                      before_publish=self.joiner.leave if self.joiner else None)
                await self.own.drain()
            if self.tasks:
                await asyncio.wait(list(self.tasks), timeout=240)
        except Exception as ex:
            self.log(f'При остановке: {type(ex).__name__}: {ex}')
        if hasattr(self.api, 'unwatch'):
            self.api.unwatch(self._handlers)
        if self.joiner:
            await self.joiner.leave()

    async def drain(self):
        if self.tasks:
            await asyncio.wait(list(self.tasks))

    # ---------------- один шаг ----------------
    async def tick(self):
        now = int(self.clock())
        st = await self.api.get_call(self.entity)
        if st is None:
            if self.seg is not None:
                await self._lost(now, 'видеочат завершён')
            await self._ensure_call(now)
            return
        if self.joiner and self.cfg.get('join'):
            await self.joiner.ensure(self.entity)
        if self.own is not None:
            await self.own.tick(self.entity, self.target, call=st)
        if self.cfg.get('mode') == 'own':
            return                                           # запись Telegram в этом режиме не трогаем совсем
        if st.recording:
            if self.seg is None:
                self.seg = {'start': st.record_start or now, 'ours': self.pending_ours}
                self.pending_ours = False
                self.log(f'Запись идёт с {_hh(self.seg["start"])} UTC ({"мы включили" if self.seg["ours"] else "взяли чужую"}).')
            if now - self.seg['start'] >= 300:
                self.storms = 0                              # запись держится — «бурю» забываем
            end = timegrid.segment_end(self.seg['start'], self.cfg['segmentMinutes'], self.cfg.get('minPartMinutes', 10))
            if now >= end:
                await self._finish(st, now, unplanned=False, reason='время отрезка вышло')
        else:
            if self.seg is not None:
                await self._lost(now, 'запись остановилась, хотя время отрезка не вышло')
            elif now >= self.cool_until:
                await self._start(now)

    # ---------------- действия ----------------
    async def _ensure_call(self, now):
        if now - self.last_create < 60:
            return
        self.last_create = now
        self.log('Видеочата нет — создаю.')
        try:
            await self.api.create_call(self.entity, self.cfg.get('title', ''))
        except Exception as ex:
            self.log(f'Не получилось создать видеочат: {type(ex).__name__}: {ex} '
                     '(нужна роль администратора с правом «Управление видеочатами»).')

    async def _start(self, now):
        while self.starts and now - self.starts[0] > START_WINDOW:
            self.starts.popleft()
        if len(self.starts) >= MAX_STARTS:
            pause = min(STORM_PAUSE * 2 ** self.storms, 3600)
            self.storms += 1
            self.cool_until = now + pause
            self.starts.clear()
            self.log(f'Запись включалась {MAX_STARTS} раза за {START_WINDOW // 60} минут и не держится — '
                     f'пауза {pause // 60} минут. Смотрите события выше.')
            return
        fresh = await self.api.get_call(self.entity)          # сверяемся с сервером прямо перед включением
        if fresh is None or fresh.recording:
            return
        self.starts.append(now)
        self.cool_until = now + START_COOLDOWN
        try:
            await self.api.record(fresh, True, self.cfg.get('title', ''))
        except Exception as ex:
            wait = getattr(ex, 'seconds', 0) or 30
            self.cool_until = now + wait
            self.log(f'Не получилось включить запись: {type(ex).__name__}: {ex}. Повторю через {wait} с. '
                     '(Нужны права администратора с «Управление видеочатами».)')
            return
        self.pending_ours = True
        self.log('Запись включена.')

    async def _finish(self, st, now, unplanned, reason):
        seg = self.seg
        try:
            await self.api.record(st, False)
        except Exception as ex:
            self.log(f'Не получилось выключить запись: {type(ex).__name__}: {ex}')
            return
        self.seg = None
        self.cool_until = now + 5
        self.log(f'Запись выключена ({reason}). Жду файл от Telegram.')
        self._deliver_later(seg['start'], now, unplanned, since=now - 5)

    async def _lost(self, now, why):
        seg, self.seg = self.seg, None
        self.cool_until = now + LOST_COOLDOWN
        self.log(f'⚠ {why.capitalize()}. Что было вокруг:')
        for ts, text in self.timeline.tail(15):
            self.log(f'     {_hh(ts)} UTC  {text}')
        self._deliver_later(seg['start'], now, True, since=now - 90)

    def _deliver_later(self, start, end, unplanned, since):
        t = asyncio.ensure_future(self._deliver(start, end, unplanned, since))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def _deliver(self, start, end, unplanned, since):
        try:
            files = await deliver.collect(self.api, since, self.claimed, clock=self.clock, sleep=self.sleep)
            for f in files:
                self.claimed.add(f[0])
            when = f'{deliver.stamp(start, self.cfg["tz"])} — {deliver.stamp(end, self.cfg["tz"])}'
            if not files:
                self.log(f'Файл записи за {when} от Telegram не пришёл (он приходит в «Избранное» того, кто включил запись).')
                await self.api.say(self.target, f'⚠️ Запись {when}: файл от Telegram не пришёл.')
                return
            total = await deliver.publish(self.api, self.target, files, self.cfg.get('title', ''), start, end,
                                          max(60, end - start), self.cfg['tz'], unplanned)
            self.log(f'Выложено файлов: {len(files)}, всего {deliver.hms(total)} из {deliver.hms(end - start)}.')
        except Exception as ex:
            self.log(f'Не получилось выложить запись: {type(ex).__name__}: {ex}')
