# Снимки окна лаунчера на виртуальном экране (xvfb) с «поддельным GitHub». Запуск: xvfb-run -a /usr/bin/python3 tests/linux/gui_shot.py <папка>
import hashlib, importlib.util, os, sys, tempfile, threading
here = os.path.dirname(os.path.abspath(__file__))
out = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()
os.makedirs(out, exist_ok=True)
spec = importlib.util.spec_from_file_location("tl", os.path.join(here, "test_launcher.py")); tl = importlib.util.module_from_spec(spec); sys.modules["tl"] = tl; spec.loader.exec_module(tl)
srv = tl.Srv(("127.0.0.1", 0), tl.H); threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp()
os.environ.update({"GSL_TEST_BASE": "http://127.0.0.1:%d" % srv.server_address[1], "GSL_HOME": tmp + "/home", "GSL_BIN": tmp + "/bin", "GSL_APPLICATIONS": tmp + "/apps", "GSL_ICONS": tmp + "/icons"})
spec = importlib.util.spec_from_file_location("gsl", os.path.join(here, "..", "..", "Linux", "ghost-shell-launcher.py")); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
tl.Fake.app_bytes = b"#!/bin/sh\nsleep 5\n"
tl.Fake.launcher_tar = b"not-a-real-archive"; tl.Fake.launcher_sha = hashlib.sha256(tl.Fake.launcher_tar).hexdigest()
# «выпуски» программ: у каждой есть файл и контрольная сумма
EX = {"solitaire-linux.deb": b"deb-1", "phonecast-linux.tar.gz": b"x", "tab-unloader.zip": b"z", "MaskPlus-extension.zip": b"z2"}
def put(name, body):
    for repo in ("game-linux", "Remote", "sstr", "launcher"):
        pth = "/botsystemtioxsit/%s/releases/latest/download/%s" % (repo, name)
        tl.Fake.files[pth] = body
        tl.Fake.files[pth + ".sha256"] = (hashlib.sha256(body).hexdigest() + "  " + name + "\n").encode()
for k, v in EX.items(): put(k, v)

# Chat Accounts: настоящие файлы из репозитория отдаёт «поддельный GitHub»; библиотеки Telegram и systemd в проверке не нужны
os.environ.update({"GSL_CA_NO_PIP": "1", "GSL_NO_SYSTEMCTL": "1", "GSL_SYSTEMD_DIR": tmp + "/units", "GS_CA_DIR": tmp + "/cadata"})
_cad = os.path.join(here, "..", "..", "Tools", "ChatAccounts")
for _n in m.CA_FILES + ["assets/" + a for a in m.CA_ASSETS]:
    tl.Fake.files["/botsystemtioxsit/launcher/main/Tools/ChatAccounts/" + _n] = open(os.path.join(_cad, _n), "rb").read()
# Ghost Shell Recorder: то же — настоящие файлы, окружение без pip
os.environ["GSR_DIR"] = tmp + "/rcdata"
_rcd = os.path.join(here, "..", "..", "Tools", "GhostRecorder")
for _n in m.RC_FILES:
    tl.Fake.files["/botsystemtioxsit/launcher/main/Tools/GhostRecorder/" + _n] = open(os.path.join(_rcd, _n), "rb").read()
tl.Fake.files["/botsystemtioxsit/launcher/main/" + m.RC_ICON] = open(os.path.join(here, "..", "..", m.RC_ICON), "rb").read()
os.makedirs(tmp + "/cadata", exist_ok=True)
import json as _j
_j.dump({"основной": {}}, open(tmp + "/cadata/accounts.json", "w")); _j.dump([{"name": "запись"}], open(tmp + "/cadata/scripts.json", "w"))

def ready(w, Gtk, GLib, Gdk):
    def shot(name, which=None):
        win = (which or w).get_window()
        pb = Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height())
        pb.savev(os.path.join(out, name), "png", [], [])
        print("снимок", name, flush=True)
        return False
    def find_mb(wd):
        if isinstance(wd, Gtk.MenuButton):
            return wd
        if isinstance(wd, Gtk.Container):
            for c in wd.get_children():
                r = find_mb(c)
                if r is not None:
                    return r
        return None
    def open_gear():
        mb = find_mb(w.tiles)
        print("шестерёнка найдена:", mb is not None, flush=True)
        if mb is not None:
            mb.set_active(True)
    def close_gear():
        mb = find_mb(w.tiles)
        if mb is not None:
            mb.set_active(False)
    def top_dialog():
        for t in Gtk.Window.list_toplevels():
            if isinstance(t, Gtk.Dialog) and t.get_visible():
                return t
    def open_versions():
        tl.Fake.atom = ('<feed><entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/v1.0.8"/></entry>'
                        '<entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/v1.0.7"/></entry>'
                        '<entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/v1.0.5"/></entry></feed>')
        info = {"name": "Ghost Shell Terminal", "installed": "1.0.7", "tags": lambda: m.release_tags(m.APP["repo"]),
                "install": lambda t: print("УСТАНОВИТЬ ВЫПУСК:", t, flush=True)}
        w.choose_version(info)
        return False
    def update_state():
        tl.Fake.version = "1.0.8"; tl.Fake.app_bytes = b"#!/bin/sh\nsleep 5\n#v8\n" + b"x" * 30_000_000; tl.Fake.launcher_version = "9.9.9"
        w.check_now(True)
        return False
    seq = [(3500, lambda: shot("1-not-installed.png")),
           (3600, lambda: (w.on_main(), False)[1]),
           (7500, lambda: shot("2-installed.png")),
           (7600, update_state),
           (9500, lambda: shot("3-update.png")),
           (9520, lambda: (open_gear(), False)[1]),
           (9700, lambda: shot("3b-gear.png")),
           (9760, lambda: (close_gear(), False)[1]),
           (9780, lambda: (GLib.idle_add(open_versions), False)[1]),
           (10300, lambda: (shot("3c-versions.png", top_dialog()), False)[1]),
           (10400, lambda: (top_dialog().response(Gtk.ResponseType.OK), False)[1]),
           (10800, lambda: (w.on_update_all(), False)[1]),
           (10900, lambda: (w.open_ops(), w.ops_win.move(40, 40), False)[2]),
           (11100, lambda: shot("4-queue.png", w.ops_win)),
           (11300, lambda: (w.ops_win.destroy(), False)[1]),
           (11700, lambda: (print("ОЧЕРЕДЬ:", [(o.key, o.state, o.error, o.note) for o in w.ops.snapshot()], flush=True), False)[1]),
           (13700, lambda: (w.show_view("ext"), False)[1]),
           (14200, lambda: shot("5-extensions.png")),
           (14300, lambda: (w.show_view("apps"), False)[1]),
           (14700, lambda: shot("6-apps-done.png")),
           (15000, lambda: (print("СОСТОЯНИЕ:", m.status(), w.tchk and w.tchk[:2]), False)[1]),
           (15400, lambda: shot("7-final.png")),
           (15500, lambda: (w.on_ca_install(), False)[1]),
           (19700, lambda: (print("CA:", w.ca, [(o.key, o.state, o.error) for o in w.ops.snapshot() if o.key == "ca"], flush=True), False)[1]),
           (20200, lambda: shot("8-chat-accounts.png")),
           (20300, lambda: (w.on_rc_install(), False)[1]),
           (24000, lambda: (print("RC:", w.rc, [(o.key, o.state, o.error) for o in w.ops.snapshot() if o.key == "rc"], flush=True), False)[1]),
           (24500, lambda: shot("8b-recorder.png")),
           (24700, lambda: (w.on_run(), False)[1]),
           (26000, lambda: shot("9-launch.png", w.launch_win)),
           (31000, lambda: (Gtk.main_quit(), False)[1])]
    for t, f in seq:
        GLib.timeout_add(t, f)

sys.exit(m.run_gui(ready))
