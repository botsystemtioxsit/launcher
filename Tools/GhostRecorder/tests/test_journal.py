"""Журнал в файле: пишется всё (в окне видны только последние строки), старый файл не растёт без конца."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from ghostrec import store  # noqa: E402


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.environ['GSR_DIR'] = self.d

    def tearDown(self):
        os.environ.pop('GSR_DIR', None)

    def test_append_and_read_all_lines(self):
        for i in range(3000):                       # больше, чем помещается в окне (1500)
            store.append_journal(f'2026-12-29 18:00:00 строка {i}')
        text = store.read_journal()
        self.assertEqual(text.count('\n'), 3000)
        self.assertIn('строка 0\n', text)
        self.assertIn('строка 2999\n', text)

    def test_rotation_keeps_old_part_and_reads_both(self):
        store._LOG_MAX, old = 200, store._LOG_MAX
        try:
            for i in range(40):
                store.append_journal(f'строка-{i:03d}-' + 'x' * 20)
        finally:
            store._LOG_MAX = old
        self.assertTrue(os.path.isfile(os.path.join(self.d, 'journal.old.txt')))
        self.assertIn('строка-039', store.read_journal())

    def test_log_write_never_raises(self):
        blocker = os.path.join(self.d, 'файл')           # «папка» внутри обычного файла создаться не может ни на Windows, ни на Linux
        with open(blocker, 'w') as f:
            f.write('x')
        os.environ['GSR_DIR'] = os.path.join(blocker, 'sub')
        store.append_journal('не должно падать')
        self.assertEqual(store.read_journal(), '')


if __name__ == '__main__':
    unittest.main()
