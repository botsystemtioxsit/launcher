"""Ghost Shell · Chat Accounts — окно программы (tkinter). Логика — в rules.py и engine.py."""
import logging
import os
import queue
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import rules
import store
from engine import Engine, explain

from version import VERSION
REC_NOTE = ('Как это работает: когда в выбранном чате начинается видеочат, аккаунт включает запись средствами самого Telegram (нужно право '
            '«Управление видеочатами»). Когда видеочат закончится, запись приходит в «Избранное» аккаунта — программа выкладывает её в выбранный чат. '
            '«Управлять видеочатом» — если видеочата нет, аккаунт его создаёт, а раз в N минут завершает и начинает новый: каждая запись '
            'выкладывается отдельно. Чат можно добавить по ссылке (аккаунт должен уже в нём состоять — сама программа никуда не вступает). '
            '«Сидеть в видеочате молча» — аккаунт заходит в видеочат участником и ничего не говорит (звук не слушается и не записывается у вас), '
            'видеочат не пустует, запись идёт. Экран не показывается. Telegram показывает участникам, что запись идёт, — предупреждайте людей.')
CLOUD_URL = 'https://github.com/botsystemtioxsit/launcher/settings/secrets/actions/new'
FORK_URL = 'https://github.com/botsystemtioxsit/launcher/fork'
OWN_STEPS = ('Пакет в буфере обмена. Это режим «свой GitHub»: всё хранится только у вас, общий сервер не используется.\n'
             '1) Если ещё нет своей копии: откройте страницу копирования (Fork) и создайте её у себя;\n'
             '2) в копии: вкладка Actions → включите запуск рабочих процессов (Enable);\n'
             '3) Settings → Secrets and variables → Actions → New repository secret: имя CA_BUNDLE, вставьте пакет (Ctrl+V);\n'
             '4) Actions → «Chat Accounts в облаке» → Run workflow. Дальше задача сама проверяет каждые 20 минут.\n'
             'ВАЖНО: настройки скриптов лежат внутри пакета. Изменили скрипт или добавили аккаунт — снова нажмите «Скопировать пакет» и замените секрет.')
CLOUD_NOTE = ('Облако: те же скрипты работают на сервере GitHub (проверка каждые 20 минут, одна работа держится ~5 ч 40 мин, потом сама продолжается), компьютер можно выключить. '
              'Пакет содержит вход в аккаунт — это как пароль: кладётся только в секрет репозитория, никому не показывайте. '
              'ВАЖНО: один и тот же вход нельзя держать на компьютере и в облаке одновременно — Telegram разорвёт его. '
              'Добавьте аккаунт ещё раз под другим названием (например «моё-облако», вход по коду) и отправьте в облако именно его; '
              'программу на компьютере тогда можно оставить с обычным входом. Telegram может счесть вход с сервера подозрительным и попросить подтвердить его.')
CLOUD_STEPS = ('Пакет в буфере обмена. Дальше один раз:\n1) на открывшейся странице имя секрета — CA_BUNDLE;\n2) вставьте пакет (Ctrl+V) в поле Secret;\n'
               '3) Add secret;\n4) Actions → «Chat Accounts в облаке» → Run workflow (дальше сама, каждые 20 минут проверяет, что работает).\n'
               'Секрет больше менять не нужно: настройки скриптов облако получает само — просто нажимайте «Сохранить» в программе (через минуту облако подхватит). '
               'Новый пакет нужен только если вы заново вошли в аккаунт или добавили другой.')
NOT_DOING = ('Чего программа НЕ делает (зашито, не настраивается): не собирает списки участников, не пишет людям в личку, '
             'не вступает в чужие чаты, не добавляет людей, не выполняет произвольный код. Скрипт — только настройки.')
BG, FG, ACC = '#0b0716', '#eaf8ff', '#00f0ff'


def _setup_log():
    try:
        os.makedirs(store.DIR, exist_ok=True)
        logging.basicConfig(filename=os.path.join(store.DIR, 'app.log'), level=logging.INFO,
                            format='%(asctime)s %(levelname)s %(message)s', encoding='utf-8')
    except OSError:
        pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        _setup_log()
        self.title(f'Ghost Shell · Chat Accounts {VERSION}')
        self.geometry('900x720')
        self.configure(bg=BG)
        self.q = queue.Queue()      # строки журнала
        self.uiq = queue.Queue()    # действия для окна из фоновых потоков
        self.engine = Engine(lambda t: self.q.put(t))
        self.scripts = store.load_json('scripts.json', [])
        self.chat_map = {}          # номер -> название (для выбранного аккаунта)
        self.sel = None
        st = ttk.Style(self)
        try:
            st.theme_use('clam')
        except tk.TclError:
            pass
        st.configure('.', background=BG, foreground=FG, fieldbackground='#1a1030')
        st.configure('TNotebook', background=BG)
        st.configure('TNotebook.Tab', background='#1a1030', foreground=FG, padding=(14, 6))
        st.map('TNotebook.Tab', background=[('selected', '#2a1a55')], foreground=[('selected', ACC)])
        st.configure('TButton', background='#2a1a55', foreground=FG, padding=6)
        st.configure('TLabel', background=BG, foreground=FG)
        st.configure('TCheckbutton', background=BG, foreground=FG)
        st.configure('Dim.TLabel', foreground='#a08fe0')
        ttk.Label(self, text=NOT_DOING, style='Dim.TLabel', wraplength=860, justify='left').pack(fill='x', padx=12, pady=(8, 2))
        nb = ttk.Notebook(self)
        nb.pack(fill='both', expand=True, padx=10, pady=8)
        self.t_acc, self.t_scr, self.t_run = ttk.Frame(nb), ttk.Frame(nb), ttk.Frame(nb)
        nb.add(self.t_acc, text='Аккаунты')
        nb.add(self.t_scr, text='Скрипты')
        nb.add(self.t_run, text='Запуск')
        self._build_accounts()
        self._build_scripts()
        self._build_run()
        self.after(100, self._pump)
        self.bind_all('<Control-KeyPress>', self._ctrl_any_layout)
        self.protocol('WM_DELETE_WINDOW', self._close)

    # ---------- общие ----------
    def _field(self, parent, label, r, width=34, show=None):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky='w', padx=6, pady=3)
        v = tk.StringVar()
        ttk.Entry(parent, textvariable=v, width=width, show=show).grid(row=r, column=1, sticky='w', padx=6, pady=3)
        return v

    def _text(self, parent, h):
        t = tk.Text(parent, height=h, width=60, bg='#1a1030', fg=FG, insertbackground=FG, relief='flat', wrap='word')
        return t

    def _bg(self, fut, ok, err=None):
        """Результат фоновой задачи возвращается в окно через очередь (Tk нельзя трогать из чужого потока)."""
        def done(f):
            try:
                r = f.result()
                self.uiq.put(lambda: ok(r))
            except BaseException as e:      # noqa: BLE001 — ошибка обязательно должна дойти до экрана
                msg = explain(e)
                logging.getLogger('gs').error('операция не вышла: %r', e, exc_info=e)
                self.uiq.put(lambda: (err or self._show_error)(msg))
        fut.add_done_callback(done)

    def _show_error(self, msg):
        self.status(msg, bad=True)
        messagebox.showerror('Не вышло', msg)

    def status(self, text, bad=False):
        self.a_status.configure(text=text, foreground='#ff5c7a' if bad else '#3cff9a')

    def _ctrl_any_layout(self, ev):
        # Ctrl+V/C/X/A по физической клавише: на русской раскладке в tkinter они иначе не работают
        if ev.keysym.lower() in ('v', 'c', 'x', 'a'):
            return None                     # латинская раскладка: tkinter справляется сам, дубль не нужен
        w = ev.widget
        act = {86: '<<Paste>>', 67: '<<Copy>>', 88: '<<Cut>>'}.get(ev.keycode)
        if act and isinstance(w, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox)):
            w.event_generate(act)
            return 'break'
        if ev.keycode == 65 and isinstance(w, (tk.Entry, ttk.Entry)):
            w.select_range(0, 'end'); w.icursor('end'); return 'break'

    def _clip(self):
        try:
            return self.clipboard_get()
        except tk.TclError:
            return ''

    def _pump(self):
        try:
            while True:
                job = self.uiq.get_nowait()
                try:
                    job()
                except Exception as e:      # noqa: BLE001 — сбой одного действия не должен остановить окно
                    logging.getLogger('gs').error('сбой в окне: %r', e, exc_info=e)
        except queue.Empty:
            pass
        try:
            while True:
                t = self.q.get_nowait()
                self.log.configure(state='normal')
                self.log.insert('end', t + '\n')
                self.log.see('end')
                self.log.configure(state='disabled')
        except queue.Empty:
            pass
        self.after(100, self._pump)

    # ---------- аккаунты ----------
    def _build_accounts(self):
        f = self.t_acc
        ttk.Label(f, text='Подключайте только СВОИ аккаунты. api_id и api_hash берутся на my.telegram.org → API development tools '
                          '(это ключи приложения, не пароль). Всё можно вставлять из буфера обмена кнопками «Вставить».',
                  style='Dim.TLabel', wraplength=840, justify='left').grid(row=0, column=0, columnspan=4, sticky='w', padx=6, pady=6)
        ttk.Button(f, text='⎘ Вставить всё из буфера (api_id, api_hash, номер)', command=self._paste_all).grid(row=1, column=1, columnspan=3, sticky='w', padx=6, pady=4)

        def row(r, label, show=None, width=36):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', padx=6, pady=3)
            v = tk.StringVar()
            e = ttk.Entry(f, textvariable=v, width=width, show=show)
            e.grid(row=r, column=1, sticky='w', padx=6, pady=3)
            return v, e

        self.a_name, _ = row(2, 'Имя (для себя)')
        self.a_id, _ = row(3, 'api_id')
        ttk.Button(f, text='Вставить', command=lambda: self._paste_one(self.a_id, rules.extract_api, 0)).grid(row=3, column=2, padx=4)
        self.a_hash, self.a_hash_e = row(4, 'api_hash')
        ttk.Button(f, text='Вставить', command=lambda: self._paste_one(self.a_hash, rules.extract_api, 1)).grid(row=4, column=2, padx=4)
        self.a_show = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text='показать', variable=self.a_show, command=lambda: self.a_hash_e.configure(show='' if self.a_show.get() else '•')).grid(row=4, column=3, sticky='w')
        self.a_hash_e.configure(show='•')
        ttk.Label(f, text='Страна и номер').grid(row=5, column=0, sticky='w', padx=6, pady=3)
        ph = ttk.Frame(f); ph.grid(row=5, column=1, sticky='w', padx=6, pady=3)
        self.a_cc = ttk.Combobox(ph, width=22, values=[f'{n} +{c}' for n, c in rules.COUNTRY_CODES])
        self.a_cc.set('Россия +7'); self.a_cc.pack(side='left')
        self.a_num = tk.StringVar(); ttk.Entry(ph, textvariable=self.a_num, width=16).pack(side='left', padx=6)
        ttk.Button(f, text='Вставить номер', command=self._paste_phone).grid(row=5, column=2, padx=4)
        ttk.Button(f, text='Отправить код в Telegram', command=self._acc_code).grid(row=6, column=1, sticky='w', padx=6, pady=6)
        self.a_code, _ = row(7, 'Код из Telegram')
        ttk.Button(f, text='Вставить код', command=self._paste_code).grid(row=7, column=2, padx=4)
        self.a_pw, _ = row(8, 'Пароль 2FA (если есть)', show='•')
        ttk.Button(f, text='Подтвердить и сохранить', command=self._acc_confirm).grid(row=9, column=1, sticky='w', padx=6, pady=6)
        self.a_status = ttk.Label(f, text='', wraplength=840, justify='left')
        self.a_status.grid(row=10, column=0, columnspan=4, sticky='w', padx=6, pady=4)
        ttk.Label(f, text='Подключённые аккаунты:').grid(row=11, column=0, sticky='w', padx=6, pady=(10, 2))
        self.acc_list = tk.Listbox(f, height=4, bg='#1a1030', fg=FG, relief='flat', exportselection=False)
        self.acc_list.grid(row=12, column=0, columnspan=3, sticky='we', padx=6)
        ttk.Button(f, text='Забыть выбранный аккаунт', command=self._acc_forget).grid(row=13, column=1, sticky='w', padx=6, pady=6)
        ttk.Label(f, text='Вход хранится на этом компьютере в зашифрованном виде (Windows DPAPI, только для вашей учётной записи Windows) и никуда не отправляется. '
                          'Журнал ошибок: ' + os.path.join(store.DIR, 'app.log'), style='Dim.TLabel', wraplength=840, justify='left').grid(row=14, column=0, columnspan=4, sticky='w', padx=6)
        self._refresh_accounts()

    # --- вставка из буфера ---
    def _paste_one(self, var, parser, idx):
        v = parser(self._clip())[idx]
        if not v:
            self.status('В буфере обмена не нашёл подходящего значения. Скопируйте его с my.telegram.org и нажмите ещё раз.', bad=True); return
        var.set(v); self.status('Вставлено.')

    def _paste_all(self):
        t = self._clip()
        api_id, api_hash = rules.extract_api(t)
        cc, num = rules.split_phone(t) if t.strip().startswith('+') else ('', '')
        got = []
        if api_id: self.a_id.set(api_id); got.append('api_id')
        if api_hash: self.a_hash.set(api_hash); got.append('api_hash')
        if num: self._set_phone(cc, num); got.append('номер')
        self.status('Вставлено: ' + ', '.join(got) if got else 'В буфере обмена ничего подходящего. Скопируйте текст со страницы my.telegram.org.', bad=not got)

    def _set_phone(self, cc, num):
        if cc:
            hit = next((f'{n} +{c}' for n, c in rules.COUNTRY_CODES if c == cc), f'+{cc}')
            self.a_cc.set(hit)
        self.a_num.set(num)

    def _paste_phone(self):
        cc, num = rules.split_phone(self._clip())
        if not num:
            self.status('В буфере обмена нет номера телефона.', bad=True); return
        self._set_phone(cc, num); self.status('Номер вставлен.')

    def _paste_code(self):
        code = rules.extract_code(self._clip())
        if not code:
            self.status('В буфере обмена нет кода (5–6 цифр). Скопируйте сообщение с кодом из Telegram.', bad=True); return
        self.a_code.set(code); self.status('Код вставлен. Нажмите «Подтвердить и сохранить».')

    def _refresh_accounts(self):
        self.acc_list.delete(0, 'end')
        names = list(store.list_accounts())
        for n in names:
            self.acc_list.insert('end', n)
        if hasattr(self, 's_acc'):
            self.s_acc['values'] = names

    def _acc_code(self):
        name = self.a_name.get().strip()
        api_id, api_hash = self.a_id.get().strip(), self.a_hash.get().strip()
        if not store.ACC_RE.match(name):
            self.status('Имя: 1–40 знаков — буквы, цифры, пробел, точка, дефис.', bad=True); return
        if not api_id.isdigit():
            self.status('api_id — число. Нажмите «Вставить» рядом с полем.', bad=True); return
        if len(api_hash) != 32:
            self.status('api_hash — 32 символа. Скопируйте его с my.telegram.org и нажмите «Вставить».', bad=True); return
        try:
            phone = rules.build_phone(self.a_cc.get().rsplit('+', 1)[-1], self.a_num.get())
        except rules.ScriptError as e:
            self.status(str(e), bad=True); return
        self.status(f'Отправляю код на {phone}… (до {45} секунд)')
        where = {'SentCodeTypeApp': 'в приложение Telegram (на другом вашем устройстве)', 'SentCodeTypeSms': 'по SMS',
                 'SentCodeTypeCall': 'звонком', 'SentCodeTypeFlashCall': 'звонком'}
        self._bg(self.engine.submit(self.engine.login_send_code(name, int(api_id), api_hash, phone)),
                 lambda t: self.status('Код отправлен ' + where.get(t, 'Telegram') + '. Скопируйте его и нажмите «Вставить код».'))

    def _acc_confirm(self):
        name = self.a_name.get().strip()
        code = rules.extract_code(self.a_code.get()) or self.a_code.get().strip()
        def ok(r):
            if r == 'password':
                self.status('У аккаунта включён пароль 2FA — введите его в поле и нажмите «Подтвердить» ещё раз.', bad=True); return
            self.a_code.set(''); self.a_pw.set(''); self.a_hash.set('')
            self._refresh_accounts()
            self.status('Готово: аккаунт подключён — ' + r[3:])
            messagebox.showinfo('Готово', 'Аккаунт подключён: ' + r[3:])
        self.status('Проверяю код…')
        self._bg(self.engine.submit(self.engine.login_confirm(name, code, self.a_pw.get() or None)), ok)

    def _acc_forget(self):
        s = self.acc_list.curselection()
        if not s:
            return
        n = self.acc_list.get(s[0])
        used = [x.get('name', '?') for x in self.scripts if x.get('account') == n]
        extra = ('\n\nЭтот аккаунт указан в скриптах: ' + ', '.join('«' + u + '»' for u in used) + '. После удаления выберите в них другой аккаунт.') if used else ''
        if messagebox.askyesno('Забыть аккаунт', f'Удалить вход «{n}» с этого компьютера? Сам аккаунт в Telegram не изменится.' + extra):
            store.forget_account(n)
            try:
                self.engine.submit(self.engine.drop_client(n))
            except Exception:
                pass
            self._refresh_accounts()

    # ---------- скрипты ----------
    def _build_scripts(self):
        f = self.t_scr
        left = ttk.Frame(f); left.pack(side='left', fill='y', padx=6, pady=6)
        self.scr_list = tk.Listbox(left, width=22, height=24, bg='#1a1030', fg=FG, relief='flat', exportselection=False)
        self.scr_list.pack()
        self.scr_list.bind('<<ListboxSelect>>', lambda _e: self._scr_pick())
        ttk.Button(left, text='Новый скрипт', command=self._scr_new).pack(fill='x', pady=3)
        ttk.Button(left, text='Копировать', command=self._scr_copy).pack(fill='x')
        ttk.Button(left, text='Добавить из файла…', command=self._scr_import).pack(fill='x', pady=3)
        ttk.Button(left, text='Сохранить в файл…', command=self._scr_export).pack(fill='x')
        ttk.Button(left, text='Удалить', command=self._scr_delete).pack(fill='x', pady=3)
        right = ttk.Frame(f); right.pack(side='left', fill='both', expand=True, padx=6, pady=6)
        r = 0
        self.s_name = self._field(right, 'Название', r); r += 1
        ttk.Label(right, text='Аккаунт').grid(row=r, column=0, sticky='w', padx=6)
        self.s_acc = ttk.Combobox(right, state='readonly', width=32, values=list(store.list_accounts())); self.s_acc.grid(row=r, column=1, sticky='w', padx=6); r += 1
        ttk.Button(right, text='Загрузить чаты аккаунта', command=self._scr_chats).grid(row=r, column=1, sticky='w', padx=6, pady=3); r += 1
        ttk.Label(right, text='Чаты (можно несколько)').grid(row=r, column=0, sticky='nw', padx=6)
        self.s_chats = tk.Listbox(right, height=5, selectmode='multiple', width=60, bg='#1a1030', fg=FG, relief='flat', exportselection=False)
        self.s_chats.grid(row=r, column=1, sticky='w', padx=6); r += 1
        ttk.Label(right, text='Или вставьте ссылку на чат').grid(row=r, column=0, sticky='w', padx=6)
        lk = ttk.Frame(right); lk.grid(row=r, column=1, sticky='w', padx=6, pady=2)
        self.s_link = tk.StringVar(); ttk.Entry(lk, textvariable=self.s_link, width=44).pack(side='left')
        ttk.Button(lk, text='Добавить в список', command=lambda: self._scr_add_link(self.s_link, 'chats')).pack(side='left', padx=4); r += 1
        self.v_enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text='Скрипт включён', variable=self.v_enabled).grid(row=r, column=1, sticky='w', padx=6); r += 1
        self.v_post = tk.BooleanVar()
        ttk.Checkbutton(right, text='Регулярные сообщения в чат', variable=self.v_post).grid(row=r, column=0, columnspan=2, sticky='w', padx=6, pady=(8, 0)); r += 1
        ttk.Label(right, text='Тексты (каждый с новой строки)').grid(row=r, column=0, sticky='nw', padx=6)
        self.s_variants = self._text(right, 4); self.s_variants.grid(row=r, column=1, padx=6); r += 1
        row = ttk.Frame(right); row.grid(row=r, column=1, sticky='w', padx=6, pady=3)
        self.s_every = tk.StringVar(value='60'); self.s_perday = tk.StringVar(value='12'); self.s_from = tk.StringVar(value='9'); self.s_to = tk.StringVar(value='23'); self.s_tz = tk.StringVar(value='3')
        self.s_order = tk.StringVar(value='random')
        for lab, var, w in (('каждые, мин', self.s_every, 5), ('в сутки ≤', self.s_perday, 4), ('с часа', self.s_from, 3), ('до', self.s_to, 3), ('пояс UTC+', self.s_tz, 3)):
            ttk.Label(row, text=lab).pack(side='left'); ttk.Entry(row, textvariable=var, width=w).pack(side='left', padx=(2, 8))
        ttk.Combobox(row, textvariable=self.s_order, state='readonly', width=9, values=['random', 'cycle']).pack(side='left'); r += 1
        self.s_image = self._field(right, 'Картинка к сообщению (файл, необязательно)', r, width=48)
        ttk.Button(right, text='Выбрать…', command=lambda: self.s_image.set(filedialog.askopenfilename(filetypes=[('Картинки и видео', '*.jpg *.jpeg *.png *.gif *.webp *.mp4')]) or self.s_image.get())).grid(row=r, column=2, padx=4); r += 1
        ttk.Label(right, text='Ответы по словам\n(слово1, слово2 => ответ)').grid(row=r, column=0, sticky='nw', padx=6, pady=(8, 0))
        self.s_replies = self._text(right, 4); self.s_replies.grid(row=r, column=1, padx=6, pady=(8, 0)); r += 1
        self.v_rec = tk.BooleanVar()
        ttk.Checkbutton(right, text='Запись видеочата Telegram', variable=self.v_rec).grid(row=r, column=0, columnspan=2, sticky='w', padx=6, pady=(10, 0)); r += 1
        ttk.Label(right, text='Выкладывать запись в чат').grid(row=r, column=0, sticky='w', padx=6)
        self.s_rec_target = ttk.Combobox(right, width=58); self.s_rec_target.grid(row=r, column=1, sticky='w', padx=6); r += 1
        ttk.Label(right, text='…или ссылка на чат / канал').grid(row=r, column=0, sticky='w', padx=6)
        lk2 = ttk.Frame(right); lk2.grid(row=r, column=1, sticky='w', padx=6, pady=2)
        self.s_link2 = tk.StringVar(); ttk.Entry(lk2, textvariable=self.s_link2, width=44).pack(side='left')
        ttk.Button(lk2, text='Выбрать', command=lambda: self._scr_add_link(self.s_link2, 'target')).pack(side='left', padx=4); r += 1
        self.v_rec_join = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text='Сидеть в видеочате молча (аккаунт заходит как участник)', variable=self.v_rec_join).grid(row=r, column=1, sticky='w', padx=6); r += 1
        self.rec_picture = ''                                  # картинка base64 (JPEG 640×360) или пусто
        self.v_pic_mode = tk.StringVar(value='camera'); self.v_pic_info = tk.StringVar(value='картинка не выбрана')
        prow = ttk.Frame(right); prow.grid(row=r, column=1, sticky='w', padx=6, pady=2)
        ttk.Button(prow, text='Картинка для видеочата…', command=self._pick_picture).pack(side='left')
        ttk.Button(prow, text='Убрать', command=self._clear_picture).pack(side='left', padx=4)
        ttk.Radiobutton(prow, text='как камера', variable=self.v_pic_mode, value='camera').pack(side='left', padx=(8, 0))
        ttk.Radiobutton(prow, text='как экран', variable=self.v_pic_mode, value='screen').pack(side='left', padx=4)
        ttk.Label(prow, textvariable=self.v_pic_info).pack(side='left', padx=6); r += 1
        self.v_rec_manage = tk.BooleanVar(); self.s_rec_restart = tk.StringVar(value='60')
        mrow = ttk.Frame(right); mrow.grid(row=r, column=1, sticky='w', padx=6, pady=3)
        ttk.Checkbutton(mrow, text='Управлять видеочатом: создавать, если нет', variable=self.v_rec_manage).pack(side='left', padx=(0, 8))
        ttk.Label(mrow, text='перезапуск каждые, мин (0 — нет)').pack(side='left'); ttk.Entry(mrow, textvariable=self.s_rec_restart, width=5).pack(side='left', padx=2); r += 1
        row2 = ttk.Frame(right); row2.grid(row=r, column=1, sticky='w', padx=6, pady=3)
        self.v_rec_video = tk.BooleanVar(); self.s_rec_title = tk.StringVar(); self.s_rec_wait = tk.StringVar(value='30')
        ttk.Checkbutton(row2, text='с видео', variable=self.v_rec_video).pack(side='left', padx=(0, 8))
        ttk.Label(row2, text='название записи').pack(side='left'); ttk.Entry(row2, textvariable=self.s_rec_title, width=18).pack(side='left', padx=(2, 8))
        ttk.Label(row2, text='ждать запись, мин').pack(side='left'); ttk.Entry(row2, textvariable=self.s_rec_wait, width=4).pack(side='left', padx=2); r += 1
        ttk.Label(right, text=REC_NOTE, style='Dim.TLabel', wraplength=520, justify='left').grid(row=r, column=0, columnspan=2, sticky='w', padx=6); r += 1
        ttk.Button(right, text='Сохранить скрипт', command=self._scr_save).grid(row=r, column=1, sticky='w', padx=6, pady=8)
        ttk.Label(right, text=f'Лимиты: сообщения не чаще раза в {rules.MIN_EVERY_MIN} мин. и не больше {rules.MAX_PER_DAY} в сутки на чат; ответы — раз в минуту; всё с задержками.',
                  style='Dim.TLabel', wraplength=520, justify='left').grid(row=r + 1, column=0, columnspan=2, sticky='w', padx=6)
        self._scr_refresh()

    def _scr_refresh(self):
        self.scr_list.delete(0, 'end')
        for s in self.scripts:
            self.scr_list.insert('end', ('● ' if s.get('enabled', True) else '○ ') + s['name'])
        if hasattr(self, 's_acc'):
            self.s_acc['values'] = list(store.list_accounts())

    def _scr_new(self):
        self.sel = None; self.scr_list.selection_clear(0, 'end')
        self._scr_fill(rules.default_script())

    def _scr_fill(self, s):
        self.s_name.set(s['name']); self.s_acc.set(s['account'])
        self.s_chats.delete(0, 'end')
        for c in s['chats']:
            self.s_chats.insert('end', f'{self.chat_map.get(c, c)}  [{c}]'); self.s_chats.selection_set('end')
        self.v_enabled.set(s.get('enabled', True)); self.v_post.set(s['post']['enabled'])
        p = s['post']
        self.s_variants.delete('1.0', 'end'); self.s_variants.insert('1.0', '\n'.join(p['variants']))
        self.s_every.set(p['everyMin']); self.s_perday.set(p['perDay']); self.s_from.set(p['from']); self.s_to.set(p['to']); self.s_tz.set(p['tz']); self.s_order.set(p['order'])
        self.s_image.set(p.get('image', ''))
        self.s_replies.delete('1.0', 'end')
        self.s_replies.insert('1.0', '\n'.join(', '.join(r['keywords']) + ' => ' + r['text'] for r in s['replies']))
        rc = s.get('record') or rules.default_script()['record']
        self.rec_picture = rc.get('picture', ''); self.v_pic_mode.set(rc.get('picMode', 'camera')); self._pic_info()
        self.v_rec_join.set(rc.get('join', False)); self.v_rec_manage.set(rc.get('manage', False)); self.s_rec_restart.set(rc.get('restartMin', 60))
        self.v_rec.set(rc['enabled']); self.v_rec_video.set(rc['video']); self.s_rec_title.set(rc['title']); self.s_rec_wait.set(rc['waitMin'])
        self.s_rec_target.set(f"{self.chat_map.get(rc['target'], rc['target'])}  [{rc['target']}]" if rc['target'] else '')

    def _scr_pick(self):
        s = self.scr_list.curselection()
        if s:
            self.sel = s[0]; self._scr_fill(self.scripts[s[0]])

    def _scr_chats(self):
        acc = self.s_acc.get()
        if not acc:
            messagebox.showinfo('Аккаунт', 'Сначала выберите аккаунт.'); return
        def ok(lst):
            keep = {self._chat_id(self.s_chats.get(i)) for i in self.s_chats.curselection()}
            self.chat_map = dict(lst)
            self.s_rec_target['values'] = [f'{t}  [{c}]' for c, t in lst]
            self.s_chats.delete(0, 'end')
            for cid, title in lst:
                self.s_chats.insert('end', f'{title}  [{cid}]')
                if cid in keep:
                    self.s_chats.selection_set('end')
        self._bg(self.engine.submit(self.engine.list_chats(acc)), ok)

    def _scr_add_link(self, var, where):
        acc = self.s_acc.get()
        if not acc:
            messagebox.showinfo('Аккаунт', 'Сначала выберите аккаунт.'); return
        text = var.get().strip()
        def ok(res):
            cid, title = res
            self.chat_map[cid] = title
            label = f'{title}  [{cid}]'
            if where == 'chats':
                if label not in self.s_chats.get(0, 'end'):
                    self.s_chats.insert('end', label)
                idx = list(self.s_chats.get(0, 'end')).index(label); self.s_chats.selection_set(idx)
            else:
                self.s_rec_target.set(label)
            var.set('')
        self._bg(self.engine.submit(self.engine.resolve_link(acc, text)), ok)

    @staticmethod
    def _chat_id(item):
        return item.rsplit('[', 1)[-1].rstrip(']')

    def _scr_collect(self):
        replies = []
        for line in self.s_replies.get('1.0', 'end').splitlines():
            if '=>' in line:
                k, t = line.split('=>', 1)
                replies.append({'keywords': [x.strip() for x in k.split(',')], 'text': t.strip()})
        return {'name': self.s_name.get().strip(), 'account': self.s_acc.get(), 'enabled': self.v_enabled.get(),
                'chats': [self._chat_id(self.s_chats.get(i)) for i in self.s_chats.curselection()],
                'post': {'enabled': self.v_post.get(), 'variants': self.s_variants.get('1.0', 'end').splitlines(), 'order': self.s_order.get(),
                         'everyMin': self.s_every.get(), 'perDay': self.s_perday.get(), 'from': self.s_from.get(), 'to': self.s_to.get(), 'tz': self.s_tz.get(), 'image': self.s_image.get().strip()},
                'replies': replies,
                'record': {'enabled': self.v_rec.get(), 'target': self._chat_id(self.s_rec_target.get()) if '[' in self.s_rec_target.get() else self.s_rec_target.get().strip(),
                           'video': self.v_rec_video.get(), 'title': self.s_rec_title.get(), 'waitMin': self.s_rec_wait.get(),
                           'manage': self.v_rec_manage.get(), 'join': self.v_rec_join.get(), 'restartMin': self.s_rec_restart.get(),
                           'picture': self.rec_picture, 'picMode': self.v_pic_mode.get()}}

    def _pic_info(self):
        self.v_pic_info.set('картинка выбрана ✓ (нужна галочка «Сидеть в видеочате»)' if self.rec_picture else 'картинка не выбрана')

    def _pick_picture(self):
        path = filedialog.askopenfilename(title='Картинка для видеочата', filetypes=[('Картинки', '*.jpg *.jpeg *.png *.gif *.webp')])
        if not path:
            return
        try:
            import picture
            self.rec_picture = picture.prepare(path)
        except Exception as ex:
            messagebox.showerror('Картинка', str(ex))
            return
        self._pic_info()

    def _clear_picture(self):
        self.rec_picture = ''; self._pic_info()

    def _scr_save(self):
        try:
            s = rules.validate(self._scr_collect())
        except rules.ScriptError as e:
            messagebox.showerror('Проверьте скрипт', str(e)); return
        if self.sel is None:
            self.scripts.append(s); self.sel = len(self.scripts) - 1
        else:
            self.scripts[self.sel] = s
        store.save_json('scripts.json', self.scripts)
        self._scr_refresh()
        self._cloud_push()
        messagebox.showinfo('Сохранено', 'Скрипт сохранён. Чтобы он заработал, нажмите «Запустить» на вкладке «Запуск».')

    def _cloud_push(self):
        """Если облако уже настроено — отправляет в него свежие скрипты (фоном, окно не ждёт)."""
        import cloud
        cid = cloud.current_id()
        if not cid:
            return
        scripts = [s for s in self.scripts if isinstance(s, dict)]
        def work():
            ok, why = cloud.push_scripts(cid, scripts)
            self.q.put('Облако: настройки скриптов отправлены — облако подхватит их за минуту.' if ok else f'Облако: настройки не отправились ({why}). Попробуйте «Сохранить» ещё раз.')
        import threading
        threading.Thread(target=work, daemon=True).start()

    def _scr_copy(self):
        if self.sel is None:
            return
        import copy
        s = copy.deepcopy(self.scripts[self.sel]); s['name'] = (s['name'] + ' копия')[:40]
        self.scripts.append(s); store.save_json('scripts.json', self.scripts); self._scr_refresh()

    def _scr_export(self):
        if self.sel is None:
            return
        p = filedialog.asksaveasfilename(defaultextension='.json', initialfile=self.scripts[self.sel]['name'] + '.json', filetypes=[('Скрипт', '*.json')])
        if p:
            import json
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(self.scripts[self.sel], f, ensure_ascii=False, indent=1)

    def _scr_import(self):
        # файл скрипта — только настройки: всё лишнее выбрасывается, лимиты применяются так же, как при ручном вводе
        import json
        p = filedialog.askopenfilename(filetypes=[('Скрипт', '*.json')])
        if not p:
            return
        try:
            with open(p, 'rb') as f:
                raw = f.read(200_000)
            s = rules.validate(json.loads(raw.decode('utf-8')))
        except (OSError, ValueError) as e:
            messagebox.showerror('Не вышло добавить', f'Файл не подошёл: {e}'); return
        if s['account'] not in store.list_accounts():
            messagebox.showinfo('Аккаунт', f'В скрипте указан аккаунт «{s["account"]}», его здесь нет. Откройте скрипт и выберите свой аккаунт и чаты.')
        self.scripts.append(s); store.save_json('scripts.json', self.scripts); self._scr_refresh()

    def _scr_delete(self):
        if self.sel is not None and messagebox.askyesno('Удалить', 'Удалить выбранный скрипт?'):
            del self.scripts[self.sel]; self.sel = None
            store.save_json('scripts.json', self.scripts); self._scr_refresh(); self._scr_fill(rules.default_script())
            self._cloud_push()

    # ---------- запуск ----------
    def _build_run(self):
        f = self.t_run
        bar = ttk.Frame(f); bar.pack(fill='x', padx=8, pady=8)
        ttk.Button(bar, text='▶ Запустить', command=self._start).pack(side='left')
        ttk.Button(bar, text='■ Остановить', command=self._stop).pack(side='left', padx=8)
        ttk.Button(bar, text='☁ Работать без компьютера…', command=self._cloud).pack(side='right')
        self.log = tk.Text(f, bg='#0b0716', fg=FG, relief='flat', state='disabled', wrap='word')
        self.log.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        self.q.put('Готово. Добавьте аккаунт, создайте скрипт и нажмите «Запустить». Программа работает, пока открыта (окно можно свернуть).')

    def _start(self):
        valid = []
        have = store.list_accounts()
        self.q.put('Подключённые аккаунты: ' + (', '.join('«' + n + '»' for n in have) or 'нет'))
        for s in self.scripts:
            try:
                v = rules.validate(s)
            except rules.ScriptError as e:
                self.q.put(f'Скрипт «{s.get("name", "?")}» пропущен: {e}')
                continue
            if v['account'] not in have:
                self.q.put(f'Скрипт «{v["name"]}» пропущен: аккаунта «{v["account"]}» нет в списке. Откройте скрипт, выберите нужный аккаунт и сохраните.')
                continue
            if v.get('enabled', True):
                self.q.put(f'Скрипт «{v["name"]}» работает от аккаунта «{v["account"]}».')
            valid.append(v)
        self._bg(self.engine.submit(self.engine.start(valid)), lambda _: None)

    def _cloud(self):
        accs = list(store.list_accounts())
        if not accs or not self.scripts:
            messagebox.showinfo('Без компьютера', 'Сначала добавьте аккаунт и создайте скрипт.'); return
        win = tk.Toplevel(self); win.title('Работать без компьютера'); win.configure(bg='#0b0716'); win.grab_set()
        ttk.Label(win, text=CLOUD_NOTE, style='Dim.TLabel', wraplength=520, justify='left').pack(padx=12, pady=10)
        ttk.Label(win, text='Какие аккаунты отправить в облако (лучше отдельный вход, см. выше):').pack(anchor='w', padx=12)
        lb = tk.Listbox(win, selectmode='multiple', height=min(6, len(accs)), bg='#1a1030', fg=FG, relief='flat', exportselection=False)
        for n in accs:
            lb.insert('end', n)
        lb.pack(fill='x', padx=12, pady=6)
        own = tk.BooleanVar(value=False)
        ttk.Checkbutton(win, text='Свой GitHub: всё только у меня (без общего сервера настроек; нужна своя копия репозитория)', variable=own).pack(anchor='w', padx=12)
        ttk.Label(win, text='Ваш логин на GitHub (нужен для ссылок в режиме «свой GitHub»):').pack(anchor='w', padx=12, pady=(6, 0))
        gh_login = tk.StringVar(value='')
        ttk.Entry(win, textvariable=gh_login, width=30).pack(anchor='w', padx=12, pady=(0, 6))
        def go():
            import webbrowser
            import cloud
            names = [accs[i] for i in lb.curselection()]
            if not names:
                messagebox.showinfo('Без компьютера', 'Отметьте хотя бы один аккаунт.', parent=win); return
            login = ''.join(ch for ch in gh_login.get().strip() if ch.isalnum() or ch == '-')[:39]
            if own.get() and not login:
                messagebox.showinfo('Без компьютера', 'Впишите свой логин на GitHub: по нему строятся ссылки на вашу копию.', parent=win); return
            try:
                cid = None if own.get() else cloud.ensure_id()
                bundle = cloud.build_bundle(names, self.scripts, cid)
            except (cloud.BundleError, rules.ScriptError) as e:
                messagebox.showerror('Без компьютера', str(e), parent=win); return
            if not own.get():
                self._cloud_push()
            self.clipboard_clear(); self.clipboard_append(bundle); self.update()
            if own.get():
                if messagebox.askyesno('Скопировано', OWN_STEPS + '\n\nОткрыть страницу копирования (Fork) сейчас?', parent=win):
                    webbrowser.open(FORK_URL)
                    if messagebox.askyesno('Секрет', 'Когда копия готова, открыть страницу создания секрета в ней?', parent=win):
                        webbrowser.open(f'https://github.com/{login}/launcher/settings/secrets/actions/new')
                else:
                    webbrowser.open(f'https://github.com/{login}/launcher/settings/secrets/actions/new')
            elif messagebox.askyesno('Скопировано', CLOUD_STEPS + '\n\nОткрыть страницу создания секрета сейчас?', parent=win):
                webbrowser.open(CLOUD_URL)
            win.destroy()
        ttk.Button(win, text='Скопировать пакет для облака', command=go).pack(pady=(4, 12))

    def _stop(self):
        self._bg(self.engine.submit(self.engine.stop()), lambda _: None)

    def _close(self):
        try:
            self.engine.submit(self.engine.stop()).result(8)
        except Exception:
            pass
        self.destroy()


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--selftest-join':
        os.environ.setdefault('GS_ALLOW_PLAIN', '1')
        import selftest
        sys.exit(selftest.selftest_join(sys.argv[2]))
    App().mainloop()
