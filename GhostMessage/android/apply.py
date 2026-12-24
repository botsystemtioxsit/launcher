#!/usr/bin/env python3
"""Ghost Shell Message (Android): накладывает наши правки на исходники Telegram для Android.

Использование: apply.py <папка с исходниками Telegram> [--version-suffix gm1]
Ничего не копирует из чужого проекта сюда: только правит чужую копию на машине сборки,
поэтому обновление Telegram = новый коммит в сборке, без ручного слияния.
Ключи Telegram API берутся из переменных GM_API_ID / GM_API_HASH (свои, с my.telegram.org).
"""
import os, re, sys, json, pathlib

PKG = 'org.ghostshell.message'
NAME = 'Ghost Shell Message'
HERE = pathlib.Path(__file__).resolve().parent
LOG = []


def log(s):
    LOG.append(s); print(s)


def rw(path, fn):
    p = pathlib.Path(path)
    s = p.read_text(encoding='utf-8')
    n = fn(s)
    if n == s:
        raise SystemExit(f'ПРАВКА НЕ ПРИМЕНИЛАСЬ: {p}')
    p.write_text(n, encoding='utf-8')


def main(root, suffix):
    R = pathlib.Path(root)
    # 1. пакет и версия
    def gp(s):
        s = re.sub(r'^APP_PACKAGE=.*$', f'APP_PACKAGE={PKG}', s, flags=re.M)
        s = re.sub(r'^APP_VERSION_NAME=(.*)$', lambda m: f'APP_VERSION_NAME={m.group(1)}-{suffix}', s, flags=re.M)
        return s
    rw(R / 'gradle.properties', gp)
    log(f'пакет → {PKG}')

    # 2. ключи Telegram API (свои)
    aid, ahash = os.environ.get('GM_API_ID', '').strip(), os.environ.get('GM_API_HASH', '').strip()
    bv = R / 'TMessagesProj/src/main/java/org/telegram/messenger/BuildVars.java'
    if aid.isdigit() and re.fullmatch(r'[0-9a-f]{32}', ahash):
        def keys(s):
            s = re.sub(r'public static int APP_ID = \d+;', f'public static int APP_ID = {int(aid)};', s)
            s = re.sub(r'public static String APP_HASH = "[0-9a-f]+";', f'public static String APP_HASH = "{ahash}";', s)
            return s
        rw(bv, keys)
        log('ключи API: свои')
    else:
        log('ключи API: НЕ заданы (остались тестовые из исходников; для раздачи нужны свои GM_API_ID / GM_API_HASH)')

    # 3. имя
    def names(s):
        s = s.replace('<string name="AppName">Telegram</string>', f'<string name="AppName">{NAME}</string>')
        s = s.replace('<string name="AppNameBeta">Telegram Beta</string>', f'<string name="AppNameBeta">{NAME} Beta</string>')
        return s
    rw(R / 'TMessagesProj/src/main/res/values/strings.xml', names)
    log(f'имя → {NAME}')

    # 4. тип аккаунта / mime / разрешения не должны совпадать с настоящим Telegram на том же телефоне
    n = 0
    for p in list((R / 'TMessagesProj/src/main/res/xml').glob('*.xml')):
        s = p.read_text(encoding='utf-8')
        t = s.replace('org.telegram.messenger', PKG)
        if t != s:
            p.write_text(t, encoding='utf-8'); n += 1
    for p in (R / 'TMessagesProj/src/main/java').rglob('*.java'):
        s = p.read_text(encoding='utf-8')
        t = s.replace('"org.telegram.messenger"', f'"{PKG}"')
        # только действия/константы (ACTION_..., SHORTCUT_SHARE) и суффиксы сборки; имена классов не трогаем
        t = re.sub(r'"org\.telegram\.messenger\.([A-Z][A-Z_]+|beta|web|regular)"', lambda m: f'"{PKG}.{m.group(1)}"', t)
        if t != s:
            p.write_text(t, encoding='utf-8'); n += 1
    manifests = list((R / 'TMessagesProj/config').rglob('AndroidManifest*.xml')) + [R / 'TMessagesProj/src/main/AndroidManifest.xml']
    for p in manifests:
        s = p.read_text(encoding='utf-8')
        # разрешения и действия (константы); классы (SMSResultService и т.п.) остаются как в исходниках
        t = re.sub(r'android:name="org\.telegram\.messenger\.(permission\.[A-Za-z_]+|[A-Z][A-Z_]+)"', lambda m: f'android:name="{PKG}.{m.group(1)}"', s)
        if t != s:
            p.write_text(t, encoding='utf-8'); n += 1
    log(f'идентификаторы аккаунта и разрешений: правок в {n} файлах')

    # 5. Firebase: файл привязан к пакету, подменяем пакет (пуши Google с нашего пакета не пойдут — работает свой фоновый режим)
    gs = R / 'TMessagesProj_App/google-services.json'
    d = json.loads(gs.read_text(encoding='utf-8'))
    for c in d.get('client', []):
        c['client_info']['android_client_info']['package_name'] = PKG
    gs.write_text(json.dumps(d), encoding='utf-8')
    log('google-services.json: пакет подменён')

    # 6. только телефоны (ускоряет сборку вдвое)
    def abis(s):
        return s.replace('abiFilters "armeabi-v7a", "arm64-v8a", "x86", "x86_64"', 'abiFilters "armeabi-v7a", "arm64-v8a"')
    rw(R / 'TMessagesProj_App/build.gradle', abis)
    log('архитектуры: arm64-v8a, armeabi-v7a')

    # 7. значки
    from PIL import Image
    src = Image.open(HERE / 'assets/ghost-icon.png').convert('RGB')
    cnt = 0
    for f in (R / 'TMessagesProj/src/main/res').glob('mipmap-*/ic_launcher*.png'):
        sz = Image.open(f).size
        src.resize(sz, Image.LANCZOS).save(f); cnt += 1
    for f in (R / 'TMessagesProj/src/main/res').glob('drawable-*/ic_launcher_dr.webp'):
        sz = Image.open(f).size
        src.resize(sz, Image.LANCZOS).save(f, 'WEBP'); cnt += 1
    log(f'значки: {cnt} файлов')

    # Современные телефоны (Android 8+) рисуют «адаптивный» значок: передний план + фон из отдельных файлов, а не ic_launcher.png —
    # поэтому без этого шага на телефоне оставался синий бумажный самолётик Telegram. Фон — фирменный зелёный (#00BF63, как у значка),
    # передний план — привидение в центральных 66% (запас под круглую и скруглённую маски).
    res = R / 'TMessagesProj/src/main/res'
    fg = 0
    for f in res.glob('mipmap-*/icon_foreground*.png'):
        sz = Image.open(f).size
        canvas = Image.new('RGBA', sz, (0, 0, 0, 0))
        inner = int(sz[0] * 0.66)
        canvas.paste(src.resize((inner, inner), Image.LANCZOS).convert('RGBA'), ((sz[0] - inner) // 2, (sz[1] - inner) // 2))
        canvas.save(f); fg += 1
    solid = '<?xml version="1.0" encoding="utf-8"?>\n<shape xmlns:android="http://schemas.android.com/apk/res/android" android:shape="rectangle">\n    <solid android:color="#00BF63" />\n</shape>\n'
    bg = 0
    for name in ('icon_background.xml', 'icon_background_round.xml'):
        for f in res.glob('drawable*/' + name):
            f.write_text(solid, encoding='utf-8'); bg += 1
    mono = 0
    for f in res.glob('mipmap-anydpi*/ic_launcher*.xml'):
        t = f.read_text(encoding='utf-8')
        t2 = re.sub(r'\s*<monochrome[^>]*/>', '', t)       # однотонный «тематический» значок был самолётиком
        if t2 != t:
            f.write_text(t2, encoding='utf-8'); mono += 1
    log(f'адаптивный значок: передний план {fg}, фон {bg}, однотонный убран в {mono} файлах')

    # 8. наш стиль: тёмная неоновая тема по умолчанию
    sys.path.insert(0, str(HERE))
    import theme
    theme.apply(R, log)

    # 9. режим «Призрак»: без «печатает…» и без отметки «прочитано»
    import ghost
    ghost.apply(R, log)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sfx = 'gm1'
    if '--version-suffix' in sys.argv:
        sfx = sys.argv[sys.argv.index('--version-suffix') + 1]
    main(sys.argv[1], sfx)
