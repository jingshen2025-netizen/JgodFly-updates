import subprocess
import hashlib
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image

from monitor import RepeatingAlarm, input_acknowledged, pause, run_state, realm_from_config, realm_from_active_override, save_verification_screenshot


class MonitorTests(unittest.TestCase):
    def test_unresponsive_console_does_not_crash_monitor(self):
        with patch('monitor.subprocess.run',side_effect=subprocess.TimeoutExpired('powershell',8)):
            self.assertFalse(pause('test',123))
            self.assertIsNone(run_state('test',123))

    def test_already_stopped_console_counts_as_paused(self):
        completed = subprocess.CompletedProcess([], 0, stdout='ALREADY_STOPPED\n', stderr='')
        with patch('monitor.subprocess.run', return_value=completed):
            self.assertTrue(pause('test', 123))

    def test_alarm_repeats_and_stops(self):
        with patch('monitor.winsound.Beep',side_effect=lambda *_: time.sleep(.005)) as beep:
            alarm = RepeatingAlarm()
            alarm.start()
            alarm.start()
            time.sleep(.18)
            alarm.stop()
            alarm.thread.join(timeout=1)
            self.assertFalse(alarm.thread.is_alive())
            self.assertGreaterEqual(beep.call_count, 2)

    def test_only_input_in_foreground_game_acknowledges(self):
        self.assertFalse(input_acknowledged(100, 5, 5, 100))
        self.assertFalse(input_acknowledged(100, 5, 6, 200))
        self.assertFalse(input_acknowledged(100, None, 6, 100))
        self.assertTrue(input_acknowledged(100, 5, 6, 100))

    def test_realm_recovery_requires_unique_role_config(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            suffix = hashlib.sha256('test-role'.encode()).hexdigest()[:24]
            self.assertIsNone(realm_from_config('test-role', root))
            (root / f'intl_{suffix}').mkdir()
            self.assertEqual(realm_from_config('test-role', root), 'intl')
            (root / f'cn_{suffix}').mkdir()
            self.assertIsNone(realm_from_config('test-role', root))

    def test_active_override_is_tied_to_process_window_and_role(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'overrides.json'
            path.write_text(json.dumps({'rootPid': 42, 'expiresAt': time.time() + 60,
                'windows': {'7': {'roleHash': hashlib.sha256(b'test-role').hexdigest(),
                                  'realm': 'intl'}}}), encoding='utf-8')
            self.assertEqual(realm_from_active_override(7, 'test-role', 42, path), 'intl')
            self.assertIsNone(realm_from_active_override(8, 'test-role', 42, path))
            self.assertIsNone(realm_from_active_override(7, 'other-role', 42, path))
            self.assertIsNone(realm_from_active_override(7, 'test-role', 43, path))

    def test_detection_screenshot_has_timestamp_and_stays_local(self):
        with TemporaryDirectory() as folder:
            with patch('monitor.VERIFICATION_SHOTS', Path(folder)):
                target = save_verification_screenshot(Image.new('RGB', (640, 400)), 123)
                self.assertRegex(target.name, r'^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_\d{3}_123\.png$')
                with Image.open(target) as image:
                    self.assertEqual(image.size, (640, 400))


if __name__ == '__main__': unittest.main()
