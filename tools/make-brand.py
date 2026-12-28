#!/usr/bin/env python3
"""Значки всех приложений Ghost Shell из логотипов владельца (Brand/logos, 1024 px).

Запуск из корня репозитория:  python3 tools/make-brand.py
Круглый значок = круг, вписанный в квадрат логотипа (углы прозрачные), для .ico и .png.
Палитра владельца: жёлтый #f5c542, фиолетовый #8b5cf6, тёмный #12071f, красный #ff3131, зелёный #00bf63.
Меняйте значок заменой файла в Brand/logos и повторным запуском, а не правкой готовых .ico."""
import os
import sys
from PIL import Image, ImageChops, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGOS = os.path.join(ROOT, "Brand", "logos")
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def load(name):
    return Image.open(os.path.join(LOGOS, name + ".png")).convert("RGB")


def circle(im, size=1024):
    """Круг, вписанный в квадрат; края сглажены (рисуем маску в 4 раза крупнее)."""
    im = im.resize((size, size), Image.LANCZOS).convert("RGBA")
    big = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(big).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    mask = big.resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out


def out(path):
    p = os.path.join(ROOT, path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def save_ico(im, path):
    im.resize((256, 256), Image.LANCZOS).save(out(path), format="ICO", sizes=ICO_SIZES)


def save_png(im, path, size):
    im.resize((size, size), Image.LANCZOS).save(out(path), optimize=True)


def key_color(im, bg, fg):
    """Фон → прозрачность вдоль прямой «фон → цвет текста» (для мягких краёв букв)."""
    px = im.convert("RGB")
    w, h = px.size
    res = Image.new("RGBA", (w, h))
    dx = [fg[i] - bg[i] for i in range(3)]
    den = float(sum(d * d for d in dx)) or 1.0
    src = px.load(); dst = res.load()
    for y in range(h):
        for x in range(w):
            p = src[x, y]
            t = sum((p[i] - bg[i]) * dx[i] for i in range(3)) / den
            t = 0.0 if t < 0 else 1.0 if t > 1 else t
            dst[x, y] = (fg[0], fg[1], fg[2], int(round(t * 255)))
    return res


def key_flood(im, tol=60):
    """Однотонный фон по краям → прозрачность (заливка от углов; лицо привидения внутри остаётся)."""
    im = im.convert("RGBA")
    w, h = im.size
    bg = im.getpixel((2, 2))[:3]
    px = im.load()
    seen = bytearray(w * h)
    stack = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    while stack:
        x, y = stack.pop()
        if x < 0 or y < 0 or x >= w or y >= h or seen[y * w + x]:
            continue
        p = px[x, y]
        if sum(abs(p[i] - bg[i]) for i in range(3)) > tol:
            continue
        seen[y * w + x] = 1
        px[x, y] = (p[0], p[1], p[2], 0)
        stack.extend(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))
    return im


def trim(im, pad=0):
    box = im.getchannel("A").getbbox()
    if not box:
        return im
    l, t, r, b = box
    return im.crop((max(0, l - pad), max(0, t - pad), min(im.width, r + pad), min(im.height, b + pad)))


def main():
    gsl, gst, ghst = circle(load("gsl")), circle(load("gst")), circle(load("ghst"))
    dns, gp, ca, mp = circle(load("dnsplus")), circle(load("gp")), circle(load("ca")), circle(load("mp"))
    lsp, lspc, ghost = circle(load("lsp")), circle(load("lspc")), circle(load("ghost-mascot-green"))
    wd, pc, tub, sol = circle(load("wd")), circle(load("pc")), circle(load("tub")), circle(load("sol"))

    # Windows: .ico
    save_ico(gsl, "Launcher/app.ico")
    save_ico(gst, "Terminal/app.ico")
    save_ico(ghst, "Native/apps/style/app.ico")
    save_ico(dns, "Plugins/DnsPlus/app.ico")
    save_ico(gp, "Plugins/GatewayPlus/app.ico")
    save_ico(lspc, "LockScreenPlus/PcStats/app.ico")
    save_ico(ca, "Tools/ChatAccounts/assets/ca.ico")
    save_png(ca, "Tools/ChatAccounts/assets/ca.png", 256)
    # Linux
    save_png(gsl, "Linux/icons/ghost-shell-launcher.png", 256)
    save_png(gst, "Linux/icons/ghost-shell-terminal.png", 256)
    tu, ph = circle(load("tu")), circle(load("placeholder"))
    for img, nm in ((ca, "chat-accounts"), (tu, "tab-unloader"), (mp, "mask-plus"), (gp, "gateway-plus"), (ph, "placeholder"),
                    (sol, "solitaire-linux"), (pc, "phonecast"), (pc, "phonecast-windows"), (circle(load("gsg")), "gram"), (wd, "world-domination"), (tub, "troll-battle"),
                    # значки для вкладки «Другие системы» — тоже круглые, как у остальных (раньше были квадратами с фоном)
                    (ghst, "ghost-style"), (dns, "dns-plus"), (gp, "gateway-plus-android"),
                    (lspc, "lockscreen-pcstats"), (lsp, "lockscreen-plus"), (wd, "world-domination-phone")):
        save_png(img, "Linux/icons/%s.png" % nm, 256)
    # плитки Windows-лаунчера: круглые логотипы (вшиваются в exe) и заглушка для приложений без значка
    for n in ("gsl", "gst", "ghst", "dnsplus", "gp", "ca", "mp", "tu", "lsp", "lspc", "wd", "pc", "tub", "sol", "gsg"):
        save_png(circle(load(n)), "Launcher/logos/%s.png" % n, 256)
    save_png(ph, "Launcher/placeholder.png", 256)
    # Мировое господство (Windows): значок exe
    save_png(wd, "Games/WorldDomination/desktop/icon.png", 512)
    # расширение для браузера
    for s in (16, 32, 48, 128):
        save_png(mp, "BrowserPlugins/MaskPlus/icons/%d.png" % s, s)
    # Android: значок лежит в drawable как PNG (раньше был векторный ic_launcher.xml)
    save_png(gsl, "Android/app/src/main/res/drawable/ic_launcher.png", 512)
    save_png(gp, "AndroidGateway/app/src/main/res/drawable/ic_launcher.png", 512)
    save_png(lsp, "LockScreenPlus/app/src/main/res/drawable/ic_launcher.png", 512)
    save_png(ghost, "AiPlus/app/src/main/res/drawable/ic_launcher.png", 512)
    # аватарки ботов и аккаунтов
    for src, dst in (("avatar-t-terminal", "gst"), ("avatar-c-core", "gsc")):
        a = load(src)
        a.resize((2000, 2000), Image.LANCZOS).save(out("Brand/%s.png" % dst), optimize=True)
        a.resize((256, 256), Image.LANCZOS).save(out("Brand/%s-icon.png" % dst), optimize=True)
    # табло Chat Accounts: талисман и надпись на прозрачном фоне
    g = trim(key_flood(load("ghost-mascot-green"), 60), 6)
    g.thumbnail((260, 382), Image.LANCZOS)
    g.save(out("Tools/ChatAccounts/assets/ghost.png"), optimize=True)
    w = trim(key_color(load("gs-wordmark"), (0x12, 0x07, 0x1F), (0xF5, 0xC5, 0x42)), 4)
    w.thumbnail((420, 185), Image.LANCZOS)
    w.save(out("Tools/ChatAccounts/assets/wordmark.png"), optimize=True)
    ghostface()
    android_logos()
    print("готово")


def android_logos():
    """Круглые логотипы приложений для карточек Android-лаунчера (res/drawable-nodpi/logo_<имя>.png) и призрак для аватарки."""
    for name, src in (("tub", "tub"), ("gst", "gst"), ("gp", "gp"), ("lsp", "lsp"), ("wd", "wd"), ("gsl", "gsl"), ("ghost", "ghost-mascot-green")):
        save_png(circle(load(src)), "Android/app/src/main/res/drawable-nodpi/logo_%s.png" % name, 192)
    Image.open(out("Launcher/logos/ghostface.png")).convert("RGBA").save(out("Android/app/src/main/res/drawable-nodpi/ghostface.png"), optimize=True)


def ghostface():
    """Аватарка аккаунта в лаунчерах: талисман с ПРОЗРАЧНЫМ лицом — через лицо видно цвет подложки, у каждого аккаунта свой."""
    face = trim(key_color(load("ghost-mascot-green"), (0x00, 0xBF, 0x63), (0x8B, 0x5C, 0xF6)), 8)
    side = max(face.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.alpha_composite(face, ((side - face.width) // 2, (side - face.height) // 2))
    for path in ("Launcher/logos/ghostface.png", "Linux/icons/ghostface.png"):
        sq.resize((256, 256), Image.LANCZOS).save(out(path), optimize=True)


if __name__ == "__main__":
    sys.exit(main())
