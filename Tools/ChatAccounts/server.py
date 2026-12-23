"""Ghost Shell · Chat Accounts — режим «сервер» (без окна): для старого ноутбука, который просто работает.

    python3 server.py add-json <имя>   то же для окна лаунчера (строки JSON вместо вопросов)
    python3 server.py add <имя>        добавить аккаунт (запросит api_id, api_hash, номер и код из Telegram)
    python3 server.py list             аккаунты и скрипты
    python3 server.py import <файл>    добавить скрипт(ы) из файла .json (тот же файл, что даёт «Экспорт» в окне)
                                       или перенести всё из файла .gsbundle (входы и скрипты; спросит пароль файла)
    python3 server.py export <файл>    сохранить входы и скрипты в файл .gsbundle под паролем — чтобы перенести на другое устройство
    python3 server.py run              запустить все включённые скрипты и держать их (по умолчанию)
    python3 server.py status           что сейчас записано в журнале

Скрипты — тот же файл scripts.json, что и у окна: его можно создать в окне на любом компьютере и положить сюда
(или `import`). Файл перечитывается каждые 10 секунд: изменили — скрипты перезапустятся сами.
Никуда, кроме Telegram, программа не ходит; список ограничений — в rules.py."""
import json
import os
import signal
import sys
import threading
import time

import rules
import store
from engine import Engine, explain
from version import VERSION

for _st in (sys.stdout, sys.stderr):       # консоль Windows бывает в cp1252/cp866: русский текст не должен ронять программу
    try:
        if _st is not None and (getattr(_st, 'encoding', '') or '').lower().replace('-', '') != 'utf8':
            _st.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

LOG_MAX = 1_000_000           # журнал в файле не растёт дальше ~1 МБ (старая половина отрезается)
RELOAD_S = 10


class Logger:
    def __init__(self, path=None, echo=True):
        self.path = path or os.path.join(store.DIR, 'server.log')
        self.echo = echo and sys.stdout is not None
        self.lock = threading.Lock()

    def __call__(self, text):
        line = time.strftime('%Y-%m-%d %H:%M:%S ') + str(text).replace('\r', '')
        with self.lock:
            if self.echo:
                try:
                    print(line, flush=True)
                except Exception:
                    self.echo = False
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                if os.path.exists(self.path) and os.path.getsize(self.path) > LOG_MAX:
                    with open(self.path, 'rb') as f:
                        tail = f.read()[LOG_MAX // 2:]
                    with open(self.path, 'wb') as f:
                        f.write(tail)
                with open(self.path, 'a', encoding='utf-8') as f:
                    f.write(line + '\n')
            except OSError:
                pass


def load_valid(log):
    """scripts.json → список проверенных скриптов, у которых есть аккаунт. Ошибки — в журнал, остальное работает."""
    raw = store.load_json('scripts.json', [])
    if not isinstance(raw, list):
        log('scripts.json: ожидался список скриптов — пропускаю файл.')
        return []
    have = store.list_accounts()
    valid = []
    for s in raw:
        try:
            v = rules.validate(s)
        except rules.ScriptError as e:
            log(f'Скрипт «{(s or {}).get("name", "?") if isinstance(s, dict) else "?"}» пропущен: {e}')
            continue
        if v['account'] not in have:
            log(f'Скрипт «{v["name"]}» пропущен: аккаунта «{v["account"]}» нет (команда: add {v["account"]}).')
            continue
        valid.append(v)
    return valid


def _stamp():
    try:
        st = os.stat(os.path.join(store.DIR, 'scripts.json'))
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


class Runner:
    """Держит движок: запускает скрипты, перезапускает при смене scripts.json, при остановке выходит из аккаунтов."""

    def __init__(self, log, engine_factory=Engine, sleep=time.sleep):
        self.log = log
        self.engine = engine_factory(log)
        self.sleep = sleep
        self.stop_flag = threading.Event()
        self.stamp = None

    def _start(self):
        self.stamp = _stamp()
        valid = load_valid(self.log)
        enabled = [v for v in valid if v.get('enabled', True)]
        self.log(f'Скриптов к запуску: {len(enabled)} из {len(valid)}.')
        for v in enabled:
            self.log(f'Скрипт «{v["name"]}» → аккаунт «{v["account"]}».')
        self.engine.submit(self.engine.start(valid)).result(180)

    def run(self, ticks=None):
        self.log(f'Chat Accounts {VERSION} — режим сервера. Остановка: Ctrl+C.')
        try:
            self._start()
        except Exception as e:
            self.log('Запуск не удался: ' + explain(e))
        n = 0
        while not self.stop_flag.is_set():
            self.sleep(RELOAD_S)
            n += 1
            if _stamp() != self.stamp:
                self.log('scripts.json изменился — перезапускаю скрипты.')
                try:
                    self.engine.submit(self.engine.stop()).result(60)
                    self._start()
                except Exception as e:
                    self.log('Перезапуск не удался: ' + explain(e))
            if ticks is not None and n >= ticks:
                break
        self.stop()

    def stop(self):
        try:
            self.engine.submit(self.engine.stop()).result(30)
        except Exception:
            pass
        self.stop_flag.set()


def cmd_add(name, log, ask=input, getpass=None):
    import getpass as gp
    getpass = getpass or gp.getpass
    if not store.ACC_RE.match(name or ''):
        print('Имя: 1–40 знаков, буквы, цифры, пробел, точка, дефис.'); return 2
    print('Нужны api_id и api_hash с https://my.telegram.org (раздел «API development tools»).')
    api_id = ask('api_id: ').strip()
    api_hash = ask('api_hash: ').strip()
    phone = ask('Номер телефона с кодом страны (например +4915112345678): ').strip()
    why = rules.api_id_problem(api_id)
    if why or len(api_hash) < 16 or not phone.startswith('+'):
        print(why or 'Проверьте данные: api_hash — длинная строка, номер начинается с «+».'); return 2
    e = Engine(log)
    try:
        how = e.submit(e.login_send_code(name, api_id, api_hash, phone)).result(60)
        print(f'Код отправлен в Telegram ({how}).')
        code = ask('Код из Telegram: ').strip()
        res = e.submit(e.login_confirm(name, rules.extract_code(code), None)).result(60)
        if res == 'password':
            res = e.submit(e.login_confirm(name, '', getpass('Облачный пароль Telegram (двухэтапная защита): '))).result(60)
        print('Готово: ' + str(res))
        return 0
    except Exception as ex:
        print('Не вышло: ' + explain(ex)); return 1
    finally:
        try:
            e.submit(e.stop()).result(10)
        except Exception:
            pass


def _emit(**kw):
    print(json.dumps(kw, ensure_ascii=False), flush=True)


def _read_json(readline):
    line = readline()
    if not line:
        return {}
    try:
        d = json.loads(line)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def cmd_add_json(name, log, readline=None, engine_factory=None):
    """То же, что add, но для окна лаунчера: вопросы и ответы — строками JSON (stdin/stdout), без подсказок для человека.
    Окно присылает {api_id, api_hash, phone} → получает {event: code_sent}; присылает {code} → {event: done} или
    {event: need_password} (тогда присылает {password}); любая беда — {event: error, text}."""
    rl = readline or sys.stdin.readline
    if not store.ACC_RE.match(name or ''):
        _emit(event='error', text='Имя: 1–40 знаков, буквы, цифры, пробел, точка, дефис.'); return 2
    first = _read_json(rl)
    api_id, api_hash, phone = str(first.get('api_id', '')).strip(), str(first.get('api_hash', '')).strip(), str(first.get('phone', '')).strip()
    why = rules.api_id_problem(api_id)
    if why or len(api_hash) < 16 or not phone.startswith('+'):
        _emit(event='error', text=why or 'Проверьте данные: api_hash — длинная строка, номер начинается с «+».'); return 2
    e = (engine_factory or Engine)(log)
    try:
        how = e.submit(e.login_send_code(name, api_id, api_hash, phone)).result(60)
        _emit(event='code_sent', how=str(how))
        code = str(_read_json(rl).get('code', '')).strip()
        res = e.submit(e.login_confirm(name, rules.extract_code(code), None)).result(60)
        if res == 'password':
            _emit(event='need_password')
            res = e.submit(e.login_confirm(name, '', str(_read_json(rl).get('password', '')))).result(60)
        _emit(event='done', result=str(res)); return 0
    except Exception as ex:
        _emit(event='error', text=explain(ex)); return 1
    finally:
        try:
            e.submit(e.stop()).result(10)
        except Exception:
            pass


def cmd_export(path, getpass=None):
    import getpass as gp
    import bundle
    getpass = getpass or gp.getpass
    pw = getpass('Пароль для файла (не короче 8 знаков): ')
    if getpass('Повторите пароль: ') != pw:
        print('Пароли не совпали.'); return 2
    try:
        n = bundle.export_file(path, pw)
    except (bundle.BundleError, OSError) as e:
        print(f'Не вышло: {e}'); return 1
    print(f'Сохранено: {path} ({n // 1024 + 1} КБ). В файле входы в Telegram — не отдавайте его посторонним.')
    print('Один и тот же вход нельзя держать запущенным на двух устройствах: остановите его на старом.')
    return 0


def cmd_import_bundle(path, getpass=None):
    import getpass as gp
    import bundle
    getpass = getpass or gp.getpass
    try:
        n_acc, n_scr, skipped = bundle.import_file(path, getpass('Пароль файла: '))
    except bundle.BundleError as e:
        print(f'Не вышло: {e}'); return 1
    for x in skipped[:10]:
        print('Пропущено: ' + x)
    print(f'Перенесено входов: {n_acc}, скриптов: {n_scr}. Дальше: python3 server.py run')
    return 0 if (n_acc or n_scr) else 1


def cmd_import(path, getpass=None):
    try:
        with open(path, 'rb') as f:
            head = f.read(16)
        import bundle
        if bundle.is_bundle(head):
            return cmd_import_bundle(path, getpass)
    except OSError as ex:
        print(f'Файл не открылся: {ex}'); return 1
    try:
        with open(path, 'rb') as f:
            data = json.loads(f.read().decode('utf-8'))
    except (OSError, ValueError) as ex:
        print(f'Файл не открылся: {ex}'); return 1
    items = data if isinstance(data, list) else [data]
    cur = store.load_json('scripts.json', [])
    cur = cur if isinstance(cur, list) else []
    added = 0
    for raw in items:
        try:
            v = rules.validate(raw)
        except rules.ScriptError as e:
            print(f'Скрипт пропущен: {e}'); continue
        cur = [c for c in cur if not (isinstance(c, dict) and c.get('name') == v['name'])] + [v]
        added += 1
    store.save_json('scripts.json', cur)
    print(f'Добавлено скриптов: {added}.')
    return 0 if added else 1


def cmd_list():
    accs = store.list_accounts()
    print('Аккаунты: ' + (', '.join(accs) or 'нет'))
    sc = store.load_json('scripts.json', [])
    for s in (sc if isinstance(sc, list) else []):
        if isinstance(s, dict):
            print(f'  {"●" if s.get("enabled", True) else "○"} {s.get("name", "?")} → {s.get("account", "?")}, чатов: {len(s.get("chats") or [])}')
    return 0


def cmd_status(n=30):
    p = os.path.join(store.DIR, 'server.log')
    try:
        with open(p, encoding='utf-8') as f:
            print(''.join(f.readlines()[-n:]), end='')
    except OSError:
        print('Журнала пока нет: сервер ещё не запускали.')
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else 'run'
    log = Logger()
    if cmd == 'add':
        return cmd_add(argv[1] if len(argv) > 1 else '', log)
    if cmd == 'add-json':
        return cmd_add_json(argv[1] if len(argv) > 1 else '', Logger(echo=False))
    if cmd == 'import-json':           # для окна лаунчера: пароль файла (если он нужен) приходит первой строкой JSON {password}
        if len(argv) < 2:
            return 2
        pw = str(_read_json(sys.stdin.readline).get('password', ''))
        return cmd_import(argv[1], getpass=lambda *_: pw)
    if cmd == 'import':
        return cmd_import(argv[1]) if len(argv) > 1 else (print('Укажите файл: import <файл.json>') or 2)
    if cmd == 'export':
        return cmd_export(argv[1]) if len(argv) > 1 else (print('Укажите файл: export <файл.gsbundle>') or 2)
    if cmd == 'list':
        return cmd_list()
    if cmd == 'status':
        return cmd_status()
    if cmd != 'run':
        print(__doc__); return 2
    r = Runner(log)
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: r.stop_flag.set())
        except (ValueError, OSError):
            pass
    r.run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
