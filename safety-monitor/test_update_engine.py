import hashlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from update_engine import (apply_plan, install_snapshot, read_manifest,
                           release_info, validate_archive)
import update_engine


def digest(data):
    return hashlib.sha256(data).hexdigest()


def archive_at(path, version, files):
    manifest = {'schema': 1, 'version': version,
                'files': {name: digest(data) for name, data in files.items()}}
    with ZipFile(path, 'w') as archive:
        archive.writestr('update-manifest.json', json.dumps(manifest))
        for name, data in files.items():
            archive.writestr(name, data)
    return manifest


class UpdateTests(unittest.TestCase):
    def test_rename_delete_and_preserve_all_local_data(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            old = {'schema': 1, 'version': '2.0.5.1',
                   'files': {'JgodFly.exe': digest(b'old'),
                             'web/old.js': digest(b'old js')}}
            (root / 'updater').mkdir()
            (root / 'updater' / 'installed-manifest.json').write_text(json.dumps(old))
            for name, data in {'JgodFly.exe': b'old', 'web/old.js': b'old js',
                               'web/safety-bridge-config.js': b'local token',
                               'profiles/session': b'cookie',
                               'logs/run.log': b'log',
                               '配置/roles.ini': b'role',
                               '怪物库/custom.png': b'image',
                               'safety-monitor/templates/current-template.png': b'user picture',
                               'safety-monitor/auto-close-settings.json': b'timer',
                               'safety-monitor/verification-screenshots/example.png': b'capture'}.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            release = root / 'release.zip'
            archive_at(release, '2.0.5.2',
                       {'JgodFly.exe': b'new', 'ui/new.js': b'new js'})
            install_snapshot(root, release, '2.0.5.2')
            self.assertEqual((root / 'JgodFly.exe').read_bytes(), b'new')
            self.assertFalse((root / 'web/old.js').exists())
            self.assertEqual((root / 'ui/new.js').read_bytes(), b'new js')
            for name, expected in {'profiles/session': b'cookie',
                                   'logs/run.log': b'log',
                                   '配置/roles.ini': b'role',
                                   '怪物库/custom.png': b'image',
                                   'web/safety-bridge-config.js': b'local token',
                                   'safety-monitor/templates/current-template.png': b'user picture',
                                   'safety-monitor/auto-close-settings.json': b'timer',
                                   'safety-monitor/verification-screenshots/example.png': b'capture'}.items():
                self.assertEqual((root / name).read_bytes(), expected)

    def test_rejects_protected_paths_and_bad_hash_before_install(self):
        for path in ('../outside.exe', 'profiles/cookie', '配置/roles.ini',
                     'safety-monitor/templates/current-template.png',
                     'safety-monitor/verification-screenshots/example.png',
                     'README_LOCAL.md'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                read_manifest({'schema': 1, 'version': '2.0.5.2',
                               'files': {path: digest(b'bad')}})
        with TemporaryDirectory() as folder:
            archive = Path(folder) / 'wrong.zip'
            manifest = {'schema': 1, 'version': '2.0.5.2',
                        'files': {'JgodFly.exe': digest(b'other')}}
            with ZipFile(archive, 'w') as z:
                z.writestr('update-manifest.json', json.dumps(manifest))
                z.writestr('JgodFly.exe', b'new')
            with self.assertRaises(ValueError):
                validate_archive(archive, '2.0.5.2')

    def test_legacy_local_readme_survives_new_release(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'updater').mkdir()
            (root / 'JgodFly.exe').write_bytes(b'old')
            (root / 'README_LOCAL.md').write_bytes(b'private maintenance notes')
            (root / 'updater/installed-manifest.json').write_text(json.dumps({
                'schema':1, 'version':'2.0.5.1',
                'files':{'JgodFly.exe':digest(b'old'),
                         'README_LOCAL.md':digest(b'private maintenance notes')}
            }))
            release = root / 'release.zip'
            archive_at(release, '2.0.5.2', {'JgodFly.exe':b'new'})
            install_snapshot(root, release, '2.0.5.2')
            self.assertEqual((root / 'README_LOCAL.md').read_bytes(),
                             b'private maintenance notes')

    def test_release_check_uses_public_metadata_only(self):
        response = {'tag_name': 'v2.0.5.2', 'assets': [{
            'name': 'JgodFly-update.zip', 'size': 75,
            'digest': 'sha256:' + digest(b'archive'),
            'browser_download_url': 'https://github.com/owner/repo/releases/download/v2.0.5.2/JgodFly-update.zip'}]}

        def opener(request, timeout):
            self.assertEqual(request.full_url,
                             'https://api.github.com/repos/owner/repo/releases/latest')
            self.assertNotIn('role', request.full_url)
            return io.BytesIO(json.dumps(response).encode())

        result = release_info('owner/repo', '2.0.5.1', opener)
        self.assertTrue(result['available'])
        self.assertEqual(result['version'], '2.0.5.2')

    def test_file_can_become_directory_and_failed_install_rolls_back(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'updater').mkdir()
            old = {'schema': 1, 'version': '2.0.5.1',
                   'files': {'JgodFly.exe': digest(b'old app'),
                             'web': digest(b'old file')}}
            (root / 'updater/installed-manifest.json').write_text(json.dumps(old))
            (root / 'JgodFly.exe').write_bytes(b'old app')
            (root / 'web').write_bytes(b'old file')
            release = root / 'release.zip'
            archive_at(release, '2.0.5.2',
                       {'JgodFly.exe': b'new app', 'web/page.js': b'page'})
            original = update_engine.os.replace

            def fail_page(source, destination):
                if str(destination).endswith('page.js'):
                    raise OSError('simulated disk failure')
                return original(source, destination)

            with patch('update_engine.os.replace', side_effect=fail_page):
                with self.assertRaises(OSError):
                    install_snapshot(root, release, '2.0.5.2')
            self.assertEqual((root / 'JgodFly.exe').read_bytes(), b'old app')
            self.assertEqual((root / 'web').read_bytes(), b'old file')
            self.assertEqual(json.loads((root / 'updater/installed-manifest.json').read_text())['version'],
                             '2.0.5.1')
            install_snapshot(root, release, '2.0.5.2')
            self.assertTrue((root / 'web').is_dir())
            self.assertEqual((root / 'web/page.js').read_bytes(), b'page')

    def test_update_flow_restarts_only_after_verified_program_install(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / 'app'
            (root / 'updater').mkdir(parents=True)
            (root / 'updater/source.json').write_text('{"repository":"owner/repo"}')
            (root / 'updater/installed-manifest.json').write_text(json.dumps({
                'schema': 1, 'version': '2.0.5.1',
                'files': {'JgodFly.exe': digest(b'old')}}))
            (root / 'JgodFly.exe').write_bytes(b'old')
            (root / 'profiles').mkdir()
            (root / 'profiles/session').write_bytes(b'cookie')
            fixture = Path(folder) / 'fixture.zip'
            archive_at(fixture, '2.0.5.2', {'JgodFly.exe': b'new'})
            plan = Path(folder) / 'plan.json'
            plan.write_text(json.dumps({'installRoot': str(root), 'rootPid': 111,
                                        'repository': 'owner/repo', 'version': '2.0.5.2'}))
            info = {'available': True, 'version': '2.0.5.2',
                    'size': fixture.stat().st_size, 'sha256': digest(fixture.read_bytes())}

            def copy_download(_info, destination):
                destination.write_bytes(fixture.read_bytes())

            with patch('update_engine.release_info', return_value=info), \
                 patch('update_engine.download_asset', side_effect=copy_download), \
                 patch('update_engine.wait_for_core') as close, \
                 patch('update_engine.wait_for_monitor') as wait, \
                 patch('update_engine.subprocess.Popen') as restart, \
                 patch('update_engine.tempfile.gettempdir', return_value=folder):
                apply_plan(plan)
            close.assert_called_once()
            wait.assert_called_once()
            restart.assert_called_once()
            self.assertEqual((root / 'JgodFly.exe').read_bytes(), b'new')
            self.assertEqual((root / 'profiles/session').read_bytes(), b'cookie')
            self.assertEqual(json.loads((root / 'updater/status.json').read_text(encoding='utf-8'))['state'],
                             'complete')


if __name__ == '__main__':
    unittest.main()
