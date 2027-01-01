"""Тонкая обёртка над Telethon: только вызовы Telegram, никакой логики решений."""
import random
import re

from .model import CallState


def parse_chat_ref(text):
    """Ссылка / @имя / номер → то, что понимает Telethon (int или str)."""
    t = str(text).strip()
    if re.fullmatch(r'-?\d{5,15}', t):
        return int(t)
    m = re.search(r't\.me/c/(\d+)', t)
    if m:
        return int('-100' + m.group(1))
    m = re.search(r'(?:t\.me|telegram\.me)/(\+[\w-]+|joinchat/[\w-]+)', t)
    if m:
        return t if t.startswith('http') else 'https://' + t
    m = re.search(r'(?:t\.me|telegram\.me)/([A-Za-z][\w]{3,31})', t)
    if m:
        return m.group(1)
    t = t.lstrip('@')
    if re.fullmatch(r'[A-Za-z][\w]{3,31}', t):
        return t
    raise ValueError(f'Не понимаю ссылку «{text}». Нужна ссылка t.me/…, @имя или номер вида -100…')


def invite_hash(text):
    """Из t.me/+HASH или t.me/joinchat/HASH достаёт HASH; иначе None."""
    m = re.search(r'(?:t\.me|telegram\.me)/(?:\+|joinchat/)([\w-]+)', str(text))
    return m.group(1) if m else None


def _dur(msg):
    try:
        return int(getattr(msg.file, 'duration', 0) or 0)
    except Exception:
        return 0


class TgApi:
    def __init__(self, client, log=lambda s: None):
        from telethon import events, types
        self.c = client
        self.log = log
        self._types = types
        self._events = events
        self.timeline = None

    # ---- адресаты ----
    async def resolve(self, ref):
        r = parse_chat_ref(ref)
        h = invite_hash(r) if isinstance(r, str) else None
        if h:
            return await self._resolve_invite(h)
        return await self.c.get_entity(r)

    async def _resolve_invite(self, h):
        """Ссылка-приглашение t.me/+… : спрашиваем Telegram, что это за чат.
        Работает, если наш аккаунт уже состоит в нём. Сами никуда не вступаем."""
        from telethon import errors
        from telethon.tl import functions, types
        try:
            res = await self.c(functions.messages.CheckChatInviteRequest(hash=h))
        except (errors.InviteHashExpiredError, errors.InviteHashInvalidError):
            raise ValueError('Ссылка-приглашение не действует (отозвана или устарела). '
                             'Возьмите свежую ссылку или вставьте @имя / ссылку на сообщение t.me/c/…')
        except errors.InviteHashEmptyError:
            raise ValueError('Ссылка-приглашение неполная: скопируйте её целиком.')
        chat = getattr(res, 'chat', None)
        if isinstance(res, (types.ChatInviteAlready, types.ChatInvitePeek)) and chat is not None:
            return chat
        raise ValueError('Аккаунт не состоит в этом чате (канале). Сначала вступите в него этим же аккаунтом '
                         'по ссылке, потом нажмите «Запустить» ещё раз.')

    # ---- звонок ----
    async def get_call(self, ent):
        from telethon.tl import functions, types
        if isinstance(ent, types.Channel):
            full = (await self.c(functions.channels.GetFullChannelRequest(ent))).full_chat
        else:
            full = (await self.c(functions.messages.GetFullChatRequest(ent.id))).full_chat
        ref = getattr(full, 'call', None)
        if ref is None:
            return None
        res = await self.c(functions.phone.GetGroupCallRequest(call=ref, limit=1))
        gc = res.call
        if not isinstance(gc, types.GroupCall):          # GroupCallDiscarded
            return None
        return CallState(call_id=gc.id, access_hash=gc.access_hash, recording=bool(gc.record_start_date),
                         record_start=int(gc.record_start_date.timestamp()) if gc.record_start_date else 0,
                         video=bool(gc.record_video_active), participants=int(gc.participants_count or 0))

    def _input(self, st):
        return self._types.InputGroupCall(id=st.call_id, access_hash=st.access_hash)

    async def create_call(self, ent, title=''):
        from telethon.tl import functions
        peer = await self.c.get_input_entity(ent)
        await self.c(functions.phone.CreateGroupCallRequest(peer=peer, random_id=random.randint(1, 2 ** 31 - 1),
                                                            title=title or None))

    async def record(self, st, start, title=''):
        from telethon.tl import functions
        if start:
            await self.c(functions.phone.ToggleGroupCallRecordRequest(call=self._input(st), start=True, video=False,
                                                                      title=title or None))
        else:
            await self.c(functions.phone.ToggleGroupCallRecordRequest(call=self._input(st), start=False))

    # ---- файлы записи: Telegram присылает их в «Избранное» того, кто включил запись ----
    async def saved_media(self, since_ts):
        out = []
        async for m in self.c.iter_messages('me', limit=40):
            if m.media and m.date and int(m.date.timestamp()) >= int(since_ts):
                out.append((m.id, int(m.date.timestamp()), _dur(m), m))
        out.sort(key=lambda x: (x[1], x[0]))
        return out

    async def send_media(self, target, item, caption):
        m = item[3]
        try:
            await self.c.send_file(target, m.media, caption=caption)
        except Exception:
            await self.c.forward_messages(target, m)
            if caption:
                await self.c.send_message(target, caption)

    async def send_path(self, target, path, caption):
        if str(path).lower().endswith('.mp4'):
            await self.c.send_file(target, path, caption=caption, supports_streaming=True)
        else:
            await self.c.send_file(target, path, caption=caption)

    async def people(self, st):
        """Кто сейчас в звонке: [{'id', 'name', 'active' (unix, когда последний раз говорил), 'muted'}]. Себя не включаем."""
        from telethon.tl import functions
        res = await self.c(functions.phone.GetGroupParticipantsRequest(call=self._input(st), ids=[], sources=[],
                                                                       offset='', limit=100))
        known = {}
        for e in list(getattr(res, 'users', []) or []) + list(getattr(res, 'chats', []) or []):
            known[e.id] = e
        out = []
        for p in getattr(res, 'participants', []) or []:
            if getattr(p, 'left', False) or getattr(p, 'self', False):
                continue
            peer = p.peer
            uid = getattr(peer, 'user_id', None) or getattr(peer, 'channel_id', None) or getattr(peer, 'chat_id', None)
            e = known.get(uid)
            name = ' '.join(x for x in (getattr(e, 'first_name', None), getattr(e, 'last_name', None)) if x) \
                or getattr(e, 'title', None) or getattr(e, 'username', None) or str(uid)
            act = getattr(p, 'active_date', None)
            act = int(act.timestamp()) if hasattr(act, 'timestamp') else int(act or 0)
            out.append({'id': int(uid or 0), 'name': str(name)[:40], 'active': act, 'muted': bool(getattr(p, 'muted', False))})
        return out

    async def say(self, target, text):
        await self.c.send_message(target, text)

    # ---- наблюдение: что происходит в звонке (только в журнал) ----
    def watch(self, timeline):
        t = self._types
        ev = self._events

        async def on_call(u):
            gc = getattr(u, 'call', None)
            if isinstance(gc, t.GroupCall):
                timeline.add(f'звонок: участников {gc.participants_count}, запись '
                             f'{"идёт" if gc.record_start_date else "нет"}, видео в записи {bool(gc.record_video_active)}')
            elif gc is not None:
                timeline.add('звонок завершён')

        async def on_people(u):
            for p in getattr(u, 'participants', []) or []:
                who = getattr(getattr(p, 'peer', None), 'user_id', None) or getattr(getattr(p, 'peer', None), 'channel_id', None)
                timeline.add(f'участник {who}: {"вышел" if p.left else "в звонке"}')

        self.c.add_event_handler(on_call, ev.Raw(t.UpdateGroupCall))
        self.c.add_event_handler(on_people, ev.Raw(t.UpdateGroupCallParticipants))
        return (on_call, on_people)

    def unwatch(self, handlers):
        for h in handlers:
            try:
                self.c.remove_event_handler(h)
            except Exception:
                pass
