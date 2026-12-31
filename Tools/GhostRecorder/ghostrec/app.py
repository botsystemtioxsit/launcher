"""Окно: вход по api_id/api_hash и коду, поле для скрипта (JSON), кнопки «Запустить» / «Остановить»."""
import asyncio
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

from . import VERSION, report, script, store
from .login import Login, LoginError, NeedPassword

BG, PANEL, FG, MUTED, ACC, ON_ACC, RED = '#12071F', '#1E1033', '#EAF8FF', '#A99BC4', '#F5C542', '#12071F', '#FF3131'


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'Ghost Shell Recorder {VERSION}')
        self.geometry('860x760')
        self.minsize(640, 560)
        self.configure(bg=BG)
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.q = queue.Queue()
        self.login = Login()
        self.stop_ev = None
        self.running = False
        self.reporter = report.Reporter(self._report_state, self._report_result)
        self._style()
        self._build()
        self._refresh_login()
        self.after(200, self._pump)
        self.reporter.start()
        self.protocol('WM_DELETE_WINDOW', self._close)

    # ---------- вид ----------
    def _style(self):
        s = ttk.Style(self)
        try:
            s.theme_use('clam')
        except tk.TclError:
            pass
        s.configure('.', background=BG, foreground=FG, fieldbackground=PANEL, bordercolor=PANEL, lightcolor=PANEL,
                    darkcolor=PANEL, troughcolor=BG, font=('Segoe UI', 10))
        s.configure('TLabelframe', background=BG, bordercolor='#4A22A0')
        s.configure('TLabelframe.Label', background=BG, foreground=ACC, font=('Segoe UI', 10, 'bold'))
        s.configure('TEntry', fieldbackground=PANEL, foreground=FG, insertcolor=FG)
        s.configure('TButton', background=PANEL, foreground=FG, padding=(12, 6), borderwidth=0)
        s.map('TButton', background=[('active', '#2B1850'), ('disabled', BG)], foreground=[('disabled', MUTED)])
        s.configure('Go.TButton', background=ACC, foreground=ON_ACC, font=('Segoe UI', 10, 'bold'))
        s.map('Go.TButton', background=[('active', '#FFD866'), ('disabled', '#6B5A2A')], foreground=[('disabled', '#2A2A2A')])
        s.configure('TCheckbutton', background=BG, foreground=FG)
        s.map('TCheckbutton', background=[('active', BG)], foreground=[('active', FG)])
        s.configure('TCheckbutton', indicatorforeground=ON_ACC, indicatorbackground=PANEL)
        s.map('TCheckbutton', indicatorcolor=[('selected', ACC), ('!selected', PANEL)], indicatorbackground=[('selected', ACC), ('!selected', PANEL)])
        s.configure('Vertical.TScrollbar', background=PANEL, arrowcolor=FG)

    def _build(self):
        pad = {'padx': 10, 'pady': 6}
        box = ttk.LabelFrame(self, text='Вход в Telegram')
        box.pack(fill='x', **pad)
        self.e_id, self.e_hash, self.e_phone = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.e_code, self.e_pass = tk.StringVar(), tk.StringVar()
        grid = ttk.Frame(box)
        grid.pack(fill='x', padx=8, pady=6)
        rows = [('api_id', self.e_id, False), ('api_hash', self.e_hash, True), ('Телефон', self.e_phone, False)]
        self.entries = []
        for i, (lab, var, secret) in enumerate(rows):
            ttk.Label(grid, text=lab).grid(row=i, column=0, sticky='w', padx=4, pady=2)
            e = ttk.Entry(grid, textvariable=var, width=40, show='•' if secret else '')
            e.grid(row=i, column=1, sticky='we', padx=4, pady=2)
            self.entries.append(e)
        self.b_code = ttk.Button(grid, text='Получить код', command=self._send_code)
        self.b_code.grid(row=2, column=2, padx=6)
        ttk.Label(grid, text='Код из Telegram').grid(row=3, column=0, sticky='w', padx=4, pady=2)
        e = ttk.Entry(grid, textvariable=self.e_code, width=14)
        e.grid(row=3, column=1, sticky='w', padx=4, pady=2)
        self.entries.append(e)
        ttk.Label(grid, text='Облачный пароль\n(если стоит)').grid(row=4, column=0, sticky='w', padx=4, pady=2)
        e = ttk.Entry(grid, textvariable=self.e_pass, width=24, show='•')
        e.grid(row=4, column=1, sticky='w', padx=4, pady=2)
        self.entries.append(e)
        self.b_in = ttk.Button(grid, text='Войти', command=self._sign_in)
        self.b_in.grid(row=4, column=2, padx=6)
        grid.columnconfigure(1, weight=1)
        self.l_state = ttk.Label(box, text='', foreground=MUTED, wraplength=760, justify='left')
        self.l_state.pack(fill='x', padx=12, pady=(0, 6))
        self.b_out = ttk.Button(box, text='Выйти из аккаунта', command=self._logout)

        sb = ttk.LabelFrame(self, text='Скрипт (JSON)')
        sb.pack(fill='both', expand=False, **pad)
        self.t_script = tk.Text(sb, height=11, bg=PANEL, fg=FG, insertbackground=FG, relief='flat', wrap='none',
                                font=('Consolas', 10) if self._has_font('Consolas') else ('DejaVu Sans Mono', 10),
                                undo=True)
        self.t_script.pack(fill='both', expand=True, padx=8, pady=6)
        self.t_script.insert('1.0', store.load_script(script.DEFAULT_TEXT))
        bar = ttk.Frame(sb)
        bar.pack(fill='x', padx=8, pady=(0, 8))
        self.b_run = ttk.Button(bar, text='Запустить', style='Go.TButton', command=self._run)
        self.b_run.pack(side='left')
        self.b_stop = ttk.Button(bar, text='Остановить', command=self._stop, state='disabled')
        self.b_stop.pack(side='left', padx=8)
        self.l_run = ttk.Label(bar, text='Не запущено', foreground=MUTED)
        self.l_run.pack(side='left', padx=8)

        tb = ttk.LabelFrame(self, text='Терминал')
        tb.pack(fill='x', **pad)
        tr = ttk.Frame(tb)
        tr.pack(fill='x', padx=8, pady=6)
        ttk.Button(tr, text='Скопировать ключ связи', command=self._copy_key).pack(side='left')
        self.v_report = tk.BooleanVar(value=report.is_enabled())
        ttk.Checkbutton(tr, text='Отправлять состояние и журнал в Терминал', variable=self.v_report, command=self._toggle_report).pack(side='left', padx=12)
        self.l_report = ttk.Label(tb, text='', foreground=MUTED, wraplength=760, justify='left')
        self.l_report.pack(fill='x', padx=12, pady=(0, 6))
        self._show_report_hint()

        lb = ttk.LabelFrame(self, text='Журнал')
        lb.pack(fill='both', expand=True, **pad)
        jb = ttk.Frame(lb)
        jb.pack(side='bottom', fill='x', padx=8, pady=(0, 8))
        ttk.Button(jb, text='Сохранить весь журнал…', command=self._save_journal).pack(side='left')
        ttk.Button(jb, text='Скопировать', command=self._copy_journal).pack(side='left', padx=8)
        ttk.Button(jb, text='Открыть папку', command=self._open_journal_dir).pack(side='left')
        ttk.Label(jb, text='В файле — весь журнал с датами.', foreground=MUTED).pack(side='left', padx=12)
        self.t_log = tk.Text(lb, height=10, bg=PANEL, fg=FG, relief='flat', wrap='word', state='disabled',
                             font=('Segoe UI', 9) if self._has_font('Segoe UI') else ('DejaVu Sans', 9))
        sc = ttk.Scrollbar(lb, command=self.t_log.yview)
        self.t_log.configure(yscrollcommand=sc.set)
        sc.pack(side='right', fill='y')
        self.t_log.pack(fill='both', expand=True, padx=(8, 0), pady=6)

    def _has_font(self, name):
        try:
            import tkinter.font as tkfont
            return name in tkfont.families()
        except Exception:
            return False

    # ---------- журнал и потоки ----------
    def log(self, text):
        store.append_journal(time.strftime('%Y-%m-%d %H:%M:%S ') + text)      # в файл — сразу и с датой (из любого потока)
        self.q.put(('log', text))

    def _pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == 'log':
                    self.t_log.configure(state='normal')
                    self.t_log.insert('end', time.strftime('%H:%M:%S ') + val + '\n')
                    n = int(self.t_log.index('end-1c').split('.')[0])
                    if n > 1500:
                        self.t_log.delete('1.0', f'{n - 1200}.0')
                    self.t_log.see('end')
                    self.t_log.configure(state='disabled')
                elif kind == 'call':
                    val()
        except queue.Empty:
            pass
        self.after(200, self._pump)

    # ---------- Терминал ----------
    def _show_report_hint(self):
        self.l_report.configure(foreground=MUTED, text=('Отчёт уходит раз в минуту.' if self.v_report.get() else
                                'Выключено. Чтобы видеть программу в Терминале: скопируйте ключ связи, вставьте его в Терминале (вкладка Recorder в приложении «Чаты»), потом поставьте здесь галочку.'))

    def _copy_key(self):
        try:
            key = report.key_text()
        except Exception as ex:
            self._show_err(ex)
            return
        self.clipboard_clear()
        self.clipboard_append(key)
        self.l_report.configure(foreground=MUTED, text='Ключ скопирован. Вставьте его в Терминале (вкладка Recorder в приложении «Чаты»). Никому его не показывайте: с ним можно слать отчёты от имени этой программы.')

    def _toggle_report(self):
        report.set_enabled(self.v_report.get())
        self._show_report_hint()
        if self.v_report.get():
            self.reporter.poke()

    def _report_state(self):
        if self.running:
            return 'запущено: запись видеочата включена по скрипту'
        return 'окно открыто, не запущено' if store.load_login() else 'окно открыто, вход в аккаунт не выполнен'

    def _report_result(self, ok, msg):
        self.q.put(('call', lambda: self.l_report.configure(foreground=MUTED if ok else RED, text=('Отчёт уходит раз в минуту: ' if ok else 'Не вышло отправить: ') + msg)))

    def _save_journal(self):
        from tkinter import filedialog
        text = store.read_journal() or 'Журнал пока пуст.\n'
        name = time.strftime('ghost-recorder-journal-%Y%m%d-%H%M.txt')
        path = filedialog.asksaveasfilename(parent=self, title='Сохранить журнал', initialfile=name,
                                            defaultextension='.txt', filetypes=[('Текст', '*.txt'), ('Все файлы', '*.*')])
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(f'Ghost Shell Recorder {VERSION}\n{text}')
            self.log(f'Журнал сохранён: {path}')
        except Exception as ex:
            self._show_err(ex)

    def _copy_journal(self):
        self.clipboard_clear()
        self.clipboard_append(store.read_journal() or self.t_log.get('1.0', 'end'))
        self.log('Журнал скопирован в буфер обмена — вставьте его туда, куда нужно (Ctrl+V).')

    def _open_journal_dir(self):
        import os
        import subprocess
        import sys
        d = store.base_dir()
        os.makedirs(d, exist_ok=True)
        try:
            if sys.platform == 'win32':
                os.startfile(d)                                                     # noqa: S606
            else:
                subprocess.Popen(['xdg-open', d])
        except Exception as ex:
            self._show_err(ex)

    def _bg(self, coro, ok=None, err=None):
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)

        def done(f):
            try:
                res = f.result()
            except Exception as ex:
                self.q.put(('call', lambda ex=ex: (err or self._show_err)(ex)))
            else:
                if ok:
                    self.q.put(('call', lambda: ok(res)))
        fut.add_done_callback(done)

    def _show_err(self, ex):
        msg = str(ex) if isinstance(ex, (LoginError, script.ScriptError)) else f'{type(ex).__name__}: {ex}'
        self.l_state.configure(text=msg, foreground=RED)
        self.log(msg)

    # ---------- вход ----------
    def _refresh_login(self):
        d = store.load_login()
        if d:
            self.l_state.configure(text=f'Вы вошли как {d["name"] or "аккаунт"}. Вход сохранён на этом компьютере.', foreground=ACC)
            for e in self.entries:
                e.state(['disabled'])
            self.b_code.state(['disabled'])
            self.b_in.state(['disabled'])
            self.b_out.pack(anchor='w', padx=12, pady=(0, 8))
        else:
            self.l_state.configure(text='Введите api_id и api_hash (my.telegram.org → API development tools), '
                                        'номер телефона и нажмите «Получить код».', foreground=MUTED)
            for e in self.entries:
                e.state(['!disabled'])
            self.b_code.state(['!disabled'])
            self.b_in.state(['!disabled'])
            self.b_out.pack_forget()

    def _send_code(self):
        self.l_state.configure(text='Отправляю код…', foreground=MUTED)
        self._bg(self.login.send_code(self.e_id.get(), self.e_hash.get(), self.e_phone.get()),
                 ok=lambda _r: self.l_state.configure(text='Код отправлен в Telegram. Введите его и нажмите «Войти».',
                                                      foreground=ACC))

    def _sign_in(self):
        def ok(res):
            api_id, api_hash, session, name = res
            store.save_login(api_id, api_hash, session, name)
            self.e_code.set(''); self.e_pass.set('')
            self._refresh_login()
            self.log(f'Вход выполнен: {name}.')

        def err(ex):
            self.l_state.configure(text=str(ex), foreground=ACC if isinstance(ex, NeedPassword) else RED)
            if not isinstance(ex, (LoginError,)):
                self._show_err(ex)
        self._bg(self.login.sign_in(self.e_code.get(), self.e_pass.get()), ok=ok, err=err)

    def _logout(self):
        if self.running:
            self.l_state.configure(text='Сначала остановите запись.', foreground=RED)
            return
        store.forget_login()
        self._refresh_login()

    # ---------- запуск ----------
    def _run(self):
        text = self.t_script.get('1.0', 'end').strip()
        try:
            script.parse(text)
        except script.ScriptError as ex:
            self._show_err(ex)
            return
        if not store.load_login():
            self._show_err(script.ScriptError('Сначала войдите в аккаунт Telegram (блок «Вход»).'))
            return
        store.save_script(text)
        self.log(f'Запуск. Ghost Shell Recorder {VERSION}, Python {sys.version.split()[0]}, {sys.platform}.')
        from .session import run_scripts
        self.running = True
        self.b_run.state(['disabled'])
        self.b_stop.state(['!disabled'])
        self.l_run.configure(text='Работает', foreground=ACC)
        self.reporter.poke()

        async def go():
            self.stop_ev = asyncio.Event()
            await run_scripts(text, self.log, self.stop_ev)

        def finished(*_):
            self.running = False
            self.b_run.state(['!disabled'])
            self.b_stop.state(['disabled'])
            self.l_run.configure(text='Не запущено', foreground=MUTED)
            self.log('Остановлено.')
            self.reporter.poke()

        self._bg(go(), ok=finished, err=lambda ex: (self._show_err(ex), finished()))

    def _stop(self):
        if self.stop_ev is not None:
            self.loop.call_soon_threadsafe(self.stop_ev.set)
            self.b_stop.state(['disabled'])
            self.l_run.configure(text='Останавливаюсь (дожидаюсь файла записи)…', foreground=MUTED)

    def _close(self):
        if self.running:
            self._stop()
            self.after(300, lambda: self.after(300, self._close) if self.running else self._bye())
            return
        self._bye()

    def _bye(self):
        self.reporter.stop()
        if report.is_enabled():
            try:
                report.send('окно закрыто', timeout=3)          # Терминал сразу видит, что программа закрыта, а не «пропала связь»
            except Exception:
                pass
        self.destroy()
