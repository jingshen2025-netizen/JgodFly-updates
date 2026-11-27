"""Shared display labels and groups for the native flat monster screenshot library."""
import json
import os
import threading
from pathlib import Path

GROUPS = ('ungrouped', '1-60', '60-90', '90-120')


class MonsterLibraryStore:
    def __init__(self, root: Path):
        self.directory = root / '怪物库'
        self.path = root / '配置' / 'monster-library.json'
        self.lock = threading.Lock()

    def _read(self):
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('entries'), dict):
            raise ValueError('invalid monster library metadata')
        return data['entries']

    def get(self):
        with self.lock:
            return {'entries': dict(self._read()), 'groups': list(GROUPS)}

    def set(self, name, group, alias):
        if (not isinstance(name, str) or not 1 <= len(name) <= 120 or
                name in ('.', '..') or '/' in name or '\\' in name or
                '\x00' in name or name.endswith('.png')):
            raise ValueError('invalid monster name')
        if group not in GROUPS:
            raise ValueError('invalid monster group')
        if not isinstance(alias, str) or len(alias) > 80 or any(c in alias for c in '\r\n\x00'):
            raise ValueError('invalid monster alias')
        alias = alias.strip()
        if not (self.directory / (name + '.png')).is_file():
            raise ValueError('monster screenshot not found')
        with self.lock:
            entries = self._read()
            entries[name] = {'group': group, 'alias': alias}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix('.json.tmp')
            temporary.write_text(json.dumps({'version': 1, 'entries': entries},
                                            ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            os.replace(temporary, self.path)
            return entries[name]
