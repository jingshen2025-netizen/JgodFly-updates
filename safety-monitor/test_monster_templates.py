import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from monster_templates import MonsterTemplateStore, prepare


def sample():
    image = np.zeros((24, 90, 3), np.uint8)
    image[:] = (20, 35, 25)
    for i in range(6):
        glyph = image[6:18, 5+i*13:16+i*13]
        glyph[::3] = (50, 230, 245)
        glyph[:, 1::3] = (50, 230, 245)
    return image


def png(image):
    return cv2.imencode('.png', image)[1].tobytes()


class TemplateTests(unittest.TestCase):
    def test_margins_do_not_change_output_or_prefix(self):
        original = sample()
        for mode in ('full', 'prefix2'):
            expected, _ = prepare(png(original), mode, '皇家小丑术士')
            for top, bottom, left, right in [(0, 20, 37, 1), (31, 8, 0, 50), (4, 5, 18, 9)]:
                padded = cv2.copyMakeBorder(original, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(20, 35, 25))
                actual, _ = prepare(png(padded), mode, '皇家小丑术士')
                self.assertEqual(actual, expected)

    def test_rejects_blank_multiline_and_wrong_prefix_name(self):
        for image in (np.zeros((25, 90, 3), np.uint8), np.vstack((sample(), sample()))):
            with self.assertRaises(ValueError):
                prepare(png(image))
        for name in ('', 'BOSS', '皇家', '皇家小丑术士皇家小丑术士'):
            with self.assertRaises(ValueError):
                prepare(png(sample()), 'prefix2', name)

    def test_backup_restore_and_recapture_use_latest_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); library = root/'怪物库'; library.mkdir()
            original = png(sample())
            for name in ('boss', 'boss·红'):
                (library/(name+'.png')).write_bytes(original)
            store = MonsterTemplateStore(root)
            store.apply('boss', 'prefix2', '皇家小丑术士')
            cropped = (library/'boss.png').read_bytes()
            self.assertNotEqual(cropped, original)
            self.assertEqual(store.sync()['changed'], [])
            store.apply('boss', 'full')
            self.assertGreater(cv2.imdecode(np.frombuffer((library/'boss.png').read_bytes(), np.uint8), 1).shape[1], 60)
            store.apply('boss', 'original')
            self.assertEqual((library/'boss.png').read_bytes(), original)
            store.apply('boss', 'prefix2', '皇家小丑术士')
            recapture = png(cv2.copyMakeBorder(sample(), 14, 8, 7, 9, cv2.BORDER_CONSTANT, value=(20, 35, 25)))
            (library/'boss.png').write_bytes(recapture)
            self.assertEqual(store.sync()['changed'], ['boss'])
            self.assertEqual((library/'boss.png').read_bytes(), cropped)
            store.apply('boss', 'original')
            self.assertEqual((library/'boss.png').read_bytes(), recapture)
            self.assertEqual((library/'boss·红.png').read_bytes(), original)

    def test_invalid_pair_does_not_replace_either_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); library = root/'怪物库'; library.mkdir()
            original = png(sample())
            (library/'boss.png').write_bytes(original)
            (library/'boss·红.png').write_bytes(b'not png')
            store = MonsterTemplateStore(root)
            with self.assertRaises(ValueError):
                store.apply('boss', 'prefix2', '皇家小丑术士')
            self.assertEqual((library/'boss.png').read_bytes(), original)
            self.assertFalse(store.path.exists())

    def test_sync_only_changes_configured_images_except_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); library = root/'怪物库'; library.mkdir()
            (library/'normal.png').write_bytes(png(sample()))
            store = MonsterTemplateStore(root)
            self.assertEqual(store.sync()['changed'], [])
            self.assertEqual(store.sync(normalize_new=True)['changed'], ['normal'])
            for name in ('../boss', 'C:boss', 'boss/../../outside'):
                with self.assertRaises(ValueError):
                    store.apply(name, 'full')


if __name__ == '__main__':
    unittest.main()
