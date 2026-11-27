import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from auto_close import AutoCloseStore
from monitor import check_auto_close


class AutoCloseTests(unittest.TestCase):
    def test_settings_are_per_role_persistent_and_do_not_store_role_names(self):
        with TemporaryDirectory() as folder:
            with patch('auto_close.time.time', return_value=100):
                store = AutoCloseStore(Path(folder))
                self.assertFalse(store.config('first')['enabled'])
                store.set('first', True, 5)
            store.set('second', False, 1)
            self.assertNotIn('first', store.path.read_text(encoding='utf-8'))
            with patch('auto_close.time.time', return_value=150):
                loaded = AutoCloseStore(Path(folder))
                self.assertEqual(loaded.status('first')['remainingSeconds'], 17950)
            self.assertEqual(loaded.config('first')['hours'], 5)
            self.assertFalse(loaded.config('second')['enabled'])

    def test_switch_on_starts_clock_and_green_button_state_does_not_reset_it(self):
        with TemporaryDirectory() as folder:
            store = AutoCloseStore(Path(folder))
            with patch('auto_close.time.time', return_value=100):
                store.set('test', True, 1)
            with patch('auto_close.time.time', return_value=500):
                store.set('test', True, 5)
                self.assertEqual(store.config('test')['startedAt'], 100)
            with patch('monitor.run_state', return_value=True), \
                 patch('monitor.pause', return_value=True) as pause, \
                 patch('monitor.user32.PostMessageW', return_value=1) as close, \
                 patch('monitor.emit'):
                self.assertFalse(check_auto_close(123, 'test', 456, 18099,
                    store.config('test'), {}, store, False))
                self.assertTrue(check_auto_close(123, 'test', 456, 18100,
                    store.config('test'), {}, store, False))
                pause.assert_called_once_with('test', 456)
                close.assert_called_once_with(123, 0x0010, 0, 0)
                self.assertFalse(store.config('test')['enabled'])

    def test_already_stopped_closes_game_without_pressing_stop_again(self):
        with TemporaryDirectory() as folder:
            store = AutoCloseStore(Path(folder))
            with patch('auto_close.time.time', return_value=100):
                store.set('test', True, 1)
            with patch('monitor.run_state', return_value=False), \
                 patch('monitor.pause') as pause, \
                 patch('monitor.user32.PostMessageW', return_value=1) as close, \
                 patch('monitor.emit'):
                self.assertTrue(check_auto_close(123, 'test', 456, 3700,
                    store.config('test'), {}, store, False))
                pause.assert_not_called()
                close.assert_called_once()

    def test_manual_switch_off_or_failed_stop_prevents_close(self):
        with TemporaryDirectory() as folder:
            store = AutoCloseStore(Path(folder))
            with patch('auto_close.time.time', return_value=100):
                store.set('test', True, 1)
            with patch('monitor.run_state', return_value=True), \
                 patch('monitor.pause', return_value=False), \
                 patch('monitor.user32.PostMessageW') as close, \
                 patch('monitor.emit'):
                attempts = {}
                self.assertTrue(check_auto_close(123, 'test', 456, 3700,
                    store.config('test'), attempts, store, False))
                close.assert_not_called()
                self.assertFalse(check_auto_close(123, 'test', 456, 3701,
                    store.config('test'), attempts, store, False))
            store.set('test', False, 1)
            self.assertFalse(check_auto_close(123, 'test', 456, 3710,
                store.config('test'), {}, store, False))
            self.assertIsNone(store.config('test')['startedAt'])

    def test_probe_failure_does_not_close_and_reenable_resets_countdown(self):
        with TemporaryDirectory() as folder:
            store = AutoCloseStore(Path(folder))
            with patch('auto_close.time.time', return_value=100):
                store.set('test', True, 1)
            with patch('monitor.run_state', return_value=None), \
                 patch('monitor.user32.PostMessageW') as close, \
                 patch('monitor.emit'):
                check_auto_close(123, 'test', 456, 3700,
                                 store.config('test'), {}, store, False)
                close.assert_not_called()
            with patch('auto_close.time.time', return_value=3800):
                store.set('test', False, 1)
                store.set('test', True, 1)
            self.assertEqual(store.config('test')['startedAt'], 3800)

    def test_manual_off_during_stop_cancels_close(self):
        with TemporaryDirectory() as folder:
            store = AutoCloseStore(Path(folder))
            with patch('auto_close.time.time', return_value=100):
                store.set('test', True, 1)

            def stop_and_cancel(*_):
                store.set('test', False, 1)
                return True

            with patch('monitor.run_state', return_value=True), \
                 patch('monitor.pause', side_effect=stop_and_cancel), \
                 patch('monitor.user32.PostMessageW') as close, \
                 patch('monitor.emit'):
                check_auto_close(123, 'test', 456, 3700,
                                 store.config('test'), {}, store, False)
                close.assert_not_called()

    def test_failed_window_close_keeps_timer_expired_for_retry(self):
        with TemporaryDirectory() as folder:
            store = AutoCloseStore(Path(folder))
            with patch('auto_close.time.time', return_value=100):
                store.set('test', True, 1)
            with patch('monitor.run_state', return_value=False), \
                 patch('monitor.user32.PostMessageW', return_value=0), \
                 patch('monitor.emit'):
                check_auto_close(123, 'test', 456, 3700,
                                 store.config('test'), {}, store, False)
                self.assertTrue(store.config('test')['enabled'])


if __name__ == '__main__':
    unittest.main()
