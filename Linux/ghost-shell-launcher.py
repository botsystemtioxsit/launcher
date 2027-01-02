#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ghost Shell Launcher для Linux.

Ставит, обновляет, запускает и удаляет ОДНО приложение — Ghost Shell Terminal (админ-панель проекта,
Electron-окно вокруг живой страницы). Это то же, что делает Windows-лаунчер, только для Linux и только
с этим приложением.

Устройство (кратко; подробности — CLAUDE.md репозитория, раздел «Лаунчер для Linux»):
- Только стандартная библиотека Python 3.8+. Окно — GTK 3 (есть на Ubuntu/Debian/Mint с рабочим столом);
  нет GTK или нет экрана — работает текстовый режим (та же логика, команды ниже).
- Версию приложения узнаём ПРЯМЫМИ адресами GitHub (переадресация /releases/latest и файл latest-linux.yml),
  не через api.github.com — у API лимит 60 запросов в час на адрес.
- Скачанный файл проверяется по sha512 из latest-linux.yml; нет суммы или не совпала — не ставим.
- Всё лежит в домашней папке (~/.local/share/ghost-shell-launcher), права администратора не нужны.
"""
import base64
import hashlib
import json
import math
import os
import re
import shutil
import ssl
import stat
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import zipfile
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.86.7"
LAUNCH_CHECK_SEC = 4.0      # сколько ждём после запуска, не упадёт ли приложение (и пока идут проценты в окне запуска)

APP = {
    "id": "terminal",
    "name": "Ghost Shell Terminal",
    "desc": "Админ-панель проекта: игра, ВидеоЧат, чаты Telegram, VPN. Вход — как обычно, подтверждением в Telegram.",
    "repo": "botsystemtioxsit/battle-admin-bot",
    "asset": re.compile(r"^battle-admin-desktop-(\d+\.\d+\.\d+)-x86_64\.AppImage$"),
    "icon": "ghost-shell-terminal",
}
TILE_W = 214          # ширина плитки (как в Windows-лаунчере)
LAUNCHER_REPO = "botsystemtioxsit/launcher"
LAUNCHER_TAG = "linux-latest"

# Адрес GitHub можно подменить ТОЛЬКО для проверок (локальный сервер вместо github.com).
_TEST_BASE = os.environ.get("GSL_TEST_BASE", "").rstrip("/")
GITHUB = _TEST_BASE or "https://github.com"
RAW = _TEST_BASE or "https://raw.githubusercontent.com"
API = _TEST_BASE or "https://api.github.com"
OWNER = "botsystemtioxsit"
_TEST_HOST = urllib.parse.urlparse(_TEST_BASE).netloc if _TEST_BASE else ""


def data_dir():
    base = os.environ.get("GSL_HOME") or os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "ghost-shell-launcher")
    return base


def paths():
    root = data_dir()
    home = os.path.expanduser("~")
    xdg = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")
    return {
        "root": root,
        "apps": os.path.join(root, "apps", APP["id"]),
        "state": os.path.join(root, "state.json"),
        "tmp": os.path.join(root, "tmp"),
        "log": os.path.join(root, "terminal.log"),
        "launcher": os.path.join(root, "launcher"),
        "bin": os.environ.get("GSL_BIN") or os.path.join(home, ".local/bin"),
        "applications": os.environ.get("GSL_APPLICATIONS") or os.path.join(xdg, "applications"),
        "icons": os.environ.get("GSL_ICONS") or os.path.join(xdg, "icons/hicolor/256x256/apps"),
    }


class LauncherError(Exception):
    """Ошибка, текст которой можно показать человеку как есть."""
    fix = ""                                   # готовая команда для терминала, если известно, что чинить


# Какой пакет Debian/Ubuntu даёт библиотеку (по началу имени файла .so): чтобы по строке из журнала назвать точную команду
_LIB_PKGS = [
    # Qt и видео (Ghost Shell Gram и другие программы на Qt): конкретные библиотеки xcb раньше общего «libxcb»
    ("libOpenGL", "libopengl0"), ("libGLX", "libglx0"), ("libGL.", "libgl1"), ("libEGL", "libegl1"), ("libxkbcommon-x11", "libxkbcommon-x11-0"),
    ("libxcb-cursor", "libxcb-cursor0"), ("libxcb-icccm", "libxcb-icccm4"), ("libxcb-image", "libxcb-image0"), ("libxcb-keysyms", "libxcb-keysyms1"),
    ("libxcb-render-util", "libxcb-render-util0"), ("libxcb-render", "libxcb-render0"), ("libxcb-xinerama", "libxcb-xinerama0"), ("libxcb-xkb", "libxcb-xkb1"),
    ("libxcb-shape", "libxcb-shape0"), ("libxcb-randr", "libxcb-randr0"), ("libxcb-sync", "libxcb-sync1"), ("libxcb-xfixes", "libxcb-xfixes0"),
    ("libxcb-shm", "libxcb-shm0"), ("libxcb-util", "libxcb-util1"), ("libfreetype", "libfreetype6"), ("libpng16", "libpng16-16"),
    ("libharfbuzz", "libharfbuzz0b"), ("libxcb-glx", "libxcb-glx0"), ("libSM.", "libsm6"), ("libICE", "libice6"), ("libXrender", "libxrender1"),
    ("libnss3", "libnss3"), ("libnspr4", "libnspr4"), ("libatk-bridge-2.0", "libatk-bridge2.0-0"), ("libatk-1.0", "libatk1.0-0"),
    ("libatspi", "libatspi2.0-0"), ("libcups", "libcups2"), ("libdrm", "libdrm2"), ("libgtk-3", "libgtk-3-0"), ("libgdk-3", "libgtk-3-0"),
    ("libgbm", "libgbm1"), ("libasound", "libasound2"), ("libXss", "libxss1"), ("libXtst", "libxtst6"), ("libxkbcommon", "libxkbcommon0"),
    ("libXdamage", "libxdamage1"), ("libXrandr", "libxrandr2"), ("libXcomposite", "libxcomposite1"), ("libXfixes", "libxfixes3"),
    ("libXext", "libxext6"), ("libXi.", "libxi6"), ("libX11-xcb", "libx11-xcb1"), ("libX11.", "libx11-6"), ("libxcb", "libxcb1"),
    ("libpango-1.0", "libpango-1.0-0"), ("libpangocairo", "libpangocairo-1.0-0"), ("libcairo", "libcairo2"), ("libglib-2.0", "libglib2.0-0"),
    ("libgobject-2.0", "libglib2.0-0"), ("libgio-2.0", "libglib2.0-0"), ("libdbus-1", "libdbus-1-3"), ("libexpat", "libexpat1"),
    ("libfontconfig", "libfontconfig1"), ("libxshmfence", "libxshmfence1"), ("libwayland", "libwayland-client0"),
]
_ALL_LIBS = ("libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libgtk-3-0 libgbm1 libasound2 libxss1 libxtst6 "
             "libxkbcommon0 libxdamage1 libxrandr2 libxcomposite1 libxfixes3 libxext6 libxi6 libx11-xcb1 libpango-1.0-0 libcairo2 "
             "libglib2.0-0 libdbus-1-3 libexpat1 libfontconfig1 libxshmfence1")


def missing_system_libs(run_path):
    """Каких системных библиотек не хватает программе — смотрим заранее (по ldd), не запуская её. Возвращает список пакетов Debian/Ubuntu."""
    if not shutil.which("ldd"):
        return []
    base = os.path.dirname(run_path)
    env = dict(os.environ)
    libdir = os.path.join(base, "lib")
    if os.path.isdir(libdir):
        env["LD_LIBRARY_PATH"] = libdir + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    cands = [run_path + ".bin", run_path, os.path.join(base, "plugins", "platforms", "libqxcb.so")]
    pk = []
    for c in cands:
        try:
            with open(c, "rb") as f:
                if f.read(4) != b"\x7fELF":
                    continue
            out = subprocess.run(["ldd", c], env=env, capture_output=True, timeout=10).stdout.decode("utf-8", "replace")
        except Exception:
            continue
        for m in re.finditer(r"^\s*(\S+) => not found", out, re.M):
            name = m.group(1)
            pkg = next((pk_ for pre, pk_ in _LIB_PKGS if name.startswith(pre)), None)
            if pkg and pkg not in pk:
                pk.append(pkg)
    return pk


FONT_PKGS = "fonts-noto-color-emoji fonts-noto-core fonts-noto-ui-core"


def missing_fonts_cmd():
    """Программам с чатами (Gram) нужны шрифты для эмодзи и редких букв: нет — вместо них квадратики. Возвращает готовую команду или пустую строку."""
    if not shutil.which("fc-list"):
        return ""
    try:
        out = subprocess.run(["fc-list", ":", "family"], capture_output=True, timeout=10).stdout.decode("utf-8", "replace").lower()
    except Exception:
        return ""
    if "emoji" in out and "noto sans" in out:
        return ""
    return "sudo apt install -y " + FONT_PKGS


def diagnose_exit(code, log_text):
    """По коду выхода и концу журнала приложения — понятная подсказка и (если есть) готовая команда: (текст, команда)."""
    t = log_text or ""
    libs = []
    for m in re.finditer(r"error while loading shared libraries: (\S+?):", t):
        name = m.group(1)
        pkg = next((pk for pre, pk in _LIB_PKGS if name.startswith(pre)), None)
        if pkg and pkg not in libs:
            libs.append(pkg)
        elif not pkg and name not in libs:
            libs.append("")
    named = [x for x in libs if x]
    if named:
        return ("Не хватает библиотек для окна приложения.", "sudo apt install -y " + " ".join(named))
    if libs or code == 127:
        # код 127 — «не найдено»: у Electron это почти всегда недостающие системные библиотеки (в «среде разработки Linux» их нет)
        return ("Не хватает системных библиотек для окна приложения (код 127).", "sudo apt install -y " + _ALL_LIBS)
    low = t.lower()
    if "libfuse" in low or "require fuse" in low:
        return ("Не хватает FUSE для запуска AppImage.", "sudo apt install -y libfuse2")
    if "cannot open display" in low or "missing x server" in low or "$display" in low:
        return ("Нет экрана: приложение нужно запускать из окна рабочего стола, а не из чистого терминала.", "")
    if "sandbox" in low:
        return ("Песочница Chromium не запустилась. Попробуйте запустить лаунчер от обычного пользователя, не от root.", "")
    return ("", "")


def _log_tail(path, n=6000):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - n))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


# ---------------------------------------------------------------- сеть

_ALLOWED_HOSTS = ("github.com",)
_ALLOWED_SUFFIXES = (".github.com", ".githubusercontent.com")


def _host_ok(url):
    p = urllib.parse.urlparse(url)
    host = (p.hostname or "").lower()
    if _TEST_HOST and p.netloc == _TEST_HOST:
        return True
    if p.scheme != "https":
        return False
    return host in _ALLOWED_HOSTS or host.endswith(_ALLOWED_SUFFIXES)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _ua():
    return {"User-Agent": "GhostShellLauncher-Linux/" + VERSION}


def explain(err):
    """Понятная причина вместо технического текста."""
    if isinstance(err, LauncherError):
        return str(err)
    if isinstance(err, urllib.error.HTTPError):
        if err.code == 404:
            return "Файла нет в релизе (404). Возможно, релиз ещё публикуется — попробуйте через несколько минут."
        if err.code in (403, 429):
            return "GitHub временно отказал (слишком много запросов). Попробуйте через несколько минут."
        return "GitHub ответил ошибкой " + str(err.code) + "."
    if isinstance(err, (urllib.error.URLError, ssl.SSLError, ConnectionError)):
        return "Нет связи с GitHub. Проверьте интернет и попробуйте ещё раз."
    if isinstance(err, TimeoutError):
        return "GitHub не ответил вовремя. Попробуйте ещё раз."
    if isinstance(err, PermissionError):
        return "Нет права записи в папку установки: " + str(err)
    if isinstance(err, OSError) and getattr(err, "errno", None) == 28:
        return "Не хватает места на диске."
    return "Не получилось: " + str(err)


def http_get(url, timeout=30, max_bytes=4 * 1024 * 1024):
    if not _host_ok(url):
        raise LauncherError("Адрес не из GitHub — не открываю: " + url)
    req = urllib.request.Request(url, headers=_ua())
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if not _host_ok(r.geturl()):
                    raise LauncherError("GitHub перенаправил на чужой адрес — не открываю.")
                data = r.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise LauncherError("Ответ слишком большой.")
                return data
        except urllib.error.HTTPError as e:
            if e.code in (404, 403, 429):
                raise
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError) as e:
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise last


def latest_tag(repo):
    """Тег последнего выпуска: /releases/latest отвечает переадресацией на /releases/tag/<тег> (саму не выполняем)."""
    url = "%s/%s/releases/latest" % (GITHUB, repo)
    if not _host_ok(url):
        raise LauncherError("Адрес не из GitHub.")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, headers=_ua()), timeout=30) as r:
            raise LauncherError("GitHub не отдал номер выпуска.")
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308):
            raise
        loc = e.headers.get("Location", "")
    m = re.search(r"/releases/tag/([^/?#]+)$", urllib.parse.urlparse(loc).path)
    if not m:
        raise LauncherError("GitHub не отдал номер выпуска.")
    tag = urllib.parse.unquote(m.group(1))
    if not re.fullmatch(r"v?\d+\.\d+\.\d+(?:[A-Za-z0-9._-]{0,20})?", tag):
        raise LauncherError("Странный номер выпуска — не доверяю.")
    return tag


def parse_latest_yml(text):
    """Минимальный разбор latest-linux.yml (electron-builder): version + файлы с sha512. Без внешних библиотек."""
    version = None
    files = []
    cur = None
    for raw in text.splitlines():
        line = raw.rstrip()
        m = re.match(r"^version:\s*['\"]?([^'\"\s]+)", line)
        if m:
            version = m.group(1)
            continue
        m = re.match(r"^\s*-\s+url:\s*['\"]?([^'\"]+?)['\"]?\s*$", line)
        if m:
            cur = {"url": m.group(1)}
            files.append(cur)
            continue
        if cur is not None:
            m = re.match(r"^\s+(sha512|size):\s*['\"]?([^'\"\s]+)", line)
            if m:
                cur[m.group(1)] = m.group(2)
                continue
            if re.match(r"^\S", line):
                cur = None
    return version, files


def find_release(tag=None):
    """Что сейчас выпущено (или что вышло под названием tag): {version, tag, name, url, sha512, size}."""
    return find_release_for(APP["repo"], APP["asset"], tag)


TAG_RE = re.compile(r"v?\d+\.\d+\.\d+(?:[A-Za-z0-9._-]{0,20})?")


def parse_release_tags(atom, limit=12):
    """Названия выпусков из ленты releases.atom (новые сверху): только вида v1.2.3, без повторов и без лишних знаков."""
    out = []
    for m in re.finditer(r"/releases/tag/([A-Za-z0-9._+%-]{1,80})", atom or ""):
        t = urllib.parse.unquote(m.group(1))
        if TAG_RE.fullmatch(t) and t not in out:
            out.append(t)
            if len(out) >= limit:
                break
    return out


def release_tags(repo, pages=10):
    """Какие версии программы есть на GitHub. Лента releases.atom отдаётся без лимита запросов (у API он 60 в час), но по 10 выпусков
    на страницу — берём до `pages` страниц (?page=N), пока появляются новые названия. Если лента страниц не даёт — один запрос к API
    (только по нажатию «Выбрать версию»)."""
    tags = []
    for n in range(1, pages + 1):
        try:
            text = http_get("%s/%s/releases.atom?page=%d" % (GITHUB, repo, n)).decode("utf-8", "replace")
        except Exception:
            if n == 1:
                raise
            break
        new = [t for t in parse_release_tags(text, limit=100) if t not in tags]
        if not new and not re.search(r"/releases/tag/", text):
            break  # страницы кончились
        tags += new
        if not new:
            break  # страница ничего нового не принесла (лента страниц не даёт)
    if len(tags) <= 10:
        try:
            data = json.loads(http_get("%s/repos/%s/releases?per_page=100" % (API, repo)).decode("utf-8", "replace"))
            via = [str(r.get("tag_name", "")) for r in data if isinstance(r, dict)]
            via = [t for t in via if TAG_RE.fullmatch(t)]
            if len(via) > len(tags):
                tags = list(dict.fromkeys(via))
        except Exception:
            pass
    return tags


def find_release_for(repo, name_re, tag=None):
    """То же для любого нашего репозитория: файл выбираем по шаблону имени из latest-linux.yml (имя меняется с версией).
    tag — взять не последний выпуск, а выбранный человеком."""
    if tag is not None and not TAG_RE.fullmatch(tag):
        raise LauncherError("Странное название выпуска — не доверяю.")
    tag = tag or latest_tag(repo)
    base = "%s/%s/releases/download/%s/" % (GITHUB, repo, urllib.parse.quote(tag))
    try:
        text = http_get(base + "latest-linux.yml").decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise LauncherError("В выпуске %s нет файла для Linux." % tag)
        raise
    version, files = parse_latest_yml(text)
    for f in files:
        name = os.path.basename(f["url"])
        m = name_re.match(name)
        if not m:
            continue
        if "sha512" not in f:
            raise LauncherError("В описании выпуска нет контрольной суммы — не ставлю.")
        try:
            raw = base64.b64decode(f["sha512"], validate=True)
        except Exception:
            raise LauncherError("Контрольная сумма в описании выпуска повреждена.")
        if len(raw) != 64:
            raise LauncherError("Контрольная сумма в описании выпуска повреждена.")
        return {"version": m.group(1), "tag": tag, "name": name, "url": base + urllib.parse.quote(name), "sha512": f["sha512"], "size": int(f.get("size") or 0)}
    raise LauncherError("В выпуске нет файла AppImage для Linux x86_64.")


def same_version(a, b):
    """«v1.2.3» и «1.2.3» — одна версия."""
    return bool(a) and bool(b) and str(a).lstrip("vV") == str(b).lstrip("vV")


def version_key(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "0")[:4])


def download(url, dest, expect_sha512_b64, progress=None, expect_size=0):
    """Качает в dest, считает sha512, сверяет. Не совпало — файл удаляется."""
    if not _host_ok(url):
        raise LauncherError("Адрес не из GitHub — не качаю.")
    h = hashlib.sha512()
    req = urllib.request.Request(url, headers=_ua())
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            if not _host_ok(r.geturl()):
                raise LauncherError("GitHub перенаправил на чужой адрес — не качаю.")
            total = int(r.headers.get("Content-Length") or expect_size or 0)
            got = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if got > 600 * 1024 * 1024:
                        raise LauncherError("Файл слишком большой — остановил.")
                    if progress and total:
                        progress(min(99, int(got * 100 / total)))
        if base64.b64encode(h.digest()).decode() != expect_sha512_b64:
            raise LauncherError("Контрольная сумма скачанного файла не совпала — файл не установлен.")
    except BaseException:
        try:
            os.remove(dest)
        except OSError:
            pass
        raise
    if progress:
        progress(100)


def download_sha256(url, dest, expect_hex, progress=None):
    """Как download(), но сверяет sha256 (так подписаны сборки Python). Не совпало — файл удаляется."""
    if not _host_ok(url):
        raise LauncherError("Адрес не из GitHub — не качаю.")
    h = hashlib.sha256()
    req = urllib.request.Request(url, headers=_ua())
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            if not _host_ok(r.geturl()):
                raise LauncherError("GitHub перенаправил на чужой адрес — не качаю.")
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if got > 200 * 1024 * 1024:
                        raise LauncherError("Файл слишком большой — остановил.")
                    if progress and total:
                        progress(min(99, int(got * 100 / total)))
        if h.hexdigest() != expect_hex.lower():
            raise LauncherError("Контрольная сумма скачанного файла не совпала — файл не установлен.")
    except BaseException:
        try:
            os.remove(dest)
        except OSError:
            pass
        raise
    if progress:
        progress(100)


# ---------------------------------------------------------------- состояние

def read_state():
    p = paths()["state"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            s = json.load(f)
        if isinstance(s, dict) and re.fullmatch(r"\d+\.\d+\.\d+", str(s.get("version", ""))) and re.fullmatch(r"[A-Za-z0-9._-]{1,120}", str(s.get("file", ""))):
            return s
    except (OSError, ValueError):
        pass
    return None


def installed_file():
    s = read_state()
    if not s:
        return None
    f = os.path.join(paths()["apps"], s["file"])
    return f if os.path.isfile(f) else None


def write_state(s):
    p = paths()
    os.makedirs(p["root"], exist_ok=True)
    tmp = p["state"] + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False)
    os.replace(tmp, p["state"])


def status():
    s = read_state()
    return {"installed": bool(s and installed_file()), "version": s["version"] if s else None}


# ---------------------------------------------------------------- ярлыки

def desktop_entry(name, comment, exec_line, icon, extra=""):
    return ("[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=%s\nIcon=%s\nTerminal=false\nCategories=Utility;\n%s"
            % (name, comment, exec_line, icon, extra))


def _exec_quote(path):
    # в Exec= пробелы и спецсимволы берутся в двойные кавычки; % удваивается
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("%", "%%") + '"'


def write_terminal_shortcut(app_file):
    p = paths()
    os.makedirs(p["applications"], exist_ok=True)
    launcher = os.path.join(p["bin"], "ghost-shell-launcher")
    exec_line = "%s run" % _exec_quote(launcher if os.path.exists(launcher) else os.path.abspath(sys.argv[0]))
    with open(os.path.join(p["applications"], "ghost-shell-terminal.desktop"), "w", encoding="utf-8") as f:
        f.write(desktop_entry(APP["name"], "Админ-панель проекта", exec_line, APP["icon"], "StartupWMClass=Ghost Shell Terminal\n"))
    _copy_icon("ghost-shell-terminal.png")


def _icon_sources():
    here = os.path.dirname(os.path.abspath(__file__))
    return [os.path.join(here, "icons"), os.path.join(paths()["launcher"], "icons"), here]


def _copy_icon(name):
    p = paths()
    for d in _icon_sources():
        src = os.path.join(d, name)
        if os.path.isfile(src):
            os.makedirs(p["icons"], exist_ok=True)
            shutil.copyfile(src, os.path.join(p["icons"], name))
            return True
    return False


def refresh_icons():
    """Подменяет значки в ~/.local/share/icons на те, что лежат у лаунчера сейчас (иначе после обновления меню приложений
    и панель задач месяцами показывают старый логотип) и просит систему забыть кэш значков."""
    p = paths()
    changed = False
    for name in ("ghost-shell-launcher.png", "ghost-shell-terminal.png"):
        dst = os.path.join(p["icons"], name)
        if not os.path.isfile(dst):
            continue   # ярлыка нет (приложение не ставили) — ничего не создаём
        for d in _icon_sources():
            src = os.path.join(d, name)
            if not os.path.isfile(src):
                continue
            try:
                with open(src, "rb") as a, open(dst, "rb") as b:
                    same = a.read() == b.read()
                if not same:
                    shutil.copyfile(src, dst)
                    changed = True
            except OSError:
                pass
            break
    if changed:
        try:
            hicolor = os.path.dirname(os.path.dirname(p["icons"]))
            subprocess.run(["gtk-update-icon-cache", "-f", "-t", hicolor], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        except Exception:
            pass
        _refresh_desktop_db()
    return changed


def remove_terminal_shortcut():
    p = paths()
    for f in (os.path.join(p["applications"], "ghost-shell-terminal.desktop"), os.path.join(p["icons"], "ghost-shell-terminal.png")):
        try:
            os.remove(f)
        except OSError:
            pass


def _refresh_desktop_db():
    try:
        subprocess.run(["update-desktop-database", paths()["applications"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except Exception:
        pass


# ---------------------------------------------------------------- установка / запуск / удаление

def check_update():
    """Возвращает (текущая, новая|None, release)."""
    s = read_state()
    cur = s["version"] if s else None
    rel = find_release()
    newer = rel["version"] if (cur is None or version_key(rel["version"]) > version_key(cur)) else None
    return cur, newer, rel


def install_terminal(progress=None, note=None, on_release=None, tag=None):
    """Ставит (или обновляет) Ghost Shell Terminal; tag — поставить именно этот выпуск. Возвращает установленную версию."""
    note = note or (lambda t: None)
    p = paths()
    if platform_machine() not in ("x86_64", "amd64"):
        raise LauncherError("Сейчас приложение есть только для 64-разрядных Linux на Intel/AMD (x86_64). У вас: %s." % platform_machine())
    note("Узнаю, что вышло…")
    rel = find_release(tag)
    if on_release:
        on_release(rel)
    os.makedirs(p["tmp"], exist_ok=True)
    os.makedirs(p["apps"], exist_ok=True)
    tmpfile = os.path.join(p["tmp"], rel["name"] + ".part")
    note("Скачиваю версию %s…" % rel["version"])
    download(rel["url"], tmpfile, rel["sha512"], progress, rel["size"])
    note("Устанавливаю…")
    os.chmod(tmpfile, 0o755)
    final = os.path.join(p["apps"], rel["name"])
    os.replace(tmpfile, final)
    old = read_state()
    write_state({"version": rel["version"], "file": rel["name"], "tag": rel["tag"], "installedAt": int(time.time())})
    if old and old.get("file") and old["file"] != rel["name"]:
        try:
            os.remove(os.path.join(p["apps"], old["file"]))
        except OSError:
            pass
    write_terminal_shortcut(final)
    _refresh_desktop_db()
    return rel["version"]


def platform_machine():
    import platform
    return platform.machine()


def _has_fuse2():
    for d in ("/usr/lib/x86_64-linux-gnu", "/usr/lib64", "/usr/lib", "/lib/x86_64-linux-gnu", "/lib64"):
        if os.path.exists(os.path.join(d, "libfuse.so.2")):
            return True
    return False


def _userns_blocked():
    try:
        if open("/proc/sys/kernel/apparmor_restrict_unprivileged_userns").read().strip() == "1":
            return True
    except OSError:
        pass
    try:
        if open("/proc/sys/kernel/unprivileged_userns_clone").read().strip() == "0":
            return True
    except OSError:
        pass
    return False


def launch_command(app_file):
    """Как запускать: AppImage без FUSE — с распаковкой на лету; где ядро запрещает песочницу пользователям — с --no-sandbox."""
    env = dict(os.environ)
    cmd = [app_file]
    if not _has_fuse2():
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    if os.getuid() == 0 or _userns_blocked():  # от root Electron без этого не стартует; где ядро запрещает песочницу обычным пользователям — тоже
        cmd.append("--no-sandbox")
    return cmd, env


_RING = {}


def ring_rgba(size, pct, track=(0x3B, 0x2A, 0x5C), arc=(0xF5, 0xC5, 0x42)):
    """Кадр кольца с процентами (RGBA, size×size) без cairo: кольцо — дорожка и дуга цвета акцента от верха по часовой стрелке.
    Таблица пикселей кольца считается один раз на размер; кадр — копия дорожки и закраска нужной доли дуги."""
    tab = _RING.get(size)
    if tab is None:
        cx = cy = (size - 1) / 2.0
        r_out, r_in = size / 2.0 - 1.5, size / 2.0 - 1.5 - max(5.0, size * 0.085)
        px = []
        for y in range(size):
            for x in range(size):
                dx, dy = x - cx, y - cy
                d = math.hypot(dx, dy)
                cov = min(d - r_in + 0.5, r_out - d + 0.5)
                if cov <= 0:
                    continue
                a = max(0.0, min(1.0, cov))
                frac = (math.atan2(dx, -dy) % (2 * math.pi)) / (2 * math.pi)     # 0 вверху, растёт по часовой
                px.append(((y * size + x) * 4, frac, int(round(a * 255))))
        tab = _RING[size] = px
    buf = bytearray(size * size * 4)
    p = max(0.0, min(1.0, pct / 100.0))
    for off, frac, a in tab:
        c = arc if frac <= p else track
        buf[off] = c[0]
        buf[off + 1] = c[1]
        buf[off + 2] = c[2]
        buf[off + 3] = a
    return bytes(buf)


def run_terminal(progress=None):
    """Запускает Terminal. progress(процент, подпись) — необязательно: окно «приложение открывается» (как в Windows-лаунчере).
    Проценты по шагам: файл найден 5% → процесс запущен 20% → ждём, не упадёт ли он (20–95%, плавно) → пережил проверку 100%."""
    def say(pct, text):
        if progress:
            try:
                progress(pct, text)
            except Exception:
                pass
    say(5, "Проверяю файлы")
    f = installed_file()
    if not f:
        raise LauncherError("Ghost Shell Terminal не установлен. Сначала нажмите «Установить».")
    cmd, env = launch_command(f)
    p = paths()
    os.makedirs(p["root"], exist_ok=True)
    log = open(p["log"], "ab")
    say(20, "Запускаю")
    proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, close_fds=True)
    # AppImage без FUSE сначала распаковывается — даём время упасть, если упадёт
    t0 = time.time()
    while time.time() - t0 < LAUNCH_CHECK_SEC and proc.poll() is None:
        time.sleep(0.15)
        t = time.time() - t0
        say(min(95, int(round(20 + 75 * (1 - math.exp(-t / 1.6))))), "Жду окно приложения" if t > 1.2 else "Запускаю")
    code = proc.poll()
    if code is not None and code != 0:
        why, fix = diagnose_exit(code, _log_tail(p["log"]))
        err = LauncherError("Приложение закрылось сразу (код %s). %s%sПодробности — в файле %s" % (
            code, (why + " ") if why else "", ("Выполните в терминале: " + fix + "\n") if fix else "", p["log"]))
        err.fix = fix
        raise err
    say(100, "Готово")
    return True


def remove_terminal():
    p = paths()
    shutil.rmtree(p["apps"], ignore_errors=True)
    try:
        os.remove(p["state"])
    except OSError:
        pass
    remove_terminal_shortcut()
    _refresh_desktop_db()


# ---------------------------------------------------------------- сам лаунчер

def self_install():
    """Кладёт лаунчер в ~/.local/share/ghost-shell-launcher/launcher, команду ghost-shell-launcher в ~/.local/bin и ярлык в меню."""
    p = paths()
    here = os.path.dirname(os.path.abspath(__file__))
    dest = p["launcher"]
    if os.path.abspath(here) != os.path.abspath(dest):
        os.makedirs(dest, exist_ok=True)
        shutil.copyfile(os.path.abspath(__file__), os.path.join(dest, "ghost-shell-launcher.py"))
        os.chmod(os.path.join(dest, "ghost-shell-launcher.py"), 0o755)
        src_icons = os.path.join(here, "icons")
        if os.path.isdir(src_icons):
            shutil.rmtree(os.path.join(dest, "icons"), ignore_errors=True)
            shutil.copytree(src_icons, os.path.join(dest, "icons"))
    os.makedirs(p["bin"], exist_ok=True)
    wrapper = os.path.join(p["bin"], "ghost-shell-launcher")
    target = os.path.join(dest, "ghost-shell-launcher.py")
    with open(wrapper, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\nexec python3 %s "$@"\n' % _sh_quote(target))
    os.chmod(wrapper, 0o755)
    os.makedirs(p["applications"], exist_ok=True)
    with open(os.path.join(p["applications"], "ghost-shell-launcher.desktop"), "w", encoding="utf-8") as f:
        f.write(desktop_entry("Ghost Shell Launcher", "Установка и запуск Ghost Shell Terminal", _exec_quote(wrapper), "ghost-shell-launcher"))
    _copy_icon("ghost-shell-launcher.png")
    _refresh_desktop_db()
    return wrapper


def _sh_quote(s):
    return "'" + s.replace("'", "'\\''") + "'"


def launcher_latest():
    """(версия, адрес архива, sha256) последнего лаунчера — из файлов выпуска linux-latest."""
    base = "%s/%s/releases/download/%s/" % (GITHUB, LAUNCHER_REPO, LAUNCHER_TAG)
    ver = http_get(base + "VERSION").decode("utf-8", "replace").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        raise LauncherError("Номер версии лаунчера повреждён.")
    sha = http_get(base + "GhostShellLauncher-linux.tar.gz.sha256").decode("utf-8", "replace").split()[0].lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise LauncherError("Контрольная сумма лаунчера повреждена.")
    return ver, base + "GhostShellLauncher-linux.tar.gz", sha


def check_launcher_update():
    ver, url, sha = launcher_latest()
    return (ver if version_key(ver) > version_key(VERSION) else None), ver, url, sha


def self_update(note=None, force=False):
    """Заменяет файлы лаунчера на новые (только если мы запущены из папки установки). Возвращает новую версию или None."""
    note = note or (lambda t: None)
    p = paths()
    here = os.path.dirname(os.path.abspath(__file__))
    if not force and os.path.abspath(here) != os.path.abspath(p["launcher"]):
        raise LauncherError("Лаунчер запущен не из папки установки. Установите его командой: python3 ghost-shell-launcher.py install-self")
    newer, ver, url, sha = check_launcher_update()
    if not newer:
        return None
    note("Скачиваю лаунчер %s…" % ver)
    os.makedirs(p["tmp"], exist_ok=True)
    tgz = os.path.join(p["tmp"], "launcher.tar.gz")
    h = hashlib.sha256()
    req = urllib.request.Request(url, headers=_ua())
    with urllib.request.urlopen(req, timeout=60) as r, open(tgz, "wb") as f:
        if not _host_ok(r.geturl()):
            raise LauncherError("GitHub перенаправил на чужой адрес — не качаю.")
        n = 0
        while True:
            c = r.read(65536)
            if not c:
                break
            n += len(c)
            if n > 20 * 1024 * 1024:
                raise LauncherError("Архив лаунчера слишком большой.")
            h.update(c)
            f.write(c)
    if h.hexdigest() != sha:
        os.remove(tgz)
        raise LauncherError("Контрольная сумма лаунчера не совпала — не обновляю.")
    stage = tempfile.mkdtemp(dir=p["tmp"])
    try:
        safe_extract(tgz, stage)
        top = stage
        entries = os.listdir(stage)
        if len(entries) == 1 and os.path.isdir(os.path.join(stage, entries[0])):
            top = os.path.join(stage, entries[0])
        if not os.path.isfile(os.path.join(top, "ghost-shell-launcher.py")):
            raise LauncherError("В архиве лаунчера нет главного файла.")
        newpy = os.path.join(top, "ghost-shell-launcher.py")
        compile(open(newpy, "rb").read(), newpy, "exec")  # хотя бы читается как Python
        shutil.copyfile(newpy, os.path.join(p["launcher"], "ghost-shell-launcher.py.new"))
        os.chmod(os.path.join(p["launcher"], "ghost-shell-launcher.py.new"), 0o755)
        os.replace(os.path.join(p["launcher"], "ghost-shell-launcher.py.new"), os.path.join(p["launcher"], "ghost-shell-launcher.py"))
        if os.path.isdir(os.path.join(top, "icons")):
            shutil.rmtree(os.path.join(p["launcher"], "icons"), ignore_errors=True)
            shutil.copytree(os.path.join(top, "icons"), os.path.join(p["launcher"], "icons"))
        refresh_icons()
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        try:
            os.remove(tgz)
        except OSError:
            pass
    return ver


def safe_extract(tgz, dest, max_files=200, max_file=5 * 1024 * 1024, keep_exec=False):
    """Распаковка без выхода за папку: только обычные файлы и папки, без ссылок и абсолютных путей."""
    dest = os.path.realpath(dest)
    with tarfile.open(tgz, "r:gz") as t:
        members = t.getmembers()
        if len(members) > max_files:
            raise LauncherError("В архиве слишком много файлов.")
        for m in members:
            if not (m.isfile() or m.isdir()):
                raise LauncherError("В архиве лишнее (ссылки или особые файлы) — не распаковываю.")
            target = os.path.realpath(os.path.join(dest, m.name))
            if not (target == dest or target.startswith(dest + os.sep)):
                raise LauncherError("Архив пытается выйти за свою папку — не распаковываю.")
            if m.isfile() and m.size > max_file:
                raise LauncherError("В архиве слишком большой файл.")
        for m in members:
            m.mode = 0o755 if (m.isdir() or m.name.endswith(".py") or (keep_exec and m.isfile() and m.mode & 0o111)) else 0o644
        try:
            t.extractall(dest, members=members, filter="data")  # Python 3.12+
        except TypeError:
            t.extractall(dest, members=members)


# ---------------------------------------------------------------- программы и расширения для Linux
# Лаунчер сам их не запускает и в систему не ставит: скачивает файл, проверяет сумму (если она есть в релизе) и раскладывает так, как
# для этого вида принято, а дальше говорит человеку точный следующий шаг (.deb ставится командой с sudo, расширение подключает сам браузер).

# Запасной список (если не удалось прочитать catalog.json): те же записи, что в catalog.json → downloads / browserPlugins.
EXTRAS_DEFAULT = [
    {"id": "gram", "name": "Ghost Shell Gram", "desc": "Лёгкий неофициальный клиент Telegram в цветах Ghost Shell: только переписка. «Призрак», «прочитаю сам», отправить позже, заметки, скрытые чаты по коду, Ctrl+K. Не связан с Telegram.", "repo": "launcher", "tag": "gram-latest", "asset": "GhostShellGram-linux-x86_64.tar.gz", "run": "GhostShellGram/GhostShellGram"},
    {"id": "solitaire-linux", "name": "Косынка", "desc": "Пасьянс «Косынка» (пакет .deb: Debian, Ubuntu, Linux Mint).", "repo": "game-linux", "tag": "latest", "asset": "solitaire-linux.deb"},
    {"id": "phonecast", "name": "Phonecast", "desc": "Экран Android-телефона на ноутбуке по USB, с управлением мышью и клавиатурой.", "repo": "Remote", "tag": "latest", "asset": "phonecast-linux.tar.gz", "run": "phonecast/run.sh", "setup": "phonecast/install.sh"},
    {"id": "world-domination", "name": "Мировое господство", "desc": "Стратегия в реальном времени: захват регионов, политика, шпионы. Как приложение, без браузера.", "repo": "launcher", "tag": "world-domination-latest", "asset": "WorldDomination.AppImage"},
    {"id": "troll-battle", "name": "Тролль-Баттл", "desc": "Голосовые баттлы — та же игра, что в Telegram.", "repo": "index.html", "tag": "latest", "asset": "troll-battle.AppImage", "yml": True},
    {"id": "tab-unloader", "name": "Tab Unloader", "desc": "Расширение для Chrome: выгружает неактивные вкладки, когда мало памяти.", "repo": "sstr", "tag": "latest", "asset": "tab-unloader.zip"},
    {"id": "mask-plus", "name": "Mask Plus", "desc": "Расширение для Chrome, Edge, Brave: подменяет часовой пояс, язык и местоположение под выбранную страну, закрывает утечку адреса через WebRTC. IP не меняет.", "repo": "launcher", "tag": "latest", "asset": "MaskPlus-extension.zip"},
]
# Программы, которые целиком на Python (Косынка): пакет .deb лаунчер распаковывает сам, в свою папку, и запускает без прав администратора.
PYAPPS = {"solitaire-linux": {"root": "usr/share/solitaire-linux", "module": "solitaire"}}
GAME_IDS = ("troll-battle", "world-domination", "world-domination-phone", "solitaire-linux")   # что показываем во вкладке «Игры»
_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,120}$")
_ID_RE = re.compile(r"^[a-z0-9-]{1,40}$")
_RUN_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]{0,119}$")


def extra_kind(asset):
    a = asset.lower()
    if a.endswith(".deb"):
        return "deb"
    if a.endswith(".tar.gz") or a.endswith(".tgz"):
        return "tar"
    if a.endswith(".zip"):
        return "ext"
    if a.endswith(".appimage"):
        return "appimage"
    return None


_FILE_RE = re.compile(r"\.(apk|exe|msi|zip|deb|appimage|tar\.gz|tgz|dmg|html)$", re.I)
# Выпуски, где имя файла меняется с версией: файл находим по описанию выпуска (latest-linux.yml), а не по имени.
YML_ASSETS = {"troll-battle": re.compile(r"^troll-battle-desktop-(\d+\.\d+\.\d+)-x86_64\.AppImage$")}


def _clean_build(d, blk, label=None):
    """Запись каталога + её блок сборки blk ({repo, tag, asset}) → проверенный словарь или None. label — сборка для другой системы."""
    try:
        item = {"id": str(d.get("id", "")), "name": str(d.get("name", ""))[:60], "desc": re.sub(r"\s+", " ", str(d.get("desc", ""))).strip()[:300],
                "repo": str(blk.get("repo", "")), "tag": str(blk.get("tag", "latest")), "asset": str(blk.get("asset", ""))}
    except AttributeError:
        return None
    if not label and item["id"] in YML_ASSETS and blk.get("yml"):
        item["asset"] = item["id"] + ".AppImage"
        item["yml"] = True
    if not (_ID_RE.match(item["id"]) and item["name"] and all(_NAME_RE.match(item[k]) for k in ("repo", "tag", "asset"))):
        return None
    if label:
        if not _FILE_RE.search(item["asset"]):
            return None
        item["kind"] = "file"
        item["foreign"] = re.sub(r"[^A-Za-z0-9А-Яа-я /._-]", "", str(label))[:30] or "другая система"
        return item
    item["kind"] = extra_kind(item["asset"])
    if item["kind"] == "deb" and item["id"] in PYAPPS:
        item["kind"] = "pyapp"
    return item if item["kind"] else None


def _clean_extra(d, extra_zip=None):
    """Одна запись каталога → проверенный словарь или None. Всё из сети проверяется по шаблонам."""
    try:
        src = extra_zip or d
        item = {"id": str(d.get("id", "")), "name": str(d.get("name", ""))[:60], "desc": re.sub(r"\s+", " ", str(d.get("desc", ""))).strip()[:300],
                "repo": str(src.get("repo", "")), "tag": str(src.get("tag", "latest")), "asset": str(src.get("asset", ""))}
    except AttributeError:
        return None
    if not (_ID_RE.match(item["id"]) and item["name"] and all(_NAME_RE.match(item[k]) for k in ("repo", "tag", "asset"))):
        return None
    item["kind"] = extra_kind(item["asset"])
    if item["kind"] == "deb" and item["id"] in PYAPPS:
        item["kind"] = "pyapp"
    run = str(d.get("run", "") or "")
    if run and item["kind"] == "tar" and _RUN_RE.match(run) and ".." not in run.split("/"):
        item["run"] = run          # путь к запускаемому файлу внутри архива (только для программ-архивов)
        setup = str(d.get("setup", "") or "")
        if setup and _RUN_RE.match(setup) and ".." not in setup.split("/"):
            item["setup"] = setup  # скрипт, который один раз готовит программу (например, ставит зависимости)
    return item if item["kind"] else None


_CAT_CACHE = {}


def catalog_data():
    """catalog.json целиком (читаем прямым адресом raw, один раз за запуск)."""
    if "d" not in _CAT_CACHE:
        _CAT_CACHE["d"] = json.loads(http_get(RAW + "/" + OWNER + "/launcher/main/catalog.json", max_bytes=512 * 1024).decode("utf-8"))
    return _CAT_CACHE["d"]


def extras_catalog():
    """Список программ для Linux: из catalog.json, при неудаче — запасной список."""
    items = []
    try:
        data = catalog_data()
        for d in data.get("downloads", []):
            if isinstance(d, dict) and "linux" in (d.get("os") or []):
                it = _clean_extra(d)
                if it:
                    items.append(it)
        for d in list(data.get("plugins", [])) + list(data.get("apps", [])):   # у записи может быть своя сборка под Linux
            if isinstance(d, dict) and isinstance(d.get("linux"), dict):
                it = _clean_build(d, d["linux"])
                if it:
                    items.append(it)
        for d in data.get("browserPlugins", []):
            if isinstance(d, dict) and isinstance(d.get("zip"), dict):
                it = _clean_extra(d, d["zip"])
                if it:
                    items.append(it)
    except Exception:
        items = []
    return items or [dict(i, kind=extra_kind(i["asset"])) for i in EXTRAS_DEFAULT]


PHONE_HELP = [
    ("h", "Способ 1 — файлом (работает всегда)"),
    ("p", "1. На вкладке «Приложения» нажмите «Скачать файл»: он сохранится в папку «Загрузки», лаунчер проверит контрольную сумму."),
    ("p", "2. Перенесите файл на телефон: по кабелю как обычный файл, через Telegram себе в «Избранное» или через облако."),
    ("p", "3. На телефоне откройте файл. Если Android спросит — разрешите установку из этого источника."),
    ("p", "4. Чтобы обновить, скачайте файл ещё раз и откройте его: новая версия встанет поверх старой."),
    ("h", "Способ 2 — по кабелю командой"),
    ("p", "1. На компьютере: sudo apt install -y adb. На телефоне: Параметры → О телефоне → семь раз «Номер сборки», потом Для разработчиков → «Отладка по USB»."),
    ("p", "2. Подключите телефон кабелем, на его экране нажмите «Разрешить отладку по USB»."),
    ("p", "3. Скачайте приложение, нажмите «Команда для кабеля» и вставьте её в терминал Linux: приложение встанет на телефон само."),
    ("h", "Игры-страницы (например, «Мировое господство»)"),
    ("p", "Это один файл .html, ставить его не нужно: перенесите на телефон и откройте в «Файлах» → «Открыть в Chrome»."),
    ("h", "Если что-то не получилось"),
    ("p", "«Приложение не установлено» поверх старой версии — на телефоне стоит сборка с другой подписью. Удалите старое приложение на телефоне (его данные пропадут) и поставьте новое."),
    ("p", "Приложения не из Google Play, поэтому телефон может предупредить об установке из неизвестного источника — это нормально для файла из нашего релиза."),
]

PHONE_CATS = [("game", "Игры"), ("net", "Сеть и связь"), ("screen", "Экран телефона"), ("ai", "Нейросеть"), ("launcher", "Лаунчер и панели"), ("other", "Другое")]


def phone_catalog():
    """Android-приложения проекта (раздел phoneApps каталога): на Linux их можно только скачать файлом, ставит на телефон человек сам."""
    out = []
    try:
        data = catalog_data()
    except Exception:
        return out
    for d in data.get("phoneApps", []):
        if not isinstance(d, dict):
            continue
        it = _clean_build(d, d, "Android")
        if it:
            cat = str(d.get("category", "other"))
            it["pcat"] = cat if cat in dict(PHONE_CATS) else "other"
            it["web"] = str(d.get("kind", "")) == "web"
            out.append(it)
    return out


def foreign_catalog():
    """Всё остальное, что есть в каталоге, но для других систем (Windows, Android…): лаунчер на Linux даёт файл, чтобы перенести его на нужное устройство."""
    out = []
    try:
        data = catalog_data()
    except Exception:
        return out
    phone_ids = {x.get("id") for x in data.get("phoneApps", []) if isinstance(x, dict)}   # Android-приложения живут во вкладке «Телефон»
    for d in data.get("downloads", []):
        if isinstance(d, dict) and "linux" not in (d.get("os") or []) and d.get("id") not in phone_ids:
            it = _clean_build(d, d, d.get("platform") or "другая система")
            if it:
                out.append(it)
    for d in data.get("plugins", []):
        if isinstance(d, dict) and isinstance(d.get("desktop"), dict) and not isinstance(d.get("linux"), dict) and d.get("id") not in ("chat-accounts", "ghost-recorder"):
            it = _clean_build(d, d["desktop"], "Windows")
            if it:
                out.append(it)
    return out


_YML_CACHE = {}


def _yml_release(item):
    c = _YML_CACHE.get(item["id"])
    if c and time.time() - c[0] < 300:
        return c[1]
    rel = find_release_for(OWNER + "/" + item["repo"], YML_ASSETS[item["id"]])
    _YML_CACHE[item["id"]] = (time.time(), rel)
    return rel


def _yml_digest(sha512_b64):
    return hashlib.sha256(sha512_b64.encode()).hexdigest()


def extra_url(item, suffix=""):
    if item.get("yml") and not suffix:
        return _yml_release(item)["url"]
    if item["tag"] == "latest":
        return "%s/%s/%s/releases/latest/download/%s%s" % (GITHUB, OWNER, item["repo"], item["asset"], suffix)
    return "%s/%s/%s/releases/download/%s/%s%s" % (GITHUB, OWNER, item["repo"], item["tag"], item["asset"], suffix)


def extra_dir(item):
    sub = "browser" if item["kind"] == "ext" else "apps"
    return os.path.join(data_dir(), sub, item["id"])


def downloads_dir():
    d = os.path.expanduser("~/Downloads")
    if os.environ.get("GSL_HOME"):
        d = os.path.join(data_dir(), "downloads")
    os.makedirs(d, exist_ok=True)
    return d


def extra_state(item):
    """Что уже скачано: путь (папка для архивов и расширений, файл для .deb) или None."""
    p = os.path.join(downloads_dir(), item["asset"]) if item["kind"] in ("deb", "file") else extra_dir(item)
    return p if os.path.exists(p) else None


def _download_plain(url, dest, progress=None, max_bytes=300 * 1024 * 1024):
    if not _host_ok(url):
        raise LauncherError("Адрес не из GitHub — не качаю.")
    h = hashlib.sha256()
    req = urllib.request.Request(url, headers=_ua())
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            if not _host_ok(r.geturl()):
                raise LauncherError("GitHub перенаправил на чужой адрес — не качаю.")
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if got > max_bytes:
                        raise LauncherError("Файл слишком большой — остановил.")
                    if progress and total:
                        progress(min(99, int(got * 100 / total)))
    except BaseException:
        try:
            os.remove(dest)
        except OSError:
            pass
        raise
    return h.hexdigest()


_EXT_ALLOWED = (".js", ".json", ".html", ".css", ".png", ".jpg", ".jpeg", ".svg", ".ico", ".txt", ".md", ".woff", ".woff2")


def safe_extract_zip(zpath, dest):
    """Распаковка расширения: только разрешённые типы файлов, без выхода за папку, с лимитами."""
    dest = os.path.realpath(dest)
    with zipfile.ZipFile(zpath) as z:
        infos = z.infolist()
        if len(infos) > 3000:
            raise LauncherError("В архиве слишком много файлов.")
        total = 0
        for i in infos:
            if i.is_dir():
                continue
            name = i.filename
            if name.startswith("/") or ".." in name.replace("\\", "/").split("/") or not name.lower().endswith(_EXT_ALLOWED):
                raise LauncherError("В архиве расширения лишнее (%s) — не распаковываю." % name[:60])
            if i.file_size > 20 * 1024 * 1024:
                raise LauncherError("В архиве слишком большой файл.")
            total += i.file_size
            target = os.path.realpath(os.path.join(dest, name))
            if not target.startswith(dest + os.sep):
                raise LauncherError("Архив пытается выйти за свою папку — не распаковываю.")
        if total > 80 * 1024 * 1024:
            raise LauncherError("Архив слишком большой.")
        for i in infos:
            if i.is_dir():
                continue
            target = os.path.join(dest, i.filename)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(i) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            os.chmod(target, 0o644)


def extract_deb_app(deb_path, dest, root, max_files=300, max_file=5 * 1024 * 1024):
    """Достаёт из .deb только папку программы (usr/share/<имя>/…) в dest. Без прав администратора. Только обычные файлы, пути строго внутри dest."""
    import io
    with open(deb_path, "rb") as f:
        raw = f.read(60 * 1024 * 1024)
    if raw[:8] != b"!<arch>\n":
        raise LauncherError("Это не пакет .deb.")
    pos, data, name = 8, None, ""
    while pos + 60 <= len(raw):
        hdr = raw[pos:pos + 60]
        name = hdr[:16].decode("ascii", "replace").strip().rstrip("/")
        try:
            size = int(hdr[48:58].decode("ascii").strip())
        except ValueError:
            raise LauncherError("Пакет .deb повреждён.")
        body = raw[pos + 60:pos + 60 + size]
        if name.startswith("data.tar"):
            data = (name, body)
            break
        pos += 60 + size + (size & 1)
    if not data:
        raise LauncherError("В пакете нет данных программы.")
    name, body = data
    if name.endswith(".zst"):
        z = shutil.which("zstd")
        if not z:
            raise LauncherError("Пакет сжат zstd, а у вас нет программы zstd. Подождите обновлённый пакет или поставьте: sudo apt install zstd")
        body = subprocess.run([z, "-dc"], input=body, capture_output=True, timeout=120).stdout
    try:
        tf = tarfile.open(fileobj=io.BytesIO(body), mode="r:*")
    except tarfile.TarError:
        raise LauncherError("Не получилось открыть данные пакета.")
    n = 0
    base = os.path.realpath(dest)
    pref = root.strip("/") + "/"
    with tf:
        for m in tf.getmembers():
            rel = m.name[2:] if m.name.startswith("./") else m.name
            if not rel.startswith(pref):
                continue
            rel = rel[len(pref):]
            if not rel or m.isdir():
                continue
            if not m.isfile():
                raise LauncherError("В пакете лишнее (ссылки или особые файлы) — не распаковываю.")
            if m.size > max_file:
                raise LauncherError("В пакете слишком большой файл.")
            n += 1
            if n > max_files:
                raise LauncherError("В пакете слишком много файлов.")
            target = os.path.realpath(os.path.join(base, rel))
            if not target.startswith(base + os.sep):
                raise LauncherError("Пакет пытается выйти за свою папку — не распаковываю.")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with tf.extractfile(m) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            os.chmod(target, 0o644)
    if not n:
        raise LauncherError("В пакете не нашлось программы.")


def _py_has_tkinter(py):
    try:
        return subprocess.run([py, "-c", "import tkinter"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def tk_python(note=None, progress=None):
    """Python с Tk для программ на tkinter. Системный, если в нём есть Tk, иначе наш готовый (качается один раз, без прав администратора)."""
    forced = os.environ.get("GSL_CA_PYTHON")           # только для проверок
    if forced:
        return forced
    seen = []
    for c in (sys.executable, shutil.which("python3"), "/usr/bin/python3"):
        if c and c not in seen and os.path.isfile(c):
            seen.append(c)
            if _py_has_tkinter(c):
                return c
    return ca_base_python(note, progress)


def _install_yml(item, tmp, progress, say):
    """Программа, у которой имя файла меняется с версией (Тролль-Баттл): файл и сумма sha512 берутся из описания выпуска."""
    _YML_CACHE.pop(item["id"], None)
    rel = _yml_release(item)
    say("Скачиваю %s…" % item["name"])
    download(rel["url"], tmp, rel["sha512"], progress, rel["size"])
    target = extra_dir(item)
    os.makedirs(target, exist_ok=True)
    dest = os.path.join(target, item["asset"])
    shutil.move(tmp, dest)
    os.chmod(dest, 0o755)
    _remember_extra(item, _yml_digest(rel["sha512"]))
    return {"path": target, "verified": True, "hint": "Готово. Нажмите «Запустить»."}


SUM_RETRY_WAIT = 10    # секунд до второй попытки, если сумма не совпала (в тестах — 0)


def install_extra(item, progress=None, note=None):
    """Скачать и разложить. Возвращает { path, hint, verified }."""
    say = note or (lambda *_: None)
    os.makedirs(os.path.join(data_dir(), "tmp"), exist_ok=True)
    tmp = os.path.join(data_dir(), "tmp", item["id"] + "-" + str(os.getpid()) + ".part")
    if item.get("yml"):
        return _install_yml(item, tmp, progress, say)
    verified = False
    for attempt in (1, 2):
        say("Скачиваю %s…" % item["name"])
        digest = _download_plain(extra_url(item), tmp, progress)
        verified, mismatch = False, False
        try:
            want = http_get(extra_url(item, ".sha256"), max_bytes=4096).decode("utf-8", "replace").split()
            if want:
                if want[0].lower() != digest:
                    mismatch = True
                else:
                    verified = True
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404):
                os.remove(tmp)
                raise
        except Exception:
            pass  # суммы в релизе нет или не прочиталась — это сообщим человеку, но не мешаем
        if not verified and not mismatch:
            d = _api_digest(item)           # файла .sha256 в выпуске нет — берём сумму, которую посчитал GitHub
            if d:
                if d != digest:
                    mismatch = True
                else:
                    verified = True
        if not mismatch:
            break
        os.remove(tmp)
        if attempt == 1:
            # файл и его сумма в выпуске заменяются не одновременно: если скачали ровно в эту секунду, одна из них ещё старая
            say("Файл в выпуске как раз обновляется — пробую ещё раз…")
            time.sleep(SUM_RETRY_WAIT)
            continue
        raise LauncherError("Контрольная сумма скачанного файла не совпала — файл не принят.")
    try:
        kind = item["kind"]
        if kind == "pyapp":
            target = extra_dir(item)
            stage = target + ".new"
            shutil.rmtree(stage, ignore_errors=True)
            os.makedirs(stage)
            say("Распаковываю…")
            try:
                extract_deb_app(tmp, stage, PYAPPS[item["id"]]["root"])
                if not os.path.isdir(os.path.join(stage, PYAPPS[item["id"]]["module"])):
                    raise LauncherError("В пакете нет нужной программы.")
            except BaseException:
                shutil.rmtree(stage, ignore_errors=True)
                raise
            shutil.rmtree(target, ignore_errors=True)
            os.replace(stage, target)
            say("Готовлю Python с Tk (один раз)…")
            tk_python(say, None)
            _remember_extra(item, digest)
            return {"path": target, "verified": verified, "hint": "Готово. Нажмите «Запустить»."}
        if kind == "file":
            dest = os.path.join(downloads_dir(), item["asset"])
            shutil.move(tmp, dest)
            _remember_extra(item, digest)
            if item["asset"].lower().endswith(".html"):
                where = "Это страница-игра: перенесите файл на телефон и откройте его в браузере («Файлы» → «Открыть в Chrome»)."
            else:
                where = {"Android": "Отправьте файл на телефон и установите его там (Android может спросить разрешение на установку из этого источника).",
                         "Windows": "Это файл для Windows: перенесите его на компьютер с Windows."}.get(item.get("foreign"), "Это файл для другой системы: перенесите его на нужное устройство.")
            return {"path": dest, "verified": verified, "hint": "Файл сохранён:\n  %s\n%s" % (dest, where)}
        if kind == "appimage":
            target = extra_dir(item)
            os.makedirs(target, exist_ok=True)
            dest = os.path.join(target, item["asset"])
            shutil.move(tmp, dest)
            os.chmod(dest, 0o755)
            _remember_extra(item, digest)
            return {"path": target, "verified": verified, "hint": "Готово. Нажмите «Запустить»."}
        if kind == "deb":
            dest = os.path.join(downloads_dir(), item["asset"])
            shutil.move(tmp, dest)
            _remember_extra(item, digest)
            return {"path": dest, "verified": verified, "hint": "Установить (нужен пароль администратора):\n  sudo apt install %s" % _sh_quote(dest)}
        target = extra_dir(item)
        stage = target + ".new"
        shutil.rmtree(stage, ignore_errors=True)
        os.makedirs(stage)
        say("Распаковываю…")
        try:
            if kind == "tar":
                safe_extract(tmp, stage, max_files=2000, max_file=200 * 1024 * 1024, keep_exec=bool(item.get("run")))
            else:
                safe_extract_zip(tmp, stage)
                if not os.path.isfile(os.path.join(stage, "manifest.json")):
                    subs = [d for d in os.listdir(stage) if os.path.isdir(os.path.join(stage, d))]
                    if len(subs) == 1 and os.path.isfile(os.path.join(stage, subs[0], "manifest.json")):
                        inner = os.path.join(stage, subs[0])
                        for n in os.listdir(inner):
                            shutil.move(os.path.join(inner, n), os.path.join(stage, n))
                        os.rmdir(inner)
                    else:
                        raise LauncherError("В архиве нет файла manifest.json — это не расширение.")
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            raise
        shutil.rmtree(target, ignore_errors=True)
        os.replace(stage, target)
        if kind == "tar":
            inst = next((os.path.join(r, "install.sh") for r, _, fs in os.walk(target) if "install.sh" in fs), None)
            hint = ("Установить:\n  cd %s && sh ./install.sh" % _sh_quote(os.path.dirname(inst))) if inst else "Папка с программой: " + target
            if item.get("run") and not inst:
                hint = "Готово. Нажмите «Запустить»."
        else:
            hint = ("Подключить в браузере: откройте chrome://extensions, включите «Режим разработчика», нажмите «Загрузить распакованное расширение» "
                    "и выберите папку:\n  %s\nПосле обновления нажмите круглую стрелку у расширения." % target)
        _remember_extra(item, digest)
        return {"path": target, "verified": verified, "hint": hint}
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def extra_run_path(item):
    """Запускаемый файл программы-архива, если он есть и внутри её папки."""
    if item.get("kind") == "appimage":
        p = os.path.join(extra_dir(item), item["asset"])
        return p if os.path.isfile(p) and os.access(p, os.X_OK) else None
    if item.get("kind") == "pyapp":
        d = extra_dir(item)
        return d if os.path.isdir(os.path.join(d, PYAPPS[item["id"]]["module"])) else None
    run = item.get("run")
    if not run or item.get("kind") != "tar":
        return None
    base = os.path.realpath(extra_dir(item))
    p = os.path.realpath(os.path.join(base, run))
    if not p.startswith(base + os.sep) or not os.path.isfile(p) or not os.access(p, os.X_OK):
        return None
    return p


def extra_run(item, progress=None):
    """Запустить программу из архива отдельным процессом (процент по шагам, как у Terminal). Бросает LauncherError."""
    def say(pct, text):
        if progress:
            try:
                progress(pct, text)
            except Exception:
                pass
    say(5, "Проверяю файлы")
    p = extra_run_path(item)
    if not p:
        raise LauncherError("Не нашла запускаемый файл программы. Нажмите «Обновить».")
    if extra_needs_setup(item):
        raise LauncherError("Программу нужно один раз подготовить: нажмите «Подготовить».")
    if item.get("kind") == "tar":
        miss = missing_system_libs(p)          # не хватает библиотек — скажем сразу и дадим готовую команду, не запуская
        if miss:
            cmd = "sudo apt install -y " + " ".join(miss)
            err = LauncherError("Не хватает системных библиотек: %s.\nНажмите «Скопировать команду», вставьте её в терминал Linux, нажмите Enter, а потом снова «Запустить»:\n%s" % (", ".join(miss), cmd))
            err.fix = cmd
            raise err
    log_path = os.path.join(data_dir(), item["id"] + ".log")
    say(20, "Запускаю")
    out = open(log_path, "wb")
    try:
        cmd, env, cwd = ([p], None, os.path.dirname(p))
        if item.get("kind") == "appimage":
            cmd, env = launch_command(p)
        elif item.get("kind") == "pyapp":
            cmd = [tk_python(), "-m", PYAPPS[item["id"]]["module"]]
            env = dict(os.environ, PYTHONPATH=p)
            cwd = p
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=out, stdin=subprocess.DEVNULL, start_new_session=True)
    finally:
        out.close()
    t0 = time.time()
    while time.time() - t0 < 3.0 and proc.poll() is None:
        time.sleep(0.1)
        say(min(95, int(round(20 + 75 * (1 - math.exp(-(time.time() - t0) / 1.2))))), "Жду окно приложения")
    code = proc.poll()
    if code not in (None, 0):
        tail = _log_tail(log_path) if os.path.exists(log_path) else ""
        lines = [ln for ln in tail.strip().splitlines() if ln.strip()][-4:]
        why, fix = diagnose_exit(code, tail)
        err = LauncherError("Программа закрылась сразу (код %s). %s%s%s" % (code, (why + " ") if why else "",
                            ("\nНажмите «Скопировать команду», вставьте её в терминал Linux и нажмите Enter:\n" + fix) if fix else "",
                            ("\nПоследние строки журнала (%s):\n%s" % (log_path, "\n".join(lines))) if lines else ""))
        err.fix = fix
        raise err
    say(100, "Готово")
    return proc


def extra_setup_path(item):
    run = item.get("setup")
    if not run or item.get("kind") != "tar":
        return None
    base = os.path.realpath(extra_dir(item))
    p = os.path.realpath(os.path.join(base, run))
    return p if p.startswith(base + os.sep) and os.path.isfile(p) else None


def extra_needs_setup(item):
    """Нужна ли подготовка: у программы есть скрипт подготовки, а окружения (.venv рядом с ним) ещё нет."""
    sp = extra_setup_path(item)
    return bool(sp and not os.path.isdir(os.path.join(os.path.dirname(sp), ".venv")))


def extra_run_setup(item, progress=None, note=None):
    """Один раз готовит программу: запускает её скрипт установки зависимостей (без прав администратора)."""
    sp = extra_setup_path(item)
    if not sp:
        raise LauncherError("Нет скрипта подготовки — нажмите «Обновить».")
    log_path = os.path.join(data_dir(), item["id"] + "-setup.log")
    if note:
        note("Ставлю зависимости (это один раз, нужен интернет)…")
    with open(log_path, "wb") as out:
        proc = subprocess.Popen(["bash", sp], cwd=os.path.dirname(sp), stdout=out, stderr=out, stdin=subprocess.DEVNULL)
        t0 = time.time()
        while proc.poll() is None:
            time.sleep(0.5)
            if progress:
                progress(int(min(90, 10 + (time.time() - t0) * 1.5)))
            if time.time() - t0 > 900:
                proc.kill()
                raise LauncherError("Подготовка заняла больше 15 минут — остановила. Журнал: " + log_path)
    if proc.returncode != 0:
        tail = _log_tail(log_path)
        fix = ""
        for ln in tail.splitlines():
            if "sudo " in ln and ("apt" in ln or "dnf" in ln or "pacman" in ln):
                fix = ln[ln.index("sudo "):].strip()
                break
        err = LauncherError("Подготовка не удалась.\n%s%s" % ("\n".join([x for x in tail.strip().splitlines() if x.strip()][-5:]), ("\nВыполните в терминале Linux: " + fix) if fix else ""))
        err.fix = fix
        raise err
    if progress:
        progress(100)


def remove_extra(item):
    p = extra_state(item)
    _forget_extra(item)
    if not p:
        return False
    if os.path.isdir(p):
        shutil.rmtree(p, ignore_errors=True)
    else:
        os.remove(p)
    return True


# ---------------------------------------------------------------- какая версия скачана, размеры, очередь (как «Загрузки» в лаунчере для Windows)

def _extras_file():
    return os.path.join(paths()["root"], "extras.json")


def read_extras_state():
    """{id программы: sha256 скачанного файла}. Мусор в файле игнорируется."""
    try:
        with open(_extras_file(), "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            return {k: v.lower() for k, v in d.items() if isinstance(k, str) and _ID_RE.match(k) and isinstance(v, str) and re.fullmatch(r"[0-9a-fA-F]{64}", v)}
    except (OSError, ValueError):
        pass
    return {}


def _write_extras_state(d):
    os.makedirs(paths()["root"], exist_ok=True)
    tmp = _extras_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, _extras_file())


def _remember_extra(item, digest):
    try:
        d = read_extras_state()
        d[item["id"]] = digest
        _write_extras_state(d)
    except OSError:
        pass


def _forget_extra(item):
    try:
        d = read_extras_state()
        if d.pop(item["id"], None) is not None:
            _write_extras_state(d)
    except OSError:
        pass


def _api_digest(item):
    """Сумма файла, которую сам GitHub посчитал при загрузке в выпуск (поле digest) — для выпусков, где нет файла .sha256."""
    try:
        tag = item["tag"]
        url = "%s/repos/%s/%s/releases/%s" % (API, OWNER, item["repo"], "latest" if tag == "latest" else "tags/" + tag)
        data = json.loads(http_get(url, max_bytes=512 * 1024).decode("utf-8"))
        for a in data.get("assets", []):
            if isinstance(a, dict) and a.get("name") == item["asset"]:
                d = str(a.get("digest") or "")
                if d.startswith("sha256:") and re.fullmatch(r"[0-9a-fA-F]{64}", d[7:]):
                    return d[7:].lower()
    except Exception:
        pass
    return None


def extra_remote_sha(item):
    """Контрольная сумма файла в выпуске (файл .sha256 рядом) или None, если её нет."""
    if item.get("yml"):
        try:
            return _yml_digest(_yml_release(item)["sha512"])
        except Exception:
            return None
    try:
        t = http_get(extra_url(item, ".sha256"), max_bytes=4096).decode("utf-8", "replace").split()
        if t and re.fullmatch(r"[0-9a-fA-F]{64}", t[0]):
            return t[0].lower()
    except Exception:
        pass
    return _api_digest(item)


def extra_update_state(item):
    """'none' — не скачано · 'ok' — последняя · 'newer' — в выпуске другой файл · 'unknown' — не удалось понять."""
    if not extra_state(item):
        return "none"
    local = read_extras_state().get(item["id"])
    remote = extra_remote_sha(item)
    if not local or not remote:
        return "unknown"
    return "ok" if local == remote else "newer"


_SIZE_CACHE = {}


def head_size(url):
    """Сколько весит файл по адресу (заголовок Content-Length), без скачивания. None — не узнали."""
    if url in _SIZE_CACHE:
        return _SIZE_CACHE[url]
    n = None
    try:
        if _host_ok(url):
            req = urllib.request.Request(url, headers=_ua(), method="HEAD")
            with urllib.request.urlopen(req, timeout=15) as r:
                if _host_ok(r.geturl()):
                    n = int(r.headers.get("Content-Length") or 0) or None
    except Exception:
        n = None
    if n:
        _SIZE_CACHE[url] = n
    return n


def fmt_size(n):
    if not n:
        return "—"
    if n >= 1024 * 1024:
        return ("%.1f МБ" % (n / 1048576.0)).replace(".", ",")
    return "%d КБ" % max(1, n // 1024)


def fmt_speed(bps):
    return "—" if not bps else (("%.1f МБ/с" % (bps / 1048576.0)).replace(".", ",") if bps >= 1048576 else "%d КБ/с" % max(1, int(bps // 1024)))


def terminal_running():
    """Запущен ли сейчас Ghost Shell Terminal (смотрим процессы этого пользователя: путь AppImage в аргументах или в APPIMAGE=)."""
    root = paths()["apps"] + os.sep
    try:
        pids = [x for x in os.listdir("/proc") if x.isdigit()]
    except OSError:
        return False
    me = str(os.getpid())
    for pid in pids:
        if pid == me:
            continue
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                first = f.read(4096).split(b"\0")[0].decode("utf-8", "replace")
            if first.startswith(root):
                return True
            with open("/proc/%s/environ" % pid, "rb") as f:
                if ("APPIMAGE=" + root).encode() in f.read(65536):
                    return True
        except OSError:
            continue
    return False


class Op:
    """Одна задача очереди: установка, обновление, обновление лаунчера. Состояния: queued, running, done, failed, cancelled."""

    def __init__(self, key, title, kind, fn):
        self.key, self.title, self.kind, self.fn = key, title, kind, fn
        self.state = "queued"
        self.phase = ""
        self.pct = None
        self.note = ""
        self.error = ""
        self.size = 0
        self.t0 = 0.0
        self.samples = []
        self.speeds = []

    def set_phase(self, text):
        self.phase = text

    def set_pct(self, pct):
        self.pct = pct
        self.samples.append((time.monotonic(), pct))
        del self.samples[:-12]

    def speed(self):
        """Байт в секунду по последним замерам (нужен размер файла), иначе None."""
        if not self.size or len(self.samples) < 2:
            return None
        t1, p1 = self.samples[-1]
        t0, p0 = next(((t, p) for t, p in self.samples if t1 - t >= 1.0), self.samples[0])
        if t1 - t0 < 0.3 or p1 <= p0:
            return None
        return (p1 - p0) / 100.0 * self.size / (t1 - t0)

    def eta(self):
        sp = self.speed()
        if not sp or self.pct is None:
            return None
        return max(0, int((100 - self.pct) / 100.0 * self.size / sp))


class OpQueue:
    """Всё, что скачивается и ставится, идёт строго по одной (как в лаунчере для Windows). Окно получает снимки и сигнал on_change."""

    def __init__(self, on_change=None):
        self.items = []
        self.lock = threading.RLock()
        self.on_change = on_change
        self.thread = None
        self.stop_flag = False

    def _changed(self):
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                pass

    def find(self, key):
        """Идущая или ожидающая задача с таким ключом."""
        with self.lock:
            return next((i for i in self.items if i.key == key and i.state in ("queued", "running")), None)

    def enqueue(self, key, title, kind, fn):
        with self.lock:
            if self.find(key):
                return None  # повторное нажатие — не плодим дубли
            op = Op(key, title, kind, fn)
            self.items.append(op)
            if self.thread is None:
                self.thread = threading.Thread(target=self._worker, daemon=True)
                self.thread.start()
        self._changed()
        return op

    def _worker(self):
        while True:
            with self.lock:
                op = next((i for i in self.items if i.state == "queued"), None)
                if not op:
                    self.thread = None
                    return
                op.state = "running"
                op.t0 = time.monotonic()
            self._changed()
            ok = True
            try:
                ok = op.fn(op) is not False
            except Exception as e:  # человеку — понятная причина
                op.error = explain(e)
                ok = False
            with self.lock:
                op.state = "done" if ok else "failed"
                if ok:
                    op.pct = 100
                if not ok and not op.error:
                    op.error = "Не вышло."
            self._changed()

    def cancel_queued(self):
        n = 0
        with self.lock:
            for i in self.items:
                if i.state == "queued":
                    i.state = "cancelled"
                    n += 1
        if n:
            self._changed()
        return n

    def remove(self, key):
        """Убрать из очереди ожидающую задачу (идущую трогать нельзя — она меняет файлы)."""
        with self.lock:
            op = next((i for i in self.items if i.key == key and i.state == "queued"), None)
            if not op:
                return False
            op.state = "cancelled"
        self._changed()
        return True

    def move_up(self, key):
        with self.lock:
            q = [i for i in self.items if i.state == "queued"]
            op = next((i for i in q if i.key == key), None)
            if not op or q[0] is op:
                return False
            prev = q[q.index(op) - 1]
            a, b = self.items.index(prev), self.items.index(op)
            self.items[a], self.items[b] = self.items[b], self.items[a]
        self._changed()
        return True

    def clear_finished(self):
        with self.lock:
            self.items = [i for i in self.items if i.state in ("queued", "running")]
        self._changed()

    def busy(self):
        with self.lock:
            return any(i.state in ("queued", "running") for i in self.items)

    def snapshot(self):
        with self.lock:
            return list(self.items)

    def wait_idle(self, timeout=30):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if not self.busy():
                return True
            time.sleep(0.02)
        return False


def check_everything(cat):
    """Что нового сразу по всему: Terminal, скачанные программы и расширения, сам лаунчер. Каждая часть — отдельно, сбой одной не мешает остальным."""
    out = {"terminal": None, "terminal_err": None, "extras": {}, "launcher": None, "launcher_err": None}
    try:
        out["terminal"] = check_update()
    except Exception as e:
        out["terminal_err"] = e
    for it in cat:
        try:
            out["extras"][it["id"]] = extra_update_state(it)
        except Exception:
            out["extras"][it["id"]] = "unknown"
    try:
        newer, ver, _url, _sha = check_launcher_update()
        out["launcher"] = ver if newer else None
    except Exception as e:
        out["launcher_err"] = e
    return out


# ---------------------------------------------------------------- уведомления о новых версиях
def system_notify(title, text):
    """Системное уведомление рабочего стола (notify-send). Ничего не ставит и не скачивает: только говорит о новой версии.
    Нет notify-send — молча ничего (останется плашка и сообщение в окне лаунчера)."""
    exe = shutil.which("notify-send")
    if not exe:
        return False
    try:
        subprocess.Popen([exe, "-a", "Ghost Shell Launcher", "-i", "software-update-available", "--", title[:80], text[:300]],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- трей, автозапуск и общий ящик уведомлений
# Лаунчер может жить в трее: окно закрывается, а он остаётся работать (проверяет обновления, показывает уведомления,
# подбирает уведомления других программ Ghost Shell). Нужен значок в трее: в GNOME — расширение AppIndicator,
# в KDE, XFCE, Cinnamon, MATE он есть; в контейнере Chromebook (Crostini) его обычно нет — тогда закрытие окна закрывает лаунчер.
HUB_NAMES = {"gram": "Ghost Shell Gram", "pcstats": "Lock Screen PC Stats", "ghost-style": "Ghost Style"}


def hub_dir():
    return os.path.join(data_dir(), "notify")


def hub_pid_path():
    return os.path.join(data_dir(), "hub.pid")


def _is_launcher_pid(pid):
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return b"ghost-shell-launcher" in f.read()
    except Exception:
        return False


def other_launcher_pid():
    """Номер уже запущенного окна лаунчера (если есть и это не мы)."""
    try:
        with open(hub_pid_path(), encoding="utf-8") as f:
            pid = int(f.read().strip())
    except Exception:
        return 0
    return pid if pid > 1 and pid != os.getpid() and _is_launcher_pid(pid) else 0


def hub_pid_write():
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(hub_pid_path(), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


def hub_pid_remove():
    try:
        with open(hub_pid_path(), encoding="utf-8") as f:
            mine = f.read().strip() == str(os.getpid())
        if mine:
            os.remove(hub_pid_path())
    except Exception:
        pass


def _hub_clean(v, n):
    if not isinstance(v, str):
        return ""
    t = "".join(" " if c in "\n\r\t" else c for c in v if c in "\n\r\t" or c.isprintable()).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def _hub_id_ok(s):
    return bool(s) and len(s) <= 24 and all(c.islower() and c.isascii() or c.isdigit() or c == "-" for c in s)


def hub_poll(recent=None, limit=10):
    """Забирает файлы из общей папки уведомлений и возвращает [(заголовок, текст, код программы)].
    Файл читается и сразу удаляется; больше 8 КБ, старше 10 минут, с мусором или слишком частые (больше 6 в минуту от программы) отбрасываются."""
    out = []
    recent = recent if recent is not None else {}
    d = hub_dir()
    try:
        names = sorted(n for n in os.listdir(d) if n.endswith(".json"))
    except Exception:
        return out
    now = time.time()
    for n in names[:limit]:
        path = os.path.join(d, n)
        try:
            st = os.stat(path)
            data = None
            if now - st.st_mtime <= 600 and st.st_size <= 8192:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            os.remove(path)
            if not isinstance(data, dict):
                continue
            app = _hub_clean(data.get("app"), 24).lower()
            if not _hub_id_ok(app):
                continue
            title, text = _hub_clean(data.get("title"), 60), _hub_clean(data.get("text"), 250)
            if not title and not text:
                continue
            marks = [t for t in recent.get(app, []) if now - t < 60]
            if len(marks) >= 6:
                recent[app] = marks
                continue
            marks.append(now)
            recent[app] = marks
            head = HUB_NAMES.get(app, app)
            out.append((head + (" · " + title if title else ""), text or title, app))
        except Exception:
            try:
                os.remove(path)
            except Exception:
                pass
    return out


def tray_conf_path():
    return os.path.join(data_dir(), "tray.json")


def tray_wanted():
    """Работать в фоне (значок в трее, запуск вместе с системой). По умолчанию включено."""
    try:
        with open(tray_conf_path(), encoding="utf-8") as f:
            return bool(json.load(f).get("tray", True))
    except Exception:
        return True


def tray_save(on):
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(tray_conf_path(), "w", encoding="utf-8") as f:
            json.dump({"tray": bool(on)}, f)
    except Exception:
        pass


def autostart_path():
    base = os.environ.get("GSL_AUTOSTART") or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")
    return os.path.join(base, "ghost-shell-launcher.desktop")


def autostart_on():
    return os.path.isfile(autostart_path())


def autostart_set(on):
    path = autostart_path()
    if not on:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return True
    launcher = os.path.join(paths()["bin"], "ghost-shell-launcher")
    exe = launcher if os.path.exists(launcher) else os.path.abspath(sys.argv[0])
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Ghost Shell Launcher\nComment=Уведомления и обновления Ghost Shell\n"
                    "Exec=%s --tray\nIcon=ghost-shell-launcher\nTerminal=false\nX-GNOME-Autostart-enabled=true\n" % _exec_quote(exe))
        return True
    except Exception:
        return False


def tray_decide_once():
    """Один раз при первом запуске новой версии включает фон и автозапуск; если потом выключили — само не включится."""
    marker = os.path.join(data_dir(), "tray-decided")
    if os.path.exists(marker):
        return
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(marker, "w", encoding="utf-8") as f:
            f.write("1")
    except Exception:
        return
    if tray_wanted():
        autostart_set(True)


def _notified_path():
    return os.path.join(data_dir(), "notified.json")


def notified_load():
    try:
        with open(_notified_path(), encoding="utf-8") as f:
            v = json.load(f)
        return set(x for x in v if isinstance(x, str))
    except Exception:
        return set()


def notified_save(seen):
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(_notified_path(), "w", encoding="utf-8") as f:
            json.dump(sorted(seen)[-200:], f)
    except Exception:
        pass


def update_news(launcher_ver, terminal_chk, extras_state, cat, ca_ver, rc_ver=None):
    """Что вышло нового: [(ключ, название)]. Ключ содержит версию — о каждой версии говорим один раз."""
    news = []
    if launcher_ver:
        news.append(("launcher:%s" % launcher_ver, "Ghost Shell Launcher %s" % launcher_ver))
    if terminal_chk and terminal_chk[0] and terminal_chk[1]:
        news.append(("terminal:%s" % terminal_chk[1], "Ghost Shell Terminal %s" % terminal_chk[1]))
    for it in cat or []:
        if extras_state.get(it.get("id")) == "newer":
            news.append(("x:%s:%s" % (it["id"], it.get("tag") or ""), it.get("name") or it["id"]))
    if ca_ver:
        news.append(("ca:%s" % ca_ver, "Chat Accounts %s" % ca_ver))
    if rc_ver:
        news.append(("rc:%s" % rc_ver, "Ghost Shell Recorder %s" % rc_ver))
    return news


# ---------------------------------------------------------------- аккаунт: вход, как в Windows-лаунчере (по почте с подтверждением в Telegram и по токену доступа)
DB_URL = (_TEST_BASE + "/__db") if _TEST_BASE else "https://zolotaya-kletka-default-rtdb.firebaseio.com"
GATEWAY = (_TEST_BASE + "/__gw") if _TEST_BASE else "https://battle-role-gateway.tioxsit.workers.dev"
_OUR_HOSTS = ("zolotaya-kletka-default-rtdb.firebaseio.com", "battle-role-gateway.tioxsit.workers.dev")
STAFF_ROLES = ("superadmin",)      # «Супердоступ»; Terminal от роли не зависит — доступен всем (решение владельца)
LOGIN_TTL = 300
LOGIN_POLL = 2.0
_SAFE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _our_host_ok(url):
    p = urllib.parse.urlparse(url)
    if _TEST_HOST and p.netloc == _TEST_HOST:
        return True
    return p.scheme == "https" and (p.hostname or "").lower() in _OUR_HOSTS


def _web(method, url, body=None, timeout=20, max_bytes=256 * 1024):
    """Запрос к нашей базе или Worker. Возвращает (код, текст). Чужие адреса и переадресации на чужие не открываем."""
    if not _our_host_ok(url):
        raise LauncherError("Адрес не наш — не открываю.")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdr = dict(_ua())
    if data is not None:
        hdr["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if not _our_host_ok(r.geturl()):
                raise LauncherError("Ответ пришёл с чужого адреса — не доверяю.")
            raw = r.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise LauncherError("Ответ слишком большой.")
            return r.status, raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


def _safe_id(x):
    if not isinstance(x, str) or not _SAFE_RE.match(x):
        raise LauncherError("Некорректный номер.")
    return x


def db_get(path):
    """Значение узла базы (разобранный JSON) по безопасному пути. Сетевые ошибки пробрасываются."""
    parts = [_safe_id(x) for x in path.split("/")]
    code, text = _web("GET", "%s/%s.json" % (DB_URL, "/".join(parts)))
    if code != 200:
        raise LauncherError("База ответила ошибкой %s." % code)
    return json.loads(text) if text.strip() else None


def _scalar(path):
    v = db_get(path)
    return str(v) if isinstance(v, (str, int)) and not isinstance(v, bool) else None


def valid_email(email):
    e = (email or "").strip()
    at = e.find("@")
    return len(e) <= 254 and at > 0 and e.find(".", at) > at + 1 and " " not in e and not e.endswith(".")


def find_account_by_email(email):
    """Номер аккаунта по почте. Почты лежат в «сейфе» Worker'а (напрямую через базу они не читаются, правила закрыты): спрашиваем только Worker."""
    e = email.strip()
    try:
        code, text = _web("POST", GATEWAY + "/email/lookup", {"email": e})
    except Exception:
        code, text = 0, ""
    if code == 429:
        raise LauncherError("Слишком много попыток. Подождите минуту.")
    if code == 200:
        try:
            tid = json.loads(text).get("telegramId")
        except Exception:
            tid = False
        if tid is not False:
            return tid if isinstance(tid, str) and _SAFE_RE.match(tid) else None
    raise LauncherError("Не удалось связаться с сервером. Проверьте интернет и попробуйте ещё раз.")


def create_login_request(tid):
    """Заявка на вход + сообщение владельцу в Telegram (Worker). Возвращает номер заявки."""
    _safe_id(tid)
    body = {"device": "Лаунчер (Linux)", "app": "launcher", "requestedAt": int(time.time() * 1000), "status": "pending"}
    code, text = _web("POST", "%s/users/%s/loginRequests.json" % (DB_URL, tid), body)
    rid = json.loads(text).get("name") if code == 200 and text.strip() else None
    if not isinstance(rid, str) or not _SAFE_RE.match(rid):
        raise LauncherError("База не приняла заявку.")
    try:
        _web("POST", GATEWAY + "/login-notify", {"telegramId": tid, "requestId": rid}, timeout=10)
    except Exception:
        pass        # сообщение в Telegram не ушло — заявку всё равно можно подтвердить в игре или в панели
    return rid


def remove_login_request(tid, rid):
    try:
        _web("DELETE", "%s/users/%s/loginRequests/%s.json" % (DB_URL, _safe_id(tid), _safe_id(rid)), timeout=10)
    except Exception:
        pass


def get_profile(tid):
    """Имя, роль, состояние — по одному полю (в профиле лежит аватарка, целиком она не нужна)."""
    tid = _safe_id(tid)
    name = _scalar("users/%s/firstName" % tid) or ""
    role = _scalar("users/%s/role" % tid) or "user"
    status = _scalar("users/%s/status" % tid) or "active"
    return {"id": tid, "name": name[:40], "role": role[:20], "status": status[:20]}


def get_access_token(token):
    """None — токена нет (отозван). Иначе {label, expiresAt}."""
    d = db_get("accessTokens/" + _safe_id(token))
    if not isinstance(d, dict):
        return None
    lab = d.get("label") if isinstance(d.get("label"), str) else ""
    exp = d.get("expiresAt") if isinstance(d.get("expiresAt"), (int, float)) and not isinstance(d.get("expiresAt"), bool) else None
    return {"label": lab[:40], "expiresAt": exp}


# Аватарка аккаунта: призрак на цветной подложке. Цвет «выпадает» случайно (по номеру аккаунта — тот же бросок, что в Windows-лаунчере,
# поэтому у одного аккаунта цвет везде один), выбрать или поменять его нельзя; у цветов разная редкость. Без входа аватарки нет.
# (подложка A, подложка B, название, шанс в процентах — сумма 100)
AVATAR_PALETTES = [
    ("#00BF63", "#7CFFB2", "Зелёный", 18), ("#F5C542", "#FFE9A3", "Жёлтый", 14), ("#FF8A3D", "#FFD08A", "Оранжевый", 14), ("#FF4D8D", "#FFA3C4", "Розовый", 14),
    ("#14B8A6", "#86EFAC", "Бирюзовый", 12), ("#22D3EE", "#A5F3FC", "Голубой", 12), ("#FF3131", "#FF8F6B", "Красный", 10), ("#12071F", "#3B1A6B", "Тёмный", 6),
]


def avatar_style(acc):
    """Какая подложка выпала аккаунту: бросок 0–99 из номера аккаунта (FNV-1a, как в Windows), дальше по шансам."""
    key = (acc or {}).get("id") or (acc or {}).get("name") or "?"
    h = 2166136261
    for ch in str(key):
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    roll, acc_sum = h % 100, 0
    for i, p in enumerate(AVATAR_PALETTES):
        acc_sum += p[3]
        if roll < acc_sum:
            return i
    return len(AVATAR_PALETTES) - 1


def avatar_rarity(style):
    w = AVATAR_PALETTES[style][3]
    return "обычный" if w >= 14 else "необычный" if w >= 10 else "редкий"


def _account_file():
    return os.path.join(paths()["root"], "account.json")


def read_account():
    """Сохранённый аккаунт или None. Мусор в файле игнорируется."""
    try:
        with open(_account_file(), "r", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("kind") not in ("email", "token"):
        return None
    name = d.get("name") if isinstance(d.get("name"), str) else ""
    if d["kind"] == "email":
        if not (isinstance(d.get("id"), str) and _SAFE_RE.match(d["id"])):
            return None
        role = d.get("role") if isinstance(d.get("role"), str) and re.fullmatch(r"[a-z]{2,20}", d.get("role")) else "user"
        out = {"kind": "email", "id": d["id"], "name": name[:40], "role": role}
        if d.get("paired") is True:
            out["paired"] = True
        return out
    if not (isinstance(d.get("token"), str) and _SAFE_RE.match(d["token"])):
        return None
    return {"kind": "token", "token": d["token"], "name": name[:40], "role": "token"}


def write_account(acc):
    os.makedirs(paths()["root"], exist_ok=True)
    tmp = _account_file() + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)      # в файле токен доступа — читать может только владелец
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(acc, f, ensure_ascii=False)
    os.replace(tmp, _account_file())


def forget_account():
    try:
        os.remove(_account_file())
    except OSError:
        pass


def account_role():
    a = read_account()
    return a["role"] if a else "guest"


def is_staff(role=None):
    return (role or account_role()) in STAFF_ROLES


def login_by_email(email, on_event=None, cancelled=None, ttl=LOGIN_TTL, poll=None):
    """Заявка на вход по почте: владелец подтверждает кнопкой в Telegram (или в игре/панели). Возвращает аккаунт и сохраняет его."""
    say = on_event or (lambda *_: None)
    poll = poll or LOGIN_POLL
    if not valid_email(email):
        raise LauncherError("Впишите почту целиком.")
    tid = find_account_by_email(email)
    if not tid:
        raise LauncherError("Эта почта не привязана ни к одному аккаунту. Привяжите её в игре: Настройки → Аккаунт.")
    rid = create_login_request(tid)
    say("sent", rid)
    deadline = time.time() + ttl
    try:
        while time.time() < deadline:
            if cancelled and cancelled():
                raise LauncherError("Отменено.")
            time.sleep(poll)
            try:
                st = _scalar("users/%s/loginRequests/%s/status" % (tid, rid))
            except Exception:
                continue            # сеть моргнула — спросим снова
            if st == "approved":
                remove_login_request(tid, rid)
                rid = None
                prof = get_profile(tid)
                if prof["status"] == "banned":
                    raise LauncherError("Аккаунт заблокирован.")
                acc = {"kind": "email", "id": tid, "name": prof["name"], "role": prof["role"]}
                write_account(acc)
                return acc
            if st == "denied":
                remove_login_request(tid, rid)
                rid = None
                raise LauncherError("Вход отклонён на другом устройстве.")
        raise LauncherError("Время ожидания истекло, попробуйте ещё раз.")
    finally:
        if rid:
            remove_login_request(tid, rid)        # заявка, которую никто не подтвердил, не должна висеть в базе


PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # без 0/O/1/I — при диктовке не путаются


def _device_file():
    return os.path.join(paths()["root"], "device.json")


def device_id():
    """Случайный секрет этого компьютера (в базу уходит только sha256). Файл — только для владельца."""
    try:
        with open(_device_file(), "r", encoding="utf-8") as f:
            d = json.load(f).get("id")
        if isinstance(d, str) and re.fullmatch(r"[0-9a-f]{32,64}", d):
            return d
    except (OSError, ValueError, AttributeError):
        pass
    d = os.urandom(24).hex()
    os.makedirs(paths()["root"], exist_ok=True)
    fd = os.open(_device_file(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"id": d}, f)
    return d


def device_key():
    return hashlib.sha256(device_id().encode()).hexdigest()


def random_pair_code():
    return "".join(PAIR_ALPHABET[b % len(PAIR_ALPHABET)] for b in os.urandom(6))


def create_pairing(code):
    _safe_id(code)
    if _scalar("devicePairings/%s/status" % code) is not None:
        raise LauncherError("Код занят, попробуйте ещё раз.")
    body = {"deviceKey": device_key(), "device": "Лаунчер / Linux", "requestedAt": int(time.time() * 1000), "status": "pending"}
    code_, _ = _web("PUT", "%s/devicePairings/%s.json" % (DB_URL, code), body)
    if code_ != 200:
        raise LauncherError("База не приняла код.")


def remove_pairing(code):
    try:
        _web("DELETE", "%s/devicePairings/%s.json" % (DB_URL, _safe_id(code)), timeout=10)
    except Exception:
        pass


def login_by_code(on_event=None, cancelled=None, ttl=LOGIN_TTL, poll=None):
    """Вход кодом устройства: человек отправляет этот код боту в Telegram — вход происходит сам. Возвращает аккаунт и сохраняет его."""
    say = on_event or (lambda *_: None)
    poll = poll or LOGIN_POLL
    code = None
    for _ in range(4):
        c = random_pair_code()
        try:
            create_pairing(c)
            code = c
            break
        except LauncherError as e:
            if "занят" not in str(e):
                raise
    if not code:
        raise LauncherError("Не получилось выбрать код, попробуйте ещё раз.")
    say("code", code)
    deadline = time.time() + ttl
    try:
        while time.time() < deadline:
            if cancelled and cancelled():
                raise LauncherError("Отменено.")
            time.sleep(poll)
            try:
                st = _scalar("devicePairings/%s/status" % code)
                tid = _scalar("devicePairings/%s/telegramId" % code)
            except Exception:
                continue
            if st == "approved" and tid and _SAFE_RE.match(tid):
                remove_pairing(code)
                code = None
                prof = get_profile(tid)
                if prof["status"] == "banned":
                    raise LauncherError("Аккаунт заблокирован.")
                acc = {"kind": "email", "id": tid, "name": prof["name"], "role": prof["role"], "paired": True}
                write_account(acc)
                return acc
            if st == "denied":
                remove_pairing(code)
                code = None
                raise LauncherError("Отклонено.")
            if st is None:
                code = None
                raise LauncherError("Код пропал — попробуйте ещё раз.")
        raise LauncherError("Время ожидания истекло, попробуйте ещё раз.")
    finally:
        if code:
            remove_pairing(code)


def login_by_token(token):
    token = (token or "").strip()
    if not _SAFE_RE.match(token):
        raise LauncherError("Впишите токен целиком.")
    info = get_access_token(token)
    if not info:
        raise LauncherError("Токен не найден или уже отозван Супердоступом.")
    if info["expiresAt"] is not None and info["expiresAt"] <= time.time() * 1000:
        raise LauncherError("Срок действия токена истёк — попросите у Супердоступа новый.")
    acc = {"kind": "token", "token": token, "name": info["label"], "role": "token"}
    write_account(acc)
    return acc


def refresh_account():
    """Роль могла смениться, токен — отозваться, аккаунт — получить бан. Возвращает свежий аккаунт или None (тогда вход сброшен).
    Нет связи — остаётся прежнее, ничего не сбрасываем."""
    a = read_account()
    if not a:
        return None
    try:
        if a["kind"] == "token":
            info = get_access_token(a["token"])
            if not info or (info["expiresAt"] is not None and info["expiresAt"] <= time.time() * 1000):
                forget_account()
                return None
            return a
        if a.get("paired") and _scalar("users/%s/trustedDevices/%s/sig" % (a["id"], device_key())) is None:
            forget_account()                      # устройство отозвали в админ-панели — выходим (как в Windows-лаунчере)
            return None
        prof = get_profile(a["id"])
        if prof["status"] == "banned":
            forget_account()
            return None
        a2 = {"kind": "email", "id": a["id"], "name": prof["name"] or a["name"], "role": prof["role"]}
        if a.get("paired"):
            a2["paired"] = True
        a = a2
        write_account(a)
        return a
    except Exception:
        return a


# ---------------------------------------------------------------- Chat Accounts: то же окно, что .exe в Windows (из Tools/ChatAccounts)
CA_FILES = ["app.py", "engine.py", "rules.py", "store.py", "version.py", "picture.py", "board.py", "bundle.py"]
CA_ASSETS = ["ghost.png", "wordmark.png", "ca.png"]
CA_OLD_UNIT = "ghost-chat-accounts.service"      # фоновая служба версий 1.75–1.76: убираем при установке и удалении


def ca_dir():
    return os.path.join(data_dir(), "chat-accounts")


def ca_data_dir():
    """Где программа хранит входы и скрипты (то же место, что у store.py)."""
    if os.environ.get("GS_CA_DIR"):
        return os.environ["GS_CA_DIR"]
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "GhostShellChatAccounts")


def ca_python():
    return os.path.join(ca_dir(), "venv", "bin", "python")


def ca_base_url():
    return "%s/%s/launcher/main/Tools/ChatAccounts" % (RAW, OWNER)


def ca_version():
    try:
        with open(os.path.join(ca_dir(), "version.py"), "r", encoding="utf-8") as f:
            m = re.search(r"VERSION\s*=\s*['\"](\d+\.\d+\.\d+)['\"]", f.read())
        return m.group(1) if m else None
    except OSError:
        return None


def ca_installed():
    return bool(ca_version() and os.path.isfile(ca_python()) and os.path.isfile(os.path.join(ca_dir(), "app.py")))


def ca_remote_version():
    try:
        m = re.search(r"VERSION\s*=\s*['\"](\d+\.\d+\.\d+)['\"]", http_get(ca_base_url() + "/version.py", max_bytes=4096).decode("utf-8", "replace"))
        return m.group(1) if m else None
    except Exception:
        return None


def _unit_dir():
    return os.environ.get("GSL_SYSTEMD_DIR") or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "systemd", "user")


def _systemctl(*args, timeout=30):
    """Команда systemctl --user; (код, вывод). Нет systemd — код 127."""
    if os.environ.get("GSL_NO_SYSTEMCTL") or not shutil.which("systemctl"):
        return 127, "systemd не найден"
    try:
        r = subprocess.run(["systemctl", "--user"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 126, str(e)


def ca_drop_old_service():
    """Убирает фоновую службу и сервер из версий 1.75–1.76: теперь работает только окно, как .exe в Windows
    (иначе служба и окно держали бы один и тот же вход, и Telegram оборвал бы его)."""
    unit = os.path.join(_unit_dir(), CA_OLD_UNIT)
    if os.path.exists(unit):
        _systemctl("disable", "--now", CA_OLD_UNIT)
        try:
            os.remove(unit)
        except OSError:
            pass
        _systemctl("daemon-reload")
    for pid in ca_pids("server.py"):
        try:
            os.kill(pid, 15)
        except OSError:
            pass
    try:
        os.remove(os.path.join(ca_dir(), "server.py"))
    except OSError:
        pass


CA_BIN = "ghost-chat-accounts"


def ca_shortcut_paths():
    p = paths()
    return os.path.join(p["bin"], CA_BIN), os.path.join(p["applications"], CA_BIN + ".desktop")


def ca_make_shortcut():
    """Команда и ярлык «Ghost Shell Chat Accounts» в меню приложений: окно открывается и без лаунчера."""
    exe, desk = ca_shortcut_paths()
    d = ca_dir()
    os.makedirs(os.path.dirname(exe), exist_ok=True)
    os.makedirs(os.path.dirname(desk), exist_ok=True)
    data = ca_data_dir()
    with open(exe, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\nmkdir -p "%s"\ncd "%s" && exec "%s" "%s" "$@" >> "%s" 2>&1\n' % (data, d, ca_python(), os.path.join(d, "app.py"), ca_window_log()))
    os.chmod(exe, 0o755)
    icon = os.path.join(d, "assets", "ca.png")
    if not os.path.isfile(icon):
        icon = os.path.join(d, "assets", "ghost.png")
    with open(desk, "w", encoding="utf-8") as f:
        f.write(desktop_entry("Ghost Shell Chat Accounts", "Аккаунты Telegram, скрипты и запись видеочата", _exec_quote(exe), icon if os.path.exists(icon) else "utilities-terminal"))


# Python со встроенным Tk: у многих Linux (Debian в контейнере Chromebook и др.) нет python3-tk и python3-venv, а sudo не у всех под рукой.
# Тогда лаунчер сам берёт готовую сборку python-build-standalone (официальный проект, в нём Tk и venv уже есть); подпись sha256 зашита здесь.
PBS_TAG = "20260718"
PBS_VER = "3.12.13"
PBS_SHA256 = {
    "x86_64": "5854aa6ec71cad00334d5065633c210b2e7feb40956767a59a91791cadcf0b79",
    "aarch64": "f226576b91491ffa5739aa85726521e9031f4d87f80627d64ed348ac77cb31e9",
}
CA_APT = "sudo apt install -y python3-tk python3-venv"


class CaNeedsRepair(LauncherError):
    """В окружении нет Tk: лаунчер может сам подготовить Python (ca_install), ничего ставить через sudo не нужно."""
    fix = CA_APT


def _py_has_tk(py):
    try:
        return subprocess.run([py, "-c", "import tkinter, venv, ensurepip"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ca_bundled_python(base=None):
    return os.path.join(base or ca_dir(), "python", "bin", "python3")


def _extract_python(tgz, dest, max_files=40000, max_total=700 * 1024 * 1024):
    """Безопасная распаковка сборки Python: только внутри dest, ссылки не выходят наружу, без устройств и лишних размеров."""
    root = os.path.realpath(dest)
    os.makedirs(root, exist_ok=True)

    def inside(path):
        rp = os.path.realpath(path)
        return rp == root or rp.startswith(root + os.sep)
    n = total = 0
    with tarfile.open(tgz, "r:gz") as t:
        for m in t:
            n += 1
            if n > max_files:
                raise LauncherError("В архиве Python слишком много файлов — остановил.")
            name = m.name
            if os.path.isabs(name) or ".." in name.split("/"):
                raise LauncherError("В архиве Python небезопасные пути — остановил.")
            target = os.path.join(root, name)
            if not inside(target):
                raise LauncherError("В архиве Python небезопасные пути — остановил.")
            if m.isdir():
                os.makedirs(target, exist_ok=True)
            elif m.isreg():
                total += m.size
                if total > max_total:
                    raise LauncherError("Архив Python слишком большой — остановил.")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                src = t.extractfile(m)
                with open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
                os.chmod(target, 0o755 if m.mode & 0o111 else 0o644)
            elif m.issym():
                if os.path.isabs(m.linkname) or not inside(os.path.join(os.path.dirname(target), m.linkname)):
                    raise LauncherError("В архиве Python небезопасная ссылка — остановил.")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.lexists(target):
                    os.remove(target)
                os.symlink(m.linkname, target)
            elif m.islnk():
                srcp = os.path.join(root, m.linkname)
                if os.path.isabs(m.linkname) or not inside(srcp) or not os.path.isfile(srcp):
                    raise LauncherError("В архиве Python небезопасная ссылка — остановил.")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.lexists(target):
                    os.remove(target)
                shutil.copy2(srcp, target)
            # устройства, каналы и прочее пропускаем


def ca_fetch_python(note=None, progress=None, base=None):
    """Скачивает и ставит Python с Tk в папку программы (base, по умолчанию — Chat Accounts). Без sudo."""
    note = note or (lambda t: None)
    progress = progress or (lambda p: None)
    arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}.get(platform_machine())
    if not arch:
        raise _ca_fail("Для вашего процессора (%s) нет готового Python. Поставьте Tk командой: %s" % (platform_machine(), CA_APT), CA_APT)
    name = "cpython-%s+%s-%s-unknown-linux-gnu-install_only_stripped.tar.gz" % (PBS_VER, PBS_TAG, arch)
    url = "https://github.com/astral-sh/python-build-standalone/releases/download/%s/%s" % (PBS_TAG, urllib.parse.quote(name))
    d = base or ca_dir()
    os.makedirs(d, exist_ok=True)
    tgz = os.path.join(d, "python.tar.gz.part")
    note("Скачиваю Python с Tk (около 20 МБ, один раз)…")
    download_sha256(url, tgz, PBS_SHA256[arch], progress)
    tmp = os.path.join(d, "python.new")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        note("Распаковываю Python…")
        _extract_python(tgz, tmp)
        if not os.path.isfile(os.path.join(tmp, "python", "bin", "python3")):
            raise LauncherError("В архиве Python нет программы python3 — остановил.")
        shutil.rmtree(os.path.join(d, "python"), ignore_errors=True)
        os.replace(os.path.join(tmp, "python"), os.path.join(d, "python"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            os.remove(tgz)
        except OSError:
            pass


def ca_base_python(note=None, progress=None, base=None):
    """Python, из которого делаем окружение: тот, где уже есть Tk, venv и pip, иначе — свой (в папке base)."""
    forced = os.environ.get("GSL_CA_PYTHON")           # только для проверок
    if forced:
        return forced
    seen = []
    for c in (sys.executable, shutil.which("python3"), "/usr/bin/python3"):
        if c and c not in seen and os.path.isfile(c):
            seen.append(c)
            if _py_has_tk(c):
                return c
    b = ca_bundled_python(base)
    if os.path.isfile(b) and _py_has_tk(b):
        return b
    ca_fetch_python(note, progress, base)
    if not _py_has_tk(b):
        raise _ca_fail("Подготовленный Python не запустился. Поставьте Tk командой: " + CA_APT, CA_APT)
    return b


def ca_venv_has_tk():
    if os.environ.get("GSL_CA_PYTHON"):
        return True
    return os.path.isfile(ca_python()) and _py_has_tk(ca_python())


def ca_install(progress=None, note=None):
    """Скачивает программу и ставит окружение Python. Возвращает {version}."""
    note = note or (lambda t: None)
    progress = progress or (lambda p: None)
    d = ca_dir()
    os.makedirs(os.path.join(d, "assets"), exist_ok=True)
    base = ca_base_url()
    names = [(n, n) for n in CA_FILES] + [("assets/" + n, "assets/" + n) for n in CA_ASSETS]
    for i, (src, dst) in enumerate(names):
        note("Скачиваю %s…" % src)
        data = http_get(base + "/" + src, max_bytes=2 * 1024 * 1024)
        tmp = os.path.join(d, dst + ".new")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, os.path.join(d, dst))
        progress(int(10 + 30 * (i + 1) / len(names)))
    venv_dir = os.path.join(d, "venv")
    if os.path.isfile(ca_python()) and not ca_venv_has_tk():
        note("Переделываю окружение Python: в нём нет Tk…")
        shutil.rmtree(venv_dir, ignore_errors=True)
    if not os.path.isfile(ca_python()):
        base = ca_base_python(note, lambda p: progress(int(40 + p / 10)))
        note("Готовлю окружение Python…")
        r = subprocess.run([base, "-m", "venv", venv_dir], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode != 0 or not os.path.isfile(ca_python()):
            raise _ca_fail("Не получилось создать окружение Python. Выполните в терминале: " + CA_APT, CA_APT)
    progress(50)
    if not os.environ.get("GSL_CA_NO_PIP"):
        note("Ставлю библиотеки Telegram (это занимает пару минут)…")
        r = subprocess.run([ca_python(), "-m", "pip", "install", "-q", "--disable-pip-version-check", "telethon==1.45.0", "py-tgcalls==3.0.1", "pillow==11.1.0"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode != 0:
            tail = r.stdout.decode("utf-8", "replace").strip().splitlines()[-3:]
            raise LauncherError("Не поставились библиотеки Telegram: " + " | ".join(tail)[:300])
    progress(90)
    ca_drop_old_service()
    try:
        ca_make_shortcut()
    except OSError:
        pass                      # ярлык — удобство; без него окно открывается из лаунчера
    progress(100)
    return {"version": ca_version()}


def ca_pids(script="app.py"):
    """Процессы «<script>» из нашей папки (окно Chat Accounts — app.py)."""
    res = []
    target = os.path.join(ca_dir(), script)
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit() or int(pid) == os.getpid():
                continue
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as f:
                    parts = f.read(4096).split(b"\0")
            except OSError:
                continue
            args = [p.decode("utf-8", "replace") for p in parts if p]
            if len(args) >= 2 and args[1] == target:
                res.append(int(pid))
    except OSError:
        pass
    return res


def ca_state():
    """'running' (окно открыто) | 'stopped' | 'none' (не установлено)."""
    if not ca_installed():
        return "none"
    return "running" if ca_pids() else "stopped"


def _ca_fail(text, fix=""):
    err = LauncherError(text)
    err.fix = fix
    return err


def ca_window_log():
    return os.path.join(ca_data_dir(), "window.log")


def ca_diagnose(code, tail):
    """По концу журнала окна — понятная причина и готовая команда (если она есть)."""
    low = (tail or "").lower()
    if "no display name" in low or "couldn't connect to display" in low or "cannot connect to x server" in low or ("display" in low and "tclerror" in low):
        return "Не получилось открыть окно: нет доступа к экрану (запустите лаунчер на рабочем столе, а не по SSH).", ""
    if "no module named 'tkinter'" in low or "no module named '_tkinter'" in low or "libtk" in low or "libtcl" in low:
        return "Не хватает библиотеки Tk для окна.", "sudo apt install -y python3-tk"
    m = re.search(r"no module named '([^']+)'", low)
    if m:
        return "Не хватает библиотеки Python «%s». Нажмите «Обновить» у Chat Accounts — она доставится." % m.group(1), ""
    return "Окно закрылось сразу (код %s)." % code, ""


def ca_window_open(on_closed=None, progress=None):
    """Открывает окно Chat Accounts — то же самое приложение, что .exe в Windows (app.py, tkinter).
    Возвращает False, если окно уже открыто; on_closed вызывается, когда окно закрыли.
    Всё, что окно пишет об ошибках, лежит в файле window.log (показываем его конец, если окно не открылось)."""
    def say(pct, text):
        if progress:
            try:
                progress(pct, text)
            except Exception:
                pass
    say(5, "Проверяю файлы")
    if not ca_installed():
        raise LauncherError("Сначала нажмите «Установить».")
    if ca_pids():
        return False
    d = ca_dir()
    py = ca_python()
    if not ca_venv_has_tk():
        raise CaNeedsRepair("В окружении программы нет Tk — окно не открыть.")
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise LauncherError("Нет экрана для окна: запустите лаунчер на рабочем столе, а не по SSH.")
    os.makedirs(ca_data_dir(), exist_ok=True)
    say(20, "Запускаю")
    log = open(ca_window_log(), "wb")
    try:
        proc = subprocess.Popen([py, os.path.join(d, "app.py")], cwd=d, env=dict(os.environ), stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log, start_new_session=True, close_fds=True)
    finally:
        log.close()

    def wait():
        proc.wait()
        if on_closed:
            on_closed()
    threading.Thread(target=wait, daemon=True).start()
    t0 = time.time()
    for _ in range(30):                                    # до 3 секунд: если окно упадёт при запуске, это видно сразу
        time.sleep(0.1)
        say(min(95, int(round(20 + 75 * (1 - math.exp(-(time.time() - t0) / 1.2))))), "Жду окно приложения")
        if proc.poll() is not None:
            break
    if proc.poll() not in (None, 0):
        tail = _log_tail(ca_window_log()) if os.path.exists(ca_window_log()) else ""
        why, fix = ca_diagnose(proc.returncode, tail)
        lines = [ln for ln in tail.strip().splitlines() if ln.strip()][-4:]
        more = ("\nПоследние строки журнала (%s):\n%s" % (ca_window_log(), "\n".join(lines))) if lines else ""
        raise _ca_fail((why + (" Выполните в терминале: " + fix if fix else "") + more).strip(), fix)
    say(100, "Готово")
    return True


def ca_counts():
    """(аккаунтов, скриптов) — читаем файлы напрямую, без Telegram и окружения Python."""
    def load(n):
        try:
            with open(os.path.join(ca_data_dir(), n), "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    a, s = load("accounts.json"), load("scripts.json")
    return (len(a) if isinstance(a, dict) else 0, len(s) if isinstance(s, list) else 0)


def ca_remove():
    """Убирает программу. Входы аккаунтов и скрипты (папка данных) остаются: удалить их — отдельное решение человека."""
    for pid in ca_pids():
        try:
            os.kill(pid, 15)
        except OSError:
            pass
    ca_drop_old_service()
    for f in ca_shortcut_paths():
        try:
            os.remove(f)
        except OSError:
            pass
    shutil.rmtree(ca_dir(), ignore_errors=True)


# ---------------------------------------------------------------- Ghost Shell Recorder: то же окно, что в Windows (из Tools/GhostRecorder)
# Запись видеочата Telegram: вход по api_id/api_hash и коду, скрипт в окне, «Запустить». Живёт, пока окно открыто и компьютер не спит.
RC_MODULES = ["__init__", "__main__", "api", "app", "deliver", "joiner", "login", "model", "ownrec", "report", "runner", "script", "session", "store", "timegrid"]
RC_FILES = ["run.py"] + ["ghostrec/%s.py" % n for n in RC_MODULES]
RC_ICON = "Tools/ChatAccounts/assets/ca.png"          # своего значка у программы нет — тот же, что у Chat Accounts
RC_BIN = "ghost-recorder"


def rc_dir():
    return os.path.join(data_dir(), "ghost-recorder")


def rc_data_dir():
    """Где программа хранит вход, скрипты и журнал (то же место, что у store.py)."""
    if os.environ.get("GSR_DIR"):
        return os.environ["GSR_DIR"]
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "ghost-shell-recorder")


def rc_python():
    return os.path.join(rc_dir(), "venv", "bin", "python")


def rc_base_url():
    return "%s/%s/launcher/main/Tools/GhostRecorder" % (RAW, OWNER)


def rc_version():
    try:
        with open(os.path.join(rc_dir(), "ghostrec", "__init__.py"), "r", encoding="utf-8") as f:
            m = re.search(r"VERSION\s*=\s*['\"](\d+\.\d+\.\d+)['\"]", f.read())
        return m.group(1) if m else None
    except OSError:
        return None


def rc_installed():
    return bool(rc_version() and os.path.isfile(rc_python()) and os.path.isfile(os.path.join(rc_dir(), "run.py")))


def rc_remote_version():
    try:
        m = re.search(r"VERSION\s*=\s*['\"](\d+\.\d+\.\d+)['\"]", http_get(rc_base_url() + "/ghostrec/__init__.py", max_bytes=4096).decode("utf-8", "replace"))
        return m.group(1) if m else None
    except Exception:
        return None


def rc_window_log():
    return os.path.join(rc_data_dir(), "window.log")


def rc_shortcut_paths():
    p = paths()
    return os.path.join(p["bin"], RC_BIN), os.path.join(p["applications"], RC_BIN + ".desktop")


def rc_make_shortcut():
    """Команда и ярлык «Ghost Shell Recorder» в меню приложений: окно открывается и без лаунчера."""
    exe, desk = rc_shortcut_paths()
    d = rc_dir()
    os.makedirs(os.path.dirname(exe), exist_ok=True)
    os.makedirs(os.path.dirname(desk), exist_ok=True)
    with open(exe, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\nmkdir -p "%s"\ncd "%s" && exec "%s" "%s" "$@" >> "%s" 2>&1\n' % (rc_data_dir(), d, rc_python(), os.path.join(d, "run.py"), rc_window_log()))
    os.chmod(exe, 0o755)
    icon = os.path.join(d, "icon.png")
    with open(desk, "w", encoding="utf-8") as f:
        f.write(desktop_entry("Ghost Shell Recorder", "Запись видеочата Telegram по расписанию", _exec_quote(exe), icon if os.path.exists(icon) else "utilities-terminal"))


def rc_venv_has_tk():
    if os.environ.get("GSL_CA_PYTHON"):
        return True
    return os.path.isfile(rc_python()) and _py_has_tk(rc_python())


def rc_install(progress=None, note=None):
    """Скачивает программу и ставит окружение Python. Возвращает {version}."""
    note = note or (lambda t: None)
    progress = progress or (lambda p: None)
    d = rc_dir()
    base = rc_base_url()
    names = [(n, n) for n in RC_FILES]
    os.makedirs(os.path.join(d, "ghostrec"), exist_ok=True)
    for i, (src, dst) in enumerate(names):
        note("Скачиваю %s…" % src)
        data = http_get(base + "/" + src, max_bytes=2 * 1024 * 1024)
        tmp = os.path.join(d, dst + ".new")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, os.path.join(d, dst))
        progress(int(10 + 30 * (i + 1) / len(names)))
    try:                                       # значок: не вышло — не беда, будет общий
        data = http_get("%s/%s/launcher/main/%s" % (RAW, OWNER, RC_ICON), max_bytes=2 * 1024 * 1024)
        with open(os.path.join(d, "icon.png"), "wb") as f:
            f.write(data)
    except Exception:
        pass
    venv_dir = os.path.join(d, "venv")
    if os.path.isfile(rc_python()) and not rc_venv_has_tk():
        note("Переделываю окружение Python: в нём нет Tk…")
        shutil.rmtree(venv_dir, ignore_errors=True)
    if not os.path.isfile(rc_python()):
        py = ca_base_python(note, lambda p: progress(int(40 + p / 10)), d)
        note("Готовлю окружение Python…")
        r = subprocess.run([py, "-m", "venv", venv_dir], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode != 0 or not os.path.isfile(rc_python()):
            raise _ca_fail("Не получилось создать окружение Python. Выполните в терминале: " + CA_APT, CA_APT)
    progress(50)
    if not os.environ.get("GSL_CA_NO_PIP"):
        note("Ставлю библиотеки Telegram (это занимает пару минут)…")
        r = subprocess.run([rc_python(), "-m", "pip", "install", "-q", "--disable-pip-version-check", "telethon==1.45.0", "py-tgcalls==3.0.1", "pillow==11.1.0"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode != 0:
            tail = r.stdout.decode("utf-8", "replace").strip().splitlines()[-3:]
            raise LauncherError("Не поставились библиотеки Telegram: " + " | ".join(tail)[:300])
    progress(90)
    try:
        rc_make_shortcut()
    except OSError:
        pass                      # ярлык — удобство; без него окно открывается из лаунчера
    progress(100)
    return {"version": rc_version()}


def rc_pids():
    """Процессы окна Recorder (run.py из нашей папки)."""
    res = []
    target = os.path.join(rc_dir(), "run.py")
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit() or int(pid) == os.getpid():
                continue
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as f:
                    parts = f.read(4096).split(b"\0")
            except OSError:
                continue
            args = [p.decode("utf-8", "replace") for p in parts if p]
            if len(args) >= 2 and args[1] == target:
                res.append(int(pid))
    except OSError:
        pass
    return res


def rc_state():
    """'running' (окно открыто) | 'stopped' | 'none' (не установлено)."""
    if not rc_installed():
        return "none"
    return "running" if rc_pids() else "stopped"


def rc_diagnose(code, tail):
    why, fix = ca_diagnose(code, tail)
    return why.replace("у Chat Accounts", "у Ghost Shell Recorder"), fix


def rc_window_open(on_closed=None, progress=None):
    """Открывает окно Recorder — то же приложение, что в Windows (run.py → ghostrec, tkinter).
    False, если окно уже открыто; on_closed вызывается, когда окно закрыли. Всё, что окно пишет об ошибках, лежит в window.log."""
    def say(pct, text):
        if progress:
            try:
                progress(pct, text)
            except Exception:
                pass
    say(5, "Проверяю файлы")
    if not rc_installed():
        raise LauncherError("Сначала нажмите «Установить».")
    if rc_pids():
        return False
    d = rc_dir()
    if not rc_venv_has_tk():
        raise CaNeedsRepair("В окружении программы нет Tk — окно не открыть.")
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise LauncherError("Нет экрана для окна: запустите лаунчер на рабочем столе, а не по SSH.")
    os.makedirs(rc_data_dir(), exist_ok=True)
    say(20, "Запускаю")
    log = open(rc_window_log(), "wb")
    try:
        proc = subprocess.Popen([rc_python(), os.path.join(d, "run.py")], cwd=d, env=dict(os.environ), stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log, start_new_session=True, close_fds=True)
    finally:
        log.close()

    def wait():
        proc.wait()
        if on_closed:
            on_closed()
    threading.Thread(target=wait, daemon=True).start()
    t0 = time.time()
    for _ in range(30):                                    # до 3 секунд: если окно упадёт при запуске, это видно сразу
        time.sleep(0.1)
        say(min(95, int(round(20 + 75 * (1 - math.exp(-(time.time() - t0) / 1.2))))), "Жду окно приложения")
        if proc.poll() is not None:
            break
    if proc.poll() not in (None, 0):
        tail = _log_tail(rc_window_log()) if os.path.exists(rc_window_log()) else ""
        why, fix = rc_diagnose(proc.returncode, tail)
        lines = [ln for ln in tail.strip().splitlines() if ln.strip()][-4:]
        more = ("\nПоследние строки журнала (%s):\n%s" % (rc_window_log(), "\n".join(lines))) if lines else ""
        raise _ca_fail((why + (" Выполните в терминале: " + fix if fix else "") + more).strip(), fix)
    say(100, "Готово")
    return True


def rc_remove():
    """Убирает программу. Вход, скрипты и журнал (папка данных) остаются: удалить их — отдельное решение человека."""
    for pid in rc_pids():
        try:
            os.kill(pid, 15)
        except OSError:
            pass
    for f in rc_shortcut_paths():
        try:
            os.remove(f)
        except OSError:
            pass
    shutil.rmtree(rc_dir(), ignore_errors=True)


def find_extra(cat, key):
    key = (key or "").lower()
    return next((i for i in cat if i["id"] == key), None)


# ---------------------------------------------------------------- текстовый режим

def cli(argv):
    cmd = argv[0] if argv else ""

    def say(t):
        print(t, flush=True)

    def bar(pct):
        sys.stdout.write("\r  %3d%%" % pct)
        if pct >= 100:
            sys.stdout.write("\n")
        sys.stdout.flush()

    try:
        if cmd == "status":
            st = status()
            say("Ghost Shell Launcher %s" % VERSION)
            say("%s: %s" % (APP["name"], ("установлен, версия " + st["version"]) if st["installed"] else "не установлен"))
        elif cmd in ("install", "update"):
            cur, newer, rel = check_update() if cmd == "update" else (None, True, find_release())
            if cmd == "update" and not newer:
                say("Уже последняя версия (%s)." % cur)
                return 0
            v = install_terminal(bar, say)
            say("Готово: %s %s." % (APP["name"], v))
        elif cmd == "check":
            cur, newer, rel = check_update()
            say("Установлена: %s · вышла: %s%s" % (cur or "нет", rel["version"], " — есть обновление" if newer and cur else ""))
        elif cmd == "autostart":
            arg = (argv[1] if len(argv) > 1 else "status").lower()
            if arg in ("on", "off"):
                tray_save(arg == "on")
                autostart_set(arg == "on")
            say("Работа в трее и запуск вместе с системой: %s" % ("включены" if autostart_on() and tray_wanted() else "выключены"))
        elif cmd == "update-all":
            cat = extras_catalog()
            chk = check_everything(cat)
            todo = 0
            if chk["terminal"] and chk["terminal"][0] and chk["terminal"][1]:
                say("Обновляю %s…" % APP["name"])
                install_terminal(bar, say)
                todo += 1
            for it in cat:
                if chk["extras"].get(it["id"]) == "newer":
                    say("Обновляю %s…" % it["name"])
                    install_extra(it, bar, say)
                    todo += 1
            if chk["launcher"]:
                say("Обновляю лаунчер до %s…" % chk["launcher"])
                self_update(say)
                todo += 1
            say("Готово: обновлено %d." % todo if todo else "Всё уже последней версии.")
        elif cmd in ("chat-accounts", "ca"):
            sub = argv[1] if len(argv) > 1 else "status"
            if sub == "install":
                r = ca_install(bar, say)
                say("Готово: Chat Accounts %s. Откройте окно: ghost-shell-launcher chat-accounts open" % r["version"])
                if not shutil.which("ffmpeg"):
                    say("Для записи видеочата нужен ffmpeg: sudo apt install -y ffmpeg")
            elif sub == "status":
                a, sc = ca_counts()
                say("Chat Accounts: %s · %s · аккаунтов %d, скриптов %d" % (ca_version() or "не установлен", {"running": "окно открыто", "stopped": "окно закрыто", "none": "—"}[ca_state()], a, sc))
            elif sub == "open":
                try:
                    opened = ca_window_open()
                except CaNeedsRepair:
                    say("Нет Tk для окна — готовлю свой Python (около 20 МБ, один раз)…")
                    ca_install(bar, say)
                    opened = ca_window_open()
                say("Окно открыто." if opened else "Окно уже открыто.")
            elif sub == "remove":
                ca_remove(); say("Программа убрана. Входы аккаунтов и скрипты остались в %s." % ca_data_dir())
            else:
                say("chat-accounts: install | open | status | remove")
                return 2
        elif cmd in ("recorder", "rc"):
            sub = argv[1] if len(argv) > 1 else "status"
            if sub == "install":
                r = rc_install(bar, say)
                say("Готово: Ghost Shell Recorder %s. Откройте окно: ghost-shell-launcher recorder open" % r["version"])
            elif sub == "status":
                say("Ghost Shell Recorder: %s · %s" % (rc_version() or "не установлен", {"running": "окно открыто", "stopped": "окно закрыто", "none": "—"}[rc_state()]))
            elif sub == "open":
                try:
                    opened = rc_window_open()
                except CaNeedsRepair:
                    say("Нет Tk для окна — готовлю свой Python (около 20 МБ, один раз)…")
                    rc_install(bar, say)
                    opened = rc_window_open()
                say("Окно открыто." if opened else "Окно уже открыто.")
            elif sub == "remove":
                rc_remove(); say("Программа убрана. Вход, скрипты и журнал остались в %s." % rc_data_dir())
            else:
                say("recorder: install | open | status | remove")
                return 2
        elif cmd == "list":
            for it in extras_catalog():
                st = extra_state(it)
                say("%-16s %-14s %s%s" % (it["id"], it["name"], {"deb": "пакет .deb", "tar": "программа", "ext": "расширение для браузера", "appimage": "программа", "pyapp": "программа", "file": "файл для другой системы"}[it["kind"]], " — скачано" if st else ""))
        elif cmd == "get":
            it = find_extra(extras_catalog(), argv[1] if len(argv) > 1 else "")
            if not it:
                say("Нет такой программы. Список: ghost-shell-launcher list")
                return 2
            r = install_extra(it, bar, say)
            say("Готово: " + r["path"] + ("" if r["verified"] else "\n(контрольной суммы в релизе нет — файл не сверялся)"))
            say(r["hint"])
        elif cmd == "drop":
            it = find_extra(extras_catalog(), argv[1] if len(argv) > 1 else "")
            say("Удалено." if it and remove_extra(it) else "Нечего удалять.")
        elif cmd == "run":
            run_terminal()
        elif cmd in ("remove", "uninstall"):
            remove_terminal()
            say("Удалено.")
        elif cmd == "install-self":
            w = self_install()
            say("Лаунчер установлен: команда %s и ярлык в меню приложений." % w)
        elif cmd == "self-update":
            v = self_update(say)
            say("Лаунчер обновлён до %s." % v if v else "Лаунчер последней версии (%s)." % VERSION)
        elif cmd == "account":
            a = read_account()
            say("Вошли: %s (%s)" % (a["name"] or a["id"] if a["kind"] == "email" else a["name"] or "токен", a["role"]) if a else "Вход не выполнен.")
        elif cmd == "login":
            if len(argv) < 2:
                say("Использование: ghost-shell-launcher login <почта>   или   login-token <токен>")
                return 2
            def ev(kind, rid):
                say("Заявка отправлена. Откройте в Telegram бота и нажмите «Разрешить» (жду до 5 минут)…")
            a = login_by_email(argv[1], ev)
            say("Вы вошли: %s (%s)." % (a["name"] or a["id"], a["role"]))
        elif cmd == "login-token":
            if len(argv) < 2:
                say("Использование: ghost-shell-launcher login-token <токен>")
                return 2
            a = login_by_token(argv[1])
            say("Вход по токену выполнен.")
        elif cmd == "logout":
            forget_account()
            say("Вы вышли.")
        elif cmd in ("version", "--version", "-V"):
            say(VERSION)
        elif cmd in ("help", "--help", "-h"):
            say(USAGE)
        else:
            say(USAGE)
            return 2
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # человеку — понятная причина, а не трассировка
        print("Ошибка: " + explain(e), file=sys.stderr)
        if os.environ.get("GSL_DEBUG"):
            raise
        return 1


USAGE = """Ghost Shell Launcher %s (Linux)

  ghost-shell-launcher            окно (если есть экран и GTK), иначе эта подсказка
  ghost-shell-launcher status     что установлено
  ghost-shell-launcher autostart [on|off]   работа в трее и запуск вместе с системой
  ghost-shell-launcher install    установить Ghost Shell Terminal
  ghost-shell-launcher update     обновить, если вышла новая версия
  ghost-shell-launcher check      узнать, что вышло
  ghost-shell-launcher update-all обновить всё, что установлено и скачано (и сам лаунчер)
  ghost-shell-launcher run        запустить
  ghost-shell-launcher remove     удалить приложение (лаунчер остаётся)
  ghost-shell-launcher account | login <почта> | login-token <токен> | logout   вход, как в лаунчере для Windows
  ghost-shell-launcher chat-accounts <install|open|status|remove>   Chat Accounts — то же окно, что в Windows
  ghost-shell-launcher recorder <install|open|status|remove>        Ghost Shell Recorder — запись видеочата, то же окно, что в Windows
  ghost-shell-launcher list       программы и расширения для Linux (Косынка, Phonecast, Tab Unloader, Mask Plus)
  ghost-shell-launcher get <имя>  скачать и разложить (имя — из списка), в конце подскажет, что делать дальше
  ghost-shell-launcher drop <имя> убрать скачанное
  ghost-shell-launcher install-self   поставить сам лаунчер (команда + ярлык в меню)
  ghost-shell-launcher self-update    обновить сам лаунчер
""" % VERSION


# ---------------------------------------------------------------- окно (GTK 3)

CSS = b"""
* { font-family: "Segoe UI Variable", "Segoe UI", "Noto Sans", "Cantarell", "DejaVu Sans", sans-serif; }
window { background-color: #12071F; }
label { color: #F7F2FF; font-size: 14px; }
headerbar { background-image: none; background-color: #1B0F2E; border: none; box-shadow: none; min-height: 44px; padding: 0 6px; }
headerbar label { font-size: 12px; }
headerbar button.titlebutton { background-image: none; background-color: transparent; border: none; box-shadow: none; min-width: 38px; min-height: 30px; padding: 0; border-radius: 4px; }
headerbar button.titlebutton:hover { background-color: #261640; }
headerbar button.titlebutton.close:hover { background-color: #FF3131; }
.sidebar { background-color: #1B0F2E; border: 1px solid #3B2A5C; border-radius: 12px; padding: 18px 12px 14px 12px; }
.island { background-color: #1B0F2E; border: 1px solid #3B2A5C; border-radius: 12px; }
.brand { font-size: 14px; font-weight: 600; }
.navbtn { background-image: none; background-color: transparent; border: none; box-shadow: none; border-radius: 4px; padding: 9px 10px; }
.navbtn:hover { background-color: #1B0F2E; }
.navbtn.selected { background-color: #261640; }
.navbtn:disabled label { color: #6B5F8A; }
.glyph { color: #F5C542; font-size: 15px; }
.navbtn:disabled .glyph { color: #4B3A75; }
.page-title { font-size: 22px; font-weight: 600; }
.muted { color: #B8A8D8; font-size: 13px; }
.small { color: #B8A8D8; font-size: 12px; }
.name { color: #F7F2FF; font-size: 17px; font-weight: 600; }
.tile { background-color: #261640; border: 1px solid #3B2A5C; border-radius: 8px; }
.tile:hover { border-color: #8B5CF6; }
.bigglyph { color: #F5C542; font-size: 120px; opacity: 0.12; margin: -18px -22px 0 0; }
.tile button { padding: 8px 12px; font-size: 13px; }
button.updbtn { background-color: #3A2F14; border-color: #F5C542; }
button.updbtn label { color: #F5C542; font-weight: 600; }
button.menuitem { background-color: transparent; border-color: transparent; padding: 6px 12px; }
button.menuitem:hover { background-color: #2A1B47; }
button.menudanger label { color: #FF3131; }
popover, popover.background { background-color: #1B0F2E; border: 1px solid #3B2A5C; border-radius: 8px; }
dialog.background, messagedialog.background { background-color: #1B0F2E; }
dialog label, messagedialog label { color: #F7F2FF; }
dialog label.muted { color: #B8A8D8; }
.tile button label { font-size: 13px; }
.chip { border: 1px solid #6B58A0; border-radius: 4px; padding: 3px 12px; font-size: 12px; }
.chip-ok { border-color: #00BF63; color: #00BF63; }
.chip-new { background-color: #F5C542; border-color: #F5C542; color: #12071F; font-weight: 600; }
.ok { color: #00BF63; }
.warn { color: #F5C542; }
.bad { color: #FF3131; }
.updbar { background-color: #2B2208; border-bottom: 1px solid #F5C542; padding: 8px 14px; }
.updtext { color: #F5C542; font-weight: 600; }
.toast { background-color: #261640; border: 1px solid #3B2A5C; border-radius: 8px; padding: 10px 18px; }
button { background-image: none; background-color: #261640; color: #F7F2FF; border: 1px solid #3B2A5C; border-radius: 4px; padding: 7px 16px; box-shadow: none; text-shadow: none; }
button label { color: #F7F2FF; }
button:hover { background-color: #31205A; border-color: #5B4A8A; }
button:disabled, button:disabled label { color: #7D6EA3; background-color: #1B0F2E; border-color: #3B2A5C; }
button.primary { background-color: #F5C542; border-color: #F5C542; }
button.primary label { color: #12071F; font-weight: 600; }
button.primary:hover { background-color: #FFD66B; border-color: #FFD66B; }
button.primary:disabled { background-color: #3A2F14; border-color: #3A2F14; }
button.primary:disabled label { color: #7D6EA3; }
button.danger { background-color: #3A1220; border-color: #7A2330; }
button.danger label { color: #FF3131; }
button.danger:hover { background-color: #4A1626; }
button.warn { background-color: #F5C542; border-color: #F5C542; }
button.warn label { color: #12071F; font-weight: 600; }
button.warn:hover { background-color: #FFD66B; }
button.flat { background-color: transparent; border-color: transparent; }
button.flat:hover { background-color: #261640; }
.launch-pct { color: #F5C542; font-size: 22px; font-weight: 800; }
progressbar trough { background-color: #3B2A5C; min-height: 4px; border-radius: 2px; border: none; }
progressbar progress { background-color: #F5C542; min-height: 4px; border-radius: 2px; border: none; }
scrollbar slider { background-color: #4B3A75; border-radius: 4px; min-width: 6px; }
entry { background-color: #1B0F2E; color: #F7F2FF; border: 1px solid #3B2A5C; border-radius: 4px; padding: 6px 10px; caret-color: #F5C542; }
entry:focus { border-color: #F5C542; }
.acc-card { background-color: #1B0F2E; border: 1px solid #3B2A5C; border-radius: 10px; padding: 20px; }
.gav { border-radius: 999px; }
.gav0 { background-image: linear-gradient(135deg, #00BF63, #7CFFB2); }
.gav1 { background-image: linear-gradient(135deg, #F5C542, #FFE9A3); }
.gav2 { background-image: linear-gradient(135deg, #FF8A3D, #FFD08A); }
.gav3 { background-image: linear-gradient(135deg, #FF4D8D, #FFA3C4); }
.gav4 { background-image: linear-gradient(135deg, #14B8A6, #86EFAC); }
.gav5 { background-image: linear-gradient(135deg, #22D3EE, #A5F3FC); }
.gav6 { background-image: linear-gradient(135deg, #FF3131, #FF8F6B); }
.gav7 { background-image: linear-gradient(135deg, #12071F, #3B1A6B); }
.acc-err { color: #FF6B6B; }
.acc-ok { color: #00BF63; }
.dl-card { background-color: #1B0F2E; border: 1px solid #3B2A5C; border-radius: 8px; padding: 16px; }
.dl-icon { background-color: #261640; border-radius: 8px; }
.dl-icon label { color: #F5C542; font-size: 44px; }
.pill { background-color: #F5C542; color: #12071F; border-radius: 18px; padding: 6px 20px; font-size: 14px; }
.bar { background-color: #F5C542; border-radius: 1px; }
.barbox { background-color: #3B2A5C; border-radius: 4px; }
"""


def make_tray(win, Gtk, GLib):
    """Значок в трее: нажатие — окно, меню — «Открыть», «Работать в трее», «Выйти совсем». Нет трея (Wayland, Chromebook) — None."""
    icon_dir = ""
    for d in _icon_sources():
        if os.path.isfile(os.path.join(d, "ghost-shell-launcher.png")):
            icon_dir = d
            break
    menu = Gtk.Menu()
    it_open = Gtk.MenuItem.new_with_label("Открыть Ghost Shell Launcher")
    it_open.connect("activate", lambda *_: win.show_from_tray())
    it_bg = Gtk.CheckMenuItem.new_with_label("Работать в трее (запускать с системой)")
    it_bg.set_active(tray_wanted())

    def toggled(item):
        on = item.get_active()
        tray_save(on)
        autostart_set(on)
        if not on:
            win.tray = None          # окно снова закрывается по-настоящему; значок убирается при выходе
    it_bg.connect("toggled", toggled)
    it_quit = Gtk.MenuItem.new_with_label("Закрыть лаунчер совсем")
    it_quit.connect("activate", lambda *_: Gtk.main_quit())
    for it in (it_open, Gtk.SeparatorMenuItem(), it_bg, Gtk.SeparatorMenuItem(), it_quit):
        menu.append(it)
    menu.show_all()
    # 1) AppIndicator (GNOME с расширением, KDE, XFCE, MATE, Cinnamon)
    for name in ("AyatanaAppIndicator3", "AppIndicator3"):
        try:
            import gi
            gi.require_version(name, "0.1")
            AI = __import__("gi.repository", fromlist=[name]).__getattribute__(name)
            ind = AI.Indicator.new_with_path("ghost-shell-launcher", "ghost-shell-launcher", AI.IndicatorCategory.APPLICATION_STATUS, icon_dir) if icon_dir \
                else AI.Indicator.new("ghost-shell-launcher", "ghost-shell-launcher", AI.IndicatorCategory.APPLICATION_STATUS)
            ind.set_status(AI.IndicatorStatus.ACTIVE)
            ind.set_menu(menu)
            ind.set_secondary_activate_target(it_open)
            return ind
        except Exception:
            continue
    # 2) старый значок GTK (работает на X11 с трей-панелью)
    try:
        if icon_dir:
            st = Gtk.StatusIcon.new_from_file(os.path.join(icon_dir, "ghost-shell-launcher.png"))
        else:
            st = Gtk.StatusIcon.new_from_icon_name("ghost-shell-launcher")
        st.set_tooltip_text("Ghost Shell Launcher")
        if not st.is_embedded():
            st.set_visible(False)
            return None
        st.connect("activate", lambda *_: win.show_from_tray())
        st.connect("popup-menu", lambda icon, btn, t: menu.popup(None, None, Gtk.StatusIcon.position_menu, icon, btn, t))
        return st
    except Exception:
        return None


def run_gui(on_ready=None, start_hidden=False):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, GLib, Gdk, GdkPixbuf, Pango

    # значок окна (панель задач, переключатель окон) и значки в меню приложений — нынешний логотип, а не прежний
    try:
        refresh_icons()
    except Exception:
        pass
    for _d in _icon_sources():
        _f = os.path.join(_d, "ghost-shell-launcher.png")
        if os.path.isfile(_f):
            try:
                Gtk.Window.set_default_icon_from_file(_f)
            except Exception:
                pass
            break

    def lbl(text="", cls=None, xalign=0.0, wrap=False, sel=False):
        l = Gtk.Label(label=text)
        l.set_xalign(xalign)
        if cls:
            for c in cls.split():
                l.get_style_context().add_class(c)
        if wrap:
            l.set_line_wrap(True)
        if sel:
            l.set_selectable(True)
        return l

    def btn(text, cls=None, cb=None):
        b = Gtk.Button(label=text)
        if cls:
            b.get_style_context().add_class(cls)
        if cb:
            b.connect("clicked", lambda *_: cb())
        return b

    def clear(box):
        for c in box.get_children():
            box.remove(c)

    class LaunchWin(Gtk.Window):
        """Окно «приложение открывается» — то же, что в Windows-лаунчере: кольцо с процентами внутри, справа логотип, название и шаг.
        Кольцо рисуется без cairo (его в минимальном контейнере Linux нет): кадр собирается из пикселей и кладётся в Gtk.Image."""
        RING = 104

        def __init__(self, main, name, key):
            super().__init__(title="Запуск")
            self.set_transient_for(main)
            self.set_modal(False)
            self.set_decorated(False)
            self.set_resizable(False)
            self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
            self.set_default_size(420, 150)
            frame = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
            frame.get_style_context().add_class("tile")
            frame.set_border_width(20)
            ov = Gtk.Overlay()
            self.ring = Gtk.Image()
            ov.add(self.ring)
            self.pct = lbl("0%", "launch-pct", xalign=0.5)
            self.pct.set_halign(Gtk.Align.CENTER)
            self.pct.set_valign(Gtk.Align.CENTER)
            ov.add_overlay(self.pct)
            ov.set_size_request(self.RING, self.RING)
            frame.pack_start(ov, False, False, 0)
            right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            right.set_valign(Gtk.Align.CENTER)
            head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            img = main.icon_image(key, 36)
            if img:
                head.pack_start(img, False, False, 0)
            head.pack_start(lbl(name, "name"), False, False, 0)
            right.pack_start(head, False, False, 0)
            self.stage = lbl("Приложение открывается…", "muted")
            right.pack_start(self.stage, False, False, 0)
            frame.pack_start(right, True, True, 0)
            self.add(frame)
            self.set(0, "Приложение открывается…")
            self.show_all()

        def set(self, pct, text):
            pct = max(0, min(100, int(pct)))
            try:
                data = ring_rgba(self.RING, pct)
                self.ring.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, True, 8,
                                                                         self.RING, self.RING, self.RING * 4))
            except Exception:
                pass
            self.pct.set_text("%d%%" % pct)
            self.stage.set_text(text)
            return False

    class OpsWin(Gtk.Window):
        """Окно «Очередь»: что качается сейчас (с графиком скорости), что ждёт, чем закончилось."""

        def __init__(self, main):
            super().__init__(title="Очередь")
            self.main = main
            self.set_default_size(760, 620)
            self.set_transient_for(main)
            hb = Gtk.HeaderBar()
            hb.set_show_close_button(True)
            hb.set_decoration_layout(":minimize,maximize,close")
            hb.pack_start(lbl("Очередь"))
            self.set_titlebar(hb)
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            self.body.set_border_width(22)
            sw.add(self.body)
            self.add(sw)
            self.chart = None
            self.tick_id = GLib.timeout_add(1000, self.tick)
            self.connect("destroy", self.on_destroy)
            self.render()

        def on_destroy(self, *_):
            if self.tick_id:
                GLib.source_remove(self.tick_id)
                self.tick_id = 0
            self.main.ops_win = None

        def tick(self):
            for op in self.main.ops.snapshot():
                if op.state == "running":
                    op.speeds.append(op.speed() or 0)
                    del op.speeds[:-60]
            self.render()
            return True

        def render(self):
            clear(self.body)
            snap = self.main.ops.snapshot()
            cur = next((o for o in snap if o.state == "running"), None)
            queued = [o for o in snap if o.state == "queued"]
            done = [o for o in snap if o.state in ("done", "failed", "cancelled")]
            if cur:
                card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
                card.get_style_context().add_class("dl-card")
                icon = Gtk.Box()
                icon.get_style_context().add_class("dl-icon")
                icon.set_size_request(110, 110)
                icon.set_valign(Gtk.Align.START)
                g = self.main.icon_image(cur.key, 84) or lbl(self.main.glyph_for(cur.key), None, 0.5)
                icon.pack_start(g, True, True, 0)
                card.pack_start(icon, False, False, 0)
                mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                head = "%s · %s" % (cur.title, cur.phase or cur.kind)
                if cur.pct is not None and cur.state == "running" and not (cur.phase or "").endswith("%"):
                    head += " %d%%" % cur.pct
                mid.pack_start(lbl(head, "name", wrap=True), False, False, 0)
                sp = cur.speed()
                mid.pack_start(lbl(fmt_speed(sp) if sp else "…", "small"), False, False, 0)
                bar = Gtk.ProgressBar()
                bar.set_fraction((cur.pct or 0) / 100.0)
                mid.pack_start(bar, False, False, 6)
                # график скорости: столбики за последнюю минуту
                chart = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=1)
                chart.get_style_context().add_class("barbox")
                chart.set_size_request(-1, 64)
                chart.set_valign(Gtk.Align.END)
                sp_hist = (cur.speeds + [sp or 0])[-60:]
                top = max(sp_hist + [1.0])
                for v in [0] * (60 - len(sp_hist)) + sp_hist:
                    b = Gtk.Box()
                    b.get_style_context().add_class("bar")
                    b.set_size_request(5, max(1, int(60 * v / top)))
                    b.set_valign(Gtk.Align.END)
                    chart.pack_start(b, True, True, 0)
                mid.pack_start(chart, True, True, 0)
                card.pack_start(mid, True, True, 0)
                side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                eta = cur.eta()
                side.pack_start(lbl("Осталось: %s" % (("%d с" % eta) if eta is not None else "—"), "pill", 0.5), False, False, 0)
                side.pack_start(lbl("Скорость: %s" % fmt_speed(sp), "pill", 0.5), False, False, 0)
                side.set_valign(Gtk.Align.CENTER)
                card.pack_start(side, False, False, 0)
                self.body.pack_start(card, False, False, 0)
            elif not queued and not done:
                self.body.pack_start(lbl("Сейчас ничего не скачивается и не ждёт своей очереди.", "muted", wrap=True), False, False, 0)
            if queued:
                self.body.pack_start(lbl("В очереди · %d" % len(queued), "muted"), False, False, 6)
                for i, o in enumerate(queued):
                    r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
                    r.get_style_context().add_class("dl-card")
                    ic = Gtk.Box()
                    ic.get_style_context().add_class("dl-icon")
                    ic.set_size_request(64, 64)
                    g = self.main.icon_image(o.key, 44) or lbl(self.main.glyph_for(o.key), None, 0.5)
                    ic.pack_start(g, True, True, 0)
                    r.pack_start(ic, False, False, 0)
                    t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    t.set_valign(Gtk.Align.CENTER)
                    t.pack_start(lbl(o.title, "name"), False, False, 0)
                    t.pack_start(lbl("%s · %s" % (o.kind, "следующий" if i == 0 else "ждёт"), "muted"), False, False, 0)
                    r.pack_start(t, True, True, 0)
                    bx = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                    up = btn("▲ Выше", None, lambda k=o.key: self.main.ops.move_up(k))
                    up.set_sensitive(i > 0)
                    bx.pack_start(up, False, False, 0)
                    bx.pack_start(btn("Убрать", None, lambda k=o.key: self.main.ops.remove(k)), False, False, 0)
                    r.pack_start(bx, False, False, 0)
                    self.body.pack_start(r, False, False, 0)
            if done:
                self.body.pack_start(lbl("Готово", "muted"), False, False, 10)
                grid = Gtk.Grid()
                grid.set_column_spacing(24)
                grid.set_row_spacing(8)
                for n, o in enumerate(reversed(done)):
                    grid.attach(lbl(o.title, "name"), 0, n, 1, 1)
                    if o.state == "done":
                        grid.attach(lbl("Готово" + (" — " + o.note if o.note else ""), "ok", wrap=True), 1, n, 1, 1)
                    elif o.state == "failed":
                        grid.attach(lbl("Не вышло: " + o.error, "bad", wrap=True), 1, n, 1, 1)
                    else:
                        grid.attach(lbl("Отменено", "muted"), 1, n, 1, 1)
                self.body.pack_start(grid, False, False, 0)
                self.body.pack_start(btn("Очистить список", "flat", lambda: self.main.ops.clear_finished()), False, False, 6)
            self.body.show_all()

    class Win(Gtk.Window):
        def __init__(self):
            super().__init__(title="Ghost Shell Launcher")
            self.set_default_size(1100, 740)
            self.set_size_request(760, 520)
            self.release = None
            self.cat = []
            self.view = "apps"
            self.tchk = None            # (текущая, новая|None, выпуск) или None
            self.xstate = {}            # id → none/ok/newer/unknown
            self.sizes = {}             # id программы → размер
            self.fcat = []              # то, что есть только для других систем
            self.pcat = []              # Android-приложения проекта (вкладка «Телефон»)
            self.phone_tab = "apps"     # apps — приложения, help — как это работает
            self.xfix = {}              # программа → готовая команда, если ей не хватает системных библиотек
            self.fontcmd = ""           # команда для установки шрифтов (эмодзи), если их в системе нет
            self.account = read_account()   # кто вошёл (или None)
            self.login = {"busy": False, "msg": "", "cls": "muted", "cancel": False}
            self.hints = {}             # ключ → (текст, класс)
            self.fix_cmd = ""
            self.launcher_newer = None
            self.chk_fail = 0
            self.chk_busy = False
            self.ops_win = None
            self.ops = OpQueue(self.on_ops_change)
            self.redraw_id = 0
            self.toast_id = 0
            self.busy_ui = {}
            self.ca = {"state": "none", "ver": None, "remote": None, "acc": 0, "scr": 0}
            self.ca_fix = ""
            self.rc = {"state": "none", "ver": None, "remote": None}
            self.rc_fix = ""
            icon = next((os.path.join(d, "ghost-shell-launcher.png") for d in _icon_sources() if os.path.isfile(os.path.join(d, "ghost-shell-launcher.png"))), None)
            if icon:
                try:
                    self.set_icon_from_file(icon)
                except Exception:
                    pass
            prov = Gtk.CssProvider()
            prov.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

            hb = Gtk.HeaderBar()
            hb.set_show_close_button(True)
            hb.set_decoration_layout(":minimize,maximize,close")
            hb.pack_start(lbl("Ghost Shell Launcher"))
            self.set_titlebar(hb)

            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.add(root)
            # плашка «вышла новая версия лаунчера»
            self.upd_rev = Gtk.Revealer()
            ub = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
            ub.get_style_context().add_class("updbar")
            ub.set_halign(Gtk.Align.FILL)
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
            inner.set_halign(Gtk.Align.CENTER)
            self.upd_text = lbl("", "updtext")
            inner.pack_start(self.upd_text, False, False, 0)
            self.upd_btn = btn("Обновить сейчас", "warn", self.on_launcher_update)
            inner.pack_start(self.upd_btn, False, False, 0)
            ub.pack_start(inner, True, True, 0)
            self.upd_rev.add(ub)
            root.pack_start(self.upd_rev, False, False, 0)

            body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            body.set_margin_start(8)
            body.set_margin_end(8)
            body.set_margin_top(8)
            body.set_margin_bottom(8)
            root.pack_start(body, True, True, 0)

            # --- боковое меню
            side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            side.get_style_context().add_class("sidebar")
            side.set_size_request(200, -1)
            brand = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            brand.set_margin_start(6)
            brand.set_margin_bottom(20)
            brand.pack_start(lbl("Ghost Shell", "brand"), False, False, 0)
            brand.pack_start(lbl("создано нейросетью", "small"), False, False, 0)
            side.pack_start(brand, False, False, 0)
            self.nav = {}
            self.nav["apps"] = self.nav_button("▦", "Приложения", lambda: self.show_view("apps"))
            self.nav["games"] = self.nav_button("◆", "Игры", lambda: self.show_view("games"))
            self.nav["ext"] = self.nav_button("✚", "Расширения", lambda: self.show_view("ext"))
            self.nav["phone"] = self.nav_button("☎", "Телефон", lambda: self.show_view("phone"))
            self.nav["other"] = self.nav_button("⇄", "Другие системы", lambda: self.show_view("other"))
            side.pack_start(self.nav["apps"], False, False, 0)
            side.pack_start(self.nav["games"], False, False, 8)
            side.pack_start(self.nav["ext"], False, False, 0)
            side.pack_start(self.nav["phone"], False, False, 0)
            side.pack_start(self.nav["other"], False, False, 0)
            self.nav["account"] = self.nav_button("☺", "Аккаунт", lambda: self.show_view("account"))
            side.pack_start(self.nav["account"], False, False, 8)
            side.pack_start(Gtk.Box(), True, True, 0)
            self.q_btn = self.nav_button("☰", "Очередь", self.open_ops)
            self.all_btn = self.nav_button("⟳", "Обновить всё", self.on_update_all)
            self.run_btn = self.nav_button("▶", "Запустить всё", self.on_launch_all)
            side.pack_start(self.q_btn, False, False, 0)
            side.pack_start(self.all_btn, False, False, 6)
            side.pack_start(self.run_btn, False, False, 0)
            self.bg_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            self.bg_box.set_margin_top(10)
            side.pack_start(self.bg_box, False, False, 0)
            ver = lbl("Версия %s" % VERSION, "small")
            ver.set_margin_start(6)
            ver.set_margin_top(14)
            side.pack_start(ver, False, False, 0)
            body.pack_start(side, False, False, 0)

            # --- страница
            ov = Gtk.Overlay()
            island = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            island.get_style_context().add_class("island")        # содержимое — отдельный «остров», как в Windows-лаунчере
            island.pack_start(ov, True, True, 0)
            body.pack_start(island, True, True, 0)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            page.set_border_width(30)
            ov.add(page)
            head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            self.title = lbl("Приложения", "page-title")
            self.sub = lbl("", "muted", wrap=True)
            self.sub.set_max_width_chars(54)
            tbox.pack_start(self.title, False, False, 0)
            tbox.pack_start(self.sub, False, False, 0)
            head.pack_start(tbox, True, True, 0)
            hb2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            hb2.set_valign(Gtk.Align.START)
            self.h_update = btn("Обновить все", "primary", self.on_update_all)
            self.h_launch = btn("Запустить все", None, self.on_launch_all)
            self.h_check = btn("Проверить обновления", "flat", self.check_now)
            for b in (self.h_update, self.h_launch, self.h_check):
                hb2.pack_start(b, False, False, 0)
            head.pack_end(hb2, False, False, 0)
            page.pack_start(head, False, False, 0)
            sp = Gtk.Box()
            sp.set_size_request(-1, 18)
            page.pack_start(sp, False, False, 0)
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.tiles = Gtk.Grid()
            self.tiles.set_row_spacing(16)
            self.tiles.set_column_spacing(16)
            self.tiles.set_valign(Gtk.Align.START)
            self.tiles.set_halign(Gtk.Align.START)
            self.tile_list = []
            self.cols = 0
            sw.connect("size-allocate", self.on_page_size)
            sw.add(self.tiles)
            page.pack_start(sw, True, True, 0)
            # всплывающее сообщение
            self.toast_rev = Gtk.Revealer()
            self.toast_rev.set_halign(Gtk.Align.CENTER)
            self.toast_rev.set_valign(Gtk.Align.END)
            self.toast_rev.set_margin_bottom(20)
            self.toast_rev.set_transition_type(Gtk.RevealerTransitionType.CROSSFADE)
            tb = Gtk.Box()
            tb.get_style_context().add_class("toast")
            self.toast_lbl = lbl("", None, 0.0, True)
            self.toast_lbl.set_max_width_chars(70)
            tb.pack_start(self.toast_lbl, False, False, 0)
            self.toast_rev.add(tb)
            ov.add_overlay(self.toast_rev)

            self.tray = None   # значок в трее (если есть): тогда закрытие окна только прячет его
            self.connect("delete-event", self.on_delete)
            self.connect("destroy", Gtk.main_quit)
            self.show_view("apps")
            self.render()
            self.load_all()
            self.refresh_account_ui()
            GLib.timeout_add_seconds(900, self.periodic)   # как в лаунчере для Windows: раз в 15 минут
            GLib.timeout_add(400, self.tick_progress)

        # ---------------------------------------------------------------- мелочи
        def nav_button(self, glyph, text, cb):
            b = Gtk.Button()
            b.get_style_context().add_class("navbtn")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            g = lbl(glyph, "glyph", 0.5)
            g.set_size_request(22, -1)
            row.pack_start(g, False, False, 0)
            t = lbl(text)
            row.pack_start(t, False, False, 0)
            b.add(row)
            b._text = t
            b.connect("clicked", lambda *_: cb())
            return b

        def icon_path(self, key):
            """Файл с логотипом приложения (или заглушкой), либо None, если нет ни того, ни другого."""
            if key == "terminal":
                name = "ghost-shell-terminal.png"
            elif key in ("ca", "rc"):
                name = "chat-accounts.png"          # у Recorder своего значка нет — тот же, что в Windows
            elif key == "ghostface":
                name = "ghostface.png"
            elif key.startswith("x:"):
                name = {"tab-unloader": "tab-unloader.png", "mask-plus": "mask-plus.png", "gateway-plus": "gateway-plus.png"}.get(key[2:], key[2:] + ".png")
                if not any(os.path.isfile(os.path.join(d, name)) for d in _icon_sources()):
                    name = "placeholder.png"       # логотипа нет — общая заглушка
            else:
                name = "placeholder.png"
            for d in _icon_sources():
                f = os.path.join(d, name)
                if os.path.isfile(f):
                    return f
            return None

        def icon_image(self, key, size):
            """Gtk.Image с логотипом нужного размера; нет файла или не открылся — None (тогда рисуется символ)."""
            f = self.icon_path(key)
            if not f:
                return None
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(f, size, size, True)
            except Exception:
                return None
            return Gtk.Image.new_from_pixbuf(pb)

        def glyph_for(self, key):
            if key == "ca":
                return "✉"
            if key == "rc":
                return "●"
            return self.kind_glyph(key[2:]) if key.startswith("x:") else "▦"

        def kind_glyph(self, xid):
            it = next((i for i in self.cat if i["id"] == xid), None)
            return "✚" if it and it["kind"] == "ext" else "▦"

        def toast(self, text, secs=6):
            self.toast_lbl.set_text(text)
            self.toast_rev.set_reveal_child(True)
            if self.toast_id:
                GLib.source_remove(self.toast_id)
            self.toast_id = GLib.timeout_add_seconds(secs, lambda: (self.toast_rev.set_reveal_child(False), setattr(self, "toast_id", 0), False)[2])

        def show_view(self, v):
            self.view = v
            for k, b in self.nav.items():
                ctx = b.get_style_context()
                (ctx.add_class if k == v else ctx.remove_class)("selected")
            if v == "apps":
                self.title.set_text("Приложения")
                self.sub.set_text("Ghost Shell Terminal и программы для Linux. Установка и обновление идут по очереди, по одной.")
            elif v == "games":
                self.title.set_text("Игры")
                self.sub.set_text("Игры из нашего каталога. Установка идёт по очереди, как у остальных программ.")
            elif v == "account":
                self.title.set_text("Аккаунт")
                self.sub.set_text("Три способа входа, как в лаунчере для Windows: почта с подтверждением в Telegram, код устройства или токен доступа. Ghost Shell Terminal от входа не зависит: он доступен всем.")
            elif v == "phone":
                self.title.set_text("Телефон")
                self.sub.set_text("Все Android-приложения проекта в одном месте. Лаунчер скачивает файл и проверяет его контрольную сумму, а на телефон его переносите вы (или ставьте по кабелю командой adb).")
            elif v == "other":
                self.title.set_text("Для других систем")
                self.sub.set_text("Программы Windows и Android из нашего каталога. На Linux они не работают: лаунчер скачивает файл, чтобы вы перенесли его на нужное устройство.")
            else:
                self.title.set_text("Расширения")
                self.sub.set_text("Расширения для Chrome, Edge и Brave. Лаунчер скачивает и распаковывает их, а подключаете их вы сами в браузере.")
            self.h_launch.set_visible(v == "apps")
            self.h_update.set_visible(v != "account")
            self.h_check.set_visible(v != "account")
            self.render()

        def open_ops(self):
            if self.ops_win is None:
                self.ops_win = OpsWin(self)
                self.ops_win.show_all()
            else:
                self.ops_win.present()

        # ---------------------------------------------------------------- очередь → окно
        def on_ops_change(self):
            GLib.idle_add(self.schedule_redraw)

        def schedule_redraw(self):
            if not self.redraw_id:
                self.redraw_id = GLib.timeout_add(200, self.do_redraw)
            return False

        def do_redraw(self):
            self.redraw_id = 0
            self.render()
            if self.ops_win:
                self.ops_win.render()
            snap = self.ops.snapshot()
            active = [o for o in snap if o.state in ("queued", "running")]
            self.q_btn._text.set_text("Очередь · %d" % len(active) if active else "Очередь")
            for o in snap:                                   # обновление самого лаунчера кончилось — перезапускаем себя
                if o.key == "launcher" and o.state == "done" and not getattr(o, "_handled", False):
                    o._handled = True
                    self.toast("Лаунчер обновлён. Перезапускаюсь…")
                    GLib.timeout_add(1500, self.restart)
            return False

        def restart(self):
            target = os.path.join(paths()["launcher"], "ghost-shell-launcher.py")
            try:
                os.execv(sys.executable, [sys.executable, target] + sys.argv[1:])
            except Exception:
                self.toast("Лаунчер обновлён. Закройте его и откройте снова.")
            return False

        def tick_progress(self):
            """Полоска и подпись в плитке идущей задачи обновляются на месте, остальное не перерисовывается."""
            for key, (bl, pb) in list(self.busy_ui.items()):
                op = self.ops.find(key)
                if not op or op.state != "running":
                    continue
                bl.set_text(op.phase or "Работаю…")
                if op.pct is not None:
                    pb.set_fraction(op.pct / 100.0)
                else:
                    pb.pulse()
            return True

        # ---------------------------------------------------------------- проверка новых версий
        def announce_updates(self):
            """О каждой новой версии говорим один раз: сообщение в окне и системное уведомление. Само ничего не обновляет."""
            if getattr(self, "_seen", None) is None:
                self._seen = notified_load()
            ca = None
            try:
                ca = self.ca["remote"] if self.ca_newer() else None
            except Exception:
                ca = None
            rc = None
            try:
                rc = self.rc["remote"] if self.rc_newer() else None
            except Exception:
                rc = None
            news = [n for n in update_news(self.launcher_newer, self.tchk, self.xstate, self.cat, ca, rc) if n[0] not in self._seen]
            if not news:
                return
            for k, _ in news:
                self._seen.add(k)
            notified_save(self._seen)
            names = ", ".join(n[1] for n in news)
            self.toast("Вышло обновление: " + names + ". Нажмите «Обновить все».", 10)
            system_notify("Ghost Shell Launcher — вышло обновление", names + ". Откройте лаунчер и нажмите «Обновить все».")

        def periodic(self):
            self.check_now(quiet=True)
            return True

        def on_delete(self, *_):
            if self.tray is not None and tray_wanted():
                self.hide()
                if not getattr(self, "_tray_hint", False):
                    self._tray_hint = True
                    system_notify("Лаунчер работает в трее", "Он остаётся включённым и присылает уведомления. Выйти совсем — правой кнопкой по значку.")
                return True      # окно не уничтожаем
            return False

        def show_from_tray(self):
            self.show_all()
            self.present()
            return True

        def on_tray_toggle(self, btn):
            on = btn.get_active()
            tray_save(on)
            autostart_set(on)
            self.toast("Лаунчер будет работать в трее и запускаться вместе с системой." if on else "Лаунчер закрывается вместе с окном.")

        # ---------------------------------------------------------------- аккаунт
        def staff(self):
            return bool(self.account and self.account["role"] in STAFF_ROLES)

        ROLE_NAMES = {"superadmin": "Супердоступ", "admin": "Администратор", "moderator": "Модератор", "token": "Токен доступа", "user": "Игрок"}

        def update_account_nav(self):
            try:
                t = self.nav["account"]._text
                t.set_text(("Аккаунт · " + (self.account["name"] or "вошли")[:14]) if self.account else "Аккаунт")
            except Exception:
                pass

        def refresh_account_ui(self):
            def work():
                a = refresh_account()
                GLib.idle_add(lambda: (self.set_account(a), False)[1])
            if self.account:
                threading.Thread(target=work, daemon=True).start()

        def set_account(self, a):
            self.account = a
            self.render()

        def avatar_widget(self, style, size):
            """Призрак на цветной подложке: круг с градиентом (CSS) и талисман с прозрачным лицом поверх."""
            box = Gtk.Box()
            box.set_size_request(size, size)
            box.set_halign(Gtk.Align.START)
            box.set_valign(Gtk.Align.CENTER)
            sc = box.get_style_context()
            sc.add_class("gav"); sc.add_class("gav%d" % style)
            img = self.icon_image("ghostface", int(size * 0.84))
            if img is not None:
                img.set_halign(Gtk.Align.CENTER)
                img.set_valign(Gtk.Align.CENTER)
                box.pack_start(img, True, True, 0)
            return box

        def account_card(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            box.get_style_context().add_class("acc-card")
            box.set_size_request(560, -1)
            box._wide = True
            L = self.login
            a = self.account
            if a:
                head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
                head.pack_start(self.avatar_widget(avatar_style(a), 64), False, False, 0)
                head.pack_start(lbl(a["name"] or "Вы вошли", "page-title"), False, False, 0)
                box.pack_start(head, False, False, 0)
                st = avatar_style(a)
                box.pack_start(lbl("Расцветка: %s (%s, шанс %d%%)" % (AVATAR_PALETTES[st][2], avatar_rarity(st), AVATAR_PALETTES[st][3]), "muted"), False, False, 0)
                how = "по токену доступа" if a["kind"] == "token" else "по почте (номер %s)" % a["id"]
                box.pack_start(lbl("%s · вход %s" % (self.ROLE_NAMES.get(a["role"], a["role"]), how), "muted", wrap=True), False, False, 0)
                box.pack_start(lbl("Ghost Shell Terminal доступен всем: его можно установить и запустить в «Приложениях». Вход нужен внутри самой панели.", "muted", wrap=True), False, False, 4)
                box.pack_start(btn("Выйти", "danger", self.on_logout), False, False, 6)
                return box
            box.pack_start(lbl("Вход по почте", "name"), False, False, 0)
            box.pack_start(lbl("Впишите почту, привязанную к аккаунту в игре (Настройки → Аккаунт). Придёт заявка: нажмите «Разрешить» в сообщении бота в Telegram.", "muted", wrap=True), False, False, 0)
            self.email_entry = Gtk.Entry()
            self.email_entry.set_placeholder_text("почта@пример.ru")
            self.email_entry.set_sensitive(not L["busy"])
            self.email_entry.connect("activate", lambda *_: self.on_login_email())
            box.pack_start(self.email_entry, False, False, 0)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            go = btn("Отправить заявку", "primary", self.on_login_email)
            go.set_sensitive(not L["busy"])
            row.pack_start(go, False, False, 0)
            if L["busy"]:
                row.pack_start(btn("Отменить", None, self.on_login_cancel), False, False, 0)
            box.pack_start(row, False, False, 0)
            box.pack_start(lbl("Вход по коду устройства", "name"), False, False, 8)
            box.pack_start(lbl("Лаунчер покажет код — отправьте его в Telegram боту, и вход произойдёт сам.", "muted", wrap=True), False, False, 0)
            if L.get("code"):
                big = lbl(L["code"], "launch-pct")
                big.set_selectable(True)
                box.pack_start(big, False, False, 4)
            cb = btn("Получить код", None, self.on_login_code)
            cb.set_sensitive(not L["busy"])
            box.pack_start(cb, False, False, 0)
            box.pack_start(lbl("Вход по токену доступа", "name"), False, False, 8)
            box.pack_start(lbl("Токен выдаёт Супердоступ. Он даёт вход помощнику без аккаунта в игре.", "muted", wrap=True), False, False, 0)
            self.token_entry = Gtk.Entry()
            self.token_entry.set_visibility(False)
            self.token_entry.set_placeholder_text("токен")
            self.token_entry.set_sensitive(not L["busy"])
            self.token_entry.connect("activate", lambda *_: self.on_login_token())
            box.pack_start(self.token_entry, False, False, 0)
            tb = btn("Войти по токену", None, self.on_login_token)
            tb.set_sensitive(not L["busy"])
            box.pack_start(tb, False, False, 0)
            if L["msg"]:
                box.pack_start(lbl(L["msg"], L["cls"], wrap=True), False, False, 6)
            return box

        def login_say(self, msg, cls="muted", busy=None):
            self.login["msg"] = msg
            self.login["cls"] = cls
            if busy is not None:
                self.login["busy"] = busy
            GLib.idle_add(lambda: (self.render() if self.view == "account" else None, False)[1])

        def on_login_email(self):
            if self.login["busy"]:
                return
            email = self.email_entry.get_text().strip()
            if not valid_email(email):
                self.login_say("Впишите почту целиком.", "acc-err")
                return
            self.login["cancel"] = False
            self.login_say("Ищу аккаунт…", "muted", True)

            def work():
                try:
                    def ev(kind, rid):
                        if kind == "sent":
                            self.login_say("⏳ Заявка отправлена. Откройте в Telegram бота и нажмите «Разрешить» в его сообщении (можно и в игре: Сообщество → Запросы). Жду 5 минут.", "muted", True)
                    acc = login_by_email(email, ev, cancelled=lambda: self.login["cancel"])
                except Exception as e:
                    self.login_say(explain(e), "acc-err", False)
                    return
                self.login["msg"] = ""
                self.login["busy"] = False
                GLib.idle_add(lambda: (self.set_account(acc), self.toast("Вы вошли: %s." % (acc["name"] or "аккаунт")), False)[2])
            threading.Thread(target=work, daemon=True).start()

        def on_login_code(self):
            if self.login["busy"]:
                return
            self.login["cancel"] = False
            self.login["code"] = ""
            self.login_say("Готовлю код…", "muted", True)

            def work():
                try:
                    def ev(kind, val):
                        if kind == "code":
                            self.login["code"] = val
                            self.login_say("Откройте в Telegram бота и отправьте ему этот код сообщением. Код живёт 5 минут.", "muted", True)
                    acc = login_by_code(ev, cancelled=lambda: self.login["cancel"])
                except Exception as e:
                    self.login["code"] = ""
                    self.login_say(explain(e), "acc-err", False)
                    return
                self.login.update({"msg": "", "busy": False, "code": ""})
                GLib.idle_add(lambda: (self.set_account(acc), self.toast("Вы вошли: %s." % (acc["name"] or "аккаунт")), False)[2])
            threading.Thread(target=work, daemon=True).start()

        def on_login_cancel(self):
            self.login["cancel"] = True
            self.login_say("Отменяю…", "muted", True)

        def on_login_token(self):
            if self.login["busy"]:
                return
            token = self.token_entry.get_text().strip()
            self.login_say("Проверяю токен…", "muted", True)

            def work():
                try:
                    acc = login_by_token(token)
                except Exception as e:
                    self.login_say(explain(e), "acc-err", False)
                    return
                self.login["msg"] = ""
                self.login["busy"] = False
                GLib.idle_add(lambda: (self.set_account(acc), self.toast("Вход по токену выполнен."), False)[2])
            threading.Thread(target=work, daemon=True).start()

        def on_logout(self):
            forget_account()
            self.login.update({"msg": "", "busy": False, "cancel": False})
            self.set_account(None)
            self.toast("Вы вышли из аккаунта.")

        def load_all(self):
            def work():
                cat = extras_catalog()
                fcat = foreign_catalog()
                pcat = phone_catalog()
                self.fontcmd = missing_fonts_cmd()
                GLib.idle_add(lambda: (self.set_cat(cat, fcat, pcat), False)[1])
                self.check_worker(cat, quiet=True)
            threading.Thread(target=work, daemon=True).start()

        def set_cat(self, cat, fcat=None, pcat=None):
            self.cat = cat
            if fcat is not None:
                self.fcat = fcat
            if pcat is not None:
                self.pcat = pcat
            self.render()

        def check_now(self, quiet=False):
            if self.chk_busy:
                return
            threading.Thread(target=lambda: self.check_worker(self.cat or extras_catalog(), quiet), daemon=True).start()

        def load_rc(self):
            def work():
                ver = rc_version()
                st = rc_state()
                remote = rc_remote_version() if ver else None
                GLib.idle_add(lambda: (self.rc.update(state=st, ver=ver, remote=remote), self.schedule_redraw(), False)[2])
            threading.Thread(target=work, daemon=True).start()

        def load_ca(self):
            def work():
                ver = ca_version()
                st = ca_state()
                acc, scr = ca_counts()
                remote = ca_remote_version() if ver else None
                GLib.idle_add(lambda: (self.ca.update(state=st, ver=ver, remote=remote, acc=acc, scr=scr), self.schedule_redraw(), False)[2])
            threading.Thread(target=work, daemon=True).start()

        def check_worker(self, cat, quiet):
            self.load_ca()
            self.load_rc()
            self.chk_busy = True
            try:
                res = check_everything(cat)
            finally:
                self.chk_busy = False
            GLib.idle_add(lambda: (self.apply_check(res, quiet), False)[1])
            for it in list(cat) + list(self.fcat) + list(self.pcat):           # размеры — после, чтобы не задерживать список
                if it["id"] not in self.sizes:
                    try:
                        n = _yml_release(it)["size"] if it.get("yml") else head_size(extra_url(it))
                    except Exception:
                        n = None
                    if n:
                        self.sizes[it["id"]] = n
                        GLib.idle_add(self.schedule_redraw)

        def apply_check(self, res, quiet):
            self.tchk = res["terminal"]
            if self.tchk:
                self.release = self.tchk[2]
                if self.release.get("size"):
                    self.sizes["terminal"] = self.release["size"]
            self.xstate = res["extras"]
            bad = res["terminal_err"] or res["launcher_err"]
            if bad:
                self.chk_fail += 1
                if self.chk_fail == 3 or (not quiet and self.chk_fail >= 1):
                    self.toast("Не удалось проверить обновления: " + explain(bad))
            else:
                self.chk_fail = 0
                if not quiet:
                    self.toast("Проверка закончена.")
            self.launcher_newer = res["launcher"]
            if self.launcher_newer:
                self.upd_text.set_text("Вышел лаунчер %s — нужно обновить." % self.launcher_newer)
                self.upd_rev.set_reveal_child(True)
            else:
                self.upd_rev.set_reveal_child(False)
            self.announce_updates()
            self.render()

        # ---------------------------------------------------------------- плитки
        def tile(self, glyph, title, desc, meta, chips, buttons, status=None, busy=None, pct=None, key=None, info=None):
            """Компактная плитка: значок и название, две строки описания, версия — и внизу одна широкая кнопка.
            Нет программы — «Установить»; есть — «Открыть/Запустить» и шестерёнка, а в ней остальное (информация, версия, удаление…)."""
            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            outer.get_style_context().add_class("tile")
            outer.set_size_request(TILE_W, -1)
            outer.set_halign(Gtk.Align.START)
            outer.set_valign(Gtk.Align.START)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            col.set_margin_start(14)
            col.set_margin_end(14)
            col.set_margin_top(12)
            col.set_margin_bottom(12)
            outer.pack_start(col, True, True, 0)
            head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            small = self.icon_image(key or "", 34)
            head.pack_start(small if small is not None else lbl(glyph, "glyph"), False, False, 0)
            nm = lbl(title, "name", wrap=True)
            nm.set_max_width_chars(20)
            head.pack_start(nm, False, False, 0)
            col.pack_start(head, False, False, 6)
            if not info:                      # описание, версии и пометки — в шестерёнке («Информация…»); на виду только название и кнопки
                d = lbl(desc, "muted", wrap=True)
                d.set_lines(2)
                d.set_ellipsize(Pango.EllipsizeMode.END)
                d.set_max_width_chars(30)
                d.set_tooltip_text(desc)
                col.pack_start(d, False, False, 4)
                col.pack_start(lbl(meta, "small", wrap=True), False, False, 4)
            if chips and not info:
                fb = Gtk.FlowBox()
                fb.set_selection_mode(Gtk.SelectionMode.NONE)
                fb.set_max_children_per_line(3)
                fb.set_column_spacing(6)
                fb.set_row_spacing(4)
                fb.set_homogeneous(False)
                for text, cls in chips:
                    chip = lbl(text, "chip " + cls if cls else "chip", 0.5)
                    chip.set_halign(Gtk.Align.START)          # не растягиваем подпись на всю строку
                    fb.add(chip)
                fb.set_halign(Gtk.Align.START)
                col.pack_start(fb, False, False, 4)
            if busy:
                bl = lbl(busy, "warn", wrap=True)
                col.pack_start(bl, False, False, 4)
                pb = Gtk.ProgressBar()
                if pct is not None:
                    pb.set_fraction(pct / 100.0)
                else:
                    pb.pulse()
                col.pack_start(pb, False, False, 2)
                if key:
                    self.busy_ui[key] = (bl, pb)
            elif status:
                st = lbl(status[0], status[1], wrap=True, sel=True)
                st.set_max_width_chars(34)
                col.pack_start(st, False, False, 4)
            if buttons:
                col.pack_start(self.action_bar(buttons, info), False, False, 8)
            return outer

        # ---- нижняя строка плитки: большая кнопка, «Обновить» полосой над ней и шестерёнка с остальным
        @staticmethod
        def _proxy(src, text=None, extra_cls=None):
            """Новая кнопка с тем же видом и тем же действием (настоящая остаётся в списке и просто «нажимается»)."""
            nb = Gtk.Button(label=text or src.get_label())
            ctx = src.get_style_context()
            for c in ("primary", "danger"):
                if ctx.has_class(c):
                    nb.get_style_context().add_class(c)
            if extra_cls:
                nb.get_style_context().add_class(extra_cls)
            nb.set_sensitive(src.get_sensitive())
            if src.get_tooltip_text():
                nb.set_tooltip_text(src.get_tooltip_text())
            nb.connect("clicked", lambda *_: src.clicked())
            return nb

        def action_bar(self, buttons, info):
            def label(b):
                return b.get_label() or ""

            def has(b, c):
                return b.get_style_context().has_class(c)
            # «Скопировать команду…» остаётся на виду: людям так проще, чем искать её в меню
            pinned = [b for b in buttons if label(b).startswith("Скопировать команду")]
            rest = [b for b in buttons if b not in pinned]
            main = (next((b for b in rest if has(b, "primary")), None) or next((b for b in pinned if has(b, "primary")), None)
                    or (rest[0] if rest else pinned[0]))
            pinned = [b for b in pinned if b is not main]
            rest = [b for b in rest if b is not main]
            upd = next((b for b in rest if label(b) == "Обновить"), None)
            extra = [b for b in rest if b is not upd]
            bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            for b in pinned:
                bar.pack_start(self._proxy(b), False, False, 0)
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            if upd is not None:               # есть новая версия — «Обновить» занимает место главной кнопки, а она уходит в шестерёнку
                big = self._proxy(upd, "▲ Обновить", "updbtn")
                extra.insert(0, main)
            else:
                big = self._proxy(main)
            line.pack_start(big, True, True, 0)
            if extra or info:
                line.pack_start(self.gear(extra, info), False, False, 0)
            bar.pack_start(line, False, False, 0)
            return bar

        def gear(self, extra, info):
            mb = Gtk.MenuButton()
            mb.add(Gtk.Label(label="⚙"))
            mb.set_tooltip_text("Настройки")
            pop = Gtk.Popover()
            mb.set_popover(pop)
            pop.set_position(Gtk.PositionType.TOP)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            for m in ("start", "end", "top", "bottom"):
                getattr(box, "set_margin_" + m)(6)

            def item(text, cb, danger=False, enabled=True, tip=None):
                b = Gtk.Button(label=text)
                b.set_relief(Gtk.ReliefStyle.NONE)
                b.get_style_context().add_class("menuitem")
                if danger:
                    b.get_style_context().add_class("menudanger")
                child = b.get_child()
                if child is not None:
                    child.set_xalign(0.0)
                b.set_sensitive(enabled)
                if tip:
                    b.set_tooltip_text(tip)
                b.connect("clicked", lambda *_: (pop.popdown(), cb()))
                box.pack_start(b, False, False, 0)
            danger_btns = [b for b in extra if b.get_style_context().has_class("danger")]
            for b in extra:
                if b not in danger_btns:
                    item(b.get_label(), b.clicked, enabled=b.get_sensitive(), tip=b.get_tooltip_text())
            if info:
                item("Информация…", lambda: self.show_info(info))
                if info.get("tags") and info.get("install"):
                    item("Выбрать версию…", lambda: self.choose_version(info))
                else:
                    item("Выбор версии недоступен", lambda: None, enabled=False,
                         tip="У этой программы нет отдельных версий для выбора: ставится последняя.")
            if danger_btns and box.get_children():
                box.pack_start(Gtk.Separator(), False, False, 4)
            for b in danger_btns:
                item(b.get_label(), b.clicked, danger=True, enabled=b.get_sensitive())
            box.show_all()
            pop.add(box)
            return mb

        def show_info(self, info):
            lines = []
            if info.get("desc"):
                lines += [info["desc"], ""]
            lines.append("Установлена: %s" % (info.get("installed") or "нет"))
            if info.get("latest"):
                lines.append("Последняя: %s" % info["latest"])
            if info.get("where"):
                lines.append("Папка: %s" % info["where"])
            if info.get("repo"):
                lines.append("Выпуски: %s/%s/releases" % (GITHUB, info["repo"]))
            d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.CLOSE, text=info["name"])
            d.set_property("secondary-text", "\n".join(lines))   # не format_secondary_text: в описании может быть «%»
            d.run()
            d.destroy()

        def choose_version(self, info):
            """Окно «Выбрать версию»: список выпусков с GitHub; выбранная ставится как обычное обновление."""
            d = Gtk.Dialog(title="Версия: " + info["name"], transient_for=self, modal=True)
            d.add_button("Закрыть", Gtk.ResponseType.CLOSE)
            ok = d.add_button("Поставить эту версию", Gtk.ResponseType.OK)
            ok.get_style_context().add_class("primary")
            ok.set_sensitive(False)
            box = d.get_content_area()
            box.set_spacing(10)
            for m in ("start", "end", "top", "bottom"):
                getattr(box, "set_margin_" + m)(16)
            st = lbl("Ищу выпуски…", "muted", wrap=True)
            st.set_max_width_chars(44)
            combo = Gtk.ComboBoxText()
            box.pack_start(st, False, False, 0)
            box.pack_start(combo, False, False, 0)
            d.show_all()
            combo.hide()
            alive = [True]
            tags = []

            def done(found, err):
                if not alive[0]:
                    return False
                if err or not found:
                    st.set_text("Список выпусков не получен: %s" % (err or "выпусков пока нет."))
                    return False
                tags[:] = found
                for i, t in enumerate(found):
                    mark = ("  ·  последняя" if i == 0 else "") + ("  ·  установлена" if same_version(t, info.get("installed")) else "")
                    combo.append_text(t + mark)
                combo.set_active(0)
                combo.show()
                ok.set_sensitive(True)
                st.set_text("У этой программы один выпуск, старых версий нет. Можно поставить её заново." if len(found) == 1
                            else "Выберите версию. Файл берётся из выпуска на GitHub; если в нём нет файла для Linux, лаунчер так и скажет.")
                return False

            def work():
                try:
                    found, err = info["tags"](), None
                except Exception as e:
                    found, err = None, explain(e)
                GLib.idle_add(done, found, err)
            threading.Thread(target=work, daemon=True).start()
            r = d.run()
            alive[0] = False
            idx = combo.get_active()
            d.destroy()
            if r == Gtk.ResponseType.OK and 0 <= idx < len(tags):
                info["install"](tags[idx])

        def op_busy(self, key):
            op = self.ops.find(key)
            if not op:
                return None, None
            if op.state == "queued":
                return "В очереди…", None
            return ((op.phase or "Работаю…"), op.pct)

        def terminal_tile(self):
            st = status()
            installed = st["installed"]
            rel = self.release
            latest = rel["version"] if rel else None
            newer = bool(self.tchk and self.tchk[0] and self.tchk[1])
            chips = []
            if installed:
                chips.append(("Установлено %s" % st["version"], "chip-ok"))
                if newer:
                    chips.append(("▲ Доступно %s" % latest, "chip-new"))
            else:
                chips.append(("Не установлено", ""))
                if latest:
                    chips.append(("Последняя %s" % latest, ""))
            busy, pct = self.op_busy("terminal")
            btns = []
            if not busy:
                if installed:
                    btns.append(btn("Запустить", "primary", self.on_run))
                    btns.append(btn("Обновить", None, self.on_main))
                    btns.append(btn("Удалить", "danger", self.on_remove))
                else:
                    btns.append(btn("Установить", "primary", self.on_main))
            if self.fix_cmd and not busy:
                btns.append(btn("Скопировать команду", None, self.on_copy_fix))
            meta = "Размер %s  ·  Версия %s" % (fmt_size(self.sizes.get("terminal")), st["version"] if installed else (latest or "—"))
            info = {"name": APP["name"], "desc": APP["desc"], "installed": st["version"] if installed else None, "latest": latest,
                    "where": paths()["apps"] if installed else None, "repo": APP["repo"],
                    "tags": lambda: release_tags(APP["repo"]), "install": lambda tag: self.on_main(tag)}
            return self.tile("▦", APP["name"], APP["desc"], meta, chips, btns, self.hints.get("terminal"), busy, pct, "terminal", info)

        def extra_tile(self, it):
            key = "x:" + it["id"]
            have = extra_state(it)
            stt = self.xstate.get(it["id"])
            chips = []
            if have:
                chips.append(("Скачано", "chip-ok"))
                if stt == "newer":
                    chips.append(("▲ Вышла новая версия", "chip-new"))
            else:
                chips.append(("Не скачано", ""))
            kind = {"deb": "пакет .deb", "tar": "программа", "ext": "расширение", "appimage": "программа", "pyapp": "программа", "file": "файл"}[it["kind"]]
            if it.get("pcat"):
                kind = "страница (открывается в браузере)" if it.get("web") else "приложение Android"
            chips.append((kind, ""))
            if it.get("foreign"):
                chips.append(("Для " + it["foreign"], "chip-new"))
            busy, pct = self.op_busy(key)
            btns = []
            if not busy:
                if have:
                    if extra_run_path(it):
                        if self.xfix.get(it["id"]):
                            btns.append(btn("Скопировать команду", "primary", lambda it=it: self.on_extra_fix(it)))
                        if extra_needs_setup(it):
                            btns.append(btn("Подготовить", "primary", lambda it=it: self.on_extra_setup(it)))
                        else:
                            btns.append(btn("Запустить", "primary", lambda it=it: self.on_extra_run(it)))
                        btns.append(btn("Обновить", None, lambda it=it: self.on_extra_get(it)))
                    elif it["kind"] == "deb":
                        btns.append(btn("Скопировать команду", "primary", lambda it=it: self.on_extra_copy(it)))
                        btns.append(btn("Обновить", None, lambda it=it: self.on_extra_get(it)))
                    elif it["kind"] == "ext":
                        btns.append(btn("Скопировать путь", "primary", lambda it=it: self.on_extra_copy(it)))
                        btns.append(btn("Обновить", None, lambda it=it: self.on_extra_get(it)))
                    else:
                        btns.append(btn("Скопировать путь", "primary", lambda it=it: self.on_extra_copy(it)))
                        if it.get("pcat") and it["asset"].lower().endswith(".apk"):
                            btns.append(btn("Команда для кабеля", None, lambda it=it: self.on_extra_adb(it)))
                        btns.append(btn("Обновить", None, lambda it=it: self.on_extra_get(it)))
                    btns.append(btn("Убрать", "danger", lambda it=it: self.on_extra_drop(it)))
                else:
                    btns.append(btn("Скачать файл" if it["kind"] == "file" else "Скачать", "primary", lambda it=it: self.on_extra_get(it)))
            ver = "—" if it["tag"] == "latest" or it.get("yml") else it["tag"]
            meta = "Размер %s  ·  Версия %s" % (fmt_size(self.sizes.get(it["id"])), ver)
            hint = self.hints.get(key)
            if have and it["id"] == "gram" and self.fontcmd and not busy:
                # квадратики вместо эмодзи и букв — нет шрифтов: одна кнопка копирует команду
                btns.append(btn("Скопировать команду шрифтов", None, self.on_copy_fonts))
                if not hint:
                    hint = ("Нет шрифтов для эмодзи: вместо них будут квадратики. Нажмите «Скопировать команду шрифтов», вставьте её в терминал Linux и нажмите Enter, потом перезапустите Gram.", "warn")
            info = {"name": it["name"], "desc": it["desc"], "installed": ("скачано" if have else None), "latest": None if ver == "—" else ver,
                    "where": None, "repo": None}
            return self.tile("✚" if it["kind"] == "ext" else "▦", it["name"], it["desc"], meta, chips, btns, hint, busy, pct, key, info)

        def on_page_size(self, sw, alloc):
            cols = max(1, min(5, (alloc.width + 14) // (TILE_W + 14)))
            if cols != self.cols:
                self.cols = cols
                GLib.idle_add(lambda: (self.layout_tiles(), False)[1])

        def layout_tiles(self):
            clear(self.tiles)
            cols = max(1, self.cols)
            row = col = 0
            for t in self.tile_list:
                if getattr(t, "_wide", False):          # заголовок раздела или широкая карточка — на всю строку
                    if col:
                        row += 1
                        col = 0
                    self.tiles.attach(t, 0, row, cols, 1)
                    row += 1
                else:
                    self.tiles.attach(t, col, row, 1, 1)
                    col += 1
                    if col >= cols:
                        col = 0
                        row += 1
            self.tiles.show_all()

        def render(self):
            self.busy_ui = {}
            self.update_account_nav()
            if self.view == "account":
                lst = [self.account_card()]
            elif self.view == "apps":
                lst = [self.terminal_tile(), self.ca_tile(), self.rc_tile()] + [self.extra_tile(it) for it in self.cat if it["kind"] != "ext" and it["id"] not in GAME_IDS]
            elif self.view == "games":
                lst = [self.extra_tile(it) for it in self.cat if it["id"] in GAME_IDS] or [lbl("Загружаю список…" if not self.cat else "Игр для Linux пока нет.", "small")]
            elif self.view == "phone":
                lst = self.phone_list()
            elif self.view == "other":
                lst = []
                for label in sorted({it["foreign"] for it in self.fcat}, key=lambda x: (x != "Windows", x != "Android", x)):
                    head = lbl(("ДЛЯ " + label).upper(), "name")
                    head.set_margin_top(10)
                    head._wide = True
                    lst.append(head)
                    lst += [self.extra_tile(it) for it in self.fcat if it["foreign"] == label]
                lst = lst or [lbl("Загружаю список…" if not self.cat else "Для других систем пока ничего нет.", "small")]
            else:
                lst = [self.extra_tile(it) for it in self.cat if it["kind"] == "ext"] or [lbl("Загружаю список…" if not self.cat else "Расширений пока нет.", "muted")]
            self.tile_list = lst
            self.layout_tiles()
            n_upd = (1 if (self.tchk and self.tchk[0] and self.tchk[1]) else 0) + sum(1 for v in self.xstate.values() if v == "newer") + (1 if self.ca_newer() else 0) + (1 if self.rc_newer() else 0)
            self.h_update.set_label("Обновить все (%d)" % n_upd if n_upd else "Обновить все")

        # ---------------------------------------------------------------- Chat Accounts (сервер, который работает сам)
        def ca_newer(self):
            c = self.ca
            return bool(c["ver"] and c["remote"] and version_key(c["remote"]) > version_key(c["ver"]))

        def ca_tile(self):
            c = self.ca
            installed = c["state"] != "none"
            chips = []
            if installed:
                chips.append(("Установлено %s" % c["ver"], "chip-ok"))
                if self.ca_newer():
                    chips.append(("▲ Доступно %s" % c["remote"], "chip-new"))
                chips.append(("Окно открыто" if c["state"] == "running" else "Окно закрыто", "chip-ok" if c["state"] == "running" else ""))
            else:
                chips.append(("Не установлено", ""))
            busy, pct = self.op_busy("ca")
            btns = []
            if not busy:
                if installed:
                    btns.append(btn("Открыть", "primary", self.on_ca_window))
                    if self.ca_fix:
                        btns.append(btn("Скопировать команду", None, self.on_ca_copy_fix))
                    btns.append(btn("Обновить", None, self.on_ca_install))
                    btns.append(btn("Удалить", "danger", self.on_ca_remove))
                else:
                    btns.append(btn("Установить", "primary", self.on_ca_install))
            status = self.hints.get("ca")
            if not status and installed:
                status = ("Аккаунтов: %d · скриптов: %d" % (c["acc"], c["scr"]), None)
            desc = "Та же программа, что Chat Accounts в Windows: аккаунты Telegram, скрипты, рассылка, запись видеочата. Работает, пока окно открыто."
            info = {"name": "Chat Accounts", "desc": desc, "installed": c["ver"] if installed else None, "latest": c["remote"], "where": None, "repo": None}
            return self.tile("✉", "Chat Accounts", desc, "Для записи нужен ffmpeg", chips, btns, status, busy, pct, "ca", info)

        def on_ca_install(self):
            self.set_hint("ca", None)
            update = self.ca["state"] != "none"

            def fn(op):
                r = ca_install(op.set_pct, op.set_phase)
                tips = ["Версия %s. Нажмите «Открыть» (или найдите «Ghost Shell Chat Accounts» в меню приложений Linux)." % r["version"]]
                if not shutil.which("ffmpeg"):
                    tips.append("Для записи видеочата нужен ffmpeg: sudo apt install -y ffmpeg")
                GLib.idle_add(lambda: (self.set_hint("ca", "\n".join(tips), "ok"), self.load_ca(), False)[2])
                op.note = "версия %s" % r["version"]
                return True
            self.ops.enqueue("ca", "Chat Accounts", "Обновление" if update else "Установка", fn)

        def on_ca_window(self):
            self.ca_fix = ""
            self.set_hint("ca", None)
            state = {}

            def work_fn(progress):
                state["opened"] = ca_window_open(on_closed=lambda: GLib.idle_add(lambda: (self.load_ca(), False)[1]), progress=progress)

            def done(err):
                if err is None:
                    self.toast("Окно открыто." if state.get("opened") else "Окно уже открыто.")
                    self.load_ca()
                elif isinstance(err, CaNeedsRepair):
                    self.ca_repair_and_open()               # нет Tk: лаунчер сам готовит Python, sudo не нужен
                else:
                    self.ca_fix = getattr(err, "fix", "")
                    self.set_hint("ca", explain(err), "bad")   # остаётся в плитке, а не пропадает, как всплывающая подсказка
            self.run_with_ring("Chat Accounts", "ca", work_fn, done)

        def ca_repair_and_open(self):
            self.set_hint("ca", "В системе нет Tk для окна — готовлю свой Python (около 20 МБ, один раз). Окно откроется само.", "ok")

            def fn(op):
                ca_install(op.set_pct, op.set_phase)
                op.set_phase("Открываю окно…")
                opened = ca_window_open(on_closed=lambda: GLib.idle_add(lambda: (self.load_ca(), False)[1]))
                GLib.idle_add(lambda: (self.set_hint("ca", None), self.toast("Окно открыто." if opened else "Окно уже открыто."), self.load_ca(), False)[3])
                return True
            self.ops.enqueue("ca", "Chat Accounts", "Подготовка Python и окна", fn)

        def on_ca_copy_fix(self):
            if self.ca_fix:
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.ca_fix, -1)
                self.toast("Команда скопирована. Вставьте её в терминал Linux.")

        def on_ca_remove(self):
            m = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.YES_NO,
                                  text="Убрать Chat Accounts с этого компьютера?")
            m.format_secondary_text("Программа будет удалена. Входы в аккаунты и скрипты останутся в папке данных — их можно использовать при новой установке.")
            r = m.run()
            m.destroy()
            if r != Gtk.ResponseType.YES:
                return

            def work():
                try:
                    ca_remove()
                    GLib.idle_add(lambda: (self.set_hint("ca", "Убрано. Входы и скрипты остались в %s." % ca_data_dir(), "ok"), self.load_ca(), False)[2])
                except Exception as e:
                    GLib.idle_add(lambda: (self.set_hint("ca", "Не вышло: " + explain(e), "bad"), False)[1])
            threading.Thread(target=work, daemon=True).start()

        # ---------------------------------------------------------------- Ghost Shell Recorder (запись видеочата, то же окно, что в Windows)
        def rc_newer(self):
            c = self.rc
            return bool(c["ver"] and c["remote"] and version_key(c["remote"]) > version_key(c["ver"]))

        def rc_tile(self):
            c = self.rc
            installed = c["state"] != "none"
            chips = []
            if installed:
                chips.append(("Установлено %s" % c["ver"], "chip-ok"))
                if self.rc_newer():
                    chips.append(("▲ Доступно %s" % c["remote"], "chip-new"))
                chips.append(("Окно открыто" if c["state"] == "running" else "Окно закрыто", "chip-ok" if c["state"] == "running" else ""))
            else:
                chips.append(("Не установлено", ""))
            busy, pct = self.op_busy("rc")
            btns = []
            if not busy:
                if installed:
                    btns.append(btn("Открыть", "primary", self.on_rc_window))
                    if self.rc_fix:
                        btns.append(btn("Скопировать команду", None, self.on_rc_copy_fix))
                    btns.append(btn("Обновить", None, self.on_rc_install))
                    btns.append(btn("Удалить", "danger", self.on_rc_remove))
                else:
                    btns.append(btn("Установить", "primary", self.on_rc_install))
            status = self.hints.get("rc")
            desc = ("Запись видеочата Telegram: войдите в аккаунт, вставьте скрипт, нажмите «Запустить». Программа включает запись Telegram, раз в отрезок "
                    "(по умолчанию 3 часа, по мировому времени) выключает её и выкладывает файл в ваш канал. Работает, пока окно открыто и компьютер не спит.")
            info = {"name": "Ghost Shell Recorder", "desc": desc, "installed": c["ver"] if installed else None, "latest": c["remote"], "where": None, "repo": None}
            return self.tile("●", "Ghost Shell Recorder", desc, "Нужен отдельный аккаунт Telegram", chips, btns, status, busy, pct, "rc", info)

        def on_rc_install(self):
            self.set_hint("rc", None)
            update = self.rc["state"] != "none"

            def fn(op):
                r = rc_install(op.set_pct, op.set_phase)
                tips = "Версия %s. Нажмите «Открыть» (или найдите «Ghost Shell Recorder» в меню приложений Linux)." % r["version"]
                GLib.idle_add(lambda: (self.set_hint("rc", tips, "ok"), self.load_rc(), False)[2])
                op.note = "версия %s" % r["version"]
                return True
            self.ops.enqueue("rc", "Ghost Shell Recorder", "Обновление" if update else "Установка", fn)

        def on_rc_window(self):
            self.rc_fix = ""
            self.set_hint("rc", None)
            state = {}

            def work_fn(progress):
                state["opened"] = rc_window_open(on_closed=lambda: GLib.idle_add(lambda: (self.load_rc(), False)[1]), progress=progress)

            def done(err):
                if err is None:
                    self.toast("Окно открыто." if state.get("opened") else "Окно уже открыто.")
                    self.load_rc()
                elif isinstance(err, CaNeedsRepair):
                    self.rc_repair_and_open()               # нет Tk: лаунчер сам готовит Python, sudo не нужен
                else:
                    self.rc_fix = getattr(err, "fix", "")
                    self.set_hint("rc", explain(err), "bad")   # остаётся в плитке, а не пропадает, как всплывающая подсказка
            self.run_with_ring("Ghost Shell Recorder", "rc", work_fn, done)

        def rc_repair_and_open(self):
            self.set_hint("rc", "В системе нет Tk для окна — готовлю свой Python (около 20 МБ, один раз). Окно откроется само.", "ok")

            def fn(op):
                rc_install(op.set_pct, op.set_phase)
                op.set_phase("Открываю окно…")
                opened = rc_window_open(on_closed=lambda: GLib.idle_add(lambda: (self.load_rc(), False)[1]))
                GLib.idle_add(lambda: (self.set_hint("rc", None), self.toast("Окно открыто." if opened else "Окно уже открыто."), self.load_rc(), False)[3])
                return True
            self.ops.enqueue("rc", "Ghost Shell Recorder", "Подготовка Python и окна", fn)

        def on_rc_copy_fix(self):
            if self.rc_fix:
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.rc_fix, -1)
                self.toast("Команда скопирована. Вставьте её в терминал Linux.")

        def on_rc_remove(self):
            m = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.YES_NO,
                                  text="Убрать Ghost Shell Recorder с этого компьютера?")
            m.format_secondary_text("Программа будет удалена. Вход, скрипты и журнал останутся в папке данных — их можно использовать при новой установке.")
            r = m.run()
            m.destroy()
            if r != Gtk.ResponseType.YES:
                return

            def work():
                try:
                    rc_remove()
                    GLib.idle_add(lambda: (self.set_hint("rc", "Убрано. Вход, скрипты и журнал остались в %s." % rc_data_dir(), "ok"), self.load_rc(), False)[2])
                except Exception as e:
                    GLib.idle_add(lambda: (self.set_hint("rc", "Не вышло: " + explain(e), "bad"), False)[1])
            threading.Thread(target=work, daemon=True).start()

        # ---------------------------------------------------------------- действия
        def set_hint(self, key, text, cls=None):
            if text:
                self.hints[key] = (text, cls)
            else:
                self.hints.pop(key, None)
            self.schedule_redraw()

        def on_main(self, tag=None):
            """Установить или обновить Terminal; tag — поставить именно этот выпуск (выбрано в «Выбрать версию»)."""
            self.fix_cmd = ""
            self.set_hint("terminal", None)

            def fn(op):
                was_running = terminal_running()
                if tag is None:
                    cur, newer, rel = check_update()
                    op.size = rel.get("size") or 0
                    if cur and not newer:
                        op.note = "уже последняя версия (%s)" % cur
                        return True
                    op.set_phase("Скачиваю версию %s" % rel["version"])
                else:
                    op.set_phase("Скачиваю выпуск %s" % tag)
                v = install_terminal(op.set_pct, op.set_phase, lambda r: setattr(op, "size", r.get("size") or 0), tag=tag)
                op.note = "версия %s" % v
                if was_running:
                    op.note += ". Приложение сейчас открыто — закройте и откройте его, чтобы заработала новая версия"
                GLib.idle_add(lambda: (self.check_now(True), False)[1])
                return True
            have = status()["installed"]
            self.ops.enqueue("terminal", APP["name"], "Обновление" if have and tag is None else "Установка", fn)

        def run_with_ring(self, name, icon_key, work_fn, on_done):
            """Показывает окно с кольцом, выполняет work_fn(progress) в потоке и вызывает on_done(исключение или None) в главном потоке."""
            win = LaunchWin(self, name, icon_key)
            self.launch_win = win

            def progress(pct, text):
                GLib.idle_add(win.set, pct, text)

            def work():
                err = None
                try:
                    work_fn(progress)
                    time.sleep(0.4)
                except Exception as e:
                    err = e

                def done():
                    win.destroy()
                    on_done(err)
                    return False
                GLib.idle_add(done)
            threading.Thread(target=work, daemon=True).start()

        def on_run(self):
            win = LaunchWin(self, APP["name"], "terminal")
            self.launch_win = win

            def progress(pct, text):
                GLib.idle_add(win.set, pct, text)

            def work():
                try:
                    run_terminal(progress)
                    res, err = True, None
                    time.sleep(0.4)
                except Exception as e:
                    res, err = None, e

                def done():
                    win.destroy()
                    self.fix_cmd = getattr(err, "fix", "") if err else ""
                    if err:
                        self.set_hint("terminal", explain(err), "bad")
                    else:
                        self.set_hint("terminal", "Запущено. Если окно не появилось, подождите несколько секунд.", "ok")
                    return False
                GLib.idle_add(done)
            self.set_hint("terminal", None)
            threading.Thread(target=work, daemon=True).start()

        def on_copy_fix(self):
            if self.fix_cmd:
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.fix_cmd, -1)
                self.toast("Команда скопирована. Вставьте её в окно терминала Linux и нажмите Enter, потом снова нажмите «Запустить».")

        def on_remove(self):
            d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.YES_NO,
                                  text="Удалить Ghost Shell Terminal с этого компьютера?")
            d.format_secondary_text("Сам лаунчер останется. Ваш аккаунт и данные в проекте не затрагиваются.")
            r = d.run()
            d.destroy()
            if r != Gtk.ResponseType.YES:
                return
            try:
                remove_terminal()
                self.tchk = None
                self.fix_cmd = ""
                self.set_hint("terminal", "Удалено.", "ok")
                self.check_now(True)
            except Exception as e:
                self.set_hint("terminal", "Не вышло: " + explain(e), "bad")
            self.render()

        def on_extra_get(self, it):
            key = "x:" + it["id"]
            self.set_hint(key, None)

            def fn(op):
                try:
                    op.size = (_yml_release(it)["size"] if it.get("yml") else head_size(extra_url(it))) or 0
                except Exception:
                    op.size = 0
                res = install_extra(it, op.set_pct, op.set_phase)
                note = res["hint"] + ("" if res["verified"] else "\n(контрольной суммы в релизе нет — файл не сверен)")
                GLib.idle_add(lambda: (self.set_hint(key, note, "ok"), self.check_now(True), False)[2])
                op.note = "скачано"
                return True
            self.ops.enqueue(key, it["name"], "Обновление" if extra_state(it) else "Скачивание", fn)

        def on_extra_run(self, it):
            key = "x:" + it["id"]
            self.set_hint(key, None)
            self.xfix.pop(it["id"], None)
            self.run_with_ring(it["name"], key, lambda progress: extra_run(it, progress),
                               lambda err: (self.xfix.__setitem__(it["id"], getattr(err, "fix", "") or ""), self.set_hint(key, explain(err), "bad")) if err else self.toast("%s запущен." % it["name"]))

        def on_extra_setup(self, it):
            key = "x:" + it["id"]
            self.set_hint(key, None)

            def fn(op):
                try:
                    extra_run_setup(it, op.set_pct, op.set_phase)
                except Exception as e:
                    GLib.idle_add(lambda: (self.set_hint(key, explain(e), "bad"), False)[1])
                    raise
                GLib.idle_add(lambda: (self.set_hint(key, "Готово. Нажмите «Запустить».", "ok"), self.render(), False)[2])
                op.note = "подготовлено"
                return True
            self.ops.enqueue(key, it["name"], "Подготовка", fn)

        def on_copy_fonts(self):
            if self.fontcmd:
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.fontcmd, -1)
                self.toast("Команда скопирована. Вставьте её в терминал Linux, нажмите Enter и перезапустите Gram.")

        def on_extra_fix(self, it):
            cmd = self.xfix.get(it["id"])
            if cmd:
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(cmd, -1)
                self.toast("Команда скопирована. Вставьте её в терминал Linux, нажмите Enter, потом снова «Запустить».")

        def on_extra_copy(self, it):
            """Скопировать команду установки или путь: папку лаунчер не «открывает» — в Chromebook она открывалась как веб-страница."""
            p = extra_state(it)
            if not p:
                return
            text = ("sudo apt install '%s'" % p) if it["kind"] == "deb" else p
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
            self.toast("Команда скопирована. Вставьте её в терминал Linux." if it["kind"] == "deb" else "Путь скопирован.")

        def on_extra_adb(self, it):
            """Скопировать команду, которой файл ставится на подключённый по кабелю телефон (нужна программа adb)."""
            p = extra_state(it)
            if not p:
                return
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text("adb install -r '%s'" % p, -1)
            self.toast("Команда скопирована. Вставьте её в терминал Linux (нужна программа adb: sudo apt install -y adb).")

        def set_phone_tab(self, tab):
            self.phone_tab = tab
            self.render()

        def phone_list(self):
            bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            for k, t in (("apps", "Приложения"), ("help", "Как это работает")):
                bar.pack_start(btn(t, "primary" if self.phone_tab == k else None, lambda k=k: self.set_phone_tab(k)), False, False, 0)
            bar._wide = True
            lst = [bar]
            if self.phone_tab == "help":
                lst.append(self.phone_help())
                return lst
            if not self.pcat:
                note = lbl("Загружаю список…" if not self.cat else "Список Android-приложений пока не загрузился — проверьте связь и нажмите «Проверить обновления».", "small", wrap=True)
                note._wide = True
                return lst + [note]
            for key, title in PHONE_CATS:
                items = sorted([it for it in self.pcat if it.get("pcat") == key], key=lambda x: x["name"].lower())
                if not items:
                    continue
                head = lbl(title.upper(), "name")
                head.set_margin_top(10)
                head._wide = True
                lst.append(head)
                lst += [self.extra_tile(it) for it in items]
            return lst

        def phone_help(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            box.get_style_context().add_class("tile")
            box.set_margin_bottom(8)
            for m in ("margin_start", "margin_end"):
                getattr(box, "set_" + m)(2)
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for m in ("start", "end", "top", "bottom"):
                getattr(inner, "set_margin_" + m)(18)
            box.pack_start(inner, True, True, 0)
            for kind, text in PHONE_HELP:
                l = lbl(text, "name" if kind == "h" else "muted", wrap=True, sel=True)
                l.set_max_width_chars(110)
                if kind == "h":
                    l.set_margin_top(10)
                inner.pack_start(l, False, False, 2)
            box._wide = True
            return box

        def on_extra_drop(self, it):
            remove_extra(it)
            self.xstate[it["id"]] = "none"
            self.set_hint("x:" + it["id"], "Убрано.", None)
            self.render()

        def on_update_all(self):
            todo = []
            if self.tchk and self.tchk[0] and self.tchk[1]:
                todo.append("terminal")
            for it in self.cat:
                if self.xstate.get(it["id"]) == "newer":
                    todo.append(it)
            if self.ca_newer():
                todo.append("ca")
            if self.rc_newer():
                todo.append("rc")
            if not todo:
                self.toast("Всё уже последней версии." if self.tchk else "Сначала проверяю, что вышло… Нажмите ещё раз через пару секунд.")
                if not self.tchk:
                    self.check_now(True)
                return
            for t in todo:
                if t == "terminal":
                    self.on_main()
                elif t == "ca":
                    self.on_ca_install()
                elif t == "rc":
                    self.on_rc_install()
                else:
                    self.on_extra_get(t)
            self.toast("Поставил в очередь обновлений: %d. Смотрите «Очередь»." % len(todo))

        def on_launch_all(self):
            if not status()["installed"]:
                self.toast("Запускать нечего: Ghost Shell Terminal не установлен.")
                return
            if terminal_running():
                self.toast("Ghost Shell Terminal уже запущен.")
                return
            self.on_run()

        def on_launcher_update(self):
            if self.ops.find("launcher"):
                return

            def fn(op):
                op.set_phase("Скачиваю новый лаунчер")
                if os.path.abspath(os.path.dirname(os.path.abspath(__file__))) != os.path.abspath(paths()["launcher"]):
                    op.set_phase("Устанавливаю лаунчер в папку приложений")
                    self_install()
                    v = self_update(op.set_phase, force=True)
                else:
                    v = self_update(op.set_phase)
                op.note = ("версия %s" % v) if v else "уже последняя"
                return True
            self.ops.enqueue("launcher", "Ghost Shell Launcher", "Обновление лаунчера", fn)

    w = Win()
    background = on_ready is None      # настоящий запуск (не проверки с подставными данными): трей, уведомления других программ, один экземпляр
    if background:
        other = other_launcher_pid()
        if other:                       # лаунчер уже работает (возможно, спрятан в трее) — просим его показать окно
            try:
                os.kill(other, signal.SIGUSR1)
                return 0
            except Exception:
                pass
        tray_decide_once()
        if shutil.which("notify-send"):
            hub_pid_write()
            import atexit
            atexit.register(hub_pid_remove)
            recent = {}

            def hub_tick():
                try:
                    for head, text, _app in hub_poll(recent):
                        system_notify(head, text)
                except Exception:
                    pass
                return True
            GLib.timeout_add_seconds(2, hub_tick)
        try:
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, w.show_from_tray)
        except Exception:
            pass
        if tray_wanted():
            w.tray = make_tray(w, Gtk, GLib)
        # переключатель «работать в фоне» или честная заметка, что значка в трее нет
        if w.tray is not None:
            cb = Gtk.CheckButton.new_with_label("Работать в трее")
            cb.set_active(tray_wanted())
            cb.connect("toggled", w.on_tray_toggle)
            w.bg_box.pack_start(cb, False, False, 0)
        else:
            note = lbl("Значка в трее нет: уведомления приходят, только пока лаунчер открыт.", "small", 0.0, True)
            note.set_max_width_chars(24)
            note.set_margin_start(6)
            w.bg_box.pack_start(note, False, False, 0)
    w.show_all()
    w.upd_rev.set_reveal_child(False)
    if start_hidden and w.tray is not None:
        w.hide()                        # запуск вместе с системой: окна нет, лаунчер ждёт в трее
    if on_ready:  # только для проверок (снимки окна)
        on_ready(w, Gtk, GLib, Gdk)
    Gtk.main()
    return 0


def gui_available():
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk  # noqa: F401
        return True
    except Exception:
        return False


def main(argv):
    if argv == ["--tray"]:
        # запуск вместе с системой: окна нет, лаунчер встаёт в трей (нет трея — окно показывается как обычно)
        if gui_available():
            try:
                return run_gui(start_hidden=True)
            except Exception as e:
                print("Окно не открылось (%s)." % e, file=sys.stderr)
                return 1
        return 0
    if argv:
        return cli(argv)
    if gui_available():
        try:
            return run_gui()
        except Exception as e:
            print("Окно не открылось (%s). Работаю в текстовом режиме.\n" % e, file=sys.stderr)
    print(USAGE)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
