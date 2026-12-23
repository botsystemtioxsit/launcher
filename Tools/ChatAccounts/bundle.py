"""Перенос на другое устройство: входы аккаунтов и скрипты — одним файлом .gsbundle, защищённым паролем.

В файле лежат сессии Telegram (то, что даёт доступ к аккаунту), поэтому он зашифрован: пароль → ключ (PBKDF2-HMAC-SHA256, 300 000 кругов),
шифр AES-256 в режиме CTR, подпись HMAC-SHA256 «шифруем, потом подписываем» (неверный пароль и порча файла видны до расшифровки).
Свой шифр не придумывался: только стандартные кирпичи (pyaes ставится вместе с Telethon, остальное — стандартная библиотека).

Один и тот же вход нельзя держать запущенным на двух устройствах сразу — Telegram разорвёт его. Поэтому после переноса
на старом устройстве вход нужно остановить (или удалить)."""
import hashlib
import hmac
import json
import os

import rules
import store

MAGIC = b'GSBUNDLE1'
ROUNDS = 300_000
MAX_BYTES = 8_000_000
MIN_PASSWORD = 8
EXT = '.gsbundle'


class BundleError(Exception):
    pass


def _keys(password, salt):
    dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, ROUNDS, 64)
    return dk[:32], dk[32:]


def _ctr(key, nonce, data):
    import pyaes
    c = pyaes.AESModeOfOperationCTR(key, counter=pyaes.Counter(initial_value=int.from_bytes(nonce, 'big')))
    out = bytearray()
    for i in range(0, len(data), 65536):                 # кусками: так не держим лишних копий
        out += c.encrypt(data[i:i + 65536])
    return bytes(out)


def _check_password(password):
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise BundleError(f'пароль файла — не короче {MIN_PASSWORD} знаков (его придётся ввести на другом устройстве)')


def collect():
    """Всё, что переносим: {accounts: {имя: {apiId, phone, apiHash, session}}, scripts: [...]}."""
    accounts = {}
    for name, meta in store.list_accounts().items():
        try:
            sec = store.load_secret(name)
        except (OSError, ValueError):
            continue                                       # вход не читается — пропускаем, остальное переносим
        accounts[name] = {'apiId': int(meta.get('apiId', 0)), 'phone': str(meta.get('phone', '')),
                          'apiHash': sec.get('apiHash', ''), 'session': sec.get('session', '')}
    scripts = store.load_json('scripts.json', [])
    return {'v': 1, 'accounts': accounts, 'scripts': scripts if isinstance(scripts, list) else []}


def pack(password, payload=None):
    """Зашифрованный файл (bytes) со всеми входами и скриптами этого устройства."""
    _check_password(password)
    payload = payload if payload is not None else collect()
    raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    salt, nonce = os.urandom(16), os.urandom(16)
    ek, mk = _keys(password, salt)
    body = _ctr(ek, nonce, raw)
    head = MAGIC + salt + nonce
    return head + body + hmac.new(mk, head + body, hashlib.sha256).digest()


def is_bundle(data):
    return isinstance(data, (bytes, bytearray)) and bytes(data[:len(MAGIC)]) == MAGIC


def unpack(data, password):
    """Файл (bytes) + пароль → словарь {accounts, scripts}. Бросает BundleError с понятным текстом."""
    if not is_bundle(data):
        raise BundleError('это не файл переноса Chat Accounts')
    if len(data) > MAX_BYTES or len(data) < len(MAGIC) + 32 + 32:
        raise BundleError('файл повреждён или слишком большой')
    salt = bytes(data[len(MAGIC):len(MAGIC) + 16]); nonce = bytes(data[len(MAGIC) + 16:len(MAGIC) + 32])
    body = bytes(data[len(MAGIC) + 32:-32]); mac = bytes(data[-32:])
    ek, mk = _keys(password or '', salt)
    if not hmac.compare_digest(mac, hmac.new(mk, bytes(data[:-32]), hashlib.sha256).digest()):
        raise BundleError('пароль не подошёл (или файл повреждён)')
    try:
        payload = json.loads(_ctr(ek, nonce, body).decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        raise BundleError('файл не читается')
    if not isinstance(payload, dict) or payload.get('v') != 1:
        raise BundleError('файл от другой версии программы — обновите её')
    return payload


def install(payload):
    """Кладёт входы и скрипты из файла на это устройство (одноимённые заменяются). Всё проверяется так же, как при ручном вводе.
    Возвращает (сколько входов, сколько скриптов, [что пропущено и почему])."""
    skipped = []
    n_acc = 0
    for name, a in (payload.get('accounts') or {}).items():
        try:
            if not store.ACC_RE.match(str(name)):
                raise ValueError('неверное имя')
            api_id = int(a['apiId'])
            why = rules.api_id_problem(str(api_id))
            api_hash, session = str(a['apiHash']), str(a['session'])
            if why or len(api_hash) < 16 or len(session) < 10:
                raise ValueError(why or 'в записи нет входа')
            store.save_account(name, api_id, api_hash, str(a.get('phone', ''))[:20], session)
            n_acc += 1
        except (KeyError, TypeError, ValueError) as e:
            skipped.append(f'вход «{str(name)[:40]}»: {e}')
    cur = store.load_json('scripts.json', [])
    cur = [c for c in (cur if isinstance(cur, list) else []) if isinstance(c, dict)]
    n_scr = 0
    for raw in (payload.get('scripts') or [])[:200]:
        try:
            v = rules.validate(raw)
        except (rules.ScriptError, TypeError, ValueError, KeyError) as e:
            skipped.append(f'скрипт: {e}'); continue
        cur = [c for c in cur if c.get('name') != v['name']] + [v]
        n_scr += 1
    if n_scr:
        store.save_json('scripts.json', cur)
    return n_acc, n_scr, skipped


def export_file(path, password):
    data = pack(password)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)
    if os.name != 'nt':
        os.chmod(path, 0o600)
    return len(data)


def import_file(path, password):
    try:
        with open(path, 'rb') as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as e:
        raise BundleError(f'файл не открылся: {e}')
    return install(unpack(data, password))
