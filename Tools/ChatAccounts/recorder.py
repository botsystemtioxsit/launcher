"""Запись видеочатов Telegram — написана заново (версия 2.0), старый код записи удалён целиком.

Что делает, по порядку, для каждого чата скрипта (проверка раз в ~20 секунд):
  1. Узнаёт, идёт ли в чате видеочат. Нет и скрипту разрешено управлять — создаёт его.
  2. Заходит в видеочат молча (тишина в микрофоне) — и сам проверяет раз в 5 минут, что действительно в нём сидит.
  3. Один раз нажимает «Начать запись» (Telegram: phone.toggleGroupCallRecord). Если Telegram сам остановил запись —
     включает заново, но не чаще 2 раз за отрезок и не чаще раза в 2 минуты (иначе в канал сыплются обрывки).
  4. Каждые 180 минут по мировому времени (00:00, 03:00, … UTC): СНАЧАЛА останавливает запись (Telegram присылает файл
     именно когда запись остановлена), потом завершает видеочат, создаёт новый и начинает отрезок заново.
  5. Файлы, которые Telegram прислал в «Избранное», выкладывает в канал записей (ищет до 90 минут после конца отрезка,
     потому что длинный файл приходит не сразу). Параллельно аккаунт пишет в mp3 то, что слышит (с паузами) — второй,
     независимый от серверной записи Telegram файл: по сравнению длин видно, где обрывается запись.
Всё состояние — в engine.state (его сохраняет облако), поэтому следующий запуск подхватывает идущий видеочат.
"""
import asyncio
import os
import random
import time

from telethon import errors
from telethon.tl import functions, types
from telethon.tl.types import Channel, User

import rules
import store

SLOT_MIN = 180                 # отрезок записи: каждые 3 часа по мировому времени
TICK_S = 20                    # как часто смотрим на каждый чат
FIRST_DELIVERY_S = 240         # раньше 4 минут после конца отрезка файлов искать рано
LATE_S = 5400                  # файлы отрезка ищем до 90 минут после его конца
GIVE_UP_S = 86400              # не вышло выложить — ждём сутки и бросаем
MAX_PRESSES = 2                # «Начать запись» на один отрезок: первое нажатие + одно повторное
PRESS_GAP_S = 120
PAUSE_S = 3                    # пауза после завершения видеочата и остановки записи
JOIN_RETRY_S = 300             # после 3 неудачных заходов подряд — пауза 5 минут
CHECK_IN_CALL_S = 300          # как часто проверять, что аккаунт правда сидит в видеочате
NOGO_S = 600                   # нет прав на видеочат — не мучаем Telegram 10 минут
SILENCE_RATE = 16000
SILENCE_SECONDS = 600
OWN_MIN_BYTES = 4096


def _slot(now):
    return int(now // (SLOT_MIN * 60))


class Recorder:
    def __init__(self, eng):
        self.e = eng
        self.tgcs = {}               # имя аккаунта -> PyTgCalls
        self.own = {}                # (аккаунт, чат) -> путь mp3, который пишется сейчас
        self.fail = {}               # (скрипт, чат) -> [число неудач захода подряд, когда последняя]
        self.nogo = {}               # (скрипт, чат) -> до какого времени не трогаем видеочат (нет прав)
        self.checked = {}            # (аккаунт, чат) -> когда последний раз проверяли «я в видеочате»
        self.report_at = {}          # (скрипт, чат) -> когда писали часовой отчёт
        self.said = {}               # (скрипт, чат, тема) -> когда писали в журнал (чтобы не повторять одно и то же)

    # ---------- мелочи ----------
    @property
    def log(self):
        return self.e.log

    def _say(self, s, chat, topic, text, every=1800):
        """Строка в журнал не чаще раза в `every` секунд на тему (повторяющиеся сбои не засоряют журнал)."""
        k = (s['name'], str(chat), topic)
        t = time.time()
        if t - self.said.get(k, 0) >= every:
            self.said[k] = t
            self.log(f'«{s["name"]}»: {text}')

    def _state(self, s, chat):
        key = f'rec2|{s["name"]}|{chat}'
        st = self.e.state.get(key)
        if not isinstance(st, dict):
            st = {}
        st.setdefault('cur', {}); st.setdefault('pend', []); st.setdefault('sent', [])
        # записи прежнего движка (rec|…), которые ещё ждут выкладки, не теряем
        old = self.e.state.get(f'rec|{s["name"]}|{chat}')
        if isinstance(old, dict) and old.get('pend'):
            for p in old.get('pend') or []:
                if isinstance(p, dict) and p.get('started'):
                    st['pend'].append({'started': p['started'], 'ended': p.get('ended'), 'why': p.get('why', '')})
            st['sent'] = list(dict.fromkeys(st['sent'] + [x for x in (old.get('sent') or []) if isinstance(x, int)]))
            old['pend'] = []
        self.e.state[key] = st
        return st

    def forget(self, name):
        self.tgcs.pop(name, None)

    # ---------- Telegram: видеочат ----------
    async def _call_of(self, c, chat):
        """Идущий в чате видеочат (InputGroupCall) или None."""
        ent = await c.get_entity(int(chat))
        if isinstance(ent, User):
            return None
        self.e.chat_titles[str(chat)] = rules.clean_text(getattr(ent, 'title', '') or '', 80)
        if isinstance(ent, Channel):
            full = await c(functions.channels.GetFullChannelRequest(ent))
        else:
            full = await c(functions.messages.GetFullChatRequest(ent.id))
        return getattr(full.full_chat, 'call', None)

    async def _create_call(self, c, s, chat, dead=None):
        cfg = s['record']
        ent = await c.get_entity(int(chat))
        await c(functions.phone.CreateGroupCallRequest(peer=ent, random_id=random.randint(1, 2 ** 31 - 1), title=cfg.get('title') or None))
        for _ in range(5):                               # старый видеочат Telegram показывает ещё пару секунд
            call = await self._call_of(c, chat)
            if call is not None and not (dead and call.id == dead):
                return call
            await asyncio.sleep(PAUSE_S)
        return None

    async def _rec_started(self, c, call):
        """record_start_date видеочата (число, 0 — запись не идёт) и сам объект."""
        info = await c(functions.phone.GetGroupCallRequest(call, limit=1))
        v = getattr(info.call, 'record_start_date', None)
        return (int(v.timestamp()) if hasattr(v, 'timestamp') else int(v or 0)), info.call

    async def _press(self, c, s, call, start):
        cfg = s['record']
        vid = bool(cfg.get('video'))
        await c(functions.phone.ToggleGroupCallRecordRequest(
            call, start=True if start else None, video=True if (start and vid) else None,
            video_portrait=False if (start and vid) else None, title=(cfg.get('title') or None) if start else None))

    # ---------- Telegram: заход в видеочат (звонки) ----------
    async def _tgc(self, name):
        t = self.tgcs.get(name)
        if t is None:
            from pytgcalls import PyTgCalls, filters
            from pytgcalls.types import ChatUpdate
            t = PyTgCalls(self.e.clients[name])
            self.tgcs[name] = t

            @t.on_update(filters.stream_end)
            async def _again(_c, update):                # тишина кончилась (10 минут) — запускаем снова
                try:
                    if (name, str(update.chat_id)) in self.e.joined and self.e.running:
                        await t.play(update.chat_id, self._silence_stream())
                except Exception as ex:
                    self.log(f'тишина в видеочате не продолжилась — {type(ex).__name__}: {ex}')

            @t.on_update(filters.chat_update(ChatUpdate.Status.LEFT_CALL))
            async def _left(_c, update):                 # аккаунт выбило из видеочата — на ближайшей проверке зайдём снова
                key = (name, str(update.chat_id))
                if key in self.e.joined and self.e.running:
                    self.e.joined.discard(key)
                    self.log('аккаунт выпал из видеочата — зайду снова на ближайшей проверке.')
            await t.start()
        return t

    @staticmethod
    def _silence_stream():
        from ntgcalls import MediaSource
        from pytgcalls.types.raw import AudioParameters, AudioStream, Stream
        path = os.path.join(store.DIR, 'silence.pcm')
        need = SILENCE_RATE * 2 * SILENCE_SECONDS
        if not (os.path.isfile(path) and os.path.getsize(path) == need):
            os.makedirs(store.DIR, exist_ok=True)
            with open(path, 'wb') as f:
                chunk, left = bytes(1024 * 1024), need
                while left > 0:
                    f.write(chunk[:left]); left -= len(chunk)
        return Stream(microphone=AudioStream(MediaSource.FILE, path, AudioParameters(SILENCE_RATE, 1)))

    @staticmethod
    def _own_stream(path):
        """Приём звука видеочата в mp3 (моно, 48 кбит/с — ≈ 65 МБ за 3 часа). Тишина записывается тоже: файл идёт всё время."""
        from ntgcalls import MediaSource
        from pytgcalls.list_to_cmd import list_to_cmd
        from pytgcalls.types import RecordStream
        from pytgcalls.types.raw import AudioParameters, AudioStream
        rs = RecordStream(audio=True, audio_parameters=AudioParameters(48000, 2))
        rs.microphone = AudioStream(MediaSource.SHELL, list_to_cmd([
            'ffmpeg', '-y', '-loglevel', 'quiet', '-f', 's16le', '-ar', '48000', '-ac', '2', '-i', 'pipe:0',
            '-ac', '1', '-ar', '32000', '-codec:a', 'libmp3lame', '-b:a', '48k', '-f', 'mp3', '-flush_packets', '1', path]),
            AudioParameters(48000, 2))
        return rs

    async def _join(self, name, s, chat):
        key = (name, str(chat))
        if key in self.e.joined:
            return True
        f = self.fail.get((s['name'], str(chat)), [0, 0])
        if f[0] >= 3 and time.time() - f[1] < JOIN_RETRY_S:
            return False
        try:
            from pytgcalls.types import GroupCallConfig
            t = await self._tgc(name)
            await t.play(int(chat), self._silence_stream(), GroupCallConfig(auto_start=False))
            self.e.joined.add(key)
            self.checked[key] = time.time()
            self.fail.pop((s['name'], str(chat)), None)
            if (s.get('record') or {}).get('audioRec', True):
                await self._start_own(t, name, s, chat)
            self.log(f'«{s["name"]}»: аккаунт «{name}» зашёл в видеочат {chat} (молча).')
            return True
        except asyncio.CancelledError:
            raise
        except Exception as ex:
            n = f[0] + 1
            self.fail[(s['name'], str(chat))] = [n, time.time()]
            self.log(f'«{s["name"]}»: не удалось зайти в видеочат {chat} ({n}) — {type(ex).__name__}: {ex}')
            if n == 3:
                self.log(f'«{s["name"]}»: после трёх неудач следующая попытка через 5 минут (запись Telegram идёт и без захода).')
            return False

    async def _start_own(self, t, name, s, chat):
        import shutil
        if not shutil.which('ffmpeg'):
            self._say(s, chat, 'ffmpeg', 'ffmpeg не найден — своя запись звука не включена (запись Telegram работает).', 86400)
            return
        d = os.path.join(store.DIR, 'arec')
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f'own-{abs(hash((name, str(chat)))) % 10**8}-{int(time.time())}.mp3')
        try:
            await t.record(int(chat), self._own_stream(path))
        except asyncio.CancelledError:
            raise
        except Exception as ex:
            self.log(f'«{s["name"]}»: своя запись звука не включилась — {type(ex).__name__}: {ex}')
            return
        self.own[(name, str(chat))] = path

    async def _leave(self, name, chat):
        key = (name, str(chat))
        if key not in self.e.joined:
            return
        self.e.joined.discard(key)
        try:
            t = await self._tgc(name)
            await t.leave_call(int(chat))
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    def _take_own(self, name, chat):
        """Закрытый файл собственной записи этого видеочата (путь) или None."""
        p = self.own.pop((name, str(chat)), None)
        return p

    async def _in_call(self, c, call):
        """Правда ли аккаунт сидит в видеочате (по списку участников Telegram)."""
        r = await c(functions.phone.GetGroupParticipantsRequest(call=call, ids=[types.InputPeerSelf()], sources=[], offset='', limit=5))
        return bool(getattr(r, 'participants', None))

    # ---------- один проход по чату ----------
    async def run(self, name, s):
        while self.e.running:
            for chat in s['chats']:
                if not self.e.running:
                    break
                try:
                    await self.tick(name, s, chat)
                except asyncio.CancelledError:
                    raise
                except errors.FloodWaitError as ex:
                    self.log(f'«{s["name"]}»: Telegram просит подождать {ex.seconds} с — жду.')
                    await asyncio.sleep(min(int(ex.seconds) + 1, 300))
                except Exception as ex:
                    self._say(s, chat, 'tick', f'сбой записи видеочата {chat} — {type(ex).__name__}: {ex}', 300)
                await asyncio.sleep(random.uniform(1.0, 3.0))
            await asyncio.sleep(TICK_S * random.uniform(0.9, 1.1))

    async def tick(self, name, s, chat, now=None):
        chat = str(chat)
        now = time.time() if now is None else now
        c = await self.e._client(name)
        cfg = s['record']
        st = self._state(s, chat)
        cur = st['cur']
        if self.nogo.get((s['name'], chat), 0) > now:
            await self._deliver_all(c, name, s, chat, st, now)
            return
        quiet = bool(cfg.get('quietEnabled', True) and cfg.get('quietFrom') and cfg.get('quietTo')
                     and rules.in_quiet(now, cfg.get('tz', 3), cfg['quietFrom'], cfg['quietTo']))
        call = await self._call_of(c, chat)
        try:
            await self._drive(c, name, s, chat, st, call, now, quiet)
        except (errors.ChatAdminRequiredError, errors.ChannelPrivateError, errors.GroupcallForbiddenError, errors.ChatWriteForbiddenError) as ex:
            self.nogo[(s['name'], chat)] = now + NOGO_S
            self.log(f'«{s["name"]}»: у аккаунта нет прав на видеочат в {chat} ({type(ex).__name__}) — проверю снова через 10 минут.')
        await self._deliver_all(c, name, s, chat, st, now)
        self.e.state[f'rec2|{s["name"]}|{chat}'] = st
        self.e._save_state()

    async def _drive(self, c, name, s, chat, st, call, now, quiet):
        cfg = s['record']
        cur = st['cur']
        # 1) «Тролль Тайм»: запись остановлена, аккаунт вышел
        if quiet:
            if cur:
                await self._finish(c, name, s, chat, st, call, now, 'quiet', discard=False)
                self.log(f'«{s["name"]}»: начался Тролль Тайм — запись остановлена, аккаунт вышел из видеочата.')
            await self._leave(name, chat)
            return
        # 2) смена отрезка по мировому времени (только если видеочатом управляем мы)
        if cfg.get('manage') and cur and call is not None and cur.get('call') == call.id and cur.get('slot') != _slot(now):
            await self._finish(c, name, s, chat, st, call, now, 'timer', discard=True)
            cur = st['cur']
            self.log(f'«{s["name"]}»: видеочат в {chat} завершён (граница отрезка, {SLOT_MIN} мин.). Запускаю новый.')
            await asyncio.sleep(PAUSE_S)
            call = None
        # 3) видеочат закончился сам или его завершили вручную — отрезок закрываем
        if cur and (call is None or call.id != cur.get('call')):
            await self._finish(c, name, s, chat, st, None, now, 'manual', discard=False)
            cur = st['cur']
        # 4) нет видеочата — создаём (если разрешено)
        if call is None:
            if not cfg.get('manage'):
                return
            call = await self._create_call(c, s, chat, st.get('dead'))
            if call is None:
                self._say(s, chat, 'nocall', f'видеочат в {chat} не создался (Telegram не показал его) — попробую снова.', 300)
                return
            st.pop('dead', None)
            self.log(f'«{s["name"]}»: новый видеочат в {chat} создан.')
        # 5) начало отрезка
        if not cur:
            cur.update({'call': call.id, 'slot': _slot(now), 'started': now, 'presses': 0, 'last_press': 0})
        # 6) заход (молча) + проверка, что аккаунт правда в видеочате
        if cfg.get('join', True):
            key = (name, chat)
            if key in self.e.joined and now - self.checked.get(key, 0) >= CHECK_IN_CALL_S:
                self.checked[key] = now
                try:
                    if not await self._in_call(c, call):
                        self.log(f'«{s["name"]}»: аккаунта нет в списке участников видеочата — захожу заново.')
                        await self._leave(name, chat)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    pass
            await self._join(name, s, chat)
        # 7) запись Telegram
        await self._ensure_record(c, s, chat, cur, call, now)
        # 8) раз в час — строка в журнал о состоянии
        self._hourly(s, chat, st, cur, now)

    async def _ensure_record(self, c, s, chat, cur, call, now):
        rsd, _ = await self._rec_started(c, call)
        if rsd:
            if not cur.get('presses') and not cur.get('foreign') and not cur.get('seen_on'):
                cur['foreign'] = True
                self.log(f'«{s["name"]}»: запись в {chat} уже идёт (включил кто-то другой) — к нам она придёт только если он тоже админ-аккаунт этого скрипта.')
            cur['seen_on'] = True
            if cur.get('rsd') and cur['rsd'] != rsd:
                self.log(f'«{s["name"]}»: Telegram перезапустил запись в {chat} (дата начала {cur["rsd"]} → {rsd}).')
            cur['rsd'] = rsd
            return
        if cur.get('foreign'):
            return
        n = int(cur.get('presses') or 0)
        if n >= MAX_PRESSES or now - float(cur.get('last_press') or 0) < PRESS_GAP_S:
            if n >= MAX_PRESSES:
                self._say(s, chat, 'off', f'запись в {chat} не идёт, а нажатий уже {n} — больше не нажимаю в этом отрезке.', 1800)
            return
        try:
            await self._press(c, s, call, True)
        except errors.GroupcallNotModifiedError:
            pass                                          # Telegram: запись уже включена
        cur['presses'] = n + 1; cur['last_press'] = now
        if n == 0:
            self.log(f'«{s["name"]}»: в чате {chat} идёт видеочат — запись включена (нажато 1 раз).')
        else:
            self.log(f'«{s["name"]}»: Telegram остановил запись в {chat} — включил заново ({n + 1} из {MAX_PRESSES}).')

    def _hourly(self, s, chat, st, cur, now):
        k = (s['name'], chat)
        if now - self.report_at.get(k, 0) < 3600:
            return
        self.report_at[k] = now
        mins = int((now - float(cur.get('started') or now)) // 60)
        self.log(f'«{s["name"]}»: отчёт: видеочат идёт, запись {"ИДЁТ" if cur.get("rsd") else "НЕ идёт"}; отрезок идёт {mins} мин.; '
                 f'нажатий записи: {cur.get("presses", 0)}; ждёт выкладки: {len(st["pend"])}; Telegram перезапускал запись: {cur.get("rchg", 0)}.')

    # ---------- конец отрезка ----------
    async def _finish(self, c, name, s, chat, st, call, now, why, discard):
        """Закрывает отрезок: останавливает запись Telegram (файл придёт после остановки), выходит, при необходимости завершает видеочат."""
        cur = st['cur']
        if call is not None and cur.get('presses') and not cur.get('foreign'):
            try:
                rsd, _ = await self._rec_started(c, call)
                if rsd:
                    await self._press(c, s, call, False)
                    await asyncio.sleep(PAUSE_S)
            except asyncio.CancelledError:
                raise
            except errors.GroupcallNotModifiedError:
                pass
            except Exception as ex:
                self.log(f'«{s["name"]}»: запись перед завершением остановить не вышло — {type(ex).__name__}: {ex}')
        await self._leave(name, chat)
        own = self._take_own(name, chat)
        if discard and call is not None:
            await c(functions.phone.DiscardGroupCallRequest(call))
            st['dead'] = call.id
        seg = {'started': cur.get('started', now), 'ended': now, 'why': '' if why == 'timer' else why}
        if own:
            seg['own'] = [own]
        if cur.get('foreign'):
            seg['foreign'] = True
        st['pend'].append(seg)
        st['cur'] = {}
        self.e._save_state()

    # ---------- выкладка ----------
    async def _deliver_all(self, c, name, s, chat, st, now):
        keep = []
        for seg in st['pend']:
            res = await self._deliver(c, name, s, chat, seg, st['sent'], now)
            if res == 'done':
                continue
            if res == 'late' and now - seg['ended'] <= LATE_S:
                keep.append(seg); continue
            if res == 'late':
                continue
            if res == 'blocked' and now - seg['ended'] > GIVE_UP_S:
                self.log(f'«{s["name"]}»: запись из {chat} так и не удалось выложить за сутки — убираю.')
                continue
            if res == 'wait' and now - seg['ended'] > max(rules.wait_seconds(s['record'].get('waitMin', 30)), LATE_S):
                self.log(f'«{s["name"]}»: запись видеочата из {chat} не появилась в «Избранном» за {int((now - seg["ended"]) // 60)} мин.')
                continue
            keep.append(seg)
        st['pend'] = keep
        st['sent'] = st['sent'][-30:]

    async def _deliver(self, c, name, s, chat, seg, sent, now):
        """'done' — всё выложено и ждать нечего, 'late' — выложено, но запоздавшие части ещё могут прийти,
        'wait' — файлов пока нет, 'blocked' — выложить не вышло."""
        cfg = s['record']
        target = int(cfg['target'])
        started, ended = float(seg.get('started', 0)), float(seg.get('ended', now))
        if now - ended < FIRST_DELIVERY_S:
            return 'wait'
        blocked = False
        # свой файл (звук с паузами)
        for p in list(seg.get('own') or []):
            if not os.path.isfile(p) or os.path.getsize(p) < OWN_MIN_BYTES:
                seg['own'].remove(p)
                continue
            span = int(ended - started)
            cap = rules.clean_text(rules.rec_caption(self.e.chat_titles.get(chat) or chat, started, ended, cfg.get('tz', 3), seg.get('why', ''))
                                   + f'\n🎧 Своя запись звука (с паузами), отрезок {rules.fmt_len(span)}. Рядом — запись Telegram.', 600)
            try:
                await c.send_file(target, p, caption=cap)
                seg['own'].remove(p)
                try: os.remove(p)
                except OSError: pass
                self.log(f'«{s["name"]}»: своя запись звука из {chat} выложена в канал записей.')
            except asyncio.CancelledError:
                raise
            except Exception as ex:
                blocked = True
                self._say(s, chat, 'ownsend', f'свою запись звука выложить не вышло — {type(ex).__name__}: {ex}', 600)
        # файлы Telegram
        until = ended + LATE_S
        found = []
        async for m in c.iter_messages('me', limit=100):
            ts = m.date.timestamp()
            if ts < started - 120:
                break
            if ts > until:
                continue
            if m.media and (m.audio or m.video or m.voice or m.document) and m.id not in sent:
                found.append(m)
        if found and now - max(m.date.timestamp() for m in found) < 30:
            return 'wait'                                  # части приходят пачкой — даём дойти остальным
        found.reverse()
        if found:
            durs = [int(getattr(getattr(m, 'file', None), 'duration', 0) or 0) for m in found]
            self.log(f'«{s["name"]}»: в «Избранном» нашёл частей записи из {chat}: {len(found)} (длины: ' + ', '.join(rules.fmt_len(d) for d in durs)
                     + f'); отрезок длился {rules.fmt_len(int(ended - started))}.')
            done0 = int(seg.get('done', 0)); total = max(done0 + len(found), int(seg.get('total', 0)))
            for i, m in enumerate(found):
                d = int(seg.get('done', 0))
                part = (d + 1, total, durs[i]) if total > 1 else None
                cap = rules.clean_text(rules.rec_caption(self.e.chat_titles.get(chat) or chat, started, ended, cfg.get('tz', 3), seg.get('why', ''),
                                                          (int(seg.get('dur_sum', 0)) + durs[i]) if d + 1 >= total else None, part), 600)
                try:
                    await c.send_file(target, m.media, caption=cap)
                except asyncio.CancelledError:
                    raise
                except Exception as ex:
                    blocked = True
                    self._say(s, chat, 'send', f'выложить запись не вышло — {type(ex).__name__}: {ex}', 600)
                    break
                sent.append(m.id); seg['done'] = d + 1; seg['total'] = total; seg['dur_sum'] = int(seg.get('dur_sum', 0)) + durs[i]
                self.log(f'«{s["name"]}»: запись видеочата из {chat} выложена (часть {d + 1} из {total}).')
        if blocked:
            return 'blocked'
        if seg.get('done'):
            return 'late'
        return 'wait'

    # ---------- остановка ----------
    async def stop(self):
        """Выходим из видеочатов. Запись Telegram не останавливаем: видеочат и запись продолжит следующий запуск облака."""
        for (n, ch) in list(self.e.joined):
            await self._leave(n, ch)
        self.tgcs.clear()
