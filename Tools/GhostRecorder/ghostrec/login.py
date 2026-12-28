"""Вход в Telegram по api_id / api_hash, номеру и коду."""
import re


class LoginError(Exception):
    pass


class NeedPassword(LoginError):
    pass


def check_keys(api_id, api_hash):
    api_id, api_hash = str(api_id).strip(), str(api_hash).strip()
    if not re.fullmatch(r'\d{3,12}', api_id):
        raise LoginError('api_id — это только цифры (например 22317490). Возьмите его на my.telegram.org → API development tools.')
    if not re.fullmatch(r'[0-9a-fA-F]{32}', api_hash):
        raise LoginError('api_hash — 32 знака из цифр и букв a–f. Скопируйте его целиком с my.telegram.org.')
    return int(api_id), api_hash.lower()


class Login:
    def __init__(self):
        self.client = None
        self.phone = self.phone_hash = None
        self.api_id = self.api_hash = None

    async def send_code(self, api_id, api_hash, phone):
        from telethon import TelegramClient
        from telethon.errors import ApiIdInvalidError, PhoneNumberInvalidError, FloodWaitError
        from telethon.sessions import StringSession
        self.api_id, self.api_hash = check_keys(api_id, api_hash)
        phone = '+' + re.sub(r'\D', '', phone)
        if len(phone) < 8:
            raise LoginError('Номер телефона — с кодом страны, например +79991234567.')
        await self.close()
        self.client = TelegramClient(StringSession(), self.api_id, self.api_hash)
        await self.client.connect()
        try:
            r = await self.client.send_code_request(phone)
        except ApiIdInvalidError:
            raise LoginError('Telegram не принял api_id/api_hash. Проверьте их на my.telegram.org.')
        except PhoneNumberInvalidError:
            raise LoginError('Telegram не принял номер телефона.')
        except FloodWaitError as ex:
            raise LoginError(f'Слишком много попыток. Подождите {ex.seconds} секунд.')
        self.phone, self.phone_hash = phone, r.phone_code_hash

    async def sign_in(self, code, password=''):
        from telethon.errors import PhoneCodeInvalidError, PhoneCodeExpiredError, PasswordHashInvalidError, \
            SessionPasswordNeededError
        if self.client is None:
            raise LoginError('Сначала нажмите «Получить код».')
        try:
            await self.client.sign_in(self.phone, re.sub(r'\D', '', code), phone_code_hash=self.phone_hash)
        except SessionPasswordNeededError:
            if not password:
                raise NeedPassword('На аккаунте стоит облачный пароль — введите его в поле «Пароль» и нажмите «Войти» ещё раз.')
            try:
                await self.client.sign_in(password=password)
            except PasswordHashInvalidError:
                raise LoginError('Облачный пароль неверный.')
        except PhoneCodeInvalidError:
            raise LoginError('Код неверный.')
        except PhoneCodeExpiredError:
            raise LoginError('Код устарел — нажмите «Получить код» заново.')
        me = await self.client.get_me()
        name = ' '.join(x for x in (me.first_name, me.last_name) if x) or str(me.id)
        session = self.client.session.save()
        await self.close()
        return self.api_id, self.api_hash, session, name

    async def close(self):
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:
                pass
            self.client = None
