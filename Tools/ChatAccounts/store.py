"""Хранение: настройки и входы аккаунтов в %APPDATA%\\GhostShellChatAccounts.
Вход в аккаунт (строка сессии) шифруется средствами Windows (DPAPI, только для вашей учётной записи Windows)."""
import base64
import ctypes
import json
import os
import sys
import re
from ctypes import wintypes

def _default_dir():
    if os.environ.get('GS_CA_DIR'):
        return os.environ['GS_CA_DIR']
    if sys.platform == 'win32' or os.environ.get('APPDATA'):
        return os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'GhostShellChatAccounts')
    return os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'share'), 'GhostShellChatAccounts')


DIR = _default_dir()
ACC_RE = re.compile(r'^[\w .\-]{1,40}$', re.UNICODE)
_ENTROPY = b'GhostShell.ChatAccounts.v1'


class _Blob(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]


def _blob(b):
    return _Blob(len(b), ctypes.cast(ctypes.create_string_buffer(b, len(b)), ctypes.POINTER(ctypes.c_char)))


def protect(data: bytes) -> bytes:
    if sys.platform != 'win32':
        # Linux (сервер): шифрования Windows нет — вход лежит открытым файлом, закрытым правами 0600 (только для вашего пользователя)
        return b'PLAIN:' + data
    out = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(_blob(data)), None, ctypes.byref(_blob(_ENTROPY)), None, None, 0, ctypes.byref(out)):
        raise RuntimeError('Windows не смогла зашифровать вход')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def unprotect(data: bytes) -> bytes:
    if sys.platform != 'win32':
        if data.startswith(b'PLAIN:'):
            return data[6:]
        raise RuntimeError('этот вход создан в Windows и здесь не открывается: добавьте аккаунт заново на этом компьютере')
    out = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(_blob(data)), None, ctypes.byref(_blob(_ENTROPY)), None, None, 0, ctypes.byref(out)):
        raise RuntimeError('не удалось расшифровать вход (другой пользователь Windows?)')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _path(*p):
    os.makedirs(DIR, exist_ok=True)
    if sys.platform != 'win32':
        try:
            os.chmod(DIR, 0o700)
        except OSError:
            pass
    return os.path.join(DIR, *p)


def _atomic_write(path, data: bytes):
    tmp = path + '.tmp'
    if sys.platform == 'win32':
        with open(tmp, 'wb') as f:
            f.write(data)
    else:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)     # файл сразу закрыт для чужих
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
    os.replace(tmp, path)


def save_json(name, obj):
    _atomic_write(_path(name), json.dumps(obj, ensure_ascii=False, indent=1).encode('utf-8'))


def load_json(name, default):
    try:
        with open(_path(name), 'rb') as f:
            return json.loads(f.read().decode('utf-8'))
    except (OSError, ValueError):
        return default


# аккаунты: accounts.json = {имя: {apiId, phone}}, сам вход и apiHash — accounts\<имя>.dat (зашифровано)
def list_accounts():
    d = load_json('accounts.json', {})
    return d if isinstance(d, dict) else {}


def save_account(name, api_id, api_hash, phone, session):
    if not ACC_RE.match(name):
        raise ValueError('неверное имя аккаунта')
    os.makedirs(os.path.join(DIR, 'accounts'), exist_ok=True)
    if sys.platform != 'win32':
        os.chmod(os.path.join(DIR, 'accounts'), 0o700)
    secret = json.dumps({'apiHash': api_hash, 'session': session}).encode('utf-8')
    _atomic_write(_path('accounts', name + '.dat'), protect(secret))
    d = list_accounts()
    d[name] = {'apiId': int(api_id), 'phone': phone}
    save_json('accounts.json', d)


def load_secret(name):
    if not ACC_RE.match(name):
        raise ValueError('неверное имя аккаунта')
    with open(_path('accounts', name + '.dat'), 'rb') as f:
        return json.loads(unprotect(f.read()).decode('utf-8'))


def forget_account(name):
    if not ACC_RE.match(name):
        return
    try:
        os.remove(_path('accounts', name + '.dat'))
    except OSError:
        pass
    d = list_accounts()
    d.pop(name, None)
    save_json('accounts.json', d)
