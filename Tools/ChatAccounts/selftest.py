"""Проверка собранной программы без окна и без Telegram (запускается CI: app.exe --selftest-join <файл>)."""
def selftest_join(out):
    """Проверка собранной программы без окна и без Telegram: библиотека видеозвонков загружается, тишина строится."""
    import asyncio, traceback, tempfile
    try:
        import store, engine
        from ntgcalls import NTgCalls
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        from pytgcalls import PyTgCalls
        from pytgcalls.methods.utilities.stream_params import StreamParams
        store.DIR = tempfile.mkdtemp()
        engine.Engine.SILENCE_SECONDS = 2
        e = engine.Engine(lambda _t: None)

        async def go():
            NTgCalls()                                              # загружается родная библиотека
            PyTgCalls(TelegramClient(StringSession(), 1, 'a' * 32))
            d = await StreamParams.get_stream_params(e._silence_stream())
            assert d.microphone is not None, 'нет микрофонного потока'
        asyncio.run(go())
        open(out, 'w').write('ok')
        return 0
    except BaseException:
        open(out, 'w').write(traceback.format_exc())
        return 1
