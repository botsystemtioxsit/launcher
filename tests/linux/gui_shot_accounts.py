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


# Настоящий каталог из репозитория: видно, что показывается на Linux и что — «для других систем»
tl.Fake.files["/botsystemtioxsit/launcher/main/catalog.json"] = open(os.path.join(here, "..", "..", "catalog.json"), "rb").read()
m.LOGIN_POLL = 0.2
tl.Fake.emails["owner@example.com"] = "777"
tl.Fake.db.update({"users/777/firstName": "Посмертие", "users/777/role": "superadmin", "users/777/status": "active"})

def ready(w, Gtk, GLib, Gdk):
    def shot(name):
        win = w.get_window()
        pb = Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height())
        pb.savev(os.path.join(out, name), "png", [], [])
        print("снимок", name, flush=True)
        return False
    def typ(entry_name, text):
        getattr(w, entry_name).set_text(text)
        return False
    def approve():
        for k in list(tl.Fake.db):
            if k.endswith("/loginRequests/req1/status"):
                tl.Fake.db[k] = "approved"
        return False
    seq = [(3500, lambda: shot("a1-apps-guest.png")),
           (3600, lambda: (w.show_view("other"), False)[1]),
           (4600, lambda: shot("a2-other-systems.png")),
           (4700, lambda: (w.show_view("games"), False)[1]),
           (5000, lambda: shot("a2b-games.png")),
           (5100, lambda: (w.show_view("account"), False)[1]),
           (5600, lambda: shot("a3-account-login.png")),
           (5700, lambda: typ("email_entry", "owner@example.com")),
           (5800, lambda: (w.on_login_email(), False)[1]),
           (7600, lambda: shot("a4-account-waiting.png")),
           (7700, approve),
           (11800, lambda: shot("a5-account-signed.png")),
           (11900, lambda: (w.show_view("apps"), False)[1]),
           (12600, lambda: shot("a6-apps-staff.png")),
           (12700, lambda: (print("АККАУНТ:", w.account, flush=True), False)[1]),
           (12800, lambda: (Gtk.main_quit(), False)[1])]
    for t, f in seq:
        GLib.timeout_add(t, f)

sys.exit(m.run_gui(ready))
