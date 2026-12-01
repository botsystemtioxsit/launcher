#!/usr/bin/env python3
# Рисует значки программ Ghost Shell в стиле Windows 11 (плоская скруглённая плитка с акцентным градиентом, белый знак без свечения) и собирает .ico (16–256).
# Значок Терминала (Terminal/app.ico) нарисован раньше в киберпанк-стиле и здесь НЕ перерисовывается: Терминал остаётся в прежнем виде.
# Запуск: python3 tools/make-icons.py  (нужен Pillow). Готовые .ico лежат рядом с проектами; этот файл — чтобы их можно было перерисовать.
import math, os
from PIL import Image, ImageDraw, ImageFilter, ImageChops

S = 1024
# Windows 11: плитка от глубокого синего к акценту, знак белый; «неоновые» цвета прежних значков заменены спокойными
BG1, BG2 = (0, 94, 184), (76, 194, 255)
LINE = (255, 255, 255)
CYAN, MAG, GREEN, YEL = (255, 255, 255), (255, 214, 92), (190, 236, 255), (255, 228, 120)
DARK = (0, 52, 112)

def base():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        gd.line([(0, y), (S, y)], fill=tuple(int(BG1[i] + (BG2[i] - BG1[i]) * t) for i in range(3)) + (255,))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([24, 24, S - 24, S - 24], radius=230, fill=255)
    img.paste(grad, (0, 0), mask)
    # мягкий блик сверху, как у плиток Windows 11
    hi = Image.new("RGBA", (S, S), (255, 255, 255, 0))
    hd = ImageDraw.Draw(hi)
    for y in range(0, 420):
        hd.line([(0, 24 + y), (S, 24 + y)], fill=(255, 255, 255, int(46 * (1 - y / 420))))
    hi.putalpha(ImageChops.multiply(hi.split()[3], mask))
    img.alpha_composite(hi)
    return img, mask

def glow(img, layer, color, radius=26, strength=1.0):
    img.alpha_composite(layer)   # стиль Windows 11: без неонового свечения

def layer(): return Image.new("RGBA", (S, S), (0, 0, 0, 0))

def ghost():
    img, _ = base()
    l = layer(); d = ImageDraw.Draw(l)
    # тело: купол сверху, прямые бока, зубцы снизу
    cx, top, w, bottom = S // 2, 250, 460, 790
    d.pieslice([cx - w // 2, top, cx + w // 2, top + w], 180, 360, fill=CYAN + (255,))
    d.rectangle([cx - w // 2, top + w // 2, cx + w // 2, bottom - 70], fill=CYAN + (255,))
    n = 4; step = w / n
    pts = [(cx - w // 2, bottom - 70)]
    for i in range(n):
        x0 = cx - w // 2 + i * step
        pts += [(x0 + step / 2, bottom), (x0 + step, bottom - 70)]
    d.polygon(pts + [(cx + w // 2, bottom - 80), (cx - w // 2, bottom - 80)], fill=CYAN + (255,))
    glow(img, l, CYAN, 30, 0.9)
    e = ImageDraw.Draw(img)
    for dx in (-95, 95):
        e.rounded_rectangle([cx + dx - 42, 440, cx + dx + 42, 560], radius=36, fill=DARK + (255,))
        e.ellipse([cx + dx - 14, 470, cx + dx + 14, 498], fill=MAG + (255,))
    e.rounded_rectangle([cx - 70, 620, cx + 70, 650], radius=14, fill=MAG + (255,))
    return img

def terminal():
    img, _ = base()
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([150, 230, S - 150, S - 230], radius=60, outline=CYAN + (255,), width=18)
    d.line([(150, 340), (S - 150, 340)], fill=CYAN + (255,), width=14)
    for i, c in enumerate((MAG, YEL, GREEN)):
        d.ellipse([205 + i * 62, 262, 245 + i * 62, 302], fill=c + (255,))
    l = layer(); ld = ImageDraw.Draw(l)
    ld.line([(270, 470), (400, 560), (270, 650)], fill=MAG + (255,), width=46, joint="curve")
    ld.rounded_rectangle([450, 620, 700, 666], radius=14, fill=CYAN + (255,))
    glow(img, l, MAG, 22, 0.8)
    return img

def taskbar():
    img, _ = base()
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([120, 640, S - 120, 790], radius=70, fill=(0, 70, 140, 255), outline=LINE + (255,), width=10)
    l = layer(); ld = ImageDraw.Draw(l)
    cols = (CYAN, MAG, CYAN, GREEN)
    for i, c in enumerate(cols):
        x = 175 + i * 170
        ld.rounded_rectangle([x, 668, x + 120, 762], radius=36, fill=c + (255,))
    glow(img, l, CYAN, 16, 0.7)
    l2 = layer(); d2 = ImageDraw.Draw(l2)
    d2.rounded_rectangle([425, 270, 599, 300 + 140], radius=0, fill=(0, 0, 0, 0))
    d2.rounded_rectangle([470, 230, 554, 470], radius=20, fill=MAG + (255,))
    d2.rounded_rectangle([392, 308, 632, 392], radius=20, fill=MAG + (255,))
    glow(img, l2, MAG, 24, 0.9)
    return img

def color():
    img, _ = base()
    l = layer()
    for (cx, cy), c in zip(((420, 430), (604, 430), (512, 590)), (CYAN, MAG, YEL)):
        c1 = layer(); ImageDraw.Draw(c1).ellipse([cx - 210, cy - 210, cx + 210, cy + 210], fill=c + (170,))
        l = ImageChops.add(l, c1)
    glow(img, l, CYAN, 26, 0.6)
    return img

def icons():
    img, _ = base()
    l = layer(); d = ImageDraw.Draw(l)
    cells = [(250, 250, CYAN), (540, 250, MAG), (250, 540, GREEN)]
    for x, y, c in cells:
        d.rounded_rectangle([x, y, x + 235, y + 235], radius=52, fill=c + (255,))
    glow(img, l, CYAN, 20, 0.7)
    l2 = layer(); d2 = ImageDraw.Draw(l2)
    d2.rounded_rectangle([540, 540, 775, 775], radius=52, outline=YEL + (255,), width=18)
    d2.rounded_rectangle([632, 592, 683, 723], radius=10, fill=YEL + (255,))
    d2.rounded_rectangle([576, 648, 739, 699], radius=10, fill=YEL + (255,))
    glow(img, l2, YEL, 16, 0.7)
    return img

def wallpaper():
    img, _ = base()
    # экран с горами-волнами и «солнцем» + треугольник «играть»: живые обои
    l = layer(); d = ImageDraw.Draw(l)
    d.rounded_rectangle([170, 250, S - 170, 700], radius=58, outline=CYAN + (255,), width=20)
    glow(img, l, CYAN, 22, 0.8)
    l2 = layer(); d2 = ImageDraw.Draw(l2)
    d2.ellipse([620, 320, 740, 440], fill=YEL + (255,))
    pts = [(190, 640), (330, 470), (430, 560), (560, 430), (680, 560), (S - 190, 500), (S - 190, 680), (190, 680)]
    d2.polygon(pts, fill=MAG + (255,))
    glow(img, l2, MAG, 22, 0.8)
    l3 = layer(); d3 = ImageDraw.Draw(l3)
    d3.polygon([(450, 770), (450, 880), (550, 825)], fill=GREEN + (255,))
    glow(img, l3, GREEN, 16, 0.8)
    return img

def cursor():
    img, _ = base()
    # стрелка-курсор с хвостом-шлейфом из кружков
    l = layer(); d = ImageDraw.Draw(l)
    for i, (x, y, r, a) in enumerate(((250, 760, 40, 90), (330, 690, 52, 140), (420, 610, 64, 200), (520, 530, 76, 255))):
        d.ellipse([x - r, y - r, x + r, y + r], fill=CYAN + (a,))
    glow(img, l, CYAN, 20, 0.7)
    l2 = layer(); d2 = ImageDraw.Draw(l2)
    arrow = [(520, 220), (520, 760), (650, 640), (740, 840), (830, 800), (740, 600), (900, 600)]
    d2.polygon(arrow, fill=MAG + (255,))
    d2.line(arrow + [arrow[0]], fill=DARK + (255,), width=22, joint="curve")
    glow(img, l2, MAG, 26, 0.9)
    return img

def seasonplus():
    img, _ = base()
    # снежинка над краем окна, на котором лежит сугроб; рядом падающий лист
    l = layer(); d = ImageDraw.Draw(l)
    cx, cy, r = 512, 400, 230
    for k in range(6):
        a = math.radians(k * 60 - 90)
        ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
        d.line([(cx, cy), (ex, ey)], fill=CYAN + (255,), width=26)
        for off in (0.55, 0.78):
            bx, by = cx + r * off * math.cos(a), cy + r * off * math.sin(a)
            for sgn in (-1, 1):
                ba = a + sgn * math.radians(55)
                d.line([(bx, by), (bx + 70 * math.cos(ba), by + 70 * math.sin(ba))], fill=CYAN + (255,), width=18)
    glow(img, l, CYAN, 22, 0.8)
    l2 = layer(); d2 = ImageDraw.Draw(l2)
    d2.rounded_rectangle([150, 700, 874, 760], radius=22, fill=MAG + (255,))
    d2.pieslice([240, 640, 520, 800], 180, 360, fill=(255, 255, 255, 255))
    d2.pieslice([440, 610, 760, 800], 180, 360, fill=(255, 255, 255, 255))
    glow(img, l2, MAG, 18, 0.7)
    l3 = layer(); d3 = ImageDraw.Draw(l3)
    d3.ellipse([760, 330, 860, 470], fill=YEL + (255,))
    d3.line([(780, 450), (840, 350)], fill=DARK + (255,), width=10)
    glow(img, l3, YEL, 14, 0.6)
    return img

def gateway():
    img, _ = base()
    # щит с глобусом внутри и стрелкой-«шлюзом», которая входит слева и выходит справа
    l = layer(); d = ImageDraw.Draw(l)
    shield = [(512, 170), (800, 270), (800, 540), (700, 700), (512, 850), (324, 700), (224, 540), (224, 270)]
    d.polygon(shield, outline=CYAN + (255,), width=26)
    glow(img, l, CYAN, 22, 0.8)
    l2 = layer(); d2 = ImageDraw.Draw(l2)
    cx, cy, r = 512, 500, 150
    d2.ellipse([cx - r, cy - r, cx + r, cy + r], outline=GREEN + (255,), width=18)
    d2.ellipse([cx - 70, cy - r, cx + 70, cy + r], outline=GREEN + (255,), width=14)
    d2.line([(cx - r, cy), (cx + r, cy)], fill=GREEN + (255,), width=14)
    d2.line([(cx - 120, cy - 78), (cx + 120, cy - 78)], fill=GREEN + (255,), width=10)
    d2.line([(cx - 120, cy + 78), (cx + 120, cy + 78)], fill=GREEN + (255,), width=10)
    glow(img, l2, GREEN, 16, 0.7)
    l3 = layer(); d3 = ImageDraw.Draw(l3)
    d3.rounded_rectangle([110, 484, 330, 516], radius=14, fill=MAG + (255,))
    d3.polygon([(310, 440), (400, 500), (310, 560)], fill=MAG + (255,))
    glow(img, l3, MAG, 16, 0.9)
    return img

def skinloader():
    img, _ = base()
    # три «карточки-скина» веером и цветная полоса-палитра снизу
    for i, (dx, rot, col) in enumerate([(-170, -12, MAG), (0, 0, CYAN), (170, 12, GREEN)]):
        l = layer(); d = ImageDraw.Draw(l)
        card = Image.new("RGBA", (260, 360), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle([6, 6, 254, 354], radius=28, outline=col + (255,), width=18)
        cd.rounded_rectangle([40, 52, 220, 190], radius=14, fill=col + (110,))
        cd.line([(40, 236), (190, 236)], fill=col + (255,), width=14)
        cd.line([(40, 280), (140, 280)], fill=col + (200,), width=12)
        card = card.rotate(rot, resample=Image.BICUBIC, expand=True)
        l.paste(card, (S // 2 + dx - card.width // 2, 400 - card.height // 2 + (0 if i == 1 else 26)), card)
        glow(img, l, col, 18, 0.7)
    l = layer(); d = ImageDraw.Draw(l)
    for i, col in enumerate([MAG, YEL, GREEN, CYAN]):
        x = 262 + i * 128
        d.rounded_rectangle([x, 760, x + 108, 836], radius=24, fill=col + (255,))
    glow(img, l, CYAN, 14, 0.5)
    return img

def dns():
    img, _ = base()
    l = layer(); d = ImageDraw.Draw(l)
    cx, cy, r = 512, 470, 270
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=CYAN + (255,), width=34)
    d.ellipse([cx - 120, cy - r, cx + 120, cy + r], outline=CYAN + (255,), width=26)
    d.line([(cx - r, cy), (cx + r, cy)], fill=CYAN + (255,), width=26)
    d.line([(cx - 215, cy - 135), (cx + 215, cy - 135)], fill=CYAN + (255,), width=20)
    d.line([(cx - 215, cy + 135), (cx + 215, cy + 135)], fill=CYAN + (255,), width=20)
    glow(img, l, CYAN, 0, 0)
    l2 = layer(); d2 = ImageDraw.Draw(l2)
    d2.rounded_rectangle([590, 600, 860, 830], radius=42, fill=MAG + (255,))
    d2.arc([635, 480, 815, 660], 180, 360, fill=MAG + (255,), width=36)
    d2.ellipse([702, 680, 748, 726], fill=DARK + (255,)); d2.rectangle([718, 715, 732, 780], fill=DARK + (255,))
    glow(img, l2, MAG, 0, 0)
    return img

JOBS = {
    "Launcher/app.ico": ghost,
    "Plugins/DnsPlus/app.ico": dns,
    "Plugins/GatewayPlus/app.ico": gateway,
    "Native/apps/style/app.ico": seasonplus,
}

if __name__ == "__main__":
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    os.makedirs("/tmp/icon-preview", exist_ok=True)
    for rel, fn in JOBS.items():
        im = fn()
        im.resize((256, 256), Image.LANCZOS).save("/tmp/icon-preview/" + os.path.basename(os.path.dirname(rel) or rel) + "-" + os.path.basename(rel).replace(".ico", ".png"))
        out = os.path.join(root, rel)
        im.resize((256, 256), Image.LANCZOS).save(out, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
        print("записан", rel)
