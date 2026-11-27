import subprocess
import time
import unittest
from unittest.mock import patch

from monitor import RepeatingAlarm, input_acknowledged, pause, run_state


class MonitorTests(unittest.TestCase):
    def test_unresponsive_console_does_not_crash_monitor(self):
        with patch('monitor.subprocess.run',side_effect=subprocess.TimeoutExpired('powershell',8)):
            self.assertFalse(pause('test',123))
            self.assertIsNone(run_state('test',123))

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


if __name__ == '__main__': unittest.main()
