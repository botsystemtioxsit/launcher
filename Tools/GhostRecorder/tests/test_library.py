import os
import shutil
import tempfile
import unittest

from ghostrec import library


class Library(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)
        os.makedirs(library.folder(self.base))

    def _file(self, name, data=b'x' * 100):
        p = os.path.join(library.folder(self.base), name)
        with open(p, 'wb') as f:
            f.write(data)
        return p

    def test_add_list_newest_first_and_no_duplicates(self):
        a, b = self._file('a.mp3'), self._file('b.mp3', b'y' * 300)
        library.add(a, 100, 200, 100, 100, 'Чат', True, base=self.base)
        library.add(b, 300, 400, 100, 300, '', False, 'нет связи', base=self.base)
        library.add(a, 100, 200, 100, 100, 'Чат', True, base=self.base)      # тот же файл второй раз
        items = library.list_items(self.base)
        self.assertEqual([d['path'] for d in items], [a, b])                  # дубль не размножился, свежая запись сверху
        self.assertEqual(len(items), 2)
        self.assertEqual(library.total_size(self.base), 400)

    def test_missing_file_is_marked_not_dropped(self):
        a = self._file('a.mp3')
        library.add(a, 1, 2, 1, 100, base=self.base)
        os.remove(a)
        items = library.list_items(self.base)
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0]['exists'])
        self.assertEqual(library.total_size(self.base), 0)

    def test_delete_removes_file_and_entry(self):
        a = self._file('a.mp3')
        library.add(a, 1, 2, 1, 100, base=self.base)
        self.assertTrue(library.delete(a, self.base))
        self.assertFalse(os.path.exists(a))
        self.assertEqual(library.list_items(self.base), [])
        self.assertFalse(library.delete(a, self.base))                        # второй раз — уже нечего

    def test_delete_never_touches_a_file_outside_the_folder(self):
        outside = os.path.join(self.base, 'secret.txt')
        with open(outside, 'w', encoding='utf-8') as f:
            f.write('нельзя')
        library.add(outside, 1, 2, 1, 5, base=self.base)                      # подложенная запись в списке
        self.assertFalse(library.list_items(self.base)[0]['exists'])          # не считается записью
        library.delete(outside, self.base)
        self.assertTrue(os.path.exists(outside))                              # сам файл цел

    def test_broken_index_is_ignored(self):
        with open(os.path.join(self.base, library.INDEX), 'w', encoding='utf-8') as f:
            f.write('{не json')
        self.assertEqual(library.list_items(self.base), [])
        a = self._file('a.mp3')
        library.add(a, 1, 2, 1, 100, base=self.base)
        self.assertEqual(len(library.list_items(self.base)), 1)

    def test_mark_published(self):
        a = self._file('a.mp3')
        library.add(a, 1, 2, 1, 100, base=self.base)
        library.mark_published(a, self.base)
        self.assertTrue(library.list_items(self.base)[0]['published'])


if __name__ == '__main__':
    unittest.main()
