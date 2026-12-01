import unittest
from PIL import Image, ImageDraw
from health_bar import EmptyHealth, health_empty


class HealthBarTests(unittest.TestCase):
    def test_full_empty_and_missing_hud(self):
        for realm, left in (('cn', 125), ('intl', 112)):
            image = Image.new('RGB', (1180, 760), (25, 25, 25))
            draw = ImageDraw.Draw(image)
            draw.rectangle((left, 37, 211, 44), fill=(198, 54, 80))
            draw.rectangle((left, 54, 211, 61), fill=(35, 100, 195))
            self.assertFalse(health_empty(image, realm))
            draw.rectangle((left, 37, 211, 44), fill=(38, 38, 38))
            self.assertTrue(health_empty(image, realm))
            self.assertIsNone(health_empty(Image.new('RGB', (1180, 760), 'black'), realm))

    def test_five_minutes_of_continuous_empty_health(self):
        tracker = EmptyHealth()
        self.assertEqual(tracker.observe(True, 0), [])
        self.assertEqual(tracker.observe(True, 1), [])
        self.assertEqual(tracker.observe(True, 2), ['alert'])
        self.assertEqual(tracker.observe(True, 299), [])
        self.assertEqual(tracker.observe(True, 300), ['close'])
        self.assertEqual(tracker.observe(True, 301), [])
        self.assertEqual(tracker.observe(False, 302), ['recovered'])
        self.assertEqual(tracker.observe(True, 303), [])


if __name__ == '__main__':
    unittest.main()
