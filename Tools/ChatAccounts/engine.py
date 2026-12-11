"""Движок: подключает ваши аккаунты (Telethon / MTProto) и выполняет скрипты из rules.py.

Жёсткие границы (проверяются здесь, а не только в окне):
 • пишет только в чаты из скрипта и только в группы/каналы — любая цель-человек отклоняется;
 • нет сбора участников, нет личных сообщений, нет вступления в чаты и добавления людей;
 • интервалы, суточные лимиты, пауза между любыми двумя сообщениями аккаунта и случайные задержки;
 • FloodWait и запрет писать → пауза или отключение чата, а не упорство.
"""
import asyncio
import os
import random
import threading
from datetime import datetime, timezone

from telethon import TelegramClient, events, errors
from telethon.sessions import StringSession
from telethon.tl import functions
from telethon.tl.types import User, Channel

import rules
import store

LOGIN_TIMEOUT_S = 45


def explain(exc):
    """Понятная причина по-русски вместо технической ошибки."""
    n = type(exc).__name__
    table = {
        'ApiIdInvalidError': 'api_id или api_hash неверные. Проверьте их на my.telegram.org → API development tools.',
        'PhoneNumberInvalidError': 'Номер телефона неверный. Проверьте код страны и цифры.',
        'PhoneNumberBannedError': 'Этот номер заблокирован Telegram.',
        'PhoneNumberFloodError': 'Слишком много попыток для этого номера. Подождите несколько часов.',
        'PhoneNumberUnoccupiedError': 'На этот номер не зарегистрирован Telegram.',
        'PhoneCodeInvalidError': 'Код неверный. Скопируйте код из Telegram заново.',
        'PhoneCodeExpiredError': 'Код устарел. Нажмите «Отправить код» ещё раз и введите новый.',
        'PasswordHashInvalidError': 'Пароль 2FA неверный.',
        'SessionPasswordNeededError': 'Нужен пароль 2FA.',
        'TimeoutError': 'Нет ответа от Telegram за ' + str(LOGIN_TIMEOUT_S) + ' секунд. Проверьте интернет; если Telegram у вас блокируется, включите VPN.',
        'ConnectionError': 'Нет соединения с Telegram. Проверьте интернет или VPN.',
        'OSError': 'Нет соединения с Telegram. Проверьте интернет или VPN.',
    }
    if n == 'FloodWaitError':
        return f'Telegram просит подождать {getattr(exc, "seconds", "?")} с. Попробуйте позже.'
    return table.get(n) or (f'{n}: {exc}' if str(exc) else n)


RECORD_CHAT_GAP = (1.0, 3.0)   # пауза между проверками разных чатов
ACCOUNT_GAP_S = 4          # минимум между двумя сообщениями одного аккаунта


class Engine:
    def __init__(self, log):
        self.log = log                      # log(текст) — вызывается из любого потока
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.clients = {}                   # имя аккаунта -> TelegramClient
        self.locks = {}                     # имя аккаунта -> (Lock, время последней отправки)
        self.tasks = []
        self.pending = {}                   # вход в процессе: имя -> (client, phone)
        self.running = False
        self.state = store.load_json('state.json', {})
        self.dead = set()                   # (скрипт, чат), где писать нельзя
        self.chat_titles = {}               # номер чата -> название (для подписи к записи)
        self.rec_dead = set()               # (скрипт, чат), где записывать видеочат нельзя (нет прав)

    # ---------- обвязка ----------
    def submit(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def _save_state(self):
        try:
            store.save_json('state.json', self.state)
        except OSError as e:
            self.log(f'Не удалось сохранить состояние: {e}')

    # ---------- вход в аккаунт ----------
    async def login_send_code(self, name, api_id, api_hash, phone):
        old = self.pending.pop(name, None)
        if old:
            try:
                await old[0].disconnect()
            except Exception:
                pass
        c = TelegramClient(StringSession(), int(api_id), api_hash)
        try:
            await asyncio.wait_for(c.connect(), LOGIN_TIMEOUT_S)
            sent = await asyncio.wait_for(c.send_code_request(phone), LOGIN_TIMEOUT_S)
        except BaseException:
            try:
                await c.disconnect()
            except Exception:
                pass
            raise
        self.pending[name] = (c, phone, int(api_id), api_hash)
        # куда Telegram отправил код — подсказка человеку (приложение Telegram, SMS, звонок)
        return type(getattr(sent, 'type', None)).__name__

    async def login_confirm(self, name, code, password=None):
        if name not in self.pending:
            raise RuntimeError('Сначала нажмите «Отправить код в Telegram».')
        c, phone, api_id, api_hash = self.pending[name]
        try:
            if password and not code:
                await asyncio.wait_for(c.sign_in(password=password), LOGIN_TIMEOUT_S)
            else:
                await asyncio.wait_for(c.sign_in(phone, code), LOGIN_TIMEOUT_S)
        except errors.SessionPasswordNeededError:
            if not password:
                return 'password'
            await asyncio.wait_for(c.sign_in(password=password), LOGIN_TIMEOUT_S)
        store.save_account(name, api_id, api_hash, phone, c.session.save())
        me = await c.get_me()
        await c.disconnect()
        self.pending.pop(name, None)
        return 'ok:' + ((me.first_name or '') + ' ' + (me.last_name or '')).strip()

    # ---------- чаты аккаунта (для выбора в окне) ----------
    async def list_chats(self, name):
        c = await self._client(name)
        res = []
        async for d in c.iter_dialogs(limit=300):
            if d.is_group or d.is_channel:
                res.append((str(d.id), (d.title or str(d.id))[:80]))
        return res

    async def _client(self, name):
        c = self.clients.get(name)
        if c and c.is_connected():
            return c
        sec = store.load_secret(name)
        acc = store.list_accounts().get(name)
        if not acc:
            raise RuntimeError('аккаунт не найден')
        c = TelegramClient(StringSession(sec['session']), int(acc['apiId']), sec['apiHash'])
        await c.connect()
        if not await c.is_user_authorized():
            raise RuntimeError(f'аккаунт «{name}» разлогинен — добавьте его заново')
        await c.get_dialogs(limit=300)      # прогрев кэша, чтобы находить чаты по номеру
        self.clients[name] = c
        self.locks[name] = [asyncio.Lock(), 0.0]
        return c

    # ---------- запуск / остановка ----------
    async def start(self, scripts):
        if self.running:
            return
        self.running = True
        self.dead.clear()
        self.rec_dead.clear()
        by_acc = {}
        for s in scripts:
            if s.get('enabled', True):
                by_acc.setdefault(s['account'], []).append(s)
        if not by_acc:
            self.running = False
            self.log('Нет включённых скриптов.')
            return
        for name, lst in by_acc.items():
            try:
                c = await self._client(name)
            except Exception as e:
                self.log(f'Аккаунт «{name}»: не подключился — {e}')
                continue
            for s in lst:
                self._attach(c, name, s)
            self.log(f'Аккаунт «{name}»: запущено скриптов — {len(lst)}')

    async def stop(self):
        self.running = False
        for t in self.tasks:
            t.cancel()
        self.tasks = []
        for c in self.clients.values():
            try:
                for cb, ev in list(c.list_event_handlers()):
                    c.remove_event_handler(cb, ev)
            except Exception:
                pass
            try:
                await c.disconnect()
            except Exception:
                pass
        self.clients.clear()
        self.locks.clear()
        self.log('Остановлено.')

    # ---------- общая отправка с предохранителями ----------
    async def _send(self, name, s, chat_id, text, reply_to=None, file=None):
        key = (s['name'], chat_id)
        if key in self.dead:
            return False
        c = self.clients[name]
        lock = self.locks[name]
        async with lock[0]:
            wait = ACCOUNT_GAP_S - (asyncio.get_event_loop().time() - lock[1])
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                ent = await c.get_entity(int(chat_id))
                if isinstance(ent, User):               # личные сообщения запрещены в принципе
                    self.dead.add(key)
                    self.log(f'«{s["name"]}»: {chat_id} — это не чат, пропускаю навсегда.')
                    return False
                if file:
                    await c.send_file(ent, file, caption=text, reply_to=reply_to)
                else:
                    await c.send_message(ent, text, reply_to=reply_to)
                lock[1] = asyncio.get_event_loop().time()
                return True
            except errors.FloodWaitError as e:
                self.log(f'«{s["name"]}»: Telegram просит подождать {e.seconds} с — жду.')
                if e.seconds > 3600:
                    self.dead.add(key)
                    self.log(f'«{s["name"]}»: ожидание слишком долгое — чат отключён до перезапуска. Проверьте аккаунт в Telegram.')
                else:
                    await asyncio.sleep(e.seconds + 5)
            except (errors.ChatWriteForbiddenError, errors.UserBannedInChannelError, errors.ChannelPrivateError,
                    errors.ChatAdminRequiredError) as e:
                self.dead.add(key)
                self.log(f'«{s["name"]}»: в чате {chat_id} писать нельзя ({type(e).__name__}) — чат отключён.')
            except Exception as e:
                self.log(f'«{s["name"]}»: ошибка отправки — {type(e).__name__}: {e}')
        return False

    # ---------- действия ----------
    def _attach(self, client, name, s):
        chats = [int(x) for x in s['chats']]
        if s['post']['enabled']:
            self.tasks.append(self.loop.create_task(self._post_loop(name, s)))
        if (s.get('record') or {}).get('enabled'):
            self.tasks.append(self.loop.create_task(self._record_loop(name, s)))
        if s['replies']:
            client.add_event_handler(self._reply_handler(name, s), events.NewMessage(chats=chats, incoming=True))

    async def _post_loop(self, name, s):
        cfg = s['post']
        while self.running:
            try:
                now = datetime.now(timezone.utc)
                for chat in s['chats']:
                    k = f'post|{s["name"]}|{chat}'
                    st = self.state.get(k, {})
                    if (s['name'], chat) in self.dead or not rules.post_due(st, cfg, now):
                        continue
                    await asyncio.sleep(random.uniform(1, 45))
                    text, st = rules.pick_variant(cfg['variants'], cfg['order'], st)
                    img = cfg.get('image') or None
                    if img and not os.path.isfile(img):
                        self.log(f'«{s["name"]}»: файл картинки не найден ({img}) — отправляю без неё.')
                        img = None
                    if await self._send(name, s, chat, rules.fill(text, '', ''), None, img):
                        self.state[k] = rules.after_post(st, cfg, datetime.now(timezone.utc))
                        self._save_state()
                        self.log(f'«{s["name"]}»: отправлено в {chat}.')
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'«{s["name"]}»: сбой цикла — {e}')
                await asyncio.sleep(60)

    # ---------- запись видеочата Telegram ----------
    # Только чаты из скрипта, где аккаунт уже состоит. Запись включает сам Telegram (нужно право
    # «Управление видеочатами»), готовая запись приходит в «Избранное» аккаунта — оттуда она
    # пересылается в выбранный чат. Программа в видеочат не заходит, звук не слушает и не передаёт.
    async def _chat_call(self, c, chat_id):
        """Идущий в чате видеочат (InputGroupCall) или None."""
        ent = await c.get_entity(int(chat_id))
        if isinstance(ent, User):
            return None
        self.chat_titles[str(chat_id)] = rules.clean_text(getattr(ent, 'title', '') or '', 80)
        if isinstance(ent, Channel):
            full = await c(functions.channels.GetFullChannelRequest(ent))
        else:
            full = await c(functions.messages.GetFullChatRequest(ent.id))
        return getattr(full.full_chat, 'call', None)

    async def _deliver_recording(self, name, s, chat, st):
        """Ищет запись в «Избранном» и выкладывает в целевой чат. True — выложена."""
        c = self.clients[name]
        cfg = s['record']
        since = float(st.get('started', 0)) - 120
        async for m in c.iter_messages('me', limit=15):
            if m.date.timestamp() < since:
                break
            if not m.media or not (m.audio or m.video or m.voice or m.document):
                continue
            if m.id in (st.get('sent') or []):
                continue
            title = self.chat_titles.get(chat) or chat
            cap = rules.clean_text(f'🎙 Запись видеочата — {title}', 200)
            if await self._send(name, s, cfg['target'], cap, None, m.media):
                st['sent'] = (st.get('sent') or [])[-9:] + [m.id]
                self.log(f'«{s["name"]}»: запись видеочата из {chat} выложена в {cfg["target"]}.')
                return True
            return False
        return False

    async def _record_tick(self, name, s, now_ts):
        c = self.clients[name]
        cfg = s['record']
        for chat in s['chats']:
            if (s['name'], chat) in self.rec_dead:
                continue
            k = f'rec|{s["name"]}|{chat}'
            st = self.state.get(k, {})
            try:
                call = await self._chat_call(c, chat)
                action, new = rules.rec_step(st, call.id if call else None, now_ts, cfg['waitMin'])
                if action == 'start':
                    if st.get('ended'):                         # прошлая запись ещё не выложена — пробуем в последний раз
                        await self._deliver_recording(name, s, chat, st)
                    info = await c(functions.phone.GetGroupCallRequest(call, limit=1))
                    if getattr(info.call, 'record_start_date', None):
                        self.log(f'«{s["name"]}»: в {chat} запись уже идёт (её включил другой админ) — к нам она не придёт.')
                        self.state[k] = {'call': call.id, 'started': now_ts, 'foreign': True}
                    else:
                        await c(functions.phone.ToggleGroupCallRecordRequest(
                            call, start=True, video=bool(cfg['video']) or None, title=cfg['title'] or None))
                        self.state[k] = new
                        self.log(f'«{s["name"]}»: в чате {chat} идёт видеочат — запись включена.')
                    self._save_state()
                elif action == 'wait':
                    if st.get('foreign'):
                        self.state[k] = {}
                    elif await self._deliver_recording(name, s, chat, new):
                        self.state[k] = {'sent': new.get('sent', [])}
                    else:
                        self.state[k] = new
                    self._save_state()
                elif action == 'give_up':
                    self.log(f'«{s["name"]}»: запись видеочата из {chat} не появилась в «Избранном» за {cfg["waitMin"]} мин.')
                    self.state[k] = {'sent': st.get('sent', [])}
                    self._save_state()
                elif new != st:
                    self.state[k] = new
                    self._save_state()
            except asyncio.CancelledError:
                raise
            except (errors.ChatAdminRequiredError, errors.GroupcallForbiddenError, errors.ChannelPrivateError) as e:
                self.rec_dead.add((s['name'], chat))
                self.log(f'«{s["name"]}»: в чате {chat} записывать видеочат нельзя ({type(e).__name__}) — нужны права '
                         f'«Управление видеочатами» у аккаунта. Чат отключён до перезапуска.')
            except errors.FloodWaitError as e:
                self.log(f'«{s["name"]}»: Telegram просит подождать {e.seconds} с — жду.')
                await asyncio.sleep(min(e.seconds, 600) + 5)
            except Exception as e:
                self.log(f'«{s["name"]}»: запись видеочата в {chat} — {type(e).__name__}: {e}')
            await asyncio.sleep(random.uniform(*RECORD_CHAT_GAP))

    async def _record_loop(self, name, s):
        while self.running:
            try:
                await self._record_tick(name, s, datetime.now(timezone.utc).timestamp())
                await asyncio.sleep(rules.jitter(rules.REC_POLL_S))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'«{s["name"]}»: сбой записи видеочата — {e}')
                await asyncio.sleep(60)

    def _reply_handler(self, name, s):
        async def h(ev):
            try:
                if not self.running or ev.out:
                    return
                sender = await ev.get_sender()
                if not sender or getattr(sender, 'bot', False):
                    return
                text = rules.reply_for(s['replies'], ev.raw_text)
                if not text:
                    return
                k = f'reply|{s["name"]}|{ev.chat_id}'
                ok, self.state[k] = rules.gate(self.state.get(k, {}), datetime.now(timezone.utc), rules.REPLY_COOLDOWN_S, rules.REPLY_MAX_PER_DAY)
                if not ok:
                    return
                await asyncio.sleep(random.uniform(5, 20))
                if await self._send(name, s, str(ev.chat_id), rules.fill(text, getattr(sender, 'first_name', '') or '', ''), ev.id):
                    self.log(f'«{s["name"]}»: ответ в {ev.chat_id}.')
            except Exception as e:
                self.log(f'«{s["name"]}»: ответ не вышел — {e}')
        return h
