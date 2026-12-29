"""Заход в видеочат: проверка «ещё в звонке» вызывает настоящий метод py-tgcalls 3.x (`time`), а не пропавший `played_time`."""
import asyncio
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from ghostrec import joiner as J  # noqa: E402


class T3:                                   # как PyTgCalls 3.x: есть time(), нет played_time()
    def __init__(self):
        self.alive, self.plays = True, 0

    async def time(self, chat):
        if not self.alive:
            raise RuntimeError('NotInCallError')
        return 5

    async def play(self, chat, stream, cfg):
        self.plays += 1
        self.alive = True


def make(t):
    logs = []
    j = J.Joiner(None, logs.append, tempfile.mkdtemp(), lambda e: -100123)
    j.t = t
    j._stream = lambda: None
    return j, logs


class JoinerTest(unittest.TestCase):
    def test_alive_uses_time_method_and_does_not_flap(self):
        try:
            import pytgcalls.types  # noqa: F401
        except Exception:
            self.skipTest('нет py-tgcalls')
        t = T3()
        j, logs = make(t)
        run = asyncio.get_event_loop_policy().new_event_loop().run_until_complete
        run(j.ensure(object()))
        self.assertTrue(j.joined)
        for _ in range(5):
            j.last_try = 0
            run(j.ensure(object()))
        self.assertEqual(t.plays, 1, 'пока аккаунт в звонке, заново не заходим')
        self.assertFalse([x for x in logs if 'выпал' in x])

    def test_drop_is_logged_with_reason_and_backs_off(self):
        try:
            import pytgcalls.types  # noqa: F401
        except Exception:
            self.skipTest('нет py-tgcalls')
        t = T3()
        j, logs = make(t)
        run = asyncio.get_event_loop_policy().new_event_loop().run_until_complete
        run(j.ensure(object()))
        t.alive = False
        j.last_try = 0
        run(j.ensure(object()))
        drop = [x for x in logs if 'выпал' in x]
        self.assertEqual(len(drop), 1)
        self.assertIn('NotInCallError', drop[0], 'в журнале причина, а не просто «выпал»')
        self.assertEqual(j.flaps, 1, 'зашёл и сразу выпал — заход не чаще, чем раз в 2 минуты')

    def test_old_played_time_name_still_works(self):
        class T2:
            async def played_time(self, chat):
                return 1
        run = asyncio.get_event_loop_policy().new_event_loop().run_until_complete
        run(J.Joiner._alive(T2(), 1))


if __name__ == '__main__':
    unittest.main()
