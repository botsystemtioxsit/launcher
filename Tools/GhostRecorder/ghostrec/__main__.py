import asyncio
import sys
import time

from . import VERSION


def _log(s):
    print(time.strftime('%H:%M:%S'), s, flush=True)


def main(argv):
    if len(argv) >= 2 and argv[0] == '--selftest-join':           # в собранной программе загружается библиотека видеозвонков
        out = argv[1]
        try:
            import ntgcalls  # noqa: F401
            import pytgcalls  # noqa: F401
            from pytgcalls.types import GroupCallConfig  # noqa: F401
            from pytgcalls.types.raw import AudioParameters, AudioStream, Stream  # noqa: F401
            res = 'ok'
        except Exception as ex:
            res = f'{type(ex).__name__}: {ex}'
        with open(out, 'w', encoding='utf-8') as f:
            f.write(res)
        return 0 if res == 'ok' else 1
    if len(argv) >= 2 and argv[0] == '--selftest-video':          # в собранной программе рисуется кадр для видео
        try:
            from . import ownrec
            pil = ownrec.load_pil()
            im = ownrec.render_frame(pil, 'test', 'x', [{'id': 1, 'name': 'Анна', 'active': 0, 'muted': False}], 0, 'y')
            res = 'ok' if im.size == (ownrec.VID_W, ownrec.VID_H) else f'bad size {im.size}'
        except Exception as ex:
            res = f'{type(ex).__name__}: {ex}'
        with open(argv[1], 'w', encoding='utf-8') as f:
            f.write(res)
        return 0 if res == 'ok' else 1
    if argv[:1] == ['--version']:
        print(VERSION)
        return 0
    if argv[:1] == ['--run'] and len(argv) >= 2:                   # без окна: python -m ghostrec --run script.json
        text = open(argv[1], encoding='utf-8').read()
        ev = asyncio.Event()

        async def go():
            loop = asyncio.get_running_loop()
            try:
                import signal
                loop.add_signal_handler(signal.SIGINT, ev.set)
                loop.add_signal_handler(signal.SIGTERM, ev.set)
            except Exception:
                pass
            from .session import run_scripts
            await run_scripts(text, _log, ev)
        try:
            asyncio.run(go())
        except KeyboardInterrupt:
            pass
        except Exception as ex:
            print(f'Ошибка: {ex}')
            return 1
        return 0
    from .app import App
    App().mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
