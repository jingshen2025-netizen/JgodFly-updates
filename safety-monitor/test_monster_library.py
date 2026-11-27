import tempfile
import unittest
from pathlib import Path

from monster_library import MonsterLibraryStore


class MonsterLibraryStoreTest(unittest.TestCase):
    def test_groups_and_aliases_persist_without_renaming_screenshots(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / '怪物库'
            library.mkdir()
            screenshot = library / '60食人鱼01.png'
            screenshot.write_bytes(b'png-content')
            store = MonsterLibraryStore(root)
            store.set('60食人鱼01', '60-90', '食人鱼')
            self.assertEqual(MonsterLibraryStore(root).get()['entries']['60食人鱼01'],
                             {'group': '60-90', 'alias': '食人鱼'})
            self.assertEqual(screenshot.read_bytes(), b'png-content')
            self.assertFalse((library / '食人鱼.png').exists())

    def test_rejects_missing_or_unsafe_screenshots(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / '怪物库').mkdir()
            store = MonsterLibraryStore(root)
            for name in ('../secret', 'missing', 'a.png'):
                with self.assertRaises(ValueError):
                    store.set(name, '1-60', 'alias')
            (root / '怪物库' / 'valid.png').write_bytes(b'png')
            with self.assertRaises(ValueError):
                store.set('valid', 'unknown', 'alias')


if __name__ == '__main__':
    unittest.main()
