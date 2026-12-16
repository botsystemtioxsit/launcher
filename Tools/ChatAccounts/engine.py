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
LATE_PARTS_S = 900              # после выкладки ещё столько секунд проверяем, не пришли ли запоздавшие части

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
        self.vc_diag = set()
        self.tick_locks = {}
        self.join_src = {}          # (аккаунт, чат) → source нашего участия в видеочате: если сменился, зашли с другого устройства
        self.vc_calls = {}          # видеочат → номер чата (из проверки записи)
        self.vc_upd_seen = set()    # типы обновлений про видеочаты, которые уже попадали в журнал
        self.vc_seen = set()        # видеочаты, из которых уже приходили сообщения (для одной строки в журнале)
        self.vc_lists = {}          # номера из /who: видеочат → {'at', 'people'}; только в памяти, на диск и в журнал не попадает
        self.dead = set()                   # (скрипт, чат), где писать нельзя
        self.chat_titles = {}               # номер чата -> название (для подписи к записи)
        self.tgcs = {}                      # имя аккаунта -> PyTgCalls (заход в видеочат)
        self.joined = set()                 # (имя аккаунта, чат), где аккаунт сидит в видеочате
        self.pics = {}                      # (имя аккаунта, чат) → (картинка base64, 'camera'|'screen')
        self.boards = {}                    # (имя аккаунта, чат) → скрипт: в этом видеочате показываем табло «кто сколько просидел»
        self.board_next = {}                # (имя аккаунта, чат) → задача: файл со следующей минутой табло
        self.board_files = {}               # (имя аккаунта, чат) → путь прежнего файла (удаляем после смены)
        self.board_mode = {}                # (имя аккаунта, чат) → 'screen'|'camera': как реально показываем табло (экран не включился — камера)
        self.board_state = {}               # (имя аккаунта, чат) → {'at', 'tries', 'ok'}: проверка, что табло видно
        self.join_fail = {}                 # (скрипт, чат) -> число неудачных заходов подряд
        self.join_fail_at = {}              # (скрипт, чат) -> когда была последняя неудача
        self.rec_calls = {}                 # (скрипт, видеочат) → (клиент, видеочат): где наша запись идёт — её надо остановить при выключении, иначе Telegram теряет файл
        self.title_checked = set()          # (скрипт, видеочат): старое «⏳»-название уже проверяли в этом запуске
        self.rec_checked = set()            # (скрипт, видеочат): после запуска облака один раз проверили, что запись идёт
        self.rec_dead = set()               # (скрипт, чат), где записывать видеочат нельзя (нет прав)
        self.rec_dead_at = {}               # когда последний раз проверяли, не появились ли права
        self.target_at = {}                 # когда последний раз проверяли права в чате, куда выкладываем записи
        self.target_last = {}               # что писали в журнал про этот чат (чтобы не повторять одно и то же)
        self.target_warn = {}               # когда последний раз писали «выложить не вышло»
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
        self.tgcs.pop(name, None)
        for key in [k for k in self.joined if k[0] == name]:
            self.joined.discard(key); self.pics.pop(key, None)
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
        self.dead.clear(); self.vc_seen.clear(); self.vc_upd_seen.clear(); self.vc_diag.clear(); self.vc_calls.clear()
        self.rec_dead.clear()
        self.target_at.clear(); self.target_last.clear(); self.target_warn.clear()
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
            elif any((x.get('record') or {}).get('enabled') and (x.get('record') or {}).get('bioVersion') for x in lst):
                await self._sync_bio(c, name)
            self.log(f'Аккаунт «{name}»: запущено скриптов — {len(lst)}')

    async def stop(self):
        self.running = False
        for t in self.tasks:
            t.cancel()
        self.tasks = []
        await self._stop_recordings()
        for (n, ch) in list(self.joined):               # выходим из видеочатов, пока соединение ещё живо
            await self._leave_call(n, ch)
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
        self.tgcs.clear(); self.joined.clear(); self.pics.clear(); self.join_fail.clear()
        self.clients.clear()
        self.locks.clear()
        self.log('Остановлено.')

    async def _stop_recordings(self):
        """Перед выключением останавливаем нашу запись видеочата: Telegram сохраняет и присылает файл только у остановленной записи.
        Если убить запуск посреди записи, файл за отрезок теряется. Успеть нужно за считанные секунды (GitHub даёт ~10 с после сигнала)."""
        items = list(self.rec_calls.items())
        self.rec_calls.clear()
        if not items:
            return

        async def one(key, c, call):
            try:
                await asyncio.wait_for(c(functions.phone.ToggleGroupCallRecordRequest(call, start=False)), 5)
                self.log(f'«{key[0]}»: перед выключением остановил запись в {key[1]} — Telegram пришлёт файл.')
            except asyncio.CancelledError:
                raise
            except errors.GroupcallNotModifiedError:
                pass
            except Exception as e:
                self.log(f'«{key[0]}»: не удалось остановить запись перед выключением ({type(e).__name__}).')

        await asyncio.gather(*(one(k, c, call) for k, (c, call) in items), return_exceptions=True)

    async def _clear_stale_title(self, c, s, chat, call):
        """Счётчик «⏳ До перезапуска…» в названии больше не ведём. Если от прежних версий в видеочате остался этот текст — убираем один раз."""
        key = (s['name'], call.id)
        if key in self.title_checked:
            return
        self.title_checked.add(key)
        try:
            info = await c(functions.phone.GetGroupCallRequest(call, limit=1))
            title = getattr(info.call, 'title', '') or ''
            if title.startswith('⏳'):
                await c(functions.phone.EditGroupCallTitleRequest(call=call, title=''))
                self.log(f'«{s["name"]}»: убрал старый счётчик из названия видеочата в {chat}.')
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.log(f'«{s["name"]}»: не смог убрать старое название видеочата ({type(e).__name__}).')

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
            self.tasks.append(self.loop.create_task(self._record_loop(name, s)))
        rec = s.get('record') or {}
        if rec.get('companion'):
            return                                             # попутчик только сидит в видеочате: ни команд, ни отчётов, чтобы не отвечать дважды
        if rec.get('enabled') and rec.get('manage') and rec.get('vcmd', True):
            client.add_event_handler(self._vc_handler(name, s), events.Raw(types=types.UpdateGroupCallMessage))
            if (rec.get('owners') or []):
                client.add_event_handler(self._vc_owner_unmute_handler(name, s), events.Raw(types=types.UpdateGroupCallParticipants))
            if name not in self.vc_diag:
                self.vc_diag.add(name)
                client.add_event_handler(self._vc_diag_handler(s), events.Raw())
        if rec.get('enabled'):                                  # «/сент-репорт» работает всегда, даже в жёстком режиме
            client.add_event_handler(self._report_vc_handler(name, s), events.Raw(types=types.UpdateGroupCallMessage))
            client.add_event_handler(self._report_chat_handler(name, s), events.NewMessage(chats=chats, incoming=True))
            self.tasks.append(self.loop.create_task(self._report_loop(name, s)))
        if s['replies']:
            client.add_event_handler(self._reply_handler(name, s), events.NewMessage(chats=chats, incoming=True))

    # ---------- отчёт о записи: раз в час в журнал и по команде «/сент-репорт» от администратора ----------
    async def _report_lines(self, name, s, chat_filter=None, titles=True):
        """Короткий отчёт: есть ли видеочат, идёт ли запись (спрашиваем Telegram), с какого времени отрезок, когда перезапуск."""
        cfg = s['record']; c = self.clients[name]; now = _now(); tz = cfg.get('tz', 3)
        restart = int(cfg.get('restartMin') or 180)
        out = []
        for chat in s['chats']:
            if chat_filter is not None and str(chat) != str(chat_filter):
                continue
            st = self.state.get(f'rec|{s["name"]}|{chat}', {}) or {}
            cur = st.get('cur') or {}
            who = (f'«{self.chat_titles.get(str(chat)) or chat}»: ' if titles else '')
            try:
                call = await self._chat_call(c, chat)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                out.append(f'{who}не смог узнать про видеочат ({type(e).__name__}).'); continue
            if call is None:
                out.append(f'{who}видеочата нет.'); continue
            try:
                info = await c(functions.phone.GetGroupCallRequest(call, limit=1))
                active = bool(getattr(info.call, 'record_start_date', None))
            except asyncio.CancelledError:
                raise
            except Exception:
                active = None
            txt = who + 'видеочат идёт, ' + ('запись ИДЁТ' if active else ('запись НЕ идёт' if active is False else 'запись: Telegram не ответил'))
            if cur.get('started') and cur.get('call') == call.id:
                left = max(0, int((rules.seg_end(cur['started'], restart) - now) // 60))
                txt += f'; отрезок с {rules.fmt_dt(cur["started"], tz)} {rules.tz_label(tz)}, до перезапуска {left} мин'
            bst = self.board_state.get((name, str(chat))) or {}
            if (name, str(chat)) in self.boards and bst.get('ok') is not None:
                txt += '; табло ' + ('видно' if bst['ok'] else 'НЕ видно') + ' (' + ('камера' if self.board_mode.get((name, str(chat))) == 'camera' else 'экран') + ')'
            if st.get('pend'):
                txt += f'; ждёт выкладки отрезков: {len(st["pend"])}'
            vt = st.get('vt') or {}
            if vt.get('days'):
                top = rules.vt_top(vt, now, tz, 1, 100)
                txt += f'; учёт гч: сегодня {len(top)} чел., сейчас в гч {len(vt.get("on") or [])}'
            out.append(txt)
        return out

    async def _report_loop(self, name, s):
        await asyncio.sleep(150)                                # даём аккаунту зайти в видеочат и включить запись
        while self.running:
            try:
                for ln in await self._report_lines(name, s):
                    self.log(f'ОТЧЁТ (раз в час, версия {VERSION}): {ln}')
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'ОТЧЁТ: не удалось собрать ({type(e).__name__}: {e}).')
            await asyncio.sleep(3600)

    async def _answer_report(self, name, s, chat, via, say):
        """Общая часть команды «/сент-репорт»: не чаще раза в минуту на чат; отчёт — в ответ, строка про запрос — в журнал (её прочитает плановая проверка)."""
        key = (name, str(chat))
        now = _now()
        if now - self.__dict__.setdefault('report_at', {}).get(key, 0) < 60:
            return
        self.report_at[key] = now
        self.log(f'ЗАПРОС ПРОВЕРКИ: администратор прислал /сент-репорт ({via}). Отчёт отправлен в ответ; плановая проверка (раз в час) прочитает журнал.')
        lines = await self._report_lines(name, s, chat_filter=chat, titles=(via != 'видеочат'))
        text = '📋 Отчёт · ' + (' · '.join(lines) if via == 'видеочат' else '\n' + '\n'.join(lines)) + ('' if via == 'видеочат' else '\nЗапрос на проверку принят.')
        for ln in lines:
            self.log(f'ОТЧЁТ по запросу: {ln}')
        await say(text)

    async def _answer_top(self, name, s, chat, short, say):
        """«/топ»: рейтинг «кто сколько просидел» из учёта. Доступно всем участникам; не чаще раза в 30 секунд на чат."""
        key = (name, str(chat), 'top')
        now = _now()
        if now - self.__dict__.setdefault('report_at', {}).get(key, 0) < 30:
            return
        self.report_at[key] = now
        st = self.state.get(f'rec|{s["name"]}|{chat}', {}) or {}
        text = rules.vt_text(st.get('vt') or {}, now, s['record'].get('tz', 3), short=short)
        self.log(f'ТОП: участник попросил рейтинг ({"видеочат" if short else "чат"}).')
        await say(text)

    def _report_vc_handler(self, name, s):
        async def h(u):
            try:
                if not self.running or not isinstance(u, types.UpdateGroupCallMessage):
                    return
                m = u.message
                txt0 = getattr(getattr(m, 'message', None), 'text', '') or ''
                if rules.is_top_text(txt0):
                    chat0, st0 = self._vc_state(s, getattr(u.call, 'id', None)) or (None, None)
                    sender0 = getattr(getattr(m, 'from_id', None), 'user_id', None)
                    c0 = self.clients[name]
                    me0 = await c0.get_me()
                    if st0 is not None and sender0 is not None and sender0 != getattr(me0, 'id', None):
                        async def say0(t):
                            await self._vc_say(c0, u.call, t)
                        await self._answer_top(name, s, chat0, True, say0)
                    return
                if not rules.is_report_text(txt0):
                    return
                chat, st = self._vc_state(s, getattr(u.call, 'id', None)) or (None, None)
                if st is None:
                    return
                c = self.clients[name]
                sender = getattr(getattr(m, 'from_id', None), 'user_id', None)
                me = await c.get_me()
                if sender is None or sender == getattr(me, 'id', None):
                    return
                if (not getattr(m, 'from_admin', False) and str(sender) not in (s['record'].get('reportOwners') or [])
                        and not await self._is_chat_admin(c, chat, sender)):
                    self.log(f'«{s["name"]}»: /сент-репорт из сообщений видеочата не от администратора — пропущено.')
                    return

                async def say(t):
                    await self._vc_say(c, u.call, t)
                await self._answer_report(name, s, chat, 'видеочат', say)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'«{s["name"]}»: /сент-репорт в видеочате: ошибка {type(e).__name__}: {e}')
        return h

    def _report_chat_handler(self, name, s):
        async def h(event):
            try:
                raw = getattr(event, 'raw_text', '') or ''
                if self.running and rules.is_top_text(raw):
                    await self._answer_top(name, s, getattr(event, 'chat_id', None), False,
                                           lambda t: self.clients[name].send_message(int(getattr(event, 'chat_id', None)), rules.clean_text(t, 1200), reply_to=getattr(event, 'id', None)))
                    return
                if not self.running or not rules.is_report_text(raw):
                    return
                chat = getattr(event, 'chat_id', None)
                c = self.clients[name]
                sender = getattr(event, 'sender_id', None)
                if str(sender) not in (s['record'].get('reportOwners') or []) and not await self._is_chat_admin(c, chat, sender):
                    return                                              # не администратор и не из списка владельцев — молчим
                async def say(t):
                    await c.send_message(int(chat), rules.clean_text(t, 900), reply_to=getattr(event, 'id', None))
                await self._answer_report(name, s, chat, 'чат', say)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'«{s["name"]}»: /сент-репорт в чате: ошибка {type(e).__name__}: {e}')
        return h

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

    def _silence_path(self):
        path = os.path.join(store.DIR, 'silence-16k.pcm')
        need = self.SILENCE_RATE * 2 * self.SILENCE_SECONDS
        if not (os.path.isfile(path) and os.path.getsize(path) == need):
            os.makedirs(store.DIR, exist_ok=True)
            with open(path, 'wb') as f:
                chunk = bytes(1024 * 1024)
                left = need
                while left > 0:
                    f.write(chunk[:left]); left -= len(chunk)
        return path

    def _picture_path(self, b64):
        import hashlib, picture
        h = hashlib.sha256(b64.encode('ascii')).hexdigest()[:16]
        path = os.path.join(store.DIR, f'picture-{h}.yuv')
        need = picture.W * picture.H * 3 // 2 * picture.FRAMES
        if not (os.path.isfile(path) and os.path.getsize(path) == need):
            os.makedirs(store.DIR, exist_ok=True)
            picture.write_video(b64, path)
        return path

    def _silence_stream(self, pic=None, mode='camera', video_path=None):
        """Поток для видеочата: тишина в микрофоне и, если задана картинка, неподвижное видео (камера или экран). video_path — готовый файл табло."""
        from ntgcalls import MediaSource
        from pytgcalls.types.raw import AudioParameters, AudioStream, Stream, VideoParameters, VideoStream
        mic = AudioStream(MediaSource.FILE, self._silence_path(), AudioParameters(self.SILENCE_RATE, 1))
        if video_path:
            import board
            vid = VideoStream(MediaSource.FILE, video_path, VideoParameters(board.W, board.H, board.FPS))
            return Stream(microphone=mic, screen=vid) if mode == 'screen' else Stream(microphone=mic, camera=vid)
        if not pic:
            return Stream(microphone=mic)
        import picture
        vid = VideoStream(MediaSource.FILE, self._picture_path(pic), VideoParameters(picture.W, picture.H, picture.FPS))
        return Stream(microphone=mic, screen=vid) if mode == 'screen' else Stream(microphone=mic, camera=vid)

    # ---------- табло «кто сколько просидел» в видеочате ----------
    def _board_data(self, name, s, chat, ts):
        cfg = s['record']; tz = cfg.get('tz', 3)
        st = self.state.get(f'rec|{s["name"]}|{chat}', {}) or {}
        vt = st.get('vt') or {}
        today = rules.vt_top(vt, ts, tz, 1, 100)
        rows = [{'id': r['id'], 'name': r['name'], 'sec': r['sec'], 'on': r['on']} for r in today[:10]]
        cur = st.get('cur') or {}
        return {'now': int(ts), 'tz': tz, 'rows': rows, 'online': len(vt.get('on') or []) + 1, 'day_total': len(today),
                'week': [(r['name'], r['sec']) for r in rules.vt_top(vt, ts, tz, 7, 5)],
                'month': [(r['name'], r['sec']) for r in rules.vt_top(vt, ts, tz, 30, 5)],
                'rec': {'on': bool(cur.get('started') and not cur.get('foreign')), 'started': cur.get('started') or int(ts),
                        'restart_min': int(cfg.get('restartMin') or 180),
                        'end': rules.seg_end(cur.get('started') or int(ts), int(cfg.get('restartMin') or 180))}}

    async def _board_file(self, name, s, chat, start_ts):
        """Файл со следующей минутой табло. Рисуем в отдельной нити, чтобы не задерживать запись и команды."""
        import hashlib, board
        data = self._board_data(name, s, chat, start_ts)
        key = hashlib.sha256(f'{name}|{chat}'.encode()).hexdigest()[:10]
        path = os.path.join(store.DIR, f'board-{key}-{int(start_ts)}.yuv')
        os.makedirs(store.DIR, exist_ok=True)
        await asyncio.get_running_loop().run_in_executor(None, board.write_video, path, data)
        return path

    async def _board_stream(self, name, s, chat):
        """Поток с табло на ближайшую минуту; следующую минуту начинаем рисовать заранее, чтобы картинка не пропадала при смене."""
        key = (name, str(chat))
        task = self.board_next.pop(key, None)
        path = None
        if task is not None:
            try:
                path = await task
            except asyncio.CancelledError:
                raise
            except Exception:
                path = None
        if path is None:
            path = await self._board_file(name, s, chat, _now())
        import board
        nxt = _now() + board.N_FRAMES
        self.board_next[key] = asyncio.ensure_future(self._board_file(name, s, chat, nxt))
        old = self.board_files.get(key)
        self.board_files[key] = path
        if old and old != path:
            try:
                os.remove(old)
            except OSError:
                pass
        return self._silence_stream(None, self.board_mode.get(key) or s['record'].get('boardMode', 'camera'), video_path=path)

    async def _board_ensure(self, c, name, s, chat, call, now_ts):
        """Табло должно быть видно: аккаунт «нажимает» показ экрана. Раз в минуту смотрим свою запись среди участников видеочата:
        есть ли у неё демонстрация экрана (или камера). Нет — просим Telegram включить показ и заново подключаем экран; после трёх неудач
        переключаемся на камеру (она включается проще)."""
        key = (name, str(chat))
        if key not in self.boards or (name, chat) not in self.joined:
            return
        bs = self.board_state.setdefault(key, {'at': 0, 'tries': 0, 'ok': None})
        if now_ts - bs['at'] < 50:
            return
        bs['at'] = now_ts
        mode = self.board_mode.get(key) or s['record'].get('boardMode', 'camera')
        try:
            me = await c.get_me()
            r = await c(functions.phone.GetGroupParticipantsRequest(call=call, ids=[types.InputPeerSelf()], sources=[], offset='', limit=5))
            mine = next((p for p in (getattr(r, 'participants', None) or []) if getattr(getattr(p, 'peer', None), 'user_id', None) == getattr(me, 'id', None)), None)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.log(f'«{s["name"]}»: табло: не смог проверить, видно ли его ({type(e).__name__}).')
            return
        if mine is None:
            return
        shown = bool(getattr(mine, 'presentation' if mode == 'screen' else 'video', None))
        if shown:
            if bs['ok'] is not True:
                self.log(f'«{s["name"]}»: табло показывается в видеочате ({"экран" if mode == "screen" else "камера"}).')
            bs['ok'] = True; bs['tries'] = 0
            return
        bs['ok'] = False; bs['tries'] += 1
        what = 'демонстрация экрана' if mode == 'screen' else 'камера'
        self.log(f'«{s["name"]}»: табло не видно ({what} не включена, попытка {bs["tries"]}) — нажимаю «показать».')
        t = self.tgcs.get(name)
        try:
            if mode == 'screen' and t is not None and hasattr(t, '_join_presentation'):
                await t._join_presentation(int(chat), True)                  # заново подключаем демонстрацию экрана
            await c(functions.phone.EditGroupCallParticipantRequest(call=call, participant=types.InputPeerSelf(),
                                                                    video_stopped=False, video_paused=False, presentation_paused=False))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.log(f'«{s["name"]}»: табло: «показать» не сработало ({type(e).__name__}: {e}).')
        if bs['tries'] >= 3 and mode == 'screen':
            self.board_mode[key] = 'camera'; bs['tries'] = 0
            self.log(f'«{s["name"]}»: демонстрация экрана не включается — показываю табло через камеру.')
            try:
                if t is not None:
                    await t.play(int(chat), await self._board_stream(name, s, chat))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'«{s["name"]}»: табло через камеру не запустилось ({type(e).__name__}: {e}).')

    async def _tgc(self, name):
        t = self.tgcs.get(name)
        if t is None:
            from pytgcalls import PyTgCalls, filters
            t = PyTgCalls(self.clients[name])
            self.tgcs[name] = t

            @t.on_update(filters.stream_end)
            async def _again(_c, update):            # тишина закончилась (10 минут) — запускаем снова
                try:
                    if (name, str(update.chat_id)) in self.joined and self.running:
                        bs = self.boards.get((name, str(update.chat_id)))
                        if bs is not None:
                            await t.play(update.chat_id, await self._board_stream(name, bs, update.chat_id))       # табло: новая минута кадров
                            return
                        pic, mode = self.pics.get((name, str(update.chat_id)), ('', 'camera'))
                        await t.play(update.chat_id, self._silence_stream(pic, mode))
                except Exception as ex:
                    self.log(f'тишина в видеочате не продолжилась — {type(ex).__name__}: {ex}')
            try:
                from pytgcalls.types import ChatUpdate

                @t.on_update(filters.chat_update(ChatUpdate.Status.LEFT_CALL))
                async def _left(_c, update):         # аккаунт выбило из видеочата — на ближайшей проверке заходит снова
                    try:
                        key = (name, str(update.chat_id))
                        if key in self.joined and self.running:
                            self.joined.discard(key); self.join_src.pop(key, None)
                            self.log('аккаунт выпал из видеочата — зайду снова на ближайшей проверке.')
                    except Exception:
                        pass
            except Exception:
                pass
            await t.start()
        return t

    async def _join_call(self, name, s, chat, call=None):
        key = (name, chat)
        if key in self.joined:
            return
        if self.join_fail.get((s['name'], chat), 0) >= 3:
            # после трёх неудач не сдаёмся навсегда: пробуем снова через 5 минут (раньше аккаунт мог остаться вне видеочата до перезапуска)
            if _now() - self.join_fail_at.get((s['name'], chat), 0) < 300:
                return
            self.join_fail.pop((s['name'], chat), None)
        try:
            from pytgcalls.types import GroupCallConfig
            t = await self._tgc(name)
            cfg = s.get('record') or {}
            pic, mode = cfg.get('picture') or '', cfg.get('picMode') or 'camera'
            stream = None
            if cfg.get('board', True) is not False:
                try:
                    self.boards[key] = s
                    stream = await self._board_stream(name, s, chat)
                except asyncio.CancelledError:
                    raise
                except Exception as bx:
                    self.boards.pop(key, None)
                    self.log(f'«{s["name"]}»: табло для видеочата не собралось ({type(bx).__name__}: {bx}) — захожу без картинки.')
            if stream is None:
                stream = self._silence_stream(pic, mode)
            await t.play(int(chat), stream, GroupCallConfig(auto_start=False))
            self.pics[key] = (pic, mode)
            self.joined.add(key)
            if cfg.get('audioRec', True):
                await self._start_arec(t, name, s, chat)
            if call is not None:
                try:
                    me = await self.clients[name].get_me()
                    ok, src = await self._my_source(self.clients[name], call, getattr(me, 'id', None))
                    self.join_src[key] = src if ok else None
                except asyncio.CancelledError:
                    raise
                except Exception:
                    pass
            self.join_fail.pop((s['name'], chat), None)
            self.log(f'«{s["name"]}»: аккаунт «{name}» зашёл в видеочат {chat} (молча' + (', с табло «кто сколько просидел»' if key in self.boards else (', с картинкой' if pic else '')) + ').')
        except Exception as ex:
            n = self.join_fail.get((s['name'], chat), 0) + 1
            self.join_fail[(s['name'], chat)] = n
            self.join_fail_at[(s['name'], chat)] = _now()
            self.log(f'«{s["name"]}»: не удалось зайти в видеочат {chat} ({n} из 3) — {type(ex).__name__}: {ex}')
            if n >= 3:
                self.log(f'«{s["name"]}»: следующая попытка через 5 минут. Запись всё равно идёт, но аккаунт в видеочате не сидит.')

    ARECS_MAX_BYTES = 1_900_000_000

    def _arec_dir(self):
        d = os.path.join(store.DIR, 'arec')
        os.makedirs(d, exist_ok=True)
        return d

    @staticmethod
    def _arec_stream(path):
        """Приём звука видеочата в mp3 через ffmpeg (моно, 48 кбит/с — около 65 МБ за 3 часа). Звук идёт непрерывно, паузы тоже записываются."""
        from pytgcalls.types import RecordStream
        from pytgcalls.types.raw import AudioParameters
        from pytgcalls.list_to_cmd import list_to_cmd
        rs = RecordStream(audio=path, audio_parameters=AudioParameters(48000, 2))
        rs.microphone.path = list_to_cmd(['ffmpeg', '-y', '-loglevel', 'quiet', '-f', 's16le', '-ar', '48000', '-ac', '2', '-i', 'pipe:0',
                                          '-ac', '1', '-ar', '32000', '-codec:a', 'libmp3lame', '-b:a', '48k', '-f', 'mp3', '-flush_packets', '1', path])
        return rs

    async def _start_arec(self, t, name, s, chat):
        """Сплошная запись звука: Telegram пишет только то время, когда в видеочате звучит речь, поэтому свою запись ведём сами — с тишиной."""
        import shutil
        if not shutil.which('ffmpeg'):
            if not getattr(self, 'arec_warned', False):
                self.arec_warned = True
                self.log(f'«{s["name"]}»: ffmpeg не найден — сплошная запись звука не включена (работает только запись Telegram).')
            return
        try:
            path = os.path.join(self._arec_dir(), f'arec-{abs(hash((s["name"], str(chat)))) % 10**8}-{int(_now())}.mp3')
            await t.record(int(chat), self._arec_stream(path))
        except asyncio.CancelledError:
            raise
        except Exception as ex:
            self.log(f'«{s["name"]}»: сплошная запись звука не включилась — {type(ex).__name__}: {ex}')
            return
        self.__dict__.setdefault('arec_files', {}).setdefault((s['name'], str(chat)), []).append(path)
        self.log(f'«{s["name"]}»: в {chat} включена сплошная запись звука (с паузами), файл отправлю вместе с записью Telegram.')

    def _arec_ready(self, s, chat, started, ended):
        """Готовые (закрытые) файлы сплошной записи этого отрезка."""
        files = (getattr(self, 'arec_files', {}) or {}).get((s['name'], str(chat)), [])
        live = files[-1] if files and (s.get('account'), str(chat)) in {(n, str(c)) for n, c in self.joined} else None
        out = []
        for p in files:
            if p == live or not os.path.isfile(p):
                continue
            try:
                ts = int(os.path.basename(p).rsplit('-', 1)[1].split('.')[0])
            except (IndexError, ValueError):
                continue
            if started - 300 <= ts <= (ended or ts) + 300:
                out.append(p)
        return out

    async def _leave_call(self, name, chat):
        if (name, chat) not in self.joined:
            return
        self.joined.discard((name, chat)); self.pics.pop((name, chat), None); self.join_src.pop((name, chat), None)
        self.boards.pop((name, str(chat)), None); self.board_state.pop((name, str(chat)), None); self.board_mode.pop((name, str(chat)), None)
        tk = self.board_next.pop((name, str(chat)), None)
        if tk is not None:
            tk.cancel()
        try:
            await self.tgcs[name].leave_call(int(chat))
        except Exception:
            pass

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

    async def _my_rights(self, c, chat):
        """Что на самом деле разрешено аккаунту в чате — для понятного сообщения об отказе."""
        try:
            p = await c.get_permissions(int(chat), 'me')
        except Exception as e:
            return f'узнать не удалось ({type(e).__name__})'
        kind = type(getattr(p, 'participant', None)).__name__
        if getattr(p, 'is_creator', False):
            return f'создатель чата ({kind})'
        if not getattr(p, 'is_admin', False):
            return f'НЕ администратор ({kind}; сделайте этот аккаунт администратором)'
        if getattr(p, 'manage_call', False):
            return f'администратор, право на видеочаты ЕСТЬ ({kind}); значит, отказ из-за чата или аккаунта, а не прав'
        return f'администратор, но права на видеочаты НЕТ ({kind}; включите "Управление трансляциями")'

    async def _target_rights(self, c, chat):
        """Можно ли аккаунту писать в чат, куда выкладываем записи: (True/False/None, пояснение)."""
        try:
            ent = await c.get_entity(int(chat))
        except Exception as e:
            return None, f'аккаунт не видит этот чат: он не состоит в нём или номер неверный ({type(e).__name__})'
        try:
            p = await c.get_permissions(ent, 'me')
        except Exception as e:
            if type(e).__name__ == 'UserNotParticipantError':
                return False, 'аккаунт не состоит в этом чате'
            return None, f'узнать не удалось ({type(e).__name__})'
        if getattr(p, 'is_creator', False):
            return True, 'создатель, публиковать можно'
        if getattr(p, 'is_banned', False):
            return False, 'аккаунт заблокирован в этом чате'
        if getattr(p, 'has_left', False):
            return False, 'аккаунт вышел из этого чата'
        is_admin = bool(getattr(p, 'is_admin', False))
        if getattr(ent, 'broadcast', False):
            if is_admin and getattr(p, 'post_messages', False):
                return True, 'администратор канала, публиковать можно'
            if is_admin:
                return False, 'администратор канала, но без права "Публикация сообщений"'
            return False, 'обычный подписчик канала: публиковать в канал могут только администраторы'
        if is_admin:
            return True, 'администратор чата, писать можно'
        rights = getattr(ent, 'default_banned_rights', None)
        if rights is not None and (getattr(rights, 'send_messages', False) or getattr(rights, 'send_media', False)):
            return False, 'участникам этого чата запрещено отправлять сообщения или файлы'
        return True, 'участник чата, отправка файлов разрешена'

    async def _check_target(self, c, s, now_ts):
        """Заранее сообщает в журнал, сможем ли выложить запись (а не через час, когда она уже готова)."""
        key = s['name']
        if now_ts - self.target_at.get(key, 0) < 600:
            return
        self.target_at[key] = now_ts
        target = s['record']['target']
        can, text = await self._target_rights(c, target)
        if self.target_last.get(key) == text:
            return
        self.target_last[key] = text
        who = await self._who(c)
        try:
            title = rules.clean_text(getattr(await c.get_entity(int(target)), 'title', '') or '', 80) or str(target)
        except Exception:
            title = str(target)
        mark = 'можно выкладывать' if can else ('ВЫКЛАДЫВАТЬ НЕЛЬЗЯ' if can is False else 'проверить не удалось')
        self.log(f'«{key}»: куда выкладывать записи — «{title}»: {mark} ({text}). Аккаунт {who}.')

    async def _warn_target(self, c, name, s, reason):
        """Запись есть, а выложить её не вышло: говорим причину простыми словами (не чаще раза в 10 минут)."""
        key = (s['name'], s['record']['target'])
        now = asyncio.get_event_loop().time()
        if now - self.target_warn.get(key, -1e9) < 600:
            return
        self.target_warn[key] = now
        can, text = await self._target_rights(c, s['record']['target'])
        who = await self._who(c)
        try:
            title = rules.clean_text(getattr(await c.get_entity(int(s['record']['target'])), 'title', '') or '', 80) or str(s['record']['target'])
        except Exception:
            title = str(s['record']['target'])
        self.log(f'«{s["name"]}»: запись видеочата готова, но выложить её в «{title}» не вышло: Telegram ответил {reason}. '
                 f'Аккаунт {who}. Права в этом чате: {text}. Для канала нужен администратор с правом "Публикация сообщений", '
                 f'для группы — участник, которому разрешены файлы. Запись не потеряется: хранится до суток, попробую снова.')

    async def _chat_admins(self, c, chat, me_id):
        """Кто на самом деле администратор этого чата (только администраторы, не все участники): имя, номер, право на видеочаты."""
        try:
            ent = await c.get_entity(int(chat))
            lst = await c.get_participants(ent, limit=30, filter=ChannelParticipantsAdmins())
        except Exception as e:
            return f'список администраторов получить не удалось ({type(e).__name__})'
        out = []; found = False
        for u in list(lst)[:15]:
            name = ' '.join(x for x in [getattr(u, 'first_name', None), getattr(u, 'last_name', None)] if x) or '—'
            part = getattr(u, 'participant', None)
            tag = ''
            if type(part).__name__ == 'ChannelParticipantCreator':
                tag = ' [создатель]'
            elif getattr(part, 'admin_rights', None) is not None:
                tag = ' [видеочаты: да]' if getattr(part.admin_rights, 'manage_call', False) else ' [видеочаты: нет]'
            if getattr(u, 'id', None) == me_id:
                found = True
            out.append(f'«{name}» @{getattr(u, "username", None) or "—"} id {getattr(u, "id", "?")}{tag}')
        head = ('Облачный аккаунт ЕСТЬ среди администраторов этого чата' if found else
                'Облачного аккаунта НЕТ среди администраторов этого чата: права выданы кому-то другому')
        return f'{head}. Администраторы: ' + ('; '.join(out) or 'список пуст')

    async def _same_title_chats(self, c, chat, title):
        """Другие чаты аккаунта с таким же названием (частая путаница: выбрали не тот чат)."""
        out = []
        try:
            async for d in c.iter_dialogs(limit=300):
                if str(d.id) == str(chat):
                    continue
                ent = d.entity
                t = (getattr(ent, 'title', '') or '').strip()
                if not t or t.lower() != title.strip().lower():
                    continue
                ar = getattr(ent, 'admin_rights', None)
                if getattr(ent, 'creator', False):
                    st = 'создатель'
                elif ar is not None:
                    st = 'администратор, видеочаты: ' + ('да' if getattr(ar, 'manage_call', False) else 'нет')
                else:
                    st = 'обычный участник'
                out.append(f'«{t}» id {d.id}: {st}')
        except Exception:
            return ''
        return '; '.join(out[:5])

    async def _can_manage_call(self, c, chat):
        """Может ли аккаунт сейчас управлять видеочатом в этом чате (создатель или администратор с правом)."""
        try:
            p = await c.get_permissions(int(chat), 'me')
        except Exception:
            return False
        return bool(getattr(p, 'is_creator', False) or (getattr(p, 'is_admin', False) and getattr(p, 'manage_call', False)))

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

    async def _deliver_recording(self, name, s, chat, seg, sent, now_ts=None):
        """Ищет записи этого отрезка в «Избранном» и выкладывает ВСЕ его части по порядку (Telegram может прислать
        длинную запись несколькими файлами). 'sent' — всё выложено, 'blocked' — выложить не вышло, 'missing' — файлов пока нет."""
        c = self.clients[name]
        cfg = s['record']
        started, ended = float(seg.get('started', 0)), float(seg.get('ended', 0) or 0)
        if ended and (now_ts if now_ts is not None else time.time()) - ended < FIRST_DELIVERY_S:         # запись приходит не сразу, а длинная может прийти кусками: даём ей дойти
            return 'missing'
        since = started - 120
        # окно, куда попадают файлы этого отрезка: Telegram присылает их через 2–5 минут после конца; короткие отрезки — окно короче, чтобы не забрать файлы следующего
        until = (ended + max(300, min(900, int(ended - started)))) if ended else None
        found = []
        async for m in c.iter_messages('me', limit=80):
            ts = m.date.timestamp()
            if ts < since:
                break
            if until and ts > until:
                continue
            if m.media and (m.audio or m.video or m.voice or m.document) and m.id not in sent:
                found.append(m)
        arec = self._arec_ready(s, chat, started, ended)
        if not found and not arec:
            return 'missing'
        nowv = now_ts if now_ts is not None else time.time()
        if not found and ended and nowv - ended < 300:
            return 'missing'                            # свой файл готов, а части Telegram приходят позже (до нескольких минут): ждём их
        if found and nowv - max(m.date.timestamp() for m in found) < 30:
            return 'missing'                            # части приходят пачкой: даём дойти остальным
        found.reverse()                                 # от ранней части к поздней
        total = seg.setdefault('total', len(found) + int(seg.get('done', 0)))
        durs = []
        for m in found:
            try:
                durs.append(int(getattr(getattr(m, 'file', None), 'duration', 0) or 0))
            except (TypeError, ValueError):
                durs.append(0)
        if found:
          self.log(f'«{s["name"]}»: в «Избранном» нашёл частей записи из {chat}: {len(found)} (длины: ' + ', '.join(rules.fmt_len(d) for d in durs) + ').')
        title = self.chat_titles.get(chat) or chat
        for i, m in enumerate(found):
            done = int(seg.get('done', 0))
            total = max(total, done + len(found) - i)
            last = (i == len(found) - 1)
            cap = rules.rec_caption(title, seg.get('started'), seg.get('ended'), cfg.get('tz', 3), seg.get('why', ''),
                                    (int(seg.get('dur_sum', 0)) + durs[i]) if (done + 1 >= total) else None,
                                    (done + 1, total, durs[i]) if total > 1 else None)
            if not await self._send(name, s, cfg['target'], cap, None, m.media, soft=True):
                seg['total'] = total
                await self._warn_target(c, name, s, self.send_err or 'отказом отправки')
                return 'blocked'
            sent.append(m.id)
            seg['done'] = done + 1
            seg['dur_sum'] = int(seg.get('dur_sum', 0)) + durs[i]
            self.log(f'«{s["name"]}»: запись видеочата из {chat} выложена в {cfg["target"]}' + (f' (часть {done + 1} из {total}).' if total > 1 else '.'))
        # сплошная запись звука (с паузами): её ведём сами, поэтому она длится весь отрезок
        for j, path in enumerate(arec):
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if size < 4096 or size > self.ARECS_MAX_BYTES:
                self.log(f'«{s["name"]}»: сплошная запись звука из {chat} пропущена ({"пустой файл" if size < 4096 else "файл больше 1,9 ГБ"}).')
                self.arec_files[(s['name'], str(chat))].remove(path)
                try: os.remove(path)
                except OSError: pass
                continue
            span = int(ended - started) if ended and started else 0
            est = int(size * 8 / 48000)                       # файл с постоянным битрейтом 48 кбит/с: длительность по размеру
            cap = rules.rec_caption(title, seg.get('started'), seg.get('ended'), cfg.get('tz', 3), seg.get('why', ''))
            cap = rules.clean_text(cap + '\n🎧 Сплошная запись звука: паузы сохранены, длится весь отрезок' + (f' ({rules.fmt_len(est)} из {rules.fmt_len(span)})' if span else '') + (f' · файл {j + 1} из {len(arec)}' if len(arec) > 1 else ''), 600)
            if not await self._send(name, s, cfg['target'], cap, None, path, soft=True):
                await self._warn_target(c, name, s, self.send_err or 'отказом отправки')
                return 'blocked'
            self.arec_files[(s['name'], str(chat))].remove(path)
            try: os.remove(path)
            except OSError: pass
            self.log(f'«{s["name"]}»: сплошная запись звука из {chat} выложена в {cfg["target"]} ({size // 1024 // 1024} МБ, ≈ {rules.fmt_len(est)}).')
        return 'sent'

    async def _start_recording(self, c, s, chat, call, now_ts, k, st):
        cfg = s['record']
        self.rec_checked.add((s['name'], call.id))              # в этом запуске запись по этому видеочату уже решена — проверка после перезапуска не нужна
        info = await c(functions.phone.GetGroupCallRequest(call, limit=1))
        mine = st.get('rtry') == call.id                       # запись в этом видеочате мы уже пытались включить (ответ Telegram мог потеряться)
        if getattr(info.call, 'record_start_date', None):
            if mine:
                self.log(f'«{s["name"]}»: запись в {chat} уже идёт — это наша (Telegram ответил ошибкой, но запись включилась). Повторно не включаю.')
                st['cur'] = {'call': call.id, 'started': st.get('rtry_at', now_ts), 'rec_at': st.get('rtry_at', now_ts)}
            else:
                self.log(f'«{s["name"]}»: в {chat} запись уже идёт (её включил другой админ) — к нам она не придёт.')
                st['cur'] = {'call': call.id, 'started': now_ts, 'foreign': True}
        else:
            # video и video_portrait Telegram принимает только парой: оба заданы или оба пусты
            vid = bool(cfg['video'])
            st['rtry'] = call.id; st['rtry_at'] = now_ts
            self.state[k] = st                                    # попытка запомнена, даже если Telegram ответит ошибкой
            try:
                await c(functions.phone.ToggleGroupCallRecordRequest(
                    call, start=True, video=True if vid else None, video_portrait=False if vid else None,
                    title=cfg['title'] or None))
            except errors.GroupcallNotModifiedError:
                self.log(f'«{s["name"]}»: Telegram ответил, что запись в {chat} уже включена — повторно не включаю.')
            st['cur'] = {'call': call.id, 'started': now_ts, 'rec_at': now_ts}
            self.log(f'«{s["name"]}»: в чате {chat} идёт видеочат — запись включена (одно нажатие на этот видеочат).')

    async def _end_call(self, name, c, s, chat, call, st, k, now_ts, why):
        """Завершает видеочат, которым управляем мы: выходим, закрываем, отрезок записи уходит на выкладку с причиной."""
        await self._leave_call(name, chat)
        await c(functions.phone.DiscardGroupCallRequest(call))
        st['pend'].append({'started': st['cur']['started'], 'ended': now_ts, **({'why': why} if why and why != 'timer' else {})})
        st['cur'] = {}
        st['dead'] = call.id
        self.join_fail.pop((s['name'], chat), None); self.join_src.pop((name, chat), None)
        self.state[k] = st; self._save_state()           # даже если дальше сбой — старый видеочат уже помечен завершённым

    async def _notify_manual_end(self, name, s, chat, now_ts):
        """Видеочат завершили вручную: сообщение в чат с записями — когда и что делаем дальше."""
        cfg = s['record']
        if not cfg.get('target'):
            return
        title = self.chat_titles.get(str(chat)) or str(chat)
        tz = cfg.get('tz', 3)
        text = (f'⚠️ Видеочат в «{title}» завершили вручную (не по таймеру): {rules.fmt_dt(now_ts, tz)} {rules.tz_label(tz)}. '
                'Запись этого отрезка выложу, как только Telegram её пришлёт.' + (' Начинаю новый видеочат.' if cfg.get('manage') else ''))
        try:
            await self._send(name, s, cfg['target'], rules.clean_text(text, 500), None, None, soft=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        self.log(f'«{s["name"]}»: видеочат в {chat} завершили вручную — сообщение в чат записей отправлено.')

    async def _my_source(self, c, call, me_id):
        try:
            r = await c(functions.phone.GetGroupParticipantsRequest(call=call, ids=[types.InputPeerSelf()], sources=[], offset='', limit=5))
        except asyncio.CancelledError:
            raise
        except Exception:
            return False, None
        for p in (getattr(r, 'participants', None) or []):
            if getattr(getattr(p, 'peer', None), 'user_id', None) == me_id:
                return True, getattr(p, 'source', None)
        return False, None

    async def _check_joined(self, c, name, s, chat, call):
        """Аккаунт числится в видеочате, но его оттуда выбило (например, вы сами зашли этим аккаунтом с телефона) — заходим снова."""
        key = (name, chat)
        if key not in self.joined:
            return
        try:
            me = await c.get_me()
            present, src = await self._my_source(c, call, getattr(me, 'id', None))
            base = self.join_src.get(key)
            if present and base is None:
                self.join_src[key] = src
                return
            if present and src == base:
                return
            reason = 'аккаунта нет среди участников' if not present else 'в видеочат зашли с другого устройства'
            self.log(f'«{s["name"]}»: аккаунт выпал из видеочата ({reason}) — захожу снова.')
            await self._leave_call(name, chat)
            self.join_src.pop(key, None); self.join_fail.pop((s['name'], chat), None)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    async def _update_title(self, c, s, chat, call, st, now_ts):
        """Пишет в название видеочата, сколько он идёт и когда перезапуск. Любой сбой — только запись в журнал, запись видеочата не страдает."""
        cfg = s['record']; cur = st.get('cur') or {}
        if not (cfg.get('timer') and cfg.get('manage') and call is not None and cur.get('started') and not cur.get('foreign')
                and cur.get('call') == call.id):
            return
        if st.get('noTitle') == call.id:
            return
        if st.get('titleFor') != call.id:
            st['titleFor'] = call.id; st['titleText'] = ''; st['titleAt'] = 0
        if now_ts < st.get('titleAt', 0):
            return
        base = cfg['title'] or ''          # название чата не подставляем: в заголовке видеочата должен быть виден только счётчик
        title = rules.timer_title(base, now_ts - cur['started'], max(0, rules.seg_end(cur['started'], cfg.get('restartMin') or 0) - cur['started']))
        if title == st.get('titleText'):
            return
        try:
            await c(functions.phone.EditGroupCallTitleRequest(call=call, title=title))
        except asyncio.CancelledError:
            raise
        except errors.FloodWaitError as e:
            st['titleAt'] = now_ts + int(getattr(e, 'seconds', 60) or 60) + 5
            return
        except Exception as e:
            st['titleAt'] = now_ts + 600
            self.log(f'«{s["name"]}»: не удалось написать время в название видеочата ({type(e).__name__}) — повторю через 10 минут.')
            return
        st['titleText'] = title; st['titleAt'] = now_ts + TITLE_EVERY_S
        cur['titleEdit'] = now_ts

    async def _create_call(self, c, s, chat, st):
        """Создаёт видеочат и возвращает его (после завершения старого Telegram ещё пару секунд показывает прежний — ждём новый)."""
        cfg = s['record']
        ent = await c.get_entity(int(chat))
        await c(functions.phone.CreateGroupCallRequest(peer=ent, random_id=random.randint(1, 2 ** 31 - 1), title=cfg['title'] or None))
        call = None
        for _ in range(4):
            call = await self._chat_call(c, chat)
            if call is not None and not (st.get('dead') and call.id == st['dead']):
                st.pop('dead', None)
                return call
            call = None
            await asyncio.sleep(RESTART_PAUSE_S)
        return call

    async def _record_tick(self, name, s, now_ts):
        lk = self.tick_locks.setdefault((name, s['name']), asyncio.Lock())
        async with lk:                                  # проверку делает либо цикл, либо команда «перезагрузить» — не одновременно
            await self._record_tick_inner(name, s, now_ts)

    async def _record_tick_inner(self, name, s, now_ts):
        c = self.clients[name]
        cfg = s['record']
        if cfg.get('target'):
            try:
                await self._check_target(c, s, now_ts)
            except asyncio.CancelledError:
                raise
            except Exception:
                pass                                    # справочная проверка никогда не должна ломать запись
        for chat in s['chats']:
            if (s['name'], chat) in self.rec_dead:
                # Не ждём перезапуска: раз в 2 минуты смотрим, не выдали ли аккаунту права
                if now_ts - self.rec_dead_at.get((s['name'], chat), 0) < 120:
                    continue
                self.rec_dead_at[(s['name'], chat)] = now_ts
                if not await self._can_manage_call(c, chat):
                    continue
                self.rec_dead.discard((s['name'], chat))
                self.log(f'«{s["name"]}»: у аккаунта появились права в чате {chat} — продолжаю.')
            k = f'rec|{s["name"]}|{chat}'
            st = self.state.get(k, {})
            if 'cur' not in st and 'pend' not in st:       # состояние старой версии (до 1.2.0)
                st = {'cur': {x: st[x] for x in ('call', 'started', 'ended', 'foreign') if x in st}, 'pend': [], 'sent': st.get('sent', [])}
            st.setdefault('cur', {}); st.setdefault('pend', []); st.setdefault('sent', [])
            try:
                call = await self._chat_call(c, chat)
                if call is not None:
                    self.vc_calls[call.id] = chat
                # Только что завершённый нами видеочат Telegram ещё какое-то время показывает как идущий — это не новый
                if call is not None and st.get('dead') and call.id == st['dead']:
                    call = None
                elif call is not None:
                    st.pop('dead', None)
                # «Тролль Тайм» (ночной тихий час): запись не ведётся, аккаунт выходит из видеочата; утром зайдёт и включит запись снова
                quiet = cfg.get('quietEnabled', True) is not False and rules.in_quiet(now_ts, cfg.get('tz', 3), cfg.get('quietFrom', ''), cfg.get('quietTo', ''))   # тумблер в панели
                qs = self.__dict__.setdefault('quiet_on', set())
                qkey = (s['name'], chat)
                if quiet and qkey not in qs:
                    qs.add(qkey)
                    self.log(f'«{s["name"]}»: идёт Тролль Тайм ({cfg.get("quietFrom")}–{cfg.get("quietTo")}, {rules.tz_label(cfg.get("tz", 3))}): аккаунт не заходит в видеочат и не ведёт запись. Закончится в {cfg.get("quietTo")}.')
                elif not quiet and qkey in qs:
                    qs.discard(qkey)
                    self.log(f'«{s["name"]}»: Тролль Тайм закончился — аккаунт заходит в видеочат и включает запись.')
                if quiet and call is not None:
                    cur0 = st['cur']
                    await self._leave_call(name, chat)
                    if cur0.get('started') and not cur0.get('foreign') and cur0.get('call') == call.id:
                        try:
                            await c(functions.phone.ToggleGroupCallRecordRequest(call, start=False))     # запись остановлена (Telegram пришлёт её в «Избранное»)
                        except asyncio.CancelledError:
                            raise
                        except Exception as ex:
                            self.log(f'«{s["name"]}»: Тролль Тайм: не удалось остановить запись — {explain(ex)}')
                        st['pend'].append({'started': cur0['started'], 'ended': now_ts, 'why': 'quiet'}); st['cur'] = {}
                        self.state[k] = st; self._save_state()
                        self.log(f'«{s["name"]}»: начался Тролль Тайм — запись в {chat} остановлена, аккаунт вышел из видеочата. Зайдёт снова, когда время кончится.')
                    call = None
                # видеочат исчез не по нашему решению — его завершили вручную: сразу сообщаем в канал записей
                why = ''
                if cfg.get('manage') and call is None and not quiet and st['cur'].get('started') and not st['cur'].get('foreign') and not st['cur'].get('ended'):
                    why = 'manual'
                    st['pend'].append({'started': st['cur']['started'], 'ended': now_ts, 'why': 'manual'}); st['cur'] = {}     # запись этого отрезка не теряем
                    await self._notify_manual_end(name, s, chat, now_ts)
                # Второй аккаунт-«попутчик»: просто сидит в видеочате молча. Telegram ведёт запись, только пока в видеочате есть кто-то ещё кроме
                # записывающего аккаунта; со вторым участником запись идёт все 3 часа, даже когда людей нет. Ничего другого он не делает.
                if cfg.get('companion'):
                    if call is not None and not quiet:
                        await self._check_joined(c, name, s, chat, call)
                        await self._join_call(name, s, chat, call)
                    else:
                        await self._leave_call(name, chat)
                    continue
                # 1) видеочата нет — создаём, если разрешено
                if call is None and cfg.get('manage') and not quiet:
                    call = await self._create_call(c, s, chat, st)
                    self.log(f'«{s["name"]}»: в чате {chat} не было видеочата — ' + ('создан.' if call else 'запрос на создание отправлен, жду.'))
                if call is not None:
                    self.vc_calls[call.id] = chat
                # 1б) заходим в видеочат (молча), если включено
                if call is not None and cfg.get('join'):
                    await self._check_joined(c, name, s, chat, call)
                    await self._join_call(name, s, chat, call)
                elif call is None:
                    await self._leave_call(name, chat)
                if call is not None and cfg.get('join'):
                    await self._board_ensure(c, name, s, chat, call, now_ts)
                # 2) шаг записи
                action, cur = rules.rec_step(st['cur'], call.id if call else None, now_ts, cfg['waitMin'])
                if action == 'start':
                    if st['cur'].get('ended'):
                        st['pend'].append({'started': st['cur']['started'], 'ended': st['cur']['ended']})
                    await self._start_recording(c, s, chat, call, now_ts, k, st)
                elif action in ('wait', 'give_up'):
                    if st['cur'].get('foreign'):
                        st['cur'] = {}
                    elif action == 'wait':
                        st['pend'].append({'started': cur['started'], 'ended': cur['ended'], **({'why': why} if why else {})}); st['cur'] = {}
                    else:
                        st['cur'] = {}
                else:
                    st['cur'] = cur
                cur2 = st.get('cur') or {}
                if call is not None and cur2.get('started') and not cur2.get('foreign') and cur2.get('call') == call.id:
                    self.rec_calls[(s['name'], chat)] = (c, call)
                    if not cfg.get('timer') and cfg.get('manage'):
                        await self._clear_stale_title(c, s, chat, call)
                else:
                    self.rec_calls.pop((s['name'], chat), None)
                # 2б) После перезапуска облака аккаунт мог выйти из видеочата, а Telegram — остановить запись; в сохранённом состоянии она «включена».
                # Проверяем один раз на видеочат за запуск: не идёт — включаем заново (прежний отрезок уходит на выкладку). Дальше кнопку не трогаем.
                if (call is not None and action == 'idle' and not quiet and st['cur'].get('started')
                        and st['cur'].get('call') == call.id and (s['name'], call.id) not in self.rec_checked):
                    self.rec_checked.add((s['name'], call.id))
                    try:
                        info0 = await c(functions.phone.GetGroupCallRequest(call, limit=1))
                        active0 = bool(getattr(info0.call, 'record_start_date', None))
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        active0 = True                                              # не смогли спросить — считаем, что идёт
                    self.log(f'«{s["name"]}»: после запуска облака проверил запись в {chat}: Telegram сообщает, что она ' + ('ИДЁТ.' if active0 else 'НЕ идёт.'))
                    if active0 and st['cur'].get('foreign'):
                        self.log(f'«{s["name"]}»: запись в {chat} идёт, но включил её не бот (другой администратор) — файл придёт не нам. Чтобы записывала программа, остановите эту запись: бот включит свою.')
                    if not active0:
                        self.log(f'«{s["name"]}»: после перезапуска облака запись в {chat} не идёт — включаю заново (один раз). Отрезок остаётся прежним: все части записи за него выложу вместе.')
                        began = st['cur']['started']
                        st['cur'] = {}
                        st.pop('rtry', None)
                        await self._start_recording(c, s, chat, call, now_ts, k, st)
                        if st['cur'].get('call') == call.id:
                            st['cur']['started'] = began                          # время отрезка и срок перезапуска видеочата (180 мин) не сдвигаем
                # 2а) сторож: запись Telegram иногда останавливается сама (владелец видел файлы по 7 секунд вместо 3 часов) — замечаем и включаем снова
                cur_ = st['cur']
                if (call is not None and action != 'start' and not quiet and cur_.get('started') and not cur_.get('foreign') and not cur_.get('ended')
                        and cur_.get('call') == call.id and not st.get('rgiveup')):
                    try:
                        info_ = await c(functions.phone.GetGroupCallRequest(call, limit=1))
                        active_ = bool(getattr(info_.call, 'record_start_date', None))
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        active_ = True                                              # не смогли спросить — считаем, что идёт
                    age_ = now_ts - cur_.get('rec_at', cur_['started'])
                    if now_ts - cur_.get('okLog', 0) >= 600:
                        cur_['okLog'] = now_ts
                        self.log(f'«{s["name"]}»: проверка записи в {chat}: Telegram сообщает, что запись ' + ('ИДЁТ' if active_ else 'НЕ идёт') + f' ({int((now_ts - cur_["started"]) // 60)} мин. с начала отрезка, включали раз: {1 + int(cur_.get("rstops", 0))}).')
                    hard_ = bool(cfg.get('noWatch'))                                # жёсткий режим: включаем заново не чаще, чем через 2 минуты, и не больше 3 раз на видеочат
                    if not active_ and age_ >= (120 if hard_ else 45):
                        n_ = int(cur_.get('rstops', 0))
                        after_title = bool(cur_.get('titleEdit') and now_ts - cur_['titleEdit'] < 150)
                        if n_ >= (3 if hard_ else 5):
                            st['rgiveup'] = True
                            self.log(f'«{s["name"]}»: запись Telegram в {chat} останавливается сама слишком часто — больше не включаю её в этом видеочате (сплошная запись звука продолжает работать).')
                        else:
                            if after_title:
                                cur_['tstops'] = int(cur_.get('tstops', 0)) + 1
                                if cur_['tstops'] >= 2:
                                    st['noTitle'] = call.id
                                    self.log(f'«{s["name"]}»: запись останавливается сразу после смены названия видеочата — счётчик времени в названии для этого видеочата выключаю.')
                            vid_ = bool(cfg['video'])
                            await c(functions.phone.ToggleGroupCallRecordRequest(
                                call, start=True, video=True if vid_ else None, video_portrait=False if vid_ else None, title=cfg['title'] or None))
                            cur_['rstops'] = n_ + 1; cur_['rec_at'] = now_ts
                            self.log(f'«{s["name"]}»: запись Telegram в {chat} остановилась сама через {age_} с' + (' (сразу после смены названия видеочата)' if after_title else '') + f' — включаю снова (раз {n_ + 1}).')
                # 3) перезапуск видеочата раз в N минут или по просьбе участника (запись выкладывается, начинается новая)
                rs = cfg.get('restartMin') or 0
                rq = st.pop('reload', None)
                ours = cfg.get('manage') and call and st['cur'].get('started') and not st['cur'].get('foreign') and not quiet
                if ours and ((rs and now_ts >= rules.seg_end(st['cur']['started'], rs)) or rq):
                    reason = 'reload' if rq else 'timer'
                    await self._end_call(name, c, s, chat, call, st, k, now_ts, reason)
                    self.log(f'«{s["name"]}»: видеочат в {chat} завершён (' + ('по просьбе участника' if rq else f'граница отрезка по мировому времени, {rs} мин.') + '), запись будет выложена. Запускаю новый.')
                    # Новый видеочат сразу, не дожидаясь следующей проверки: создаём, заходим, включаем запись
                    await asyncio.sleep(RESTART_PAUSE_S)
                    call = await self._create_call(c, s, chat, st)
                    if call is not None:
                        self.vc_calls[call.id] = chat
                        self.log(f'«{s["name"]}»: новый видеочат в {chat} создан.')
                        if cfg.get('join'):
                            await self._join_call(name, s, chat, call)
                        await self._start_recording(c, s, chat, call, now_ts, k, st)
                # 3а) отключённые командой микрофоны: срок вышел — снять, идёт — подтвердить заново
                await self._vc_sync(c, s, chat, call, st, now_ts)
                await self._vt_tick(c, name, s, chat, call, st, now_ts, quiet)
                # 3б) счётчик времени в названии видеочата
                await self._update_title(c, s, chat, call, st, now_ts)
                # 4) выкладываем записи завершённых отрезков
                keep = []
                for seg in st['pend']:
                    res = await self._deliver_recording(name, s, chat, seg, st['sent'], now_ts)
                    if res == 'sent':
                        if now_ts - seg['ended'] <= LATE_PARTS_S:
                            keep.append(seg)                # запоздавшие части ещё могут прийти — смотрим дальше
                        continue
                    if res == 'missing' and seg.get('done'):
                        if now_ts - seg['ended'] <= LATE_PARTS_S:
                            keep.append(seg)
                        continue                            # всё, что пришло, выложено; новых частей нет
                    if res == 'blocked':                # запись есть, выложить не вышло — не теряем её сутки
                        if now_ts - seg['ended'] > 86400:
                            self.log(f'«{s["name"]}»: запись видеочата из {chat} так и не удалось выложить за сутки — убираю.')
                            continue
                        keep.append(seg)
                        continue
                    if now_ts - seg['ended'] > rules.wait_seconds(cfg['waitMin']):
                        self.log(f'«{s["name"]}»: запись видеочата из {chat} не появилась в «Избранном» за {rules.wait_seconds(cfg["waitMin"]) // 60} мин.')
                        continue
                    keep.append(seg)
                st['pend'] = keep; st['sent'] = st['sent'][-20:]
                self.state[k] = st
                self._save_state()
            except asyncio.CancelledError:
                raise
            except (errors.ChatAdminRequiredError, errors.GroupcallForbiddenError, errors.ChannelPrivateError) as e:
                self.rec_dead.add((s['name'], chat))
                self.rec_dead_at[(s['name'], chat)] = now_ts
                step = STEP_NAMES.get(type(getattr(e, 'request', None)).__name__, 'неизвестный шаг')
                rights = await self._my_rights(c, chat)
                who = await self._who(c)
                title = self.chat_titles.get(str(chat), '') or str(chat)
                self.log(f'«{s["name"]}»: аккаунт {who} в чате «{title}» ({chat}) НЕ может управлять видеочатом: Telegram ответил {type(e).__name__} '
                         f'на шаге "{step}". Права этого аккаунта в чате: {rights}. Нужно право "Управление видеочатами" '
                         f'(в новом Telegram — "Управление трансляциями"). Проверяю снова каждые 2 минуты: как только права появятся, продолжу сам.')
                try:
                    me_id = getattr((await c.get_me()), 'id', None)
                    self.log(f'«{s["name"]}»: ' + await self._chat_admins(c, chat, me_id))
                    same = await self._same_title_chats(c, chat, title)
                    if same:
                        self.log(f'«{s["name"]}»: есть другие чаты с таким же названием — возможно, права выданы в другом: {same}')
                except asyncio.CancelledError:
                    raise
                except Exception:
                    pass                                # справочная диагностика никогда не должна ломать работу
            except errors.FloodWaitError as e:
                self.log(f'«{s["name"]}»: Telegram просит подождать {e.seconds} с — жду.')
                await asyncio.sleep(min(e.seconds, 600) + 5)
            except Exception as e:
                self.log(f'«{s["name"]}»: запись видеочата в {chat} — {explain(e)}')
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

    # ---------- команды в сообщениях видеочата ----------
    async def _vc_say(self, c, call, text):
        """Отвечает в сообщения видеочата. Любой сбой — тишина: ответ не важнее самой команды."""
        try:
            await c(functions.phone.SendGroupCallMessageRequest(
                call=call, message=types.TextWithEntities(text=rules.clean_text(text, VC_MSG_MAX), entities=[]), random_id=random.randint(1, 2 ** 62)))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.log(f'не удалось ответить в сообщения видеочата ({type(e).__name__}).')

    async def _vc_mute_one(self, c, call, peer, muted):
        await c(functions.phone.EditGroupCallParticipantRequest(call=call, participant=peer, muted=muted))

    def _vc_owner_unmute_handler(self, name, s):
        """Владельца проекта заглушили в видеочате обычным способом (администратор нажал «Отключить микрофон») — сразу снимаем."""
        async def h(u):
            try:
                if not self.running or not isinstance(u, types.UpdateGroupCallParticipants):
                    return
                owners = (s.get('record') or {}).get('owners') or []
                hit = []
                for p in (getattr(u, 'participants', None) or []):
                    uid = getattr(getattr(p, 'peer', None), 'user_id', None)
                    if uid is not None and str(uid) in owners and getattr(p, 'muted', False) and not getattr(p, 'can_self_unmute', False) \
                            and not getattr(p, 'left', False):
                        hit.append(p)
                if not hit:
                    return
                chat, st = self._vc_state(s, getattr(u.call, 'id', None))
                if st is None:
                    return
                c = self.clients.get(name)
                if c is None:
                    return
                for p in hit:
                    peer = types.InputPeerUser(int(p.peer.user_id), 0)
                    try:
                        peer = await c.get_input_entity(int(p.peer.user_id))
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        pass
                    st.setdefault('vm', {}).pop(str(p.peer.user_id), None)
                    await self._vc_mute_one(c, u.call, peer, False)
                    self.log(f'«{s["name"]}»: владельца проекта заглушили в видеочате — микрофон возвращён.')
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'«{s["name"]}»: не удалось вернуть микрофон владельцу проекта — {type(e).__name__}.')
        return h

    def _vc_diag_handler(self, s):
        """Одна строка в журнал на каждый вид обновлений про видеочаты — видно, что Telegram вообще присылает аккаунту."""
        async def h(u):
            try:
                n = type(u).__name__
                if 'GroupCall' in n and n not in self.vc_upd_seen:
                    self.vc_upd_seen.add(n)
                    self.log(f'«{s["name"]}»: от Telegram пришло обновление видеочата: {n}.')
            except Exception:
                pass
        return h

    def _vc_state(self, s, call_id):
        """Состояние чата, в котором сейчас идёт этот видеочат (или None). Не зависит от того, ведём ли запись мы."""
        for chat in s['chats']:
            st = self.state.get(f'rec|{s["name"]}|{chat}')
            if st and (st.get('cur') or {}).get('call') == call_id:
                return chat, st
        chat = self.vc_calls.get(call_id)
        if chat is not None and chat in s['chats']:
            return chat, self.state.setdefault(f'rec|{s["name"]}|{chat}', {})
        return None, None

    async def _is_chat_admin(self, c, chat, uid):
        """Администратор или создатель чата? Один запрос про одного человека, список участников не запрашиваем."""
        if not uid:
            return False
        try:
            ent = await c.get_entity(int(chat))
            who = await c.get_input_entity(int(uid))
            r = await c(functions.channels.GetParticipantRequest(ent, who))
            return isinstance(r.participant, (types.ChannelParticipantAdmin, types.ChannelParticipantCreator))
        except asyncio.CancelledError:
            raise
        except Exception:
            return False

    async def _vc_roster_all(self, c, call, me_id, pages=6):
        """Все, кто сейчас в видеочате (до pages*60 человек), без самого аккаунта и ботов: {id: имя}."""
        out = {}; offset = ''
        for _ in range(pages):
            res = await c(functions.phone.GetGroupParticipantsRequest(call=call, ids=[], sources=[], offset=offset, limit=60))
            users = {getattr(u, 'id', None): u for u in (getattr(res, 'users', None) or [])}
            for p in (getattr(res, 'participants', None) or []):
                uid = getattr(getattr(p, 'peer', None), 'user_id', None)
                u = users.get(uid)
                if uid is None or u is None or uid == me_id or getattr(u, 'bot', False):
                    continue
                nm = ' '.join(((getattr(u, 'first_name', '') or '') + ' ' + (getattr(u, 'last_name', '') or '')).split()) or 'без имени'
                out[uid] = rules.clean_text(nm, 24).replace('\n', ' ')
            offset = getattr(res, 'next_offset', '') or ''
            if not offset:
                break
        return out

    async def _vt_tick(self, c, name, s, chat, call, st, now_ts, quiet):
        """Учёт «кто сколько просидел»: раз в минуту смотрим, кто в видеочате, и прибавляем время. Хранится в состоянии чата (st['vt'])."""
        cfg = s['record']
        if cfg.get('voiceTime') is False:
            return
        vt = st.get('vt') or {}
        if call is None or quiet:
            if vt.get('on') or vt.get('at'):
                st['vt'] = {**vt, 'at': 0, 'on': []}                  # видеочата нет — следующий замер начнёт заново, пропущенное время не выдумываем
            return
        if now_ts - float(vt.get('at') or 0) < 55:
            return
        try:
            me = await c.get_me()
            present = await self._vc_roster_all(c, call, getattr(me, 'id', None))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if now_ts - self.__dict__.setdefault('vt_err_at', {}).get(chat, 0) > 1800:
                self.vt_err_at[chat] = now_ts
                self.log(f'«{s["name"]}»: учёт времени в видеочате: не удалось получить список участников ({type(e).__name__}).')
            return
        st['vt'] = rules.vt_add(vt, present, now_ts, cfg.get('tz', 3))
        self.state[f'rec|{s["name"]}|{chat}'] = st

    async def _vc_roster(self, c, call, me_id):
        """Кто сейчас в видеочате (только участники этого видеочата, только сейчас). Возвращает [{id, hash, name, muted}]."""
        res = await c(functions.phone.GetGroupParticipantsRequest(call=call, ids=[], sources=[], offset='', limit=60))
        users = {getattr(u, 'id', None): u for u in (getattr(res, 'users', None) or [])}
        out = []
        for p in (getattr(res, 'participants', None) or []):
            uid = getattr(getattr(p, 'peer', None), 'user_id', None)
            u = users.get(uid)
            if uid is None or u is None or uid == me_id or getattr(u, 'bot', False):
                continue
            nm = ' '.join(((getattr(u, 'first_name', '') or '') + ' ' + (getattr(u, 'last_name', '') or '')).split()) or 'без имени'
            out.append({'id': uid, 'hash': getattr(u, 'access_hash', 0) or 0, 'name': rules.clean_text(nm, 20).replace('\n', ' '),
                        'muted': bool(getattr(p, 'muted', False))})
        return out

    async def _vc_who(self, c, call, me_id):
        people = await self._vc_roster(c, call, me_id)
        self.vc_lists[call.id] = {'at': _now(), 'people': people}
        if not people:
            await self._vc_say(c, call, 'Кроме меня в видеочате никого нет.')
            return
        items = [f'{i} {p["name"]}{" 🔇" if p["muted"] else ""}' for i, p in enumerate(people, 1)]
        head = f'👥 В видеочате {len(people)}: '
        chunks, cur = [], head
        for it in items:
            if len(cur) + len(it) + 3 > VC_MSG_MAX - 6:          # одно сообщение — не длиннее лимита Telegram
                chunks.append(cur.rstrip(' ·')); cur = ''
            cur = cur + (' · ' if cur and cur != head else '') + it
        if cur.strip():
            chunks.append(cur)
        chunks = chunks[:8]
        chunks.append('Заглушить: /mute 3 2 часа · снять: /unmute 3')
        for ch in chunks:
            await self._vc_say(c, call, ch)
            await asyncio.sleep(0.6)

    async def _vc_reload(self, name, s, u, m):
        """Видеочат лагает, админов рядом нет: любой участник пишет «перезагрузить» или «reloaded» — видеочат завершается и начинается новый."""
        chat, st = self._vc_state(s, getattr(u.call, 'id', None))
        c = self.clients.get(name)
        if st is None or c is None:
            return
        me = await c.get_me()
        sender = getattr(getattr(m, 'from_id', None), 'user_id', None)
        if sender is None or sender == getattr(me, 'id', None):
            return
        cfg = s['record']; cur = st.get('cur') or {}
        now = _now()
        if not (cfg.get('manage') and cur.get('started') and not cur.get('foreign')):
            await self._vc_say(c, u.call, 'Перезагрузка недоступна: этим видеочатом аккаунт не управляет.')
            return
        left = RELOAD_COOLDOWN_S - (now - st.get('reloadAt', 0))
        if left > 0:
            await self._vc_say(c, u.call, f'Видеочат только что перезагружали. Подождите ещё {max(1, int(left // 60) + 1)} мин.')
            return
        st['reloadAt'] = now; st['reload'] = now
        self.log(f'«{s["name"]}»: участник попросил перезагрузить видеочат.')
        await self._vc_say(c, u.call, '🔄 Перезагружаю видеочат: через несколько секунд он начнётся заново, зайдите снова.')
        await self._record_tick(name, s, now)

    def _vc_handler(self, name, s):
        async def h(u):
            try:
                if not self.running or not isinstance(u, types.UpdateGroupCallMessage):
                    return
                m = u.message
                cid = getattr(u.call, 'id', None)
                if cid not in self.vc_seen:
                    self.vc_seen.add(cid)
                    self.log(f'«{s["name"]}»: Telegram присылает аккаунту сообщения из видеочата — приём команд работает.')
                text = getattr(getattr(m, 'message', None), 'text', '') or ''
                if (s.get('record') or {}).get('reloadCmd', True) and rules.is_reload_text(text):
                    await self._vc_reload(name, s, u, m)       # «перезагрузить» может написать любой участник
                    return
                cmd = rules.parse_vc_command(text)
                if not cmd:
                    return
                chat, st = self._vc_state(s, getattr(u.call, 'id', None))
                if st is None:
                    self.log(f'«{s["name"]}»: команда из сообщений видеочата пришла из видеочата, которого нет в этом скрипте — пропущена.')
                    return
                sender_id = getattr(getattr(m, 'from_id', None), 'user_id', None)
                if not getattr(m, 'from_admin', False) and str(sender_id) not in (s.get('record') or {}).get('owners', []):
                    # Telegram не отметил «от администратора» (так бывает и у создателя чата) — проверяем сами: администратор или создатель чата
                    if not await self._is_chat_admin(self.clients[name], chat, getattr(getattr(m, 'from_id', None), 'user_id', None)):
                        self.log(f'«{s["name"]}»: команда из сообщений видеочата не от администратора чата — пропущена.')
                        return
                self.log(f'«{s["name"]}»: получена команда из сообщений видеочата ({cmd["cmd"]}).')
                c = self.clients[name]
                me = await c.get_me()
                sender = getattr(getattr(m, 'from_id', None), 'user_id', None)
                if sender is None or sender == getattr(me, 'id', None):
                    return
                vm = st.setdefault('vm', {})
                now_ts = _now()
                if cmd['cmd'] == 'list':
                    live = [f'{v.get("name") or k} — ещё {max(1, int((v["until"] - now_ts) // 60))} мин.' for k, v in vm.items() if v['until'] > now_ts]
                    await self._vc_say(c, u.call, 'Без микрофона: ' + ('; '.join(live[:8]) if live else 'никого.'))
                    return
                if cmd['cmd'] == 'who':
                    await self._vc_who(c, u.call, getattr(me, 'id', None))
                    return
                if cmd['cmd'] == 'bad':
                    await self._vc_say(c, u.call, 'Не понял срок. Пример: /mute @ник 30 · /mute @ник 2 часа · /mute @ник полчаса')
                    return
                label = cmd['target']
                try:
                    tgt = cmd['target']
                    if tgt.isdigit() and len(tgt) <= 3:                 # номер из списка /who
                        lst = self.vc_lists.get(u.call.id)
                        if not lst or _now() - lst['at'] > 900:
                            await self._vc_say(c, u.call, 'Сначала напишите /who: покажу список с номерами.')
                            return
                        n = int(tgt)
                        if not 1 <= n <= len(lst['people']):
                            await self._vc_say(c, u.call, f'Нет номера {n}. Напишите /who, чтобы увидеть свежий список.')
                            return
                        pp = lst['people'][n - 1]
                        peer = types.InputPeerUser(int(pp['id']), int(pp['hash']))
                        label = pp['name']
                    else:
                        peer = await c.get_input_entity(tgt if tgt.startswith('@') else int(tgt))
                    uid = getattr(peer, 'user_id', None)
                    if uid is None:
                        raise ValueError('не человек')
                except asyncio.CancelledError:
                    raise
                except Exception:
                    await self._vc_say(c, u.call, f'Не нашёл такого человека: {cmd["target"]}. Напишите @ник, номер Telegram или /who.')
                    return
                if uid == getattr(me, 'id', None) or uid == sender:
                    await self._vc_say(c, u.call, 'Себя и служебный аккаунт отключать нельзя.')
                    return
                if str(uid) in (s.get('record') or {}).get('owners', []):
                    await self._vc_say(c, u.call, 'Владельца проекта заглушить нельзя.')
                    return
                key = str(uid)
                if cmd['cmd'] == 'unmute':
                    vm.pop(key, None); self._save_state()
                    try:
                        await self._vc_mute_one(c, u.call, peer, False)
                    except Exception:
                        pass
                    await self._vc_say(c, u.call, f'🔊 {label}: микрофон снова можно включить.')
                    self.log(f'«{s["name"]}»: администратор снял отключение микрофона в видеочате.')
                    return
                if key not in vm and len([1 for v in vm.values() if v['until'] > now_ts]) >= rules.VC_MAX_MUTES:
                    await self._vc_say(c, u.call, f'Одновременно можно отключить не больше {rules.VC_MAX_MUTES} человек.')
                    return
                vm[key] = {'until': int(now_ts + cmd['sec']), 'name': label, 'peer': {'id': uid, 'hash': getattr(peer, 'access_hash', 0)}}
                self._save_state()
                try:
                    await self._vc_mute_one(c, u.call, peer, True)
                    said = f'🔇 {label}: микрофон отключён на {self._fmt_sec(cmd["sec"])}.'
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    said = (f'🔇 {label}: запомнил на {self._fmt_sec(cmd["sec"])} — отключу, как только человек зайдёт в видеочат'
                            if type(e).__name__ in ('GroupcallParticipantMissingError', 'ParticipantNotFoundError') or 'MISSING' in str(e).upper()
                            else f'Не получилось отключить {label}: {type(e).__name__}. Нужно право «Управление трансляциями».')
                await self._vc_say(c, u.call, said)
                self.log(f'«{s["name"]}»: администратор отключил микрофон человеку в видеочате на {self._fmt_sec(cmd["sec"])}.')
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f'«{s["name"]}»: команда из сообщений видеочата не выполнилась — {type(e).__name__}.')
        return h

    @staticmethod
    def _fmt_sec(sec):
        if sec >= 86400 and sec % 86400 == 0:
            return f'{sec // 86400} дн.'
        if sec >= 3600 and sec % 3600 == 0:
            return f'{sec // 3600} ч.'
        return f'{max(1, round(sec / 60))} мин.'

    async def _vc_sync(self, c, s, chat, call, st, now_ts):
        """В каждой проверке: сроки вышли — снимаем отключение, ещё идут — подтверждаем заново (после перезапуска видеочата
        и если человек зашёл позже). Сбой одного человека не мешает остальным и записи."""
        vm = st.get('vm') or {}
        if not vm or call is None:
            return
        for key, v in list(vm.items()):
            try:
                peer = types.InputPeerUser(int(v['peer']['id']), int(v['peer'].get('hash') or 0))
                if v['until'] <= now_ts:
                    vm.pop(key, None)
                    try:
                        await self._vc_mute_one(c, call, peer, False)
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        pass
                    self.log(f'«{s["name"]}»: срок отключения микрофона вышел — снято.')
                else:
                    await self._vc_mute_one(c, call, peer, True)
            except asyncio.CancelledError:
                raise
            except Exception:
                continue                                   # человека нет в видеочате — подтвердим при следующей проверке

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
