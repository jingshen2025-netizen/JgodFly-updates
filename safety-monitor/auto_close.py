"""Per-role, persistent automatic-close countdown stored only on this PC."""
import hashlib
import json
import os
import threading
import time


class AutoCloseStore:
    DEFAULT = {'enabled': False, 'hours': 2, 'startedAt': None}

    def __init__(self, root):
        self.path = root / 'auto-close-settings.json'
        self.lock = threading.RLock()
        self.values = {}
        self.revisions = {}
        migrate = False
        if self.path.exists():
            try:
                source = json.loads(self.path.read_text(encoding='utf-8'))
                if isinstance(source, dict):
                    for key, value in source.items():
                        if (isinstance(key, str) and len(key) == 64 and
                                isinstance(value, dict) and
                                type(value.get('enabled')) is bool and
                                type(value.get('hours')) is int and
                                1 <= value['hours'] <= 5):
                            started = value.get('startedAt')
                            if value['enabled'] and not self._valid_time(started):
                                # Old settings had no activation timestamp. Start once on upgrade.
                                started = time.time()
                                migrate = True
                            if not value['enabled']:
                                started = None
                            self.values[key] = {'enabled': value['enabled'],
                                                'hours': value['hours'],
                                                'startedAt': started}
            except (OSError, ValueError):
                pass
        if migrate:
            with self.lock:
                self._save(self.values)

    @staticmethod
    def _valid_time(value):
        return type(value) in (int, float) and 0 < value <= time.time() + 60

    @staticmethod
    def key(role):
        return hashlib.sha256(role.encode('utf-8')).hexdigest()

    def _save(self, values):
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(values, indent=2) + '\n', encoding='utf-8')
        os.replace(temporary, self.path)

    def config(self, role):
        key = self.key(role)
        with self.lock:
            return {**self.values.get(key, self.DEFAULT),
                    'revision': self.revisions.get(key, 0)}

    def set(self, role, enabled, hours):
        if (not isinstance(role, str) or not 1 <= len(role) <= 100 or
                any(ord(char) < 32 for char in role) or
                type(enabled) is not bool or type(hours) is not int or
                not 1 <= hours <= 5):
            raise ValueError('invalid auto-close setting')
        key = self.key(role)
        with self.lock:
            previous = self.values.get(key, self.DEFAULT)
            started = previous['startedAt'] if enabled and previous['enabled'] else None
            if enabled and started is None:
                started = time.time()
            updated = {**self.values, key: {'enabled': enabled, 'hours': hours,
                                            'startedAt': started}}
            self._save(updated)
            self.values = updated
            self.revisions[key] = self.revisions.get(key, 0) + 1
            return self.config(role)

    def finish(self, role, started_at):
        """Disarm only the countdown that actually requested a game close."""
        key = self.key(role)
        with self.lock:
            current = self.values.get(key)
            if not current or not current['enabled'] or current['startedAt'] != started_at:
                return False
            updated = {**self.values, key: {**current, 'enabled': False,
                                            'startedAt': None}}
            self._save(updated)
            self.values = updated
            self.revisions[key] = self.revisions.get(key, 0) + 1
            return True

    def status(self, role):
        config = self.config(role)
        started = config['startedAt'] if config['enabled'] else None
        elapsed = max(0, int(time.time() - started)) if started is not None else 0
        remaining = max(0, config['hours'] * 3600 - elapsed)
        return {'enabled': config['enabled'], 'hours': config['hours'],
                'running': started is not None, 'startedAt': started,
                'elapsedSeconds': elapsed, 'remainingSeconds': remaining}
