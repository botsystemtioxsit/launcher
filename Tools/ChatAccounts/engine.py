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
import time
from datetime import datetime, timezone

from telethon import TelegramClient, events, errors
from telethon.sessions import StringSession
from telethon.tl import functions, types
from telethon.tl.types import User, Channel, ChannelParticipantsAdmins

import rules
import store
from version import VERSION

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
        'AuthKeyDuplicatedError': 'Этот вход использовали с двух адресов сразу (например, на компьютере и в облаке), и Telegram его закрыл навсегда. '
                                  'Удалите аккаунт во вкладке «Аккаунты» и добавьте заново по коду. Один и тот же вход нельзя держать в двух местах — для облака заведите отдельный.',
        'AuthKeyUnregisteredError': 'Telegram больше не принимает этот вход. Удалите аккаунт во вкладке «Аккаунты» и добавьте заново по коду.',
        'SessionRevokedError': 'Этот вход закрыт в Telegram (Настройки → Устройства). Удалите аккаунт во вкладке «Аккаунты» и добавьте заново по коду.',
        'UserDeactivatedError': 'Аккаунт Telegram удалён или заблокирован.',
        'UserDeactivatedBanError': 'Аккаунт Telegram заблокирован.',
    }
    if n == 'FloodWaitError':
        return f'Telegram просит подождать {getattr(exc, "seconds", "?")} с. Попробуйте позже.'
    return table.get(n) or (f'{n}: {exc}' if str(exc) else n)


RECORD_CHAT_GAP = (1.0, 3.0)        # пауза между проверками разных чатов
def _now():
    return time.time()


VC_MSG_MAX = 120                   # Telegram: сообщение внутри видеочата не длиннее 128 знаков (запас на разметку)
TITLE_EVERY_S = 60                # как часто обновлять счётчик времени в названии видеочата
FIRST_DELIVERY_S = 240          # запись приходит из Telegram через 2–4 минуты после конца: раньше не выкладываем, чтобы не отправить только часть
LATE_PARTS_S = 5400              # после выкладки ещё столько секунд проверяем, не пришли ли запоздавшие части

RELOAD_COOLDOWN_S = 300             # «перезагрузить» в видеочате: не чаще раза в 5 минут
RESTART_PAUSE_S = 3.0               # пауза между «завершили» и «создаём новый видеочат»
ACCOUNT_GAP_S = 4          # минимум между двумя сообщениями одного аккаунта


STEP_NAMES = {
    'GetFullChannelRequest': 'узнать о видеочате', 'GetFullChatRequest': 'узнать о видеочате',
    'CreateGroupCallRequest': 'создать видеочат', 'DiscardGroupCallRequest': 'завершить видеочат',
    'ToggleGroupCallRecordRequest': 'включить запись', 'GetGroupCallRequest': 'прочитать видеочат',
}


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
        self.tick_locks = {}
        self.joined = set()                 # (имя аккаунта, чат), где аккаунт сидит в видеочате (ведёт recorder.py)
        self.chat_titles = {}               # номер чата -> название
        self.dead = set()                   # (скрипт, чат), где писать нельзя
        self.recorder = None                # recorder.Recorder: вся запись видеочатов
        self.send_err = None                # почему последняя отправка «мягкого» режима не прошла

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
        await self.drop_client(name)                    # прежняя связь под этим именем больше не годится
        me = await c.get_me()
        await c.disconnect()
        self.pending.pop(name, None)
        return 'ok:' + ((me.first_name or '') + ' ' + (me.last_name or '')).strip()

    async def drop_client(self, name):
        """Забывает подключённого клиента аккаунта (удалили аккаунт или вошли в него заново): иначе запуск
        продолжал бы работать со старой, уже недействительной связью, пока не нажата «Остановить»."""
        c = self.clients.pop(name, None)
        self.locks.pop(name, None)
        if self.recorder is not None:
            self.recorder.forget(name)
        for key in [k for k in self.joined if k[0] == name]:
            self.joined.discard(key)
        if c is not None:
            try:
                await c.disconnect()
            except Exception:
                pass

    # ---------- чаты аккаунта (для выбора в окне) ----------
    async def list_chats(self, name):
        c = await self._client(name)
        res = []
        async for d in c.iter_dialogs(limit=300):
            if d.is_group or d.is_channel:
                res.append((str(d.id), (d.title or str(d.id))[:80]))
        return res

    async def list_chats_info(self, name):
        """Чаты и каналы аккаунта с пометками «админ» и «может вести видеочат» — для окна выбора в панели."""
        c = await self._client(name)
        res = []
        async for d in c.iter_dialogs(limit=300):
            if not (d.is_group or d.is_channel):
                continue
            ent = d.entity
            creator = bool(getattr(ent, 'creator', False))
            rights = getattr(ent, 'admin_rights', None)
            res.append({'id': str(d.id), 'title': ' '.join(rules.clean_text(d.title or '', 80).split()) or str(d.id),
                        'kind': 'channel' if (d.is_channel and not getattr(ent, 'megagroup', False)) else 'group',
                        'admin': bool(creator or rights is not None),
                        'call': bool(creator or (rights is not None and getattr(rights, 'manage_call', False)))})
        return res

    async def resolve_link(self, name, text):
        """Ссылка на чат/канал → (номер, название). Только чаты, где аккаунт уже состоит: сама программа никуда не вступает."""
        kind = rules.parse_chat_link(text)
        if not kind:
            raise RuntimeError('Не похоже на ссылку на чат. Пример: https://t.me/имя_чата или https://t.me/+AbCdEf…')
        c = await self._client(name)
        what, val = kind
        if what == 'invite':
            info = await c(functions.messages.CheckChatInviteRequest(val))
            ent = getattr(info, 'chat', None)
            if type(info).__name__ != 'ChatInviteAlready' or ent is None:
                raise RuntimeError('Аккаунт не состоит в этом чате. Вступите в него сами в Telegram, потом вставьте ссылку ещё раз '
                                   '(программа сама никуда не вступает).')
        else:
            ent = await c.get_entity(val if what == 'user' else int(val))
        if isinstance(ent, User):
            raise RuntimeError('Это человек, а не чат или канал.')
        from telethon import utils
        return str(utils.get_peer_id(ent)), rules.clean_text(getattr(ent, 'title', '') or '', 80) or 'чат'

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

    async def _apply_profile(self, c, name):
        """Ставит на аккаунт оформление, которое владелец задал в панели (self.profile_override): название, описание (с версией программы),
        аватарка. Всё только если отличается. Если оформление в панели не задано — профиль не трогаем совсем.
        Любой сбой — строка в журнале, работа не страдает."""
        ov = getattr(self, 'profile_override', None)
        if not ov:
            return
        try:
            me = await c.get_me()
            full = await c(functions.users.GetFullUserRequest(types.InputUserSelf()))
            cur_about = getattr(getattr(full, 'full_user', None), 'about', '') or ''
            limit = 140 if len(cur_about) > rules.BIO_MAX else rules.BIO_MAX
            want_name = str(ov['name'])[:64]
            base = str(ov.get('about') or '')
            want_about = rules.bio_with_version(base, VERSION, limit) if ov.get('showVer', True) and base else base[:limit]
            if want_about is None:
                want_about = base[:limit]
            cur_name = ' '.join(x for x in [getattr(me, 'first_name', '') or '', getattr(me, 'last_name', '') or ''] if x)
            kw = {}
            if cur_name != want_name:
                kw['first_name'] = want_name; kw['last_name'] = ''
            if cur_about != want_about:
                kw['about'] = want_about
            if kw:
                await c(functions.account.UpdateProfileRequest(**kw))
                self.log(f'Аккаунт «{name}»: оформление профиля обновлено ({", ".join(sorted(kw))}).')
            if ov.get('avatar'):
                await self._apply_avatar_bytes(c, name, ov['avatar'])           # аватарка из панели; своей нет — аватарку не трогаем
        except asyncio.CancelledError:
            raise
        except errors.FloodWaitError:
            pass
        except Exception as e:
            self.log(f'Аккаунт «{name}»: не удалось оформить профиль — {explain(e)}')

    async def apply_profiles(self, names, prof):
        """Оформление из панели — на ВСЕ подключённые аккаунты (prof=None — оформление в панели не задано: профиль не трогаем)."""
        import base64
        ov = None
        if isinstance(prof, dict) and str(prof.get('name') or '').strip():
            av = None
            raw = str(prof.get('avatar') or '')
            if raw:
                try:
                    av = base64.b64decode(raw, validate=True)
                    if not av.startswith(b'\xff\xd8\xff') or len(av) > 200000:
                        av = None
                except Exception:
                    av = None
            ov = {'name': str(prof['name']), 'about': str(prof.get('about') or ''), 'showVer': prof.get('showVer', True) is not False,
                  'avatar': av}                                     # None — своей аватарки нет
        self.profile_override = ov
        for n in names:
            try:
                c = await self._client(n)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'Аккаунт «{n}»: не удалось подключиться для оформления — {explain(e)}')
                continue
            await self._apply_profile(c, n)

    async def _apply_avatar_bytes(self, c, name, data):
        """Аватарка из панели: ставится, только если отличается от уже поставленной нами (по сумме); прежнюю нашу удаляем,
        чтобы в профиле не копились старые фото. Пустые данные — убрать нашу аватарку."""
        import hashlib, io
        key = f'prof|{name}'
        st = dict(self.state.get(key) or {})
        if not data:
            if st.get('photo') == 'none':
                return
            await self._drop_photo(c, st)
            self.state[key] = {'photo': 'none'}; self._save_state()
            self.log(f'Аккаунт «{name}»: аватарка убрана.')
            return
        h = hashlib.sha256(data).hexdigest()[:16]
        if st.get('photo') == h:
            return
        f = await c.upload_file(data, file_name='avatar.jpg')
        r = await c(functions.photos.UploadProfilePhotoRequest(file=f))
        await self._drop_photo(c, st)
        new = {'photo': h}
        ph = getattr(r, 'photo', None)
        if ph is not None and getattr(ph, 'id', None) is not None:
            try:
                import base64
                new['pid'] = int(ph.id); new['ph'] = int(ph.access_hash); new['pf'] = base64.b64encode(bytes(ph.file_reference)).decode()
            except Exception:
                pass
        self.state[key] = new; self._save_state()
        self.log(f'Аккаунт «{name}»: поставлена аватарка из панели.')

    async def _drop_photo(self, c, st):
        """Удаляет прежнюю аватарку, поставленную нами (если запомнили её номер). Сбой не страшен."""
        if not st.get('pid'):
            return
        try:
            import base64
            await c(functions.photos.DeletePhotosRequest(id=[types.InputPhoto(id=int(st['pid']), access_hash=int(st['ph']), file_reference=base64.b64decode(st['pf']))]))
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    async def _sync_bio(self, c, name):
        """Дописывает в конец описания аккаунта версию программы. Любой сбой — только строка в журнале, работа не страдает."""
        try:
            full = await c(functions.users.GetFullUserRequest(types.InputUserSelf()))
            cur = getattr(getattr(full, 'full_user', None), 'about', '') or ''
            new = rules.bio_with_version(cur, VERSION, 140 if len(cur) > rules.BIO_MAX else rules.BIO_MAX)
            if new is None or new == cur:
                return
            await c(functions.account.UpdateProfileRequest(about=new))
            self.log(f'Аккаунт «{name}»: в описании аккаунта обновлена версия программы (v{VERSION}).')
        except asyncio.CancelledError:
            raise
        except errors.FloodWaitError:
            pass
        except Exception as e:
            self.log(f'Аккаунт «{name}»: не удалось записать версию в описание аккаунта — {explain(e)}')

    # ---------- запуск / остановка ----------
    async def start(self, scripts):
        if self.running:
            return
        self.running = True
        self.dead.clear()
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
                self.log(f'Аккаунт «{name}»: не подключился — {explain(e)}')
                continue
            for s in lst:
                self._attach(c, name, s)
            if getattr(self, 'profile_override', None):
                await self._apply_profile(c, name)
            self.log(f'Аккаунт «{name}»: запущено скриптов — {len(lst)}')

    async def stop(self):
        self.running = False
        for t in self.tasks:
            t.cancel()
        self.tasks = []
        if self.recorder is not None:                   # выходим из видеочатов, пока соединение ещё живо
            await self.recorder.stop()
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
        self.joined.clear()
        self.clients.clear()
        self.locks.clear()
        self.log('Остановлено.')

    # ---------- общая отправка с предохранителями ----------
    async def _send(self, name, s, chat_id, text, reply_to=None, file=None, soft=False):
        """soft=True: отказ Telegram не отключает чат навсегда, причина остаётся в self.send_err (так выкладываем записи)."""
        key = (s['name'], chat_id)
        self.send_err = None
        if key in self.dead and not soft:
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
                if soft:
                    self.send_err = type(e).__name__
                    return False
                self.dead.add(key)
                self.log(f'«{s["name"]}»: в чате {chat_id} писать нельзя ({type(e).__name__}) — чат отключён.')
            except ValueError as e:
                if soft:
                    self.send_err = 'NotMember'
                    return False
                self.log(f'«{s["name"]}»: ошибка отправки — {type(e).__name__}: {e}')
            except Exception as e:
                self.log(f'«{s["name"]}»: ошибка отправки — {type(e).__name__}: {e}')
        return False

    # ---------- действия ----------
    def _attach(self, client, name, s):
        chats = [int(x) for x in s['chats']]
        if s['post']['enabled']:
            self.tasks.append(self.loop.create_task(self._post_loop(name, s)))
        if (s.get('record') or {}).get('enabled'):
            if self.recorder is None:
                import recorder
                self.recorder = recorder.Recorder(self)
            self.tasks.append(self.loop.create_task(self.recorder.run(name, s)))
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
    # ---------- заход в видеочат (тишина) ----------
    # Аккаунт заходит в видеочат участником и «молчит», чтобы Telegram вёл запись и видеочат не пустовал.
    # Звук не принимается и не передаётся; можно показывать неподвижную картинку (камера или экран). Только чаты из скрипта.
    SILENCE_RATE = 16000
    SILENCE_SECONDS = 600


    async def _who(self, c):
        """Под каким аккаунтом Telegram работает вход (имя, @ник, номер) — чтобы сверить с тем, кому выдали права."""
        try:
            me = await c.get_me()
            name = ' '.join(x for x in [getattr(me, 'first_name', None), getattr(me, 'last_name', None)] if x) or '—'
            return f'«{name}» @{getattr(me, "username", None) or "—"} id {me.id}'
        except Exception as e:
            return f'узнать не удалось ({type(e).__name__})'

    async def who_all(self, names):
        """Под какими аккаунтами Telegram работают входы (для панели; видит только владелец)."""
        out = []
        for n in names:
            try:
                c = await self._client(n)
                out.append(f'{n}: {await self._who(c)}')
            except Exception as e:
                out.append(f'{n}: не удалось узнать ({type(e).__name__})')
        return out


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
