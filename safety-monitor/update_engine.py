"""Program-only GitHub Release updates. Local role and browser data stay untouched."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile


ASSET_NAME = 'JgodFly-update.zip'
MAX_ARCHIVE_BYTES = 300 * 1024 * 1024
MAX_UNPACKED_BYTES = 500 * 1024 * 1024
REPO_RE = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')
VERSION_RE = re.compile(r'^v?(\d+(?:\.\d+){1,4})$')
HASH_RE = re.compile(r'^[0-9a-f]{64}$')
PROTECTED_TOP = {'profiles', 'logs', '配置', '怪物库', 'audit-tools'}
PROTECTED_EXACT = {
    'README_LOCAL.md',
    'web/safety-bridge-config.js',
    'safety-monitor/auto-close-settings.json',
    'safety-monitor/monitor-events.jsonl',
    'safety-monitor/disabled.flag',
    'safety-monitor/active-realm-overrides.json',
    'updater/status.json',
    'updater/installed-manifest.json',
}


def version_tuple(value):
    match = VERSION_RE.fullmatch(value or '')
    if not match:
        raise ValueError('invalid version tag')
    return tuple(int(part) for part in match.group(1).split('.'))


def program_path(name):
    if not isinstance(name, str) or not name or '\\' in name or ':' in name:
        raise ValueError('invalid program path')
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ('', '.', '..') for part in name.split('/')):
        raise ValueError('invalid program path')
    if (path.parts[0] in PROTECTED_TOP or name in PROTECTED_EXACT or
            path.parts[:2] in {('safety-monitor', 'templates'),
                               ('safety-monitor', 'verification-screenshots'),
                               ('updater', 'build')} or
            (len(path.parts) == 1 and name.endswith('.jsonl'))):
        raise ValueError('local data is not a program file')
    return path


def target_path(root, name):
    relative = program_path(name)
    root = root.resolve()
    target = (root.joinpath(*relative.parts)).resolve(strict=False)
    if not target.is_relative_to(root):
        raise ValueError('program path escapes install folder')
    return target


def read_manifest(data):
    if isinstance(data, (bytes, str)):
        data = json.loads(data)
    if not isinstance(data, dict) or data.get('schema') != 1:
        raise ValueError('invalid update manifest')
    version_tuple(data.get('version'))
    files = data.get('files')
    if not isinstance(files, dict) or not files or len(files) > 5000:
        raise ValueError('invalid program file list')
    for name, digest in files.items():
        program_path(name)
        if not isinstance(digest, str) or not HASH_RE.fullmatch(digest):
            raise ValueError('invalid file hash')
    return data


def current_manifest(root):
    path = root / 'updater' / 'installed-manifest.json'
    data = json.loads(path.read_bytes())
    # Early local baselines listed this maintenance note as a program file.
    # Keep it on disk and exclude it from future public releases and deletion plans.
    if isinstance(data, dict) and isinstance(data.get('files'), dict):
        data['files'].pop('README_LOCAL.md', None)
    return read_manifest(data)


def repository(root):
    source = root / 'updater' / 'source.json'
    value = json.loads(source.read_text(encoding='utf-8')).get('repository', '')
    if value and not REPO_RE.fullmatch(value):
        raise ValueError('invalid GitHub repository')
    return value


def release_info(repo, current, opener=urlopen):
    if not REPO_RE.fullmatch(repo):
        raise ValueError('GitHub repository is not configured')
    url = f'https://api.github.com/repos/{repo}/releases/latest'
    request = Request(url, headers={'User-Agent': 'JgodFly-Updater',
                                    'Accept': 'application/vnd.github+json'})
    with opener(request, timeout=12) as response:
        release = json.load(response)
    version = release.get('tag_name', '')
    latest = version_tuple(version)
    asset = next((item for item in release.get('assets', [])
                  if item.get('name') == ASSET_NAME), None)
    if asset is None:
        raise ValueError('latest release has no JgodFly update package')
    digest = asset.get('digest', '')
    size = asset.get('size')
    download = asset.get('browser_download_url', '')
    if (not isinstance(digest, str) or not digest.startswith('sha256:') or
            not HASH_RE.fullmatch(digest[7:]) or
            type(size) is not int or not 0 < size <= MAX_ARCHIVE_BYTES or
            not download.startswith(f'https://github.com/{repo}/releases/download/')):
        raise ValueError('release package metadata is incomplete')
    return {'version': version.lstrip('v'), 'currentVersion': current,
            'available': latest > version_tuple(current),
            'url': download, 'sha256': digest[7:], 'size': size}


def validate_archive(archive_path, expected_version):
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError('update package is too large')
    with ZipFile(archive_path) as archive:
        infos = archive.infolist()
        if len(infos) > 5001 or sum(info.file_size for info in infos) > MAX_UNPACKED_BYTES:
            raise ValueError('update package expands too large')
        names = {info.filename for info in infos}
        if len(names) != len(infos) or 'update-manifest.json' not in names:
            raise ValueError('duplicate or missing update files')
        manifest = read_manifest(archive.read('update-manifest.json'))
        if version_tuple(manifest['version']) != version_tuple(expected_version):
            raise ValueError('release version does not match package')
        if names != set(manifest['files']) | {'update-manifest.json'}:
            raise ValueError('package files differ from manifest')
        for info in infos:
            if info.is_dir() or ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError('update package contains a directory or link')
            digest = hashlib.sha256()
            with archive.open(info) as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            if info.filename != 'update-manifest.json' and digest.hexdigest() != manifest['files'][info.filename]:
                raise ValueError('program file checksum mismatch')
    return manifest


def install_snapshot(root, archive_path, expected_version):
    """Install a verified snapshot; delete only files from the previous manifest."""
    root = root.resolve()
    new = validate_archive(archive_path, expected_version)
    old = current_manifest(root)
    if version_tuple(new['version']) <= version_tuple(old['version']):
        raise ValueError('update version must be newer')
    old_files, new_files = set(old['files']), set(new['files'])
    for name in old_files | new_files:
        target = target_path(root, name)
        if name in new_files and target.exists() and name not in old_files:
            raise ValueError('new program file conflicts with local file')
    installed_manifest = root / 'updater' / 'installed-manifest.json'
    previous_manifest = installed_manifest.read_bytes()
    with tempfile.TemporaryDirectory(prefix='JgodFly-update-backup-') as temp:
        backup = Path(temp)
        existed = set()
        for name in old_files:
            target = target_path(root, name)
            if target.is_file():
                destination = backup.joinpath(*PurePosixPath(name).parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, destination)
                existed.add(name)
        written = []
        staged_files = []
        created_dirs = set()
        try:
            for name in sorted(old_files - new_files, key=lambda value: -len(value)):
                target = target_path(root, name)
                if target.is_file():
                    target.unlink()
            with ZipFile(archive_path) as archive:
                for name in sorted(new_files):
                    target = target_path(root, name)
                    parent = target.parent
                    while parent != root and not parent.exists():
                        created_dirs.add(parent)
                        parent = parent.parent
                    target.parent.mkdir(parents=True, exist_ok=True)
                    staged = target.with_name(target.name + '.jgodfly-update-tmp')
                    staged_files.append(staged)
                    with archive.open(name) as source, staged.open('wb') as output:
                        shutil.copyfileobj(source, output)
                    os.replace(staged, target)
                    written.append(name)
            staged_manifest = installed_manifest.with_suffix('.tmp')
            staged_manifest.write_text(json.dumps(new, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            os.replace(staged_manifest, installed_manifest)
            for name in old_files - new_files:
                directory = target_path(root, name).parent
                while directory != root:
                    try:
                        directory.rmdir()
                    except OSError:
                        break
                    directory = directory.parent
        except BaseException:
            for staged in staged_files:
                try:
                    staged.unlink(missing_ok=True)
                except OSError:
                    pass
            for name in reversed(written):
                target = target_path(root, name)
                if target.is_file():
                    target.unlink()
            for directory in sorted(created_dirs, key=lambda item: len(item.parts), reverse=True):
                try:
                    directory.rmdir()
                except OSError:
                    pass
            for name in existed:
                source = backup.joinpath(*PurePosixPath(name).parts)
                target = target_path(root, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            installed_manifest.write_bytes(previous_manifest)
            raise
    return new


def write_status(root, state, message, **fields):
    path = root / 'updater' / 'status.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'state': state, 'message': message,
                                     'updatedAt': time.time(), **fields},
                                    ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(temporary, path)


def download_asset(info, destination):
    digest = hashlib.sha256()
    total = 0
    request = Request(info['url'], headers={'User-Agent': 'JgodFly-Updater'})
    with urlopen(request, timeout=30) as response, destination.open('wb') as output:
        for chunk in iter(lambda: response.read(1024 * 1024), b''):
            total += len(chunk)
            if total > MAX_ARCHIVE_BYTES:
                raise ValueError('update download is too large')
            digest.update(chunk)
            output.write(chunk)
    if total != info['size'] or digest.hexdigest() != info['sha256']:
        raise ValueError('download checksum does not match GitHub release')


def wait_for_core(root_pid, root, timeout=25):
    import psutil
    from inspect_windows import windows, user32
    try:
        process = psutil.Process(root_pid)
        if process.exe().lower() != str(root / 'JgodFly.Core.exe').lower():
            raise ValueError('update target is not this JgodFly instance')
        child_pids = [child.pid for child in process.children(recursive=True)]
        manager = [window for window in windows() if window['pid'] == root_pid
                   and window['title'].startswith('JgodFly')
                   and '正式版' in window['title']]
        if len(manager) != 1:
            raise ValueError('cannot identify the main window to close')
        user32.PostMessageW(manager[0]['hwnd'], 0x0010, 0, 0)
        try:
            process.wait(timeout=timeout)
        except psutil.TimeoutExpired as exc:
            raise ValueError('please close JgodFly before installing') from exc
        children = []
        for pid in child_pids:
            try:
                children.append(psutil.Process(pid))
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(children, timeout=10)
        if alive:
            raise ValueError('game or browser processes are still running')
    except psutil.NoSuchProcess:
        return


def wait_for_monitor(root, timeout=20):
    import psutil
    target = str(root / 'safety-monitor' / 'JgodFly.VisualMonitor.exe').lower()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        active = False
        for process in psutil.process_iter(['exe']):
            try:
                if (process.pid != os.getpid() and
                        str(process.info['exe'] or '').lower() == target):
                    active = True
                    break
            except psutil.Error:
                pass
        if not active:
            return
        time.sleep(.5)
    raise ValueError('本地监测器仍在运行，请稍后重试更新')


def apply_plan(plan_path):
    plan = json.loads(Path(plan_path).read_text(encoding='utf-8'))
    root = Path(plan['installRoot']).resolve()
    if not (root / 'JgodFly.exe').is_file():
        raise ValueError('JgodFly install folder not found')
    if plan['repository'] != repository(root):
        raise ValueError('update source changed')
    work = Path(tempfile.gettempdir()) / 'JgodFlyUpdater'
    work.mkdir(exist_ok=True)
    archive = work / 'download.zip'
    try:
        info = release_info(plan['repository'], current_manifest(root)['version'])
        if not info['available'] or info['version'] != plan['version']:
            raise ValueError('release changed; please check for updates again')
        write_status(root, 'downloading', '正在下载程序更新…', version=info['version'])
        download_asset(info, archive)
        write_status(root, 'verifying', '正在校验程序文件…', version=info['version'])
        validate_archive(archive, info['version'])
        write_status(root, 'closing', '正在关闭助手以安装更新…', version=info['version'])
        wait_for_core(int(plan['rootPid']), root)
        wait_for_monitor(root)
        write_status(root, 'installing', '正在替换程序文件…', version=info['version'])
        install_snapshot(root, archive, info['version'])
        write_status(root, 'complete', '更新完成，正在重新启动…', version=info['version'])
        subprocess.Popen([str(root / 'JgodFly.exe')], cwd=str(root),
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception as exc:
        write_status(root, 'error', str(exc)[:180])
        try:
            import psutil
            if not psutil.pid_exists(int(plan['rootPid'])) and (root / 'JgodFly.exe').is_file():
                subprocess.Popen([str(root / 'JgodFly.exe')], cwd=str(root),
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, ValueError):
            pass
        raise


class UpdateManager:
    """Small authenticated bridge between the main page and the updater helper."""

    def __init__(self, root, root_pid):
        self.root = root
        self.root_pid = root_pid
        self.lock = threading.Lock()
        self.cached = None
        self.cached_at = 0
        self.cached_repo = None

    def status(self):
        current = current_manifest(self.root)['version']
        path = self.root / 'updater' / 'status.json'
        try:
            state = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            state = {'state': 'idle', 'message': ''}
        return {'currentVersion': current, 'configured': bool(repository(self.root)),
                **state}

    def check(self, force=False):
        repo = repository(self.root)
        current = current_manifest(self.root)['version']
        if not repo:
            return {'configured': False, 'currentVersion': current,
                    'available': False, 'message': '尚未配置 GitHub 发布仓库'}
        with self.lock:
            if (not force and self.cached and self.cached_repo == repo and
                    time.time() - self.cached_at < 300 and
                    self.cached['currentVersion'] == current):
                info = self.cached
            else:
                info = release_info(repo, current)
                self.cached = info
                self.cached_at = time.time()
                self.cached_repo = repo
        return {'configured': True, 'currentVersion': current,
                'latestVersion': info['version'], 'available': info['available'],
                'size': info['size']}

    def start(self):
        checked = self.check()
        if not checked['available']:
            raise ValueError('没有可安装的新版本')
        state = self.status()
        if state.get('state') in {'starting', 'downloading', 'verifying', 'closing', 'installing'}:
            if time.time() - state.get('updatedAt', 0) < 600:
                raise ValueError('更新已经在进行中')
        work = Path(tempfile.gettempdir()) / 'JgodFlyUpdater'
        work.mkdir(exist_ok=True)
        plan_path = work / 'plan.json'
        plan_path.write_text(json.dumps({'installRoot': str(self.root),
                                         'rootPid': self.root_pid,
                                         'repository': repository(self.root),
                                         'version': checked['latestVersion']}),
                             encoding='utf-8')
        if getattr(sys, 'frozen', False):
            helper = work / 'JgodFly.UpdaterHelper.exe'
            shutil.copy2(sys.executable, helper)
            command = [str(helper), '--apply-update', str(plan_path)]
        else:
            command = [sys.executable, str(self.root / 'safety-monitor' / 'monitor.py'),
                       '--apply-update', str(plan_path)]
        write_status(self.root, 'starting', '正在准备下载更新…',
                     version=checked['latestVersion'])
        try:
            subprocess.Popen(command, cwd=str(work),
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError as exc:
            write_status(self.root, 'error', '无法启动更新器：' + str(exc)[:140])
            raise
        return {'started': True, 'version': checked['latestVersion']}
