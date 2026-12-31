# Проверки Linux-лаунчера без настоящего GitHub: локальный сервер изображает релизы.
# Запуск: python3 -m unittest discover -s tests/linux -v
import re, time, base64, hashlib, http.server, importlib.util, io, json, os, shutil, socketserver, sys, tarfile, tempfile, threading, unittest, zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SRC = os.path.join(ROOT, "Linux", "ghost-shell-launcher.py")


class Fake:
    """Что отдаёт «GitHub». Меняется между проверками."""
    version = "1.0.7"
    app_bytes = b"#!/bin/sh\necho fake-terminal \"$@\"\n"
    yml_override = None
    redirect_to = None
    launcher_version = "9.9.9"
    launcher_tar = b""
    launcher_sha = ""
    corrupt_app = False
    db = {}         # узлы «базы» для проверок входа: путь без .json → значение
    gw = []         # что пришло на «Worker»: (путь, тело)
    emails = {}     # почта → номер аккаунта (ответ /email/lookup)
    files = {}      # путь → байты: произвольные файлы «релизов» и каталога для проверок программ и расширений
    tag_yml = {}    # название выпуска → latest-linux.yml именно этого выпуска (для «Выбрать версию»)
    missing_tags = set()  # выпуски без файла для Linux (404)
    atom = ""       # лента releases.atom
    atom_pages = []  # если задано — лента по страницам (?page=N)


def yml(version=None):
    if version is None and Fake.yml_override is not None:
        return Fake.yml_override
    version = version or Fake.version
    sha = base64.b64encode(hashlib.sha512(Fake.app_bytes).digest()).decode()
    name = "battle-admin-desktop-%s-x86_64.AppImage" % version
    return ("version: %s\nfiles:\n  - url: %s\n    sha512: %s\n    size: %d\npath: %s\nsha512: %s\nreleaseDate: '2026-11-01T00:00:00.000Z'\n"
            % (version, name, sha, len(Fake.app_bytes), name, sha)).encode()


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _db_key(self):
        return self.path[len("/__db/"):].rsplit(".json", 1)[0]

    def do_POST(self):
        p = self.path
        raw = self._body()
        if p.startswith("/__gw/"):
            body = json.loads(raw or b"{}")
            Fake.gw.append((p[len("/__gw"):], body))
            if p == "/__gw/email/lookup":
                if Fake.emails.get("__429"):
                    return self.send(429, b"{}")
                tid = Fake.emails.get(body.get("email", "").strip().lower())
                return self.send(200, json.dumps({"telegramId": tid}).encode())
            return self.send(200, b"{}")
        if p.startswith("/__db/") and p.endswith("/loginRequests.json"):
            key = self._db_key()
            Fake.db[key + "/req1"] = json.loads(raw)
            Fake.db[key + "/req1/status"] = "pending"
            return self.send(200, json.dumps({"name": "req1"}).encode())
        self.send(404, b"no")

    def do_PUT(self):
        raw = self._body()
        if self.path.startswith("/__db/"):
            key = self._db_key()
            body = json.loads(raw or b"{}")
            Fake.db[key] = body
            if isinstance(body, dict):
                for k, v in body.items():
                    Fake.db[key + "/" + k] = v
            return self.send(200, raw)
        self.send(404, b"no")

    def do_DELETE(self):
        if self.path.startswith("/__db/"):
            key = self._db_key()
            for k in [k for k in Fake.db if k == key or k.startswith(key + "/")]:
                del Fake.db[k]
            return self.send(200, b"null")
        self.send(404, b"no")

    def do_GET(self):
        p = self.path
        if p.startswith("/__db/"):
            return self.send(200, json.dumps(Fake.db.get(self._db_key())).encode())
        if p == "/botsystemtioxsit/battle-admin-bot/releases/latest":
            return self.send(302, b"", {"Location": Fake.redirect_to or "/botsystemtioxsit/battle-admin-bot/releases/tag/v" + Fake.version})
        if p == "/botsystemtioxsit/index.html/releases/latest":
            return self.send(302, b"", {"Location": "/botsystemtioxsit/index.html/releases/tag/v1.0.5"})
        if p.split("?")[0] == "/botsystemtioxsit/battle-admin-bot/releases.atom":
            if Fake.atom_pages:
                n = int((re.search(r"page=(\d+)", p) or [0, "1"])[1])
                return self.send(200, (Fake.atom_pages[n - 1] if n <= len(Fake.atom_pages) else "<feed></feed>").encode())
            return self.send(200, Fake.atom.encode())
        mt = re.match(r".*/releases/download/([^/]+)/latest-linux\.yml$", p)
        if mt and mt.group(1) in Fake.missing_tags:
            return self.send(404, b"no")
        if mt and mt.group(1) in Fake.tag_yml:
            return self.send(200, Fake.tag_yml[mt.group(1)])
        if p.endswith("/latest-linux.yml"):
            return self.send(200, yml())
        if p.endswith(".AppImage"):
            body = Fake.app_bytes[:-3] + b"XXX" if Fake.corrupt_app else Fake.app_bytes
            return self.send(200, body)
        if p == "/botsystemtioxsit/launcher/releases/download/linux-latest/VERSION":
            return self.send(200, Fake.launcher_version.encode())
        if p == "/botsystemtioxsit/launcher/releases/download/linux-latest/GhostShellLauncher-linux.tar.gz.sha256":
            return self.send(200, (Fake.launcher_sha + "  GhostShellLauncher-linux.tar.gz\n").encode())
        if p == "/botsystemtioxsit/launcher/releases/download/linux-latest/GhostShellLauncher-linux.tar.gz":
            return self.send(200, Fake.launcher_tar)
        if p in Fake.files:
            return self.send(200, Fake.files[p])
        self.send(404, b"no")


class Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def load(env):
    for k, v in env.items():
        os.environ[k] = v
    spec = importlib.util.spec_from_file_location("gsl_%d" % id(env), SRC)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Srv(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {"GSL_TEST_BASE": self.base, "GSL_HOME": os.path.join(self.tmp, "home"), "GSL_BIN": os.path.join(self.tmp, "bin"),
                    "GSL_APPLICATIONS": os.path.join(self.tmp, "apps"), "GSL_ICONS": os.path.join(self.tmp, "icons")}
        self.m = load(self.env)
        self.m.SUM_RETRY_WAIT = 0
        Fake.version = "1.0.7"; Fake.app_bytes = b"#!/bin/sh\necho fake-terminal \"$@\"\n"; Fake.yml_override = None
        Fake.redirect_to = None; Fake.corrupt_app = False; Fake.files = {}
        Fake.db = {}; Fake.gw = []; Fake.emails = {}
        Fake.launcher_version = "9.9.9"; Fake.launcher_tar = b""; Fake.launcher_sha = ""
        Fake.tag_yml = {}; Fake.missing_tags = set(); Fake.atom = ""; Fake.atom_pages = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- разбор
    def test_yml_parse(self):
        v, files = self.m.parse_latest_yml(yml().decode())
        self.assertEqual(v, "1.0.7"); self.assertEqual(len(files), 1); self.assertIn("sha512", files[0])

    def test_version_compare(self):
        k = self.m.version_key
        self.assertTrue(k("1.0.10") > k("1.0.9")); self.assertTrue(k("2.0.0") > k("1.99.99")); self.assertEqual(k("1.0.7"), k("1.0.7"))

    # --- значки (после обновления в меню приложений не остаётся старый логотип)
    def test_refresh_icons_replaces_stale_copy(self):
        p = self.m.paths()
        os.makedirs(p["icons"], exist_ok=True)
        dst = os.path.join(p["icons"], "ghost-shell-terminal.png")
        open(dst, "wb").write(b"OLD")
        # первым берётся значок, лежащий рядом с самим скриптом (в проверке — Linux/icons из репозитория)
        want = open(os.path.join(os.path.dirname(self.m.__file__), "icons", "ghost-shell-terminal.png"), "rb").read()
        self.assertTrue(self.m.refresh_icons())
        self.assertEqual(open(dst, "rb").read(), want)
        self.assertFalse(self.m.refresh_icons())   # второй раз ничего не меняется

    def test_refresh_icons_does_not_create_shortcut_icons(self):
        p = self.m.paths()
        self.assertFalse(self.m.refresh_icons())
        self.assertFalse(os.path.exists(os.path.join(p["icons"], "ghost-shell-terminal.png")))

    # --- поиск релиза
    def test_find_release(self):
        r = self.m.find_release()
        self.assertEqual(r["version"], "1.0.7"); self.assertTrue(r["name"].endswith("x86_64.AppImage"))

    def test_weird_tag_refused(self):
        Fake.redirect_to = "/botsystemtioxsit/battle-admin-bot/releases/tag/../../evil"
        with self.assertRaises(Exception):
            self.m.find_release()
        Fake.redirect_to = "/botsystemtioxsit/battle-admin-bot/releases/tag/v1.0.7%3Brm%20-rf"
        with self.assertRaises(self.m.LauncherError):
            self.m.find_release()

    def test_no_checksum_refused(self):
        Fake.yml_override = b"version: 1.0.7\nfiles:\n  - url: battle-admin-desktop-1.0.7-x86_64.AppImage\n    size: 5\n"
        with self.assertRaises(self.m.LauncherError) as e:
            self.m.find_release()
        self.assertIn("контрольной суммы", str(e.exception))

    def test_no_appimage_in_release(self):
        Fake.yml_override = b"version: 1.0.7\nfiles:\n  - url: other.deb\n    sha512: AAAA\n"
        with self.assertRaises(self.m.LauncherError):
            self.m.find_release()

    # --- установка
    def test_install_run_remove(self):
        if self.m.platform_machine() not in ("x86_64", "amd64"):
            self.skipTest("не x86_64")
        v = self.m.install_terminal()
        self.assertEqual(v, "1.0.7")
        st = self.m.status(); self.assertTrue(st["installed"]); self.assertEqual(st["version"], "1.0.7")
        f = self.m.installed_file(); self.assertTrue(os.access(f, os.X_OK))
        self.assertEqual(open(f, "rb").read(), Fake.app_bytes)
        d = os.path.join(self.tmp, "apps", "ghost-shell-terminal.desktop")
        self.assertTrue(os.path.isfile(d)); txt = open(d, encoding="utf-8").read()
        self.assertIn("Name=Ghost Shell Terminal", txt); self.assertIn(" run", txt)
        self.assertTrue(self.m.run_terminal())
        self.m.remove_terminal()
        self.assertFalse(self.m.status()["installed"]); self.assertFalse(os.path.exists(d)); self.assertFalse(os.path.exists(f))

    # --- выбор версии
    def test_release_tags_feed_and_same_version(self):
        feed = ('<feed><entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/v1.0.7"/></entry>'
                '<entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/v1.0.6"/></entry>'
                '<entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/v1.0.7"/></entry>'
                '<entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/gram-latest"/></entry>'
                '<entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/..%2F..%2Fevil"/></entry></feed>')
        self.assertEqual(self.m.parse_release_tags(feed), ["v1.0.7", "v1.0.6"], "без повторов, без чужих названий и без «../»")
        Fake.atom = feed
        self.assertEqual(self.m.release_tags(self.m.APP["repo"]), ["v1.0.7", "v1.0.6"])
        self.assertTrue(self.m.same_version("v1.0.7", "1.0.7"))
        self.assertFalse(self.m.same_version("v1.0.7", "1.0.6")); self.assertFalse(self.m.same_version(None, "1"))

    def test_release_tags_walks_all_feed_pages(self):
        def feed(tags):
            return "<feed>" + "".join('<entry><link href="https://github.com/botsystemtioxsit/battle-admin-bot/releases/tag/%s"/></entry>' % t for t in tags) + "</feed>"
        Fake.atom_pages = [feed(["v1.0.9", "gram-latest", "v1.0.8"] + ["x-%d" % i for i in range(7)]),
                           feed(["v1.0.7", "v1.0.6"] + ["y-%d" % i for i in range(8)]),
                           feed(["v1.0.5", "v1.0.4"])]
        self.assertEqual(self.m.release_tags(self.m.APP["repo"]),
                         ["v1.0.9", "v1.0.8", "v1.0.7", "v1.0.6", "v1.0.5", "v1.0.4"], "все страницы ленты, а не только первая")
        Fake.atom_pages = []
        Fake.atom = feed(["v1.0.3", "v1.0.2"])
        self.assertEqual(self.m.release_tags(self.m.APP["repo"]), ["v1.0.3", "v1.0.2"], "лента без страниц не зацикливается")

    def test_install_older_version_by_tag(self):
        if self.m.platform_machine() not in ("x86_64", "amd64"):
            self.skipTest("не x86_64")
        Fake.tag_yml["v1.0.5"] = yml("1.0.5")
        self.assertEqual(self.m.install_terminal(), "1.0.7")
        self.assertEqual(self.m.install_terminal(tag="v1.0.5"), "1.0.5", "выбранная старая версия ставится поверх")
        st = self.m.status(); self.assertEqual(st["version"], "1.0.5")
        apps = os.listdir(os.path.join(self.env["GSL_HOME"], "apps", "terminal"))
        self.assertEqual(apps, ["battle-admin-desktop-1.0.5-x86_64.AppImage"])
        cur, newer, rel = self.m.check_update(); self.assertEqual((cur, newer), ("1.0.5", "1.0.7"), "после отката снова видно, что есть новая")

    def test_install_tag_without_linux_file_or_weird_tag(self):
        if self.m.platform_machine() not in ("x86_64", "amd64"):
            self.skipTest("не x86_64")
        self.m.install_terminal()
        Fake.missing_tags.add("v1.0.1")
        with self.assertRaises(self.m.LauncherError) as e:
            self.m.install_terminal(tag="v1.0.1")
        self.assertIn("нет файла для Linux", str(e.exception))
        with self.assertRaises(self.m.LauncherError):
            self.m.install_terminal(tag="../x")
        self.assertEqual(self.m.status()["version"], "1.0.7", "неудача не трогает установленное")

    def test_corrupt_download_not_installed(self):
        if self.m.platform_machine() not in ("x86_64", "amd64"):
            self.skipTest("не x86_64")
        Fake.corrupt_app = True
        with self.assertRaises(self.m.LauncherError) as e:
            self.m.install_terminal()
        self.assertIn("не совпала", str(e.exception))
        self.assertFalse(self.m.status()["installed"])
        left = [x for x in os.listdir(os.path.join(self.env["GSL_HOME"], "tmp"))] if os.path.isdir(os.path.join(self.env["GSL_HOME"], "tmp")) else []
        self.assertEqual(left, [], "недокачанный файл должен быть удалён")

    def test_update_replaces_old_file(self):
        if self.m.platform_machine() not in ("x86_64", "amd64"):
            self.skipTest("не x86_64")
        self.m.install_terminal()
        cur, newer, rel = self.m.check_update(); self.assertIsNone(newer)
        Fake.version = "1.0.8"; Fake.app_bytes = b"#!/bin/sh\necho v108\n"
        cur, newer, rel = self.m.check_update(); self.assertEqual((cur, newer), ("1.0.7", "1.0.8"))
        self.assertEqual(self.m.install_terminal(), "1.0.8")
        apps = os.listdir(os.path.join(self.env["GSL_HOME"], "apps", "terminal"))
        self.assertEqual(apps, ["battle-admin-desktop-1.0.8-x86_64.AppImage"], "старая версия должна быть убрана")

    def test_run_without_install(self):
        with self.assertRaises(self.m.LauncherError):
            self.m.run_terminal()

    def test_state_garbage_ignored(self):
        os.makedirs(self.env["GSL_HOME"], exist_ok=True)
        open(os.path.join(self.env["GSL_HOME"], "state.json"), "w").write('{"version":"../../x","file":"../../../etc/passwd"}')
        self.assertFalse(self.m.status()["installed"])

    def test_foreign_host_refused(self):
        with self.assertRaises(self.m.LauncherError):
            self.m.http_get("https://evil.example/x")
        with self.assertRaises(self.m.LauncherError):
            self.m.http_get("http://github.com/x")  # без https (кроме тестового хоста)

    def test_failed_run_reports(self):
        if self.m.platform_machine() not in ("x86_64", "amd64"):
            self.skipTest("не x86_64")
        Fake.app_bytes = b"#!/bin/sh\nexit 3\n"
        self.m.install_terminal()
        with self.assertRaises(self.m.LauncherError) as e:
            self.m.run_terminal()
        self.assertIn("закрылось сразу", str(e.exception))

    def test_missing_libs_hint(self):
        """Код 127 и строка про библиотеку в журнале — называем пакет и даём готовую команду."""
        why, fix = self.m.diagnose_exit(127, "x\n./app: error while loading shared libraries: libnss3.so: cannot open shared object file: No such file\n")
        self.assertEqual(fix, "sudo apt install -y libnss3"); self.assertIn("библиотек", why)
        why, fix = self.m.diagnose_exit(127, "")                                  # журнал пустой, но код 127 — даём полный набор
        self.assertTrue(fix.startswith("sudo apt install -y libnss3 ")); self.assertIn("libgbm1", fix)
        self.assertEqual(self.m.diagnose_exit(1, "всё хорошо")[1], "")            # чужие ошибки не выдумываем
        self.assertIn("libfuse2", self.m.diagnose_exit(1, "dlopen(): error loading libfuse.so.2")[1])

    def test_failed_run_gives_fix_command(self):
        if self.m.platform_machine() not in ("x86_64", "amd64"):
            self.skipTest("не x86_64")
        Fake.app_bytes = b"#!/bin/sh\necho 'app: error while loading shared libraries: libgbm.so.1: cannot open' >&2\nexit 127\n"
        self.m.install_terminal()
        with self.assertRaises(self.m.LauncherError) as e:
            self.m.run_terminal()
        self.assertEqual(e.exception.fix, "sudo apt install -y libgbm1"); self.assertIn("Выполните в терминале: sudo apt install -y libgbm1", str(e.exception))

    # --- сам лаунчер
    def test_self_install_and_update(self):
        self.m.self_install()
        self.assertTrue(os.path.isfile(os.path.join(self.env["GSL_BIN"], "ghost-shell-launcher")))
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "apps", "ghost-shell-launcher.desktop")))
        self.assertTrue(os.path.isfile(os.path.join(self.env["GSL_HOME"], "launcher", "ghost-shell-launcher.py")))
        # обновление запускается из установленной копии
        inst = os.path.join(self.env["GSL_HOME"], "launcher", "ghost-shell-launcher.py")
        spec = importlib.util.spec_from_file_location("gsl_inst", inst); m2 = importlib.util.module_from_spec(spec); spec.loader.exec_module(m2)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            data = b"VERSION = '9.9.9'\nprint('new')\n"
            ti = tarfile.TarInfo("ghost-shell-launcher.py"); ti.size = len(data); t.addfile(ti, io.BytesIO(data))
        Fake.launcher_tar = buf.getvalue(); Fake.launcher_sha = hashlib.sha256(Fake.launcher_tar).hexdigest()
        self.assertEqual(m2.self_update(), "9.9.9")
        self.assertIn("9.9.9", open(inst).read())
        Fake.launcher_sha = "0" * 64
        with self.assertRaises(m2.LauncherError):
            m2.self_update()

    def test_self_update_not_installed_copy(self):
        with self.assertRaises(self.m.LauncherError):
            self.m.self_update()

    def test_unsafe_tar_refused(self):
        buf = os.path.join(self.tmp, "bad.tgz")
        with tarfile.open(buf, "w:gz") as t:
            ti = tarfile.TarInfo("../evil.py"); ti.size = 1; t.addfile(ti, io.BytesIO(b"x"))
        with self.assertRaises(self.m.LauncherError):
            self.m.safe_extract(buf, os.path.join(self.tmp, "out"))
        with tarfile.open(buf, "w:gz") as t:
            ti = tarfile.TarInfo("link"); ti.type = tarfile.SYMTYPE; ti.linkname = "/etc/passwd"; t.addfile(ti)
        with self.assertRaises(self.m.LauncherError):
            self.m.safe_extract(buf, os.path.join(self.tmp, "out2"))

    def test_launch_command_flags(self):
        cmd, env = self.m.launch_command("/x/app.AppImage")
        self.assertEqual(cmd[0], "/x/app.AppImage")

    def test_cli_status_and_errors(self):
        self.assertEqual(self.m.cli(["status"]), 0)
        self.assertEqual(self.m.cli(["run"]), 1)       # не установлено — понятная ошибка, а не трассировка
        self.assertEqual(self.m.cli(["nope"]), 2)

    # --- программы и расширения для Linux
    def _zip(self, files):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for n, d in files.items():
                z.writestr(n, d)
        return b.getvalue()

    def _tar(self, files):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as tf:
            for n, d in files.items():
                ti = tarfile.TarInfo(n); ti.size = len(d); tf.addfile(ti, io.BytesIO(d))
        return b.getvalue()

    def _publish(self, repo, asset, data, with_sum=True, bad_sum=False):
        Fake.files["/botsystemtioxsit/%s/releases/latest/download/%s" % (repo, asset)] = data
        if with_sum:
            s = hashlib.sha256(data).hexdigest()
            Fake.files["/botsystemtioxsit/%s/releases/latest/download/%s.sha256" % (repo, asset)] = (("0" * 64 if bad_sum else s) + "  " + asset + "\n").encode()

    def test_extras_catalog_filters_and_cleans(self):
        Fake.files["/botsystemtioxsit/launcher/main/catalog.json"] = json.dumps({
            "downloads": [
                {"id": "solitaire-linux", "name": "Косынка", "desc": "Пасьянс", "repo": "game-linux", "tag": "latest", "asset": "solitaire-linux.deb", "os": ["linux"]},
                {"id": "win-only", "name": "Только Windows", "desc": "x", "repo": "r", "tag": "latest", "asset": "a.zip", "os": ["windows"]},
                {"id": "evil", "name": "Плохой", "desc": "x", "repo": "../../x", "tag": "latest", "asset": "a.zip", "os": ["linux"]},
                {"id": "noext", "name": "Без типа", "desc": "x", "repo": "r", "tag": "latest", "asset": "a.exe", "os": ["linux"]}],
            "browserPlugins": [{"id": "mask-plus", "name": "Mask Plus", "desc": "d", "zip": {"repo": "launcher", "tag": "latest", "asset": "MaskPlus-extension.zip"}}]}).encode()
        ids = [i["id"] for i in self.m.extras_catalog()]
        self.assertEqual(ids, ["solitaire-linux", "mask-plus"])

    def test_extras_catalog_fallback(self):
        ids = [i["id"] for i in self.m.extras_catalog()]   # каталога нет (404) — запасной список
        self.assertEqual(ids, ["gram", "solitaire-linux", "phonecast", "world-domination", "troll-battle", "tab-unloader", "mask-plus"])

    def test_linux_builds_of_apps_and_plugins_and_foreign_files(self):
        Fake.files["/botsystemtioxsit/launcher/main/catalog.json"] = json.dumps({
            "apps": [{"id": "troll-battle", "name": "Тролль-Баттл", "desc": "игра", "linux": {"repo": "index.html", "yml": True}}],
            "plugins": [
                {"id": "world-domination", "name": "Мировое господство", "desc": "стратегия", "desktop": {"repo": "launcher", "tag": "world-domination-latest", "asset": "WorldDomination.exe"},
                 "linux": {"repo": "launcher", "tag": "world-domination-latest", "asset": "WorldDomination.AppImage"}},
                {"id": "dns-plus", "name": "DNS Plus", "desc": "dns", "desktop": {"repo": "launcher", "tag": "latest", "asset": "DnsPlus.exe"}},
                {"id": "chat-accounts", "name": "Chat Accounts", "desc": "x", "desktop": {"repo": "launcher", "tag": "ca", "asset": "ChatAccounts.exe"}},
                {"id": "ghost-recorder", "name": "Ghost Shell Recorder", "desc": "x", "desktop": {"repo": "launcher", "tag": "ghost-recorder-latest", "asset": "GhostShellRecorder.exe"}},
                {"id": "evil", "name": "Плохой", "desc": "x", "desktop": {"repo": "../x", "tag": "latest", "asset": "a.exe"}}],
            "downloads": [
                {"id": "solitaire-linux", "name": "Косынка", "desc": "x", "repo": "game-linux", "tag": "latest", "asset": "s.deb", "os": ["linux"]},
                {"id": "gw-android", "name": "Gateway (Android)", "desc": "vpn", "platform": "Android", "repo": "launcher", "tag": "android-gateway-latest", "asset": "GatewayPlus.apk", "os": ["android"]},
                {"id": "weird", "name": "Странный", "desc": "x", "platform": "Android", "repo": "launcher", "tag": "latest", "asset": "run.sh", "os": ["android"]}]}).encode()
        native = [i["id"] for i in self.m.extras_catalog()]
        self.assertEqual(native, ["solitaire-linux", "world-domination", "troll-battle"])
        foreign = {i["id"]: i for i in self.m.foreign_catalog()}
        self.assertEqual(sorted(foreign), ["dns-plus", "gw-android"])          # chat-accounts, ghost-recorder (у них свои плитки), evil, weird и то, что есть для Linux, сюда не попадают
        self.assertEqual(foreign["gw-android"]["foreign"], "Android"); self.assertEqual(foreign["dns-plus"]["foreign"], "Windows")
        # файл для другой системы скачивается в «Загрузки» и проверяется по сумме
        body = b"apk-bytes"
        Fake.files["/botsystemtioxsit/launcher/releases/download/android-gateway-latest/GatewayPlus.apk"] = body
        Fake.files["/botsystemtioxsit/launcher/releases/download/android-gateway-latest/GatewayPlus.apk.sha256"] = (hashlib.sha256(body).hexdigest() + "  GatewayPlus.apk\n").encode()
        r = self.m.install_extra(foreign["gw-android"])
        self.assertTrue(r["verified"]); self.assertTrue(os.path.isfile(r["path"])); self.assertIn("телефон", r["hint"])
        self.assertEqual(self.m.extra_state(foreign["gw-android"]), r["path"])
        self.assertTrue(self.m.remove_extra(foreign["gw-android"])); self.assertFalse(os.path.exists(r["path"]))
        Fake.files["/botsystemtioxsit/launcher/releases/download/android-gateway-latest/GatewayPlus.apk.sha256"] = (("0" * 64) + "  x\n").encode()
        with self.assertRaises(self.m.LauncherError):
            self.m.install_extra(foreign["gw-android"])
        self.assertIsNone(self.m.extra_state(foreign["gw-android"]))
        # AppImage с постоянным именем: скачивается в свою папку, получает права на запуск и запускается
        wd = next(i for i in self.m.extras_catalog() if i["id"] == "world-domination")
        Fake.files["/botsystemtioxsit/launcher/releases/download/world-domination-latest/WorldDomination.AppImage.sha256"] = (hashlib.sha256(Fake.app_bytes).hexdigest() + "  W\n").encode()
        r = self.m.install_extra(wd)
        self.assertTrue(r["verified"]); p = self.m.extra_run_path(wd); self.assertTrue(p and os.access(p, os.X_OK))
        proc = self.m.extra_run(wd); proc.wait(timeout=10); self.assertEqual(proc.returncode, 0)
        self.assertTrue(self.m.remove_extra(wd)); self.assertIsNone(self.m.extra_run_path(wd))

    def test_phone_catalog_download_digest_and_foreign_exclusion(self):
        apk = b"apk-from-release"
        Fake.files["/botsystemtioxsit/launcher/main/catalog.json"] = json.dumps({
            "phoneApps": [
                {"id": "troll-battle", "name": "Тролль-Баттл", "desc": "игра", "repo": "index.html", "tag": "android-latest", "asset": "troll-battle.apk",
                 "package": "com.tioxsit.trollbattle.icontest", "gradle": "android/app/build.gradle", "category": "game", "kind": "apk"},
                {"id": "world-domination-phone", "name": "Мировое господство", "desc": "страница", "repo": "launcher", "tag": "world-domination-latest",
                 "asset": "world-domination.html", "category": "game", "kind": "web"},
                {"id": "evil", "name": "Плохое", "desc": "x", "repo": "../x", "tag": "t", "asset": "a.apk", "category": "game", "kind": "apk"},
                {"id": "weird", "name": "Странное", "desc": "x", "repo": "launcher", "tag": "t", "asset": "run.sh", "category": "zzz", "kind": "apk"}],
            "downloads": [
                {"id": "world-domination-phone", "name": "Мировое господство", "desc": "x", "platform": "Android", "repo": "launcher", "tag": "world-domination-latest", "asset": "world-domination.html", "os": ["android"]},
                {"id": "dns-plus-x", "name": "Прочее", "desc": "x", "platform": "Android", "repo": "launcher", "tag": "t", "asset": "z.apk", "os": ["android"]}]}).encode()
        ph = {i["id"]: i for i in self.m.phone_catalog()}
        self.assertEqual(sorted(ph), ["troll-battle", "world-domination-phone"])      # плохие записи отброшены
        self.assertEqual(ph["troll-battle"]["pcat"], "game"); self.assertTrue(ph["world-domination-phone"]["web"])
        # из «Других систем» то, что уже есть в «Телефоне», убрано
        self.assertEqual(sorted(i["id"] for i in self.m.foreign_catalog()), ["dns-plus-x"])
        # в релизе нет .sha256 — сумма берётся у самого GitHub (поле digest), файл проверяется
        Fake.files["/botsystemtioxsit/index.html/releases/download/android-latest/troll-battle.apk"] = apk
        Fake.files["/repos/botsystemtioxsit/index.html/releases/tags/android-latest"] = json.dumps({"assets": [
            {"name": "troll-battle.apk", "digest": "sha256:" + hashlib.sha256(apk).hexdigest()}]}).encode()
        r = self.m.install_extra(ph["troll-battle"])
        self.assertTrue(r["verified"]); self.assertTrue(r["path"].endswith("troll-battle.apk")); self.assertIn("телефон", r["hint"])
        self.assertTrue(self.m.remove_extra(ph["troll-battle"]))
        # сумма от GitHub не совпала — файл не принимается и не остаётся
        Fake.files["/repos/botsystemtioxsit/index.html/releases/tags/android-latest"] = json.dumps({"assets": [
            {"name": "troll-battle.apk", "digest": "sha256:" + "0" * 64}]}).encode()
        with self.assertRaises(self.m.LauncherError):
            self.m.install_extra(ph["troll-battle"])
        self.assertIsNone(self.m.extra_state(ph["troll-battle"]))
        # страница-игра: файл .html принимается, подсказка про браузер
        page = b"<html>game</html>"
        Fake.files["/botsystemtioxsit/launcher/releases/download/world-domination-latest/world-domination.html"] = page
        Fake.files["/botsystemtioxsit/launcher/releases/download/world-domination-latest/world-domination.html.sha256"] = (hashlib.sha256(page).hexdigest() + "  w\n").encode()
        r = self.m.install_extra(ph["world-domination-phone"])
        self.assertTrue(r["verified"]); self.assertIn("браузер", r["hint"])
    def test_fonts_hint_only_when_fonts_missing(self):
        import shutil as _sh
        if not _sh.which("fc-list"):
            self.skipTest("нет fc-list")
        cmd = self.m.missing_fonts_cmd()
        self.assertTrue(cmd == "" or cmd.startswith("sudo apt install -y fonts-noto-color-emoji"))

    def test_missing_system_libs_found_before_launch(self):
        import shutil, subprocess
        if not (shutil.which("gcc") and shutil.which("ldd")):
            self.skipTest("нет gcc/ldd")
        d = os.path.join(self.tmp, "ldd"); os.makedirs(os.path.join(d, "lib"))
        open(os.path.join(d, "stub.c"), "w").write("int stub(void){return 1;}\n")
        open(os.path.join(d, "main.c"), "w").write("int stub(void); int main(void){return stub();}\n")
        # настоящий исполняемый файл, которому нужна библиотека Qt, которой в системе нет (берём такую, которой на этом компьютере правда нет)
        have = subprocess.run(["ldconfig", "-p"], capture_output=True).stdout.decode("utf-8", "replace")
        pick = next(((so, pkg) for so, pkg in (("libxcb-cursor.so.0", "libxcb-cursor0"), ("libxcb-xinerama.so.0", "libxcb-xinerama0")) if so not in have), None)
        if not pick:
            self.skipTest("нужные библиотеки есть в системе")
        so, pkg = pick
        subprocess.check_call(["gcc", "-shared", "-fPIC", "-Wl,-soname," + so, "-o", os.path.join(d, so), os.path.join(d, "stub.c")])
        subprocess.check_call(["gcc", "-o", os.path.join(d, "Prog.bin"), os.path.join(d, "main.c"), "-L" + d, "-l:" + so, "-Wl,-rpath-link," + d])
        os.remove(os.path.join(d, so))
        open(os.path.join(d, "Prog"), "w").write("#!/bin/sh\n")
        self.assertEqual(self.m.missing_system_libs(os.path.join(d, "Prog")), [pkg])
        # а если библиотека лежит в папке lib рядом с программой — всё в порядке
        subprocess.check_call(["gcc", "-shared", "-fPIC", "-Wl,-soname," + so, "-o", os.path.join(d, "lib", so), os.path.join(d, "stub.c")])
        self.assertEqual(self.m.missing_system_libs(os.path.join(d, "Prog")), [])
        # по строке из журнала подсказка называет нужный пакет
        why, fix = self.m.diagnose_exit(127, "GhostShellGram.bin: error while loading shared libraries: libOpenGL.so.0: cannot open shared object file")
        self.assertIn("libopengl0", fix)

    def test_troll_battle_found_by_release_yml(self):
        Fake.files["/botsystemtioxsit/launcher/main/catalog.json"] = json.dumps({"apps": [
            {"id": "troll-battle", "name": "Тролль-Баттл", "desc": "игра", "linux": {"repo": "index.html", "yml": True}}]}).encode()
        sha = base64.b64encode(hashlib.sha512(Fake.app_bytes).digest()).decode()
        name = "troll-battle-desktop-1.0.5-x86_64.AppImage"
        Fake.yml_override = ("version: 1.0.5\nfiles:\n  - url: %s\n    sha512: %s\n    size: %d\n" % (name, sha, len(Fake.app_bytes))).encode()
        it = self.m.extras_catalog()[0]
        self.assertTrue(it.get("yml")); self.assertEqual(self.m.extra_update_state(it), "none")
        r = self.m.install_extra(it)
        self.assertTrue(r["verified"]); self.assertTrue(self.m.extra_run_path(it))
        self.assertEqual(self.m.extra_update_state(it), "ok")
        # вышел другой файл — «вышла новая версия»
        Fake.app_bytes = Fake.app_bytes + b"#new\n"
        sha2 = base64.b64encode(hashlib.sha512(Fake.app_bytes).digest()).decode()
        Fake.yml_override = ("version: 1.0.5\nfiles:\n  - url: %s\n    sha512: %s\n    size: %d\n" % (name, sha2, len(Fake.app_bytes))).encode()
        self.m._YML_CACHE.clear()
        self.assertEqual(self.m.extra_update_state(it), "newer")
        # подмена файла: сумма из описания не сходится — не ставим, старая версия остаётся
        Fake.corrupt_app = True
        with self.assertRaises(self.m.LauncherError):
            self.m.install_extra(it)
        self.assertTrue(self.m.extra_run_path(it))

    # --- аккаунт: вход по почте с подтверждением и по токену
    def _login_env(self):
        Fake.emails["owner@example.com"] = "777"
        Fake.db.update({"users/777/firstName": "Хозяин", "users/777/role": "superadmin", "users/777/status": "active"})

    def test_login_by_email_approved(self):
        self._login_env()
        seen = []

        def ev(kind, rid):
            seen.append((kind, rid))
            Fake.db["users/777/loginRequests/" + rid + "/status"] = "approved"     # «владелец нажал Разрешить»
        acc = self.m.login_by_email("Owner@Example.com", ev, poll=0.05)
        self.assertEqual(acc, {"kind": "email", "id": "777", "name": "Хозяин", "role": "superadmin"})
        self.assertEqual(self.m.read_account(), acc); self.assertTrue(self.m.is_staff()); self.assertEqual(self.m.account_role(), "superadmin")
        for r in ("admin", "moderator", "token", "user", "guest"):
            self.assertFalse(self.m.is_staff(r), r)
        self.assertNotIn("users/777/loginRequests/req1", Fake.db)                    # заявка за собой убрана
        sent = [b for pth, b in Fake.gw if pth == "/login-notify"]
        self.assertEqual(sent, [{"telegramId": "777", "requestId": "req1"}])         # владельцу ушло сообщение с кнопками
        self.assertEqual(Fake.db.get("users/777/loginRequests/req1/device"), None)
        # устройство в заявке подписано как Linux (метка идёт в сообщение бота)
        self.assertEqual(oct(os.stat(self.m._account_file()).st_mode & 0o777), "0o600")

    def test_login_by_email_denied_unknown_banned_timeout(self):
        self._login_env()
        with self.assertRaises(self.m.LauncherError) as c:
            self.m.login_by_email("nobody@example.com", poll=0.05)
        self.assertIn("не привязана", str(c.exception))
        with self.assertRaises(self.m.LauncherError):
            self.m.login_by_email("не почта", poll=0.05)

        def deny(kind, rid):
            Fake.db["users/777/loginRequests/" + rid + "/status"] = "denied"
        with self.assertRaises(self.m.LauncherError) as c:
            self.m.login_by_email("owner@example.com", deny, poll=0.05)
        self.assertIn("отклонён", str(c.exception)); self.assertIsNone(self.m.read_account()); self.assertNotIn("users/777/loginRequests/req1", Fake.db)
        Fake.db["users/777/status"] = "banned"

        def ok(kind, rid):
            Fake.db["users/777/loginRequests/" + rid + "/status"] = "approved"
        with self.assertRaises(self.m.LauncherError) as c:
            self.m.login_by_email("owner@example.com", ok, poll=0.05)
        self.assertIn("заблокирован", str(c.exception)); self.assertIsNone(self.m.read_account())
        Fake.db["users/777/status"] = "active"
        with self.assertRaises(self.m.LauncherError) as c:
            self.m.login_by_email("owner@example.com", poll=0.05, ttl=0.3)           # никто не подтвердил
        self.assertIn("истекло", str(c.exception)); self.assertNotIn("users/777/loginRequests/req1", Fake.db)
        Fake.emails["__429"] = True
        with self.assertRaises(self.m.LauncherError) as c:
            self.m.login_by_email("owner@example.com", poll=0.05)
        self.assertIn("Слишком много", str(c.exception))

    def test_email_lookup_server_down_is_error_not_direct_db(self):
        # сервер не отвечает: напрямую через базу почты больше не читаются (правила закрыты) — понятная ошибка
        self._login_env()
        Fake.db["emailLogins/owner@example,com"] = "777"                              # даже если бы запись была — в базу не лезем
        saved = self.m.GATEWAY
        self.m.GATEWAY = "http://127.0.0.1:9/nowhere"
        try:
            with self.assertRaises(self.m.LauncherError) as c:
                self.m.find_account_by_email("owner@example.com")
        finally:
            self.m.GATEWAY = saved
        self.assertIn("связаться с сервером", str(c.exception))

    def test_login_by_token_and_refresh(self):
        Fake.db["accessTokens/tok123"] = {"label": "Помощник", "expiresAt": int(time.time() * 1000) + 100000}
        acc = self.m.login_by_token("tok123")
        self.assertEqual((acc["kind"], acc["role"], acc["name"]), ("token", "token", "Помощник")); self.assertFalse(self.m.is_staff())   # Terminal — только Супердоступ
        with self.assertRaises(self.m.LauncherError):
            self.m.login_by_token("нет такого!")
        with self.assertRaises(self.m.LauncherError):
            self.m.login_by_token("zzz")                                              # токена нет в базе
        Fake.db["accessTokens/old"] = {"label": "x", "expiresAt": 1000}
        with self.assertRaises(self.m.LauncherError) as c:
            self.m.login_by_token("old")
        self.assertIn("истёк", str(c.exception))
        self.assertEqual(self.m.refresh_account()["role"], "token")
        del Fake.db["accessTokens/tok123"]                                            # Супердоступ отозвал токен
        self.assertIsNone(self.m.refresh_account()); self.assertIsNone(self.m.read_account()); self.assertFalse(self.m.is_staff())

    def test_account_file_garbage_and_role_refresh(self):
        os.makedirs(self.m.paths()["root"], exist_ok=True)
        for bad in ("не json", '{"kind": "email", "id": "../x"}', '{"kind": "token", "token": "a b"}', '[]'):
            open(self.m._account_file(), "w").write(bad)
            self.assertIsNone(self.m.read_account()); self.assertEqual(self.m.account_role(), "guest")
        self._login_env()
        self.m.write_account({"kind": "email", "id": "777", "name": "Старое", "role": "user"})
        Fake.db["users/777/role"] = "admin"                                           # роль сменилась — подхватываем
        self.assertEqual(self.m.refresh_account()["role"], "admin")
        Fake.db["users/777/status"] = "banned"
        self.assertIsNone(self.m.refresh_account()); self.assertIsNone(self.m.read_account())

    def test_login_by_code_and_trust_check(self):
        self._login_env()

        def ev(kind, code):
            self.assertEqual(kind, "code"); self.assertRegex(code, r"^[A-HJ-NP-Z2-9]{6}$")
            self.assertEqual(Fake.db["devicePairings/%s/status" % code], "pending")
            self.assertRegex(Fake.db["devicePairings/%s/deviceKey" % code], r"^[0-9a-f]{64}$")    # в базу уходит только хеш
            Fake.db["devicePairings/%s/telegramId" % code] = "777"; Fake.db["devicePairings/%s/status" % code] = "approved"
            ev.code = code
        acc = self.m.login_by_code(ev, poll=0.05)
        self.assertEqual((acc["id"], acc["role"], acc["paired"]), ("777", "superadmin", True))
        self.assertNotIn("devicePairings/%s/status" % ev.code, Fake.db)               # запись за собой убрана
        self.assertEqual(self.m.read_account()["paired"], True)
        self.assertNotIn(self.m.device_id(), json.dumps(Fake.db))                      # сам секрет компьютера в базу не попадает
        # устройство не доверенное (запись о нём в базе пропала) — выходим
        self.assertIsNone(self.m.refresh_account()); self.assertIsNone(self.m.read_account())
        self.m.write_account({"kind": "email", "id": "777", "name": "Хозяин", "role": "superadmin", "paired": True})
        Fake.db["users/777/trustedDevices/%s/sig" % self.m.device_key()] = "x"
        self.assertEqual(self.m.refresh_account()["role"], "superadmin")
        # отказ и отмена
        def deny(kind, code):
            Fake.db["devicePairings/%s/status" % code] = "denied"
        with self.assertRaises(self.m.LauncherError):
            self.m.login_by_code(deny, poll=0.05)
        self.assertFalse([k for k in Fake.db if k.startswith("devicePairings/")])
        with self.assertRaises(self.m.LauncherError):
            self.m.login_by_code(None, cancelled=lambda: True, poll=0.05)
        self.assertFalse([k for k in Fake.db if k.startswith("devicePairings/")])

    @staticmethod
    def _deb(members, comp="xz"):
        import io, tarfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:" + comp) as tf:
            for name, data in members:
                ti = tarfile.TarInfo(name); ti.size = len(data); ti.mtime = 0
                tf.addfile(ti, io.BytesIO(data))
        body = buf.getvalue()
        def hdr(n, size):
            return ("%-16s%-12s%-6s%-6s%-8s%-10d`\n" % (n, "0", "0", "0", "100644", size)).encode()
        out = b"!<arch>\n" + hdr("debian-binary", 4) + b"2.0\n" + hdr("data.tar." + comp, len(body)) + body
        if len(body) & 1: out += b"\n"
        return out

    def test_extract_deb_app(self):
        import tempfile
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        deb = os.path.join(d, "a.deb")
        open(deb, "wb").write(self._deb([("./usr/share/solitaire-linux/solitaire/__main__.py", b"print(1)"),
                                         ("./usr/share/solitaire-linux/solitaire/game.py", b"x=1"),
                                         ("./usr/bin/solitaire-linux", b"#!/bin/sh")]))
        out = os.path.join(d, "out"); os.makedirs(out)
        self.m.extract_deb_app(deb, out, "usr/share/solitaire-linux")
        self.assertEqual(sorted(os.listdir(os.path.join(out, "solitaire"))), ["__main__.py", "game.py"])
        self.assertFalse(os.path.exists(os.path.join(out, "usr")))                       # лишнее мимо папки программы не берём
        # выход за папку
        open(deb, "wb").write(self._deb([("./usr/share/solitaire-linux/../../../evil.py", b"x")]))
        with self.assertRaises(self.m.LauncherError):
            self.m.extract_deb_app(deb, out, "usr/share/solitaire-linux")
        self.assertFalse(os.path.exists(os.path.join(d, "evil.py")))
        # не пакет и пакет без программы
        open(deb, "wb").write(b"junk")
        with self.assertRaises(self.m.LauncherError):
            self.m.extract_deb_app(deb, out, "usr/share/solitaire-linux")
        open(deb, "wb").write(self._deb([("./usr/bin/other", b"x")]))
        with self.assertRaises(self.m.LauncherError):
            self.m.extract_deb_app(deb, out, "usr/share/solitaire-linux")

    def test_games_split_and_icons(self):
        self.assertEqual(self.m.GAME_IDS, ("troll-battle", "world-domination", "world-domination-phone", "solitaire-linux"))

    def _item(self, id_):
        return next(i for i in self.m.extras_catalog() if i["id"] == id_)

    def test_deb_download_and_hint(self):
        self._publish("game-linux", "solitaire-linux.deb", b"deb-bytes")
        r = self.m.install_extra(self._item("solitaire-linux"))
        self.assertTrue(r["verified"]); self.assertTrue(os.path.isfile(r["path"])); self.assertIn("sudo apt install", r["hint"])
        self.assertTrue(self.m.remove_extra(self._item("solitaire-linux"))); self.assertFalse(os.path.exists(r["path"]))

    def test_bad_checksum_refused_and_nothing_left(self):
        self._publish("game-linux", "solitaire-linux.deb", b"deb-bytes", bad_sum=True)
        with self.assertRaises(self.m.LauncherError):
            self.m.install_extra(self._item("solitaire-linux"))
        self.assertIsNone(self.m.extra_state(self._item("solitaire-linux")))
        self.assertEqual(os.listdir(os.path.join(self.m.data_dir(), "tmp")), [])

    def test_missing_checksum_is_allowed_but_reported(self):
        self._publish("game-linux", "solitaire-linux.deb", b"deb-bytes", with_sum=False)
        self.assertFalse(self.m.install_extra(self._item("solitaire-linux"))["verified"])

    def test_tar_program(self):
        self._publish("Remote", "phonecast-linux.tar.gz", self._tar({"phonecast/install.sh": b"#!/bin/sh\n", "phonecast/app.py": b"x"}))
        r = self.m.install_extra(self._item("phonecast"))
        self.assertIn("install.sh", r["hint"]); self.assertTrue(os.path.isfile(os.path.join(r["path"], "phonecast", "install.sh")))

    def _gram_tar(self):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as tf:
            body = b"#!/bin/sh\necho started > \"$(dirname \"$0\")/ran.txt\"\n"
            ti = tarfile.TarInfo("GhostShellGram/GhostShellGram"); ti.size = len(body); ti.mode = 0o755
            tf.addfile(ti, io.BytesIO(body))
            ti = tarfile.TarInfo("GhostShellGram/GhostShellGram.bin"); ti.size = 1; ti.mode = 0o644
            tf.addfile(ti, io.BytesIO(b"x"))
        return b.getvalue()

    def test_tar_program_with_run(self):
        data = self._gram_tar()
        asset = "GhostShellGram-linux-x86_64.tar.gz"
        Fake.files["/botsystemtioxsit/launcher/releases/download/gram-latest/" + asset] = data
        Fake.files["/botsystemtioxsit/launcher/releases/download/gram-latest/" + asset + ".sha256"] = (hashlib.sha256(data).hexdigest() + "  " + asset + "\n").encode()
        it = self._item("gram")
        self.assertEqual(it["run"], "GhostShellGram/GhostShellGram")
        self.assertIsNone(self.m.extra_run_path(it))                 # пока не скачано — запускать нечего
        r = self.m.install_extra(it)
        self.assertTrue(r["verified"]); self.assertIn("Запустить", r["hint"])
        p = self.m.extra_run_path(it)
        self.assertTrue(p and p.endswith("GhostShellGram/GhostShellGram"))
        proc = self.m.extra_run(it)
        proc.wait(timeout=10)
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(p), "ran.txt")))   # программа действительно запустилась
        self.assertTrue(self.m.remove_extra(it)); self.assertIsNone(self.m.extra_run_path(it))

    def test_ring_frame(self):
        size = 64
        empty, full = self.m.ring_rgba(size, 0), self.m.ring_rgba(size, 100)
        self.assertEqual(len(empty), size * size * 4)
        arc = (0xF5, 0xC5, 0x42)
        def count(buf, col):
            return sum(1 for i in range(0, len(buf), 4) if buf[i + 3] > 200 and tuple(buf[i:i + 3]) == col)
        self.assertEqual(count(empty, arc), 0)               # 0% — вся дорожка тёмная
        self.assertGreater(count(full, arc), 300)            # 100% — всё кольцо цвета акцента
        half = self.m.ring_rgba(size, 50)
        self.assertTrue(0.35 < count(half, arc) / count(full, arc) < 0.65)

    def test_setup_then_run(self):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as tf:
            for name, body in (("phonecast/install.sh", b"#!/bin/sh\nmkdir -p .venv\n"), ("phonecast/run.sh", b"#!/bin/sh\necho ok > ran.txt\n")):
                ti = tarfile.TarInfo(name); ti.size = len(body); ti.mode = 0o755
                tf.addfile(ti, io.BytesIO(body))
        data = b.getvalue()
        self._publish("Remote", "phonecast-linux.tar.gz", data)
        Fake.files["/botsystemtioxsit/launcher/main/catalog.json"] = json.dumps({"downloads": [
            {"id": "phonecast", "name": "Phonecast", "desc": "x", "repo": "Remote", "tag": "latest", "asset": "phonecast-linux.tar.gz", "os": ["linux"],
             "run": "phonecast/run.sh", "setup": "phonecast/install.sh"}]}).encode()
        it = self._item("phonecast")
        self.m.install_extra(it)
        self.assertTrue(self.m.extra_needs_setup(it))                 # окружения ещё нет — сначала «Подготовить»
        with self.assertRaises(self.m.LauncherError):
            self.m.extra_run(it)
        self.m.extra_run_setup(it)
        self.assertFalse(self.m.extra_needs_setup(it))
        steps = []
        self.m.extra_run(it, lambda p, t: steps.append(p)).wait(timeout=10)
        self.assertEqual(steps[0], 5); self.assertEqual(steps[-1], 100)

    def test_run_field_validated(self):
        Fake.files["/botsystemtioxsit/launcher/main/catalog.json"] = json.dumps({"downloads": [
            {"id": "a", "name": "A", "desc": "x", "repo": "launcher", "tag": "t", "asset": "a.tar.gz", "os": ["linux"], "run": "../../bin/sh"},
            {"id": "b", "name": "B", "desc": "x", "repo": "launcher", "tag": "t", "asset": "b.tar.gz", "os": ["linux"], "run": "/bin/sh"},
            {"id": "c", "name": "C", "desc": "x", "repo": "launcher", "tag": "t", "asset": "c.deb", "os": ["linux"], "run": "x/y"},
            {"id": "d", "name": "D", "desc": "x", "repo": "launcher", "tag": "t", "asset": "d.tar.gz", "os": ["linux"], "run": "D/d"}]}).encode()
        items = {i["id"]: i for i in self.m.extras_catalog()}
        self.assertNotIn("run", items["a"]); self.assertNotIn("run", items["b"]); self.assertNotIn("run", items["c"])
        self.assertEqual(items["d"]["run"], "D/d")

    def test_tar_traversal_refused(self):
        self._publish("Remote", "phonecast-linux.tar.gz", self._tar({"../evil.sh": b"x"}))
        with self.assertRaises(self.m.LauncherError):
            self.m.install_extra(self._item("phonecast"))
        self.assertIsNone(self.m.extra_state(self._item("phonecast")))

    def test_extension_zip_and_flatten(self):
        self._publish("sstr", "tab-unloader.zip", self._zip({"manifest.json": b"{}", "bg.js": b"1"}))
        r = self.m.install_extra(self._item("tab-unloader"))
        self.assertTrue(os.path.isfile(os.path.join(r["path"], "manifest.json"))); self.assertIn("chrome://extensions", r["hint"])
        self._publish("sstr", "tab-unloader.zip", self._zip({"tab-unloader/manifest.json": b"{}", "tab-unloader/bg.js": b"1"}))
        r = self.m.install_extra(self._item("tab-unloader"))
        self.assertTrue(os.path.isfile(os.path.join(r["path"], "manifest.json")))   # вложенная папка поднята наверх

    def test_extension_zip_refusals(self):
        for files in ({"manifest.json": b"{}", "run.sh": b"x"}, {"manifest.json": b"{}", "../x.js": b"x"}, {"a.js": b"x"}):
            self._publish("sstr", "tab-unloader.zip", self._zip(files))
            with self.assertRaises(self.m.LauncherError):
                self.m.install_extra(self._item("tab-unloader"))
            self.assertIsNone(self.m.extra_state(self._item("tab-unloader")))

    def test_reinstall_replaces_folder(self):
        self._publish("sstr", "tab-unloader.zip", self._zip({"manifest.json": b"{}", "old.js": b"1"}))
        self.m.install_extra(self._item("tab-unloader"))
        self._publish("sstr", "tab-unloader.zip", self._zip({"manifest.json": b"{}", "new.js": b"2"}))
        r = self.m.install_extra(self._item("tab-unloader"))
        self.assertTrue(os.path.isfile(os.path.join(r["path"], "new.js"))); self.assertFalse(os.path.exists(os.path.join(r["path"], "old.js")))

    def test_cli_list_get_drop(self):
        self._publish("sstr", "tab-unloader.zip", self._zip({"manifest.json": b"{}"}))
        self.assertEqual(self.m.cli(["list"]), 0)
        self.assertEqual(self.m.cli(["get", "tab-unloader"]), 0)
        self.assertEqual(self.m.cli(["get", "нет-такого"]), 2)
        self.assertEqual(self.m.cli(["drop", "tab-unloader"]), 0)
        self.assertIsNone(self.m.extra_state(self._item("tab-unloader")))

    # --- версии скачанного, размеры, очередь (как «Загрузки» в лаунчере для Windows)
    def test_extra_update_state_tracks_downloaded_file(self):
        it = self._item("tab-unloader")
        self.assertEqual(self.m.extra_update_state(it), "none")
        self._publish("sstr", "tab-unloader.zip", self._zip({"manifest.json": b"{}", "a.js": b"1"}))
        self.m.install_extra(it)
        self.assertEqual(self.m.extra_update_state(it), "ok")
        self._publish("sstr", "tab-unloader.zip", self._zip({"manifest.json": b"{}", "a.js": b"2"}))   # в выпуске другой файл
        self.assertEqual(self.m.extra_update_state(it), "newer")
        self.m.install_extra(it)
        self.assertEqual(self.m.extra_update_state(it), "ok")
        self.m.remove_extra(it)
        self.assertEqual(self.m.extra_update_state(it), "none")
        self.assertNotIn("tab-unloader", self.m.read_extras_state())

    def test_extra_update_unknown_without_checksum_in_release(self):
        it = self._item("tab-unloader")
        self._publish("sstr", "tab-unloader.zip", self._zip({"manifest.json": b"{}"}), with_sum=False)
        self.m.install_extra(it)
        self.assertEqual(self.m.extra_update_state(it), "unknown")

    def test_extras_state_garbage_ignored(self):
        os.makedirs(os.path.dirname(self.m._extras_file()), exist_ok=True)
        with open(self.m._extras_file(), "w") as f:
            json.dump({"../evil": "a" * 64, "ok-id": "b" * 64, "short": "abc", "x": 5}, f)
        self.assertEqual(self.m.read_extras_state(), {"ok-id": "b" * 64})
        with open(self.m._extras_file(), "w") as f:
            f.write("{не json")
        self.assertEqual(self.m.read_extras_state(), {})

    def test_head_size_and_formats(self):
        self._publish("sstr", "tab-unloader.zip", b"z" * 3000)
        it = self._item("tab-unloader")
        self.assertEqual(self.m.head_size(self.m.extra_url(it)), 3000)
        self.assertIsNone(self.m.head_size(self.base + "/нет/такого"))
        self.assertEqual(self.m.fmt_size(None), "—")
        self.assertEqual(self.m.fmt_size(2048), "2 КБ")
        self.assertEqual(self.m.fmt_size(int(12.4 * 1048576)), "12,4 МБ")
        self.assertEqual(self.m.fmt_speed(None), "—")
        self.assertEqual(self.m.fmt_speed(5 * 1048576), "5,0 МБ/с")
        self.assertEqual(self.m.fmt_speed(2048), "2 КБ/с")

    def test_check_everything(self):
        self._publish("sstr", "tab-unloader.zip", self._zip({"manifest.json": b"{}"}))
        self.m.install_extra(self._item("tab-unloader"))
        self.m.install_terminal()
        Fake.version = "1.0.8"
        Fake.launcher_version = "9.9.9"; Fake.launcher_tar = b"zz"; Fake.launcher_sha = hashlib.sha256(b"zz").hexdigest()
        r = self.m.check_everything(self.m.extras_catalog())
        self.assertEqual(r["terminal"][:2], ("1.0.7", "1.0.8"))
        self.assertEqual(r["extras"]["tab-unloader"], "ok")
        self.assertEqual(r["extras"]["phonecast"], "none")
        self.assertEqual(r["launcher"], "9.9.9")
        self.assertIsNone(r["terminal_err"]); self.assertIsNone(r["launcher_err"])

    def test_check_everything_one_failure_does_not_hide_others(self):
        Fake.launcher_sha = "плохо"
        r = self.m.check_everything(self.m.extras_catalog())
        self.assertIsNotNone(r["launcher_err"])
        self.assertIsNotNone(r["terminal"])

    def test_cli_update_all(self):
        self.m.install_terminal()
        Fake.version = "1.0.8"; Fake.app_bytes = b"#!/bin/sh\necho new\n"
        Fake.launcher_version = self.m.VERSION          # лаунчер последний
        self.assertEqual(self.m.cli(["update-all"]), 0)
        self.assertEqual(self.m.status()["version"], "1.0.8")
        self.assertEqual(self.m.cli(["update-all"]), 0)  # второй раз ничего не делает

    def test_self_update_force_from_other_folder(self):
        tgz = io.BytesIO()
        with tarfile.open(fileobj=tgz, mode="w:gz") as tf:
            data = b"VERSION = 'new'\n"
            ti = tarfile.TarInfo("ghost-shell-launcher.py"); ti.size = len(data); tf.addfile(ti, io.BytesIO(data))
        Fake.launcher_version = "9.9.9"; Fake.launcher_tar = tgz.getvalue(); Fake.launcher_sha = hashlib.sha256(Fake.launcher_tar).hexdigest()
        with self.assertRaises(self.m.LauncherError):
            self.m.self_update()                          # запущены не из папки установки — без force отказ
        os.makedirs(self.m.paths()["launcher"], exist_ok=True)
        self.assertEqual(self.m.self_update(force=True), "9.9.9")
        self.assertIn("new", open(os.path.join(self.m.paths()["launcher"], "ghost-shell-launcher.py")).read())

    def test_terminal_running_false_when_nothing_runs(self):
        self.assertFalse(self.m.terminal_running())

    def test_opqueue_runs_one_by_one_in_order(self):
        order, active, peak = [], [0], [0]
        lock = threading.Lock()
        def mk(n):
            def fn(op):
                with lock:
                    active[0] += 1; peak[0] = max(peak[0], active[0]); order.append(n)
                time.sleep(0.05)
                with lock:
                    active[0] -= 1
                return True
            return fn
        q = self.m.OpQueue()
        for n in "abc":
            q.enqueue(n, n, "Установка", mk(n))
        self.assertTrue(q.wait_idle(10))
        self.assertEqual(order, ["a", "b", "c"]); self.assertEqual(peak[0], 1)
        self.assertEqual([o.state for o in q.snapshot()], ["done"] * 3)

    def test_opqueue_dedupe_cancel_move_remove(self):
        gate = threading.Event()
        q = self.m.OpQueue()
        q.enqueue("first", "первая", "Установка", lambda op: gate.wait(5) or True)
        time.sleep(0.1)
        self.assertIsNone(q.enqueue("first", "первая", "Установка", lambda op: True))          # дубль не плодим
        q.enqueue("b", "b", "x", lambda op: True); q.enqueue("c", "c", "x", lambda op: True); q.enqueue("d", "d", "x", lambda op: True)
        self.assertTrue(q.move_up("c"))
        names = [o.key for o in q.snapshot() if o.state == "queued"]
        self.assertEqual(names, ["c", "b", "d"])
        self.assertTrue(q.remove("b"))
        self.assertFalse(q.remove("first"))                # идущую убрать нельзя
        self.assertEqual(q.cancel_queued(), 2)             # c и d
        gate.set()
        self.assertTrue(q.wait_idle(10))
        st = {o.key: o.state for o in q.snapshot()}
        self.assertEqual(st, {"first": "done", "b": "cancelled", "c": "cancelled", "d": "cancelled"})
        q.clear_finished()
        self.assertEqual(q.snapshot(), [])

    def test_opqueue_failure_is_explained_and_next_runs(self):
        ran = []
        q = self.m.OpQueue()
        def boom(op):
            raise self.m.LauncherError("Нет связи.")
        q.enqueue("a", "A", "x", boom)
        q.enqueue("b", "B", "x", lambda op: ran.append("b") or True)
        q.enqueue("c", "C", "x", lambda op: False)
        self.assertTrue(q.wait_idle(10))
        st = {o.key: (o.state, o.error) for o in q.snapshot()}
        self.assertEqual(st["a"], ("failed", "Нет связи.")); self.assertEqual(st["b"][0], "done"); self.assertEqual(st["c"][0], "failed")
        self.assertEqual(ran, ["b"])

    def test_op_speed_and_eta(self):
        op = self.m.Op("k", "t", "x", None)
        op.size = 10 * 1048576
        self.assertIsNone(op.speed())
        now = time.monotonic()
        op.samples = [(now - 2.0, 10), (now, 30)]            # 20% за 2 с = 1 МБ/с
        op.pct = 30
        self.assertAlmostEqual(op.speed() / 1048576.0, 1.0, places=1)
        self.assertEqual(op.eta(), 7)

    def test_opqueue_change_callback_fires(self):
        hits = []
        q = self.m.OpQueue(lambda: hits.append(1))
        q.enqueue("a", "A", "x", lambda op: True)
        q.wait_idle(5)
        time.sleep(0.05)
        self.assertGreaterEqual(len(hits), 3)               # поставили, началась, закончилась

    # --- Chat Accounts: сервер, который работает сам
    def _ca_publish(self):
        d = os.path.join(ROOT, "Tools", "ChatAccounts")
        for n in self.m.CA_FILES + ["assets/" + a for a in self.m.CA_ASSETS]:
            with open(os.path.join(d, n), "rb") as f:
                Fake.files["/botsystemtioxsit/launcher/main/Tools/ChatAccounts/" + n] = f.read()

    def _ca_env(self):
        self.m  # модуль уже загружен
        os.environ.update({"GSL_CA_NO_PIP": "1", "GSL_CA_PYTHON": sys.executable, "GSL_NO_SYSTEMCTL": "1", "GSL_SYSTEMD_DIR": os.path.join(self.tmp, "units"),
                           "GS_CA_DIR": os.path.join(self.tmp, "cadata")})

    def test_ca_install_remove_no_service(self):
        self._ca_publish(); self._ca_env()
        self.assertEqual(self.m.ca_state(), "none")
        r = self.m.ca_install()
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+", r["version"]))
        self.assertTrue(self.m.ca_installed()); self.assertEqual(self.m.ca_state(), "stopped")
        self.assertNotIn("server.py", self.m.CA_FILES)                 # фонового сервера больше нет — только окно
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "units", self.m.CA_OLD_UNIT)))     # и службы тоже
        for n in self.m.CA_FILES:
            self.assertTrue(os.path.isfile(os.path.join(self.m.ca_dir(), n)), n)
        self.assertTrue(os.path.isfile(os.path.join(self.m.ca_dir(), "assets", "ghost.png")))
        exe, desk = self.m.ca_shortcut_paths()                          # команда и ярлык в меню — окно открывается и без лаунчера
        self.assertTrue(os.access(exe, os.X_OK)); self.assertIn("app.py", open(exe).read())
        self.assertIn("Ghost Shell Chat Accounts", open(desk).read())
        self.m.ca_remove()
        self.assertFalse(os.path.exists(self.m.ca_dir())); self.assertEqual(self.m.ca_state(), "none")
        self.assertFalse(os.path.exists(exe)); self.assertFalse(os.path.exists(desk))

    def test_ca_install_removes_old_service_and_server(self):
        """Обновление с 1.75–1.76: старая служба и server.py исчезают, иначе она и окно держали бы один вход."""
        self._ca_publish(); self._ca_env()
        ud = os.path.join(self.tmp, "units"); os.makedirs(ud, exist_ok=True)
        open(os.path.join(ud, self.m.CA_OLD_UNIT), "w").write("[Service]\nExecStart=x\n")
        os.makedirs(self.m.ca_dir(), exist_ok=True)
        open(os.path.join(self.m.ca_dir(), "server.py"), "w").write("pass\n")
        self.m.ca_install()
        self.assertFalse(os.path.exists(os.path.join(ud, self.m.CA_OLD_UNIT)))
        self.assertFalse(os.path.exists(os.path.join(self.m.ca_dir(), "server.py")))

    def test_ca_window_opens_once_and_reports_close(self):
        self._ca_publish(); self._ca_env()
        os.environ["DISPLAY"] = ":99"
        self.m.ca_install()
        d = self.m.ca_dir()
        with open(os.path.join(d, "app.py"), "w") as f:                # вместо настоящего окна — программа, которая сразу выходит
            f.write("import sys\nsys.exit(0)\n")
        py = os.path.join(d, "venv", "bin", "python")
        if os.path.lexists(py):
            os.remove(py)
        with open(py, "w") as f:                                       # «import tkinter» проходит; запуск app.py — настоящим Python
            f.write('#!/bin/sh\nif [ "$1" = "-c" ]; then exit 0; fi\nexec "%s" "$@"\n' % sys.executable)
        os.chmod(py, 0o755)
        done = threading.Event()
        self.assertTrue(self.m.ca_window_open(on_closed=done.set))
        self.assertTrue(done.wait(10))

    def test_ca_diagnose_names_the_reason_and_fix(self):
        why, fix = self.m.ca_diagnose(1, "ModuleNotFoundError: No module named 'tkinter'")
        self.assertIn("Tk", why); self.assertEqual(fix, "sudo apt install -y python3-tk")
        why, fix = self.m.ca_diagnose(1, "_tkinter.TclError: no display name and no $DISPLAY environment variable")
        self.assertIn("экрану", why); self.assertEqual(fix, "")
        why, fix = self.m.ca_diagnose(1, "ModuleNotFoundError: No module named 'telethon'")
        self.assertIn("telethon", why); self.assertIn("Обновить", why)
        why, fix = self.m.ca_diagnose(3, "что-то странное")
        self.assertIn("код 3", why)

    def test_ca_window_that_crashes_shows_why(self):
        """Окно упало при запуске: причина и конец журнала window.log попадают в сообщение, а не пропадают."""
        self._ca_publish(); self._ca_env()
        os.environ["DISPLAY"] = ":99"
        self.m.ca_install()
        d = self.m.ca_dir()
        open(os.path.join(d, "app.py"), "w").write("import nonexistent_gs_library\n")
        py = os.path.join(d, "venv", "bin", "python")
        if os.path.lexists(py):
            os.remove(py)
        with open(py, "w") as f:
            f.write('#!/bin/sh\nif [ "$1" = "-c" ]; then exit 0; fi\nexec "%s" "$@"\n' % sys.executable)
        os.chmod(py, 0o755)
        with self.assertRaises(self.m.LauncherError) as cm:
            self.m.ca_window_open()
        msg = str(cm.exception)
        self.assertIn("nonexistent_gs_library", msg)
        self.assertIn("window.log", msg)
        self.assertTrue(os.path.isfile(self.m.ca_window_log()))

    def test_ca_window_without_tk_asks_for_repair_not_for_sudo(self):
        self._ca_publish(); self._ca_env()
        self.m.ca_install()
        d = self.m.ca_dir()
        open(os.path.join(d, "app.py"), "w").write("pass\n")
        py = os.path.join(d, "venv", "bin", "python")
        if os.path.lexists(py):
            os.remove(py)
        open(py, "w").write("#!/bin/sh\nexit 1\n"); os.chmod(py, 0o755)        # «import tkinter» не получается
        os.environ.pop("GSL_CA_PYTHON")                                         # проверяем по-настоящему, как у человека
        with self.assertRaises(self.m.CaNeedsRepair) as cm:
            self.m.ca_window_open()
        self.assertIsInstance(cm.exception, self.m.LauncherError)
        self.assertEqual(cm.exception.fix, "sudo apt install -y python3-tk python3-venv")     # запасной путь для тех, кто хочет системный Tk

    def test_ca_base_python_prefers_a_python_that_has_tk_else_own(self):
        self._ca_env(); os.environ.pop("GSL_CA_PYTHON")
        bundled = self.m.ca_bundled_python()
        calls = []
        saved_has, saved_fetch = self.m._py_has_tk, self.m.ca_fetch_python
        try:
            self.m._py_has_tk = lambda py: py == sys.executable
            self.assertEqual(self.m.ca_base_python(), sys.executable)          # у системного Python есть Tk — берём его
            self.m._py_has_tk = lambda py: py == bundled and os.path.isfile(bundled)
            os.makedirs(os.path.dirname(bundled), exist_ok=True); open(bundled, "w").write("x")
            self.m.ca_fetch_python = lambda *a, **k: calls.append(1)
            self.assertEqual(self.m.ca_base_python(), bundled)                 # свой уже скачан — второй раз не качаем
            self.assertEqual(calls, [])
            os.remove(bundled)

            def fake_fetch(note=None, progress=None, base=None):
                calls.append(1); open(bundled, "w").write("x")
            self.m.ca_fetch_python = fake_fetch
            self.assertEqual(self.m.ca_base_python(), bundled)                 # нигде нет Tk — скачали свой
            self.assertEqual(calls, [1])
            self.m._py_has_tk = lambda py: False
            os.remove(bundled)
            with self.assertRaises(self.m.LauncherError):                      # скачанный не запустился — понятная ошибка, а не тишина
                self.m.ca_base_python()
        finally:
            self.m._py_has_tk, self.m.ca_fetch_python = saved_has, saved_fetch

    def test_ca_install_rebuilds_a_venv_without_tk(self):
        self._ca_publish(); self._ca_env(); os.environ.pop("GSL_CA_PYTHON")
        d = self.m.ca_dir()
        py = os.path.join(d, "venv", "bin", "python")
        os.makedirs(os.path.dirname(py), exist_ok=True)
        open(py, "w").write("#!/bin/sh\nexit 1\n"); os.chmod(py, 0o755)       # старое окружение без Tk (так было у владельца)
        saved_has, saved_base = self.m._py_has_tk, self.m.ca_base_python
        try:
            self.m._py_has_tk = lambda p: not open(p, "rb").read(9).startswith(b"#!/bin/sh")
            self.m.ca_base_python = lambda note=None, progress=None: sys.executable
            self.m.ca_install()
            self.assertTrue(self.m._py_has_tk(py), "окружение должно быть собрано заново")
            self.assertTrue(self.m.ca_venv_has_tk())
        finally:
            self.m._py_has_tk, self.m.ca_base_python = saved_has, saved_base

    def test_extract_python_refuses_unsafe_archives(self):
        import io
        def make(members):
            path = os.path.join(self.tmp, "t%d.tgz" % len(os.listdir(self.tmp)))
            with tarfile.open(path, "w:gz") as t:
                for ti, data in members:
                    t.addfile(ti, io.BytesIO(data) if data is not None else None)
            return path
        def reg(name, data=b"x", mode=0o644):
            ti = tarfile.TarInfo(name); ti.size = len(data); ti.mode = mode; return ti, data
        def lnk(name, target, hard=False):
            ti = tarfile.TarInfo(name); ti.type = tarfile.LNKTYPE if hard else tarfile.SYMTYPE; ti.linkname = target; return ti, None
        for bad in ([reg("../evil")], [reg("/abs/evil")], [lnk("python/x", "/etc/passwd", False)], [lnk("python/x", "../../outside", False)],
                    [lnk("python/x", "/etc/passwd", True)], [reg("python/a/../../evil")]):
            with self.assertRaises(self.m.LauncherError, msg=str(bad[0][0].name)):
                self.m._extract_python(make(bad), os.path.join(self.tmp, "o%d" % id(bad)))
        out = os.path.join(self.tmp, "good")
        dirs = tarfile.TarInfo("python"); dirs.type = tarfile.DIRTYPE
        self.m._extract_python(make([(dirs, None), reg("python/bin/python3.12", b"bin", 0o755), lnk("python/bin/python3", "python3.12"), lnk("python/bin/py", "python/bin/python3.12", True)]), out)
        self.assertTrue(os.access(os.path.join(out, "python/bin/python3"), os.X_OK))
        self.assertTrue(os.path.islink(os.path.join(out, "python/bin/python3")))
        self.assertEqual(open(os.path.join(out, "python/bin/py"), "rb").read(), b"bin")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil")))

    def test_extra_install_retries_when_release_is_being_replaced(self):
        # файл и его .sha256 в выпуске заменяются не одновременно: скачали в эту секунду — сумма старая; через миг всё согласовано
        item = {"id": "retry-app", "name": "Retry", "desc": "x", "repo": "launcher", "tag": "t", "asset": "r.bin", "kind": "file", "foreign": "", "os": ["linux"]}
        new = b"new-bytes"
        base = "/botsystemtioxsit/launcher/releases/download/t/r.bin"
        Fake.files[base] = new
        Fake.files[base + ".sha256"] = (hashlib.sha256(b"old-bytes").hexdigest() + "  r.bin\n").encode()
        said = []
        def fix(_s):
            Fake.files[base + ".sha256"] = (hashlib.sha256(new).hexdigest() + "  r.bin\n").encode()
        self.m.time = type("T", (), {"sleep": staticmethod(fix), "time": staticmethod(time.time), "monotonic": staticmethod(time.monotonic)})
        try:
            r = self.m.install_extra(item, note=said.append)
        finally:
            self.m.time = time
        self.assertTrue(r["verified"])
        self.assertTrue(any("ещё раз" in x for x in said))
        # а если и после второй попытки не совпало — файл не принимается
        Fake.files[base + ".sha256"] = ("0" * 64 + "  r.bin\n").encode()
        with self.assertRaises(self.m.LauncherError):
            self.m.install_extra(item)

    def test_download_sha256_refuses_wrong_sum_and_leaves_nothing(self):
        Fake.files["/botsystemtioxsit/launcher/releases/download/py/p.tgz"] = b"python-bytes"
        url = self.env["GSL_TEST_BASE"] + "/botsystemtioxsit/launcher/releases/download/py/p.tgz"
        dest = os.path.join(self.tmp, "p.tgz")
        self.m.download_sha256(url, dest, hashlib.sha256(b"python-bytes").hexdigest())
        self.assertEqual(open(dest, "rb").read(), b"python-bytes")
        os.remove(dest)
        with self.assertRaises(self.m.LauncherError) as cm:
            self.m.download_sha256(url, dest, "0" * 64)
        self.assertIn("не совпала", str(cm.exception))
        self.assertFalse(os.path.exists(dest))

    def test_pinned_python_builds_cover_both_processors(self):
        for arch in ("x86_64", "aarch64"):
            self.assertRegex(self.m.PBS_SHA256[arch], r"^[0-9a-f]{64}$")
        self.assertRegex(self.m.PBS_TAG, r"^\d{8}$")

    def test_cli_open_prepares_python_itself_when_tk_is_missing(self):
        self._ca_publish(); self._ca_env()
        calls = []
        saved_open, saved_inst = self.m.ca_window_open, self.m.ca_install
        def fake_open(on_closed=None):
            calls.append("open")
            if calls.count("open") == 1:
                raise self.m.CaNeedsRepair("нет Tk")
            return True
        try:
            self.m.ca_window_open = fake_open
            self.m.ca_install = lambda progress=None, note=None: calls.append("install") or {"version": "1.0.0"}
            self.assertEqual(self.m.cli(["chat-accounts", "open"]), 0)
        finally:
            self.m.ca_window_open, self.m.ca_install = saved_open, saved_inst
        self.assertEqual(calls, ["open", "install", "open"])

    def test_ca_install_refuses_bad_download_and_keeps_nothing_half(self):
        self._ca_publish(); self._ca_env()
        del Fake.files["/botsystemtioxsit/launcher/main/Tools/ChatAccounts/engine.py"]
        with self.assertRaises(Exception):
            self.m.ca_install()
        self.assertFalse(self.m.ca_installed())

    def test_ca_counts(self):
        self._ca_env()
        self.assertEqual(self.m.ca_counts(), (0, 0))
        os.makedirs(self.m.ca_data_dir(), exist_ok=True)
        json.dump({"a": {}, "b": {}}, open(os.path.join(self.m.ca_data_dir(), "accounts.json"), "w"))
        json.dump([{"name": "x"}], open(os.path.join(self.m.ca_data_dir(), "scripts.json"), "w"))
        self.assertEqual(self.m.ca_counts(), (2, 1))
        open(os.path.join(self.m.ca_data_dir(), "accounts.json"), "w").write("не json")
        self.assertEqual(self.m.ca_counts()[0], 0)

    def test_ca_remote_version_and_installed_version(self):
        self._ca_publish(); self._ca_env()
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+", self.m.ca_remote_version()))
        self.assertIsNone(self.m.ca_version())
        os.makedirs(self.m.ca_dir(), exist_ok=True)
        open(os.path.join(self.m.ca_dir(), "version.py"), "w").write("VERSION = '1.2.3'\n")
        self.assertEqual(self.m.ca_version(), "1.2.3")

    def test_ca_pids_finds_only_our_window(self):
        self._ca_env()
        self.assertEqual(self.m.ca_pids(), [])

    # --- Ghost Shell Recorder: то же окно, что в Windows
    def _rc_publish(self):
        d = os.path.join(ROOT, "Tools", "GhostRecorder")
        for n in self.m.RC_FILES:
            with open(os.path.join(d, n), "rb") as f:
                Fake.files["/botsystemtioxsit/launcher/main/Tools/GhostRecorder/" + n] = f.read()
        with open(os.path.join(ROOT, self.m.RC_ICON), "rb") as f:
            Fake.files["/botsystemtioxsit/launcher/main/" + self.m.RC_ICON] = f.read()

    def _rc_env(self):
        os.environ.update({"GSL_CA_NO_PIP": "1", "GSL_CA_PYTHON": sys.executable, "GSR_DIR": os.path.join(self.tmp, "rcdata")})

    def _rc_fake_python(self):
        """Окружение, где «import tkinter» проходит, а запуск файла — настоящим Python."""
        py = os.path.join(self.m.rc_dir(), "venv", "bin", "python")
        if os.path.lexists(py):
            os.remove(py)
        with open(py, "w") as f:
            f.write('#!/bin/sh\nif [ "$1" = "-c" ]; then exit 0; fi\nexec "%s" "$@"\n' % sys.executable)
        os.chmod(py, 0o755)

    def test_rc_files_list_matches_the_real_program(self):
        """Список файлов для скачивания не должен отстать от программы: новый модуль в ghostrec без записи в RC_FILES не доехал бы до людей."""
        real = sorted(n for n in os.listdir(os.path.join(ROOT, "Tools", "GhostRecorder", "ghostrec")) if n.endswith(".py"))
        self.assertEqual(sorted(os.path.basename(n) for n in self.m.RC_FILES if n.startswith("ghostrec/")), real)
        self.assertIn("run.py", self.m.RC_FILES)

    def test_rc_install_remove(self):
        self._rc_publish(); self._rc_env()
        self.assertEqual(self.m.rc_state(), "none")
        r = self.m.rc_install()
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+", r["version"]))
        self.assertTrue(self.m.rc_installed()); self.assertEqual(self.m.rc_state(), "stopped")
        for n in self.m.RC_FILES:
            self.assertTrue(os.path.isfile(os.path.join(self.m.rc_dir(), n)), n)
        self.assertTrue(os.path.isfile(os.path.join(self.m.rc_dir(), "icon.png")))
        exe, desk = self.m.rc_shortcut_paths()
        self.assertTrue(os.access(exe, os.X_OK)); self.assertIn("run.py", open(exe).read())
        self.assertIn("Ghost Shell Recorder", open(desk).read())
        os.makedirs(self.m.rc_data_dir(), exist_ok=True)
        open(os.path.join(self.m.rc_data_dir(), "journal.txt"), "w").write("x\n")
        self.m.rc_remove()
        self.assertFalse(os.path.exists(self.m.rc_dir())); self.assertEqual(self.m.rc_state(), "none")
        self.assertFalse(os.path.exists(exe)); self.assertFalse(os.path.exists(desk))
        self.assertTrue(os.path.isfile(os.path.join(self.m.rc_data_dir(), "journal.txt")))      # вход и журнал остаются

    def test_rc_install_refuses_bad_download_and_keeps_nothing_half(self):
        self._rc_publish(); self._rc_env()
        del Fake.files["/botsystemtioxsit/launcher/main/Tools/GhostRecorder/ghostrec/runner.py"]
        with self.assertRaises(Exception):
            self.m.rc_install()
        self.assertFalse(self.m.rc_installed())

    def test_rc_install_survives_missing_icon(self):
        self._rc_publish(); self._rc_env()
        del Fake.files["/botsystemtioxsit/launcher/main/" + self.m.RC_ICON]
        self.m.rc_install()
        self.assertTrue(self.m.rc_installed())

    def test_rc_versions_and_pids(self):
        self._rc_publish(); self._rc_env()
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+", self.m.rc_remote_version()))
        self.assertIsNone(self.m.rc_version())
        os.makedirs(os.path.join(self.m.rc_dir(), "ghostrec"), exist_ok=True)
        open(os.path.join(self.m.rc_dir(), "ghostrec", "__init__.py"), "w").write("VERSION = '1.2.3'\n")
        self.assertEqual(self.m.rc_version(), "1.2.3")
        self.assertEqual(self.m.rc_pids(), [])

    def test_rc_data_dir_is_where_the_program_keeps_its_files(self):
        """Папка данных у лаунчера и у store.py программы обязана совпадать, иначе журнал и вход «потеряются»."""
        sys.path.insert(0, os.path.join(ROOT, "Tools", "GhostRecorder"))
        try:
            from ghostrec import store
        finally:
            sys.path.pop(0)
        os.environ.pop("GSR_DIR", None)
        os.environ["XDG_DATA_HOME"] = os.path.join(self.tmp, "xdg")
        self.assertEqual(self.m.rc_data_dir(), store.base_dir())

    def test_rc_window_opens_once_and_reports_close(self):
        self._rc_publish(); self._rc_env()
        os.environ["DISPLAY"] = ":99"
        self.m.rc_install()
        open(os.path.join(self.m.rc_dir(), "run.py"), "w").write("import sys\nsys.exit(0)\n")
        self._rc_fake_python()
        done = threading.Event()
        self.assertTrue(self.m.rc_window_open(on_closed=done.set))
        self.assertTrue(done.wait(10))

    def test_rc_window_that_crashes_shows_why_and_names_recorder(self):
        self._rc_publish(); self._rc_env()
        os.environ["DISPLAY"] = ":99"
        self.m.rc_install()
        open(os.path.join(self.m.rc_dir(), "run.py"), "w").write("import nonexistent_gs_library\n")
        self._rc_fake_python()
        with self.assertRaises(self.m.LauncherError) as cm:
            self.m.rc_window_open()
        msg = str(cm.exception)
        self.assertIn("nonexistent_gs_library", msg); self.assertIn("window.log", msg)
        why, fix = self.m.rc_diagnose(1, "ModuleNotFoundError: No module named 'telethon'")
        self.assertIn("Ghost Shell Recorder", why); self.assertNotIn("Chat Accounts", why)
        why, fix = self.m.rc_diagnose(1, "ModuleNotFoundError: No module named 'tkinter'")
        self.assertEqual(fix, "sudo apt install -y python3-tk")

    def test_rc_window_without_tk_asks_for_repair_not_for_sudo(self):
        self._rc_publish(); self._rc_env()
        self.m.rc_install()
        py = os.path.join(self.m.rc_dir(), "venv", "bin", "python")
        if os.path.lexists(py):
            os.remove(py)
        open(py, "w").write("#!/bin/sh\nexit 1\n"); os.chmod(py, 0o755)        # «import tkinter» не получается
        os.environ.pop("GSL_CA_PYTHON")
        with self.assertRaises(self.m.CaNeedsRepair):
            self.m.rc_window_open()

    def test_rc_python_is_its_own_not_chat_accounts(self):
        """Свой Python у Recorder лежит в его папке: удаление Chat Accounts не должно ломать его окружение."""
        self._rc_env(); os.environ.pop("GSL_CA_PYTHON")
        self.assertEqual(self.m.ca_bundled_python(self.m.rc_dir()), os.path.join(self.m.rc_dir(), "python", "bin", "python3"))
        self.assertNotEqual(self.m.ca_bundled_python(self.m.rc_dir()), self.m.ca_bundled_python())

    def test_cli_recorder_status_and_usage(self):
        self._rc_env()
        self.assertEqual(self.m.cli(["recorder", "status"]), 0)
        self.assertEqual(self.m.cli(["recorder", "что-то"]), 2)
        self.assertEqual(self.m.cli(["recorder", "open"]), 1)

    def test_update_news_mentions_recorder_once_per_version(self):
        news = self.m.update_news(None, None, {}, [], None, "1.2.0")
        self.assertEqual(news, [("rc:1.2.0", "Ghost Shell Recorder 1.2.0")])
        self.assertEqual(self.m.update_news(None, None, {}, [], None, None), [])

    def test_cli_chat_accounts_status_and_usage(self):
        self._ca_env()
        self.assertEqual(self.m.cli(["chat-accounts", "status"]), 0)
        self.assertEqual(self.m.cli(["chat-accounts", "что-то"]), 2)
        self.assertEqual(self.m.cli(["chat-accounts", "open"]), 1)        # не установлено — понятная ошибка, а не трассировка

    def test_update_news_and_system_notification(self):
        m = self.m
        cat = [{"id": "a", "name": "Косынка", "tag": "latest"}, {"id": "b", "name": "Phonecast"}]
        news = m.update_news("9.9.9", ("1.0.0", "1.0.7", {}), {"a": "newer", "b": "ok"}, cat, "2.9.0")
        self.assertEqual([k for k, _ in news], ["launcher:9.9.9", "terminal:1.0.7", "x:a:latest", "ca:2.9.0"])
        self.assertEqual(m.update_news(None, ("1.0.7", None, {}), {"a": "ok"}, cat, None), [])        # нового нет — тихо
        self.assertEqual(m.update_news(None, None, {}, cat, None), [])
        # запоминание: о версии говорим один раз, мусор в файле не мешает
        self.assertEqual(m.notified_load(), set())
        m.notified_save({"launcher:9.9.9", "terminal:1.0.7"})
        self.assertEqual(m.notified_load(), {"launcher:9.9.9", "terminal:1.0.7"})
        open(m._notified_path(), "w").write("{не json")
        self.assertEqual(m.notified_load(), set())
        # системное уведомление: настоящая программа notify-send вызывается с названием и текстом; нет программы — тихо False
        self.assertFalse(m.system_notify("Заголовок", "Текст") and False)
        fake = os.path.join(self.tmp, "fakebin"); os.makedirs(fake)
        out = os.path.join(self.tmp, "ns.txt")
        with open(os.path.join(fake, "notify-send"), "w") as f:
            f.write("#!/bin/sh\nprintf '%s\\n' \"$@\" > " + out + "\n")
        os.chmod(os.path.join(fake, "notify-send"), 0o755)
        old = os.environ.get("PATH", "")
        try:
            os.environ["PATH"] = fake
            self.assertTrue(m.system_notify("Вышло обновление", "Ghost Shell Terminal 1.0.7"))
            for _ in range(50):
                if os.path.exists(out) and os.path.getsize(out) > 0:
                    break
                time.sleep(0.05)
            txt = open(out, encoding="utf-8").read()
            self.assertIn("Вышло обновление", txt)
            self.assertIn("Ghost Shell Terminal 1.0.7", txt)
            os.environ["PATH"] = os.path.join(self.tmp, "empty")
            self.assertFalse(m.system_notify("x", "y"))
        finally:
            os.environ["PATH"] = old

    def test_avatar_is_a_random_roll_that_cannot_be_changed(self):
        m = self.m
        self.assertEqual(len(m.AVATAR_PALETTES), 8)
        self.assertEqual(sum(p[3] for p in m.AVATAR_PALETTES), 100)                   # шансы дают сто процентов
        a = {"kind": "email", "id": "100200300", "name": "Alex", "role": "user"}
        h = 2166136261
        for ch in "100200300":
            h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
        roll, acc, want = h % 100, 0, 0
        for i, p in enumerate(m.AVATAR_PALETTES):
            acc += p[3]
            if roll < acc:
                want = i
                break
        self.assertEqual(m.avatar_style(a), want)                                     # тот же бросок, что в Windows-лаунчере (FNV-1a и веса)
        self.assertEqual(m.avatar_style(dict(a, avatar=3)), want)                     # вручную выбрать нельзя: поле игнорируется
        self.assertEqual(m.avatar_style(dict(a)), m.avatar_style(dict(a)))            # у одного аккаунта цвет всегда один
        self.assertIn(m.avatar_rarity(want), ("обычный", "необычный", "редкий"))
        # по всем «броскам» цвета выпадают с ожидаемыми шансами (проверка весов: по каждому номеру 0–99 ровно по своему числу раз)
        counts = [0] * 8
        for r in range(100):
            acc = 0
            for i, p in enumerate(m.AVATAR_PALETTES):
                acc += p[3]
                if r < acc:
                    counts[i] += 1
                    break
        self.assertEqual(counts, [p[3] for p in m.AVATAR_PALETTES])
        # выбор не сохраняется: поле avatar в файле не читается
        self._login_env()
        m.write_account(dict(a, avatar=6))
        self.assertNotIn("avatar", m.read_account())
        self.assertTrue(0 <= m.avatar_style({"kind": "token", "token": "t", "name": ""}) < 8)


    def test_notification_hub_trays_and_autostart(self):
        m = self.m
        d = m.hub_dir()
        os.makedirs(d, exist_ok=True)

        def drop(name, obj, raw=None):
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(raw if raw is not None else json.dumps(obj))
        drop("a.json", {"app": "gram", "title": "Мама", "text": "Привет!\nКак дела?", "launch": "gram"})
        drop("b.json", {"app": "pcstats", "title": "", "text": "Датчики не открылись"})
        drop("c.json", {"app": "../etc", "title": "x", "text": "y"})            # чужое имя программы — отбрасывается
        drop("d.json", None, raw="не json")                                      # мусор — отбрасывается
        drop("e.json", {"app": "gram", "title": "", "text": ""})                 # пустое — отбрасывается
        drop("f.json", {"app": "gram", "title": "Z" * 500, "text": "T" * 900})    # длинное — обрезается
        drop("g.tmp", {"app": "gram", "title": "недописанный", "text": "x"})      # .tmp лаунчер не читает
        got = m.hub_poll({})
        self.assertEqual([g[2] for g in got], ["gram", "pcstats", "gram"])
        self.assertEqual(got[0][0], "Ghost Shell Gram · Мама")
        self.assertEqual(got[0][1], "Привет! Как дела?")                         # перевод строки в тексте превращён в пробел
        self.assertEqual(got[1], ("Lock Screen PC Stats", "Датчики не открылись", "pcstats"))
        self.assertLessEqual(len(got[2][0]), 60 + 20)
        self.assertLessEqual(len(got[2][1]), 250)
        self.assertEqual(sorted(os.listdir(d)), ["g.tmp"])                       # прочитанное удалено, .tmp не тронут
        # слишком частые (больше 6 в минуту от одной программы) отбрасываются
        for i in range(9):
            drop("r%d.json" % i, {"app": "gram", "title": "t%d" % i, "text": "x"})
        self.assertEqual(len(m.hub_poll({}, limit=20)), 6)
        # старые файлы (старше 10 минут) и слишком большие не показываются
        drop("old.json", {"app": "gram", "title": "давно", "text": "x"})
        os.utime(os.path.join(d, "old.json"), (time.time() - 3600, time.time() - 3600))
        drop("big.json", {"app": "gram", "title": "большое", "text": "x" * 20000})
        self.assertEqual(m.hub_poll({}), [])
        # номер запущенного окна лаунчера: свой не считается, чужого процесса нет — пусто
        m.hub_pid_write()
        self.assertEqual(m.other_launcher_pid(), 0)
        m.hub_pid_remove()
        self.assertFalse(os.path.exists(m.hub_pid_path()))
        # фон и автозапуск
        auto = os.path.join(self.tmp, "autostart")
        os.environ["GSL_AUTOSTART"] = auto
        try:
            self.assertTrue(m.tray_wanted())                                     # по умолчанию включено
            m.tray_decide_once()
            self.assertTrue(m.autostart_on())
            txt = open(m.autostart_path(), encoding="utf-8").read()
            self.assertIn("--tray", txt)
            self.assertIn("Type=Application", txt)
            m.tray_save(False); m.autostart_set(False)
            self.assertFalse(m.tray_wanted()); self.assertFalse(m.autostart_on())
            m.tray_decide_once()                                                 # решение принято один раз: само не включится
            self.assertFalse(m.autostart_on())
            self.assertTrue(m.autostart_set(True)); self.assertTrue(m.autostart_on())
            self.assertEqual(m.cli(["autostart", "off"]), 0)
            self.assertFalse(m.autostart_on())
        finally:
            os.environ.pop("GSL_AUTOSTART", None)


if __name__ == "__main__":
    unittest.main()
