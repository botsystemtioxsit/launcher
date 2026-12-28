"""Запуск скриптов: подключение под сохранённым входом, по одной задаче на скрипт."""
import asyncio

from . import script, store
from .api import TgApi
from .runner import Job


async def run_scripts(text, log, stop_event, make_joiner=True):
    jobs_cfg = script.parse(text)
    login = store.load_login()
    if not login:
        raise script.ScriptError('Сначала войдите в аккаунт Telegram (блок «Вход»).')
    from telethon import TelegramClient, utils
    from telethon.sessions import StringSession
    client = TelegramClient(StringSession(login['session']), login['api_id'], login['api_hash'])
    await client.connect()
    try:
        if not await client.is_user_authorized():
            store.forget_login()
            raise script.ScriptError('Вход устарел (сеанс закрыт в Telegram). Войдите заново.')
        api = TgApi(client, log)
        jobs = []
        for cfg in jobs_cfg:
            joiner = None
            if cfg['join'] and make_joiner:
                from .joiner import Joiner
                joiner = Joiner(client, log, store.base_dir(), utils.get_peer_id)
            jobs.append(Job(cfg, api, log, joiner=joiner))
        tasks = [asyncio.ensure_future(j.run()) for j in jobs]

        async def watcher():
            await stop_event.wait()
            for j in jobs:
                j.stopping = True
        w = asyncio.ensure_future(watcher())
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
            for t in done:
                if t.exception():
                    log(f'Скрипт остановился с ошибкой: {type(t.exception()).__name__}: {t.exception()}')
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            w.cancel()
    finally:
        await client.disconnect()
