"""Build a program-only snapshot for JgodFly's updater."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIRS = ('assets', 'web', 'licenses')
MONITOR_FILES = (
    'JgodFly.VisualMonitor.exe', 'pause-role.ps1', 'monitor-switch.ps1',
    'j-brand.ico', 'disable-monitor.cmd', 'enable-monitor.cmd',
)
ROOT_FILES = ('JgodFly.exe', 'JgodFly.Core.exe', 'FlyffCaptureWorker.exe')


def program_files(runtime_root=None):
    runtime_root = Path(runtime_root) if runtime_root else ROOT
    files = []
    for name in ROOT_FILES:
        files.append(runtime_root / name)
    files.extend(runtime_root.glob('*.dll'))
    for folder in RUNTIME_DIRS:
        files.extend(path for path in (runtime_root / folder).rglob('*')
                     if path.is_file() and not path.is_symlink()
                     and path.name != 'safety-bridge-config.js')
    files.extend(runtime_root / 'safety-monitor' / name for name in MONITOR_FILES)
    files.append(runtime_root / 'updater' / 'source.json')
    for path in files:
        if not path.is_file():
            raise FileNotFoundError(path)
    return sorted(set(files), key=lambda path: path.relative_to(runtime_root).as_posix())


def build(version, output, install_baseline, runtime_root=None):
    runtime_root = Path(runtime_root).resolve() if runtime_root else ROOT
    from sys import path as search_path
    search_path.insert(0, str(ROOT / 'safety-monitor'))
    from update_engine import read_manifest
    paths = program_files(runtime_root)
    manifest = read_manifest({'schema': 1, 'version': version,
                              'files': {path.relative_to(runtime_root).as_posix():
                                        sha256(path.read_bytes()).hexdigest()
                                        for path in paths}})
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.zip.tmp')
    try:
        with ZipFile(temporary, 'w', compression=ZIP_DEFLATED,
                     compresslevel=6, allowZip64=True) as archive:
            archive.writestr('update-manifest.json',
                             json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
            for path in paths:
                archive.write(path, path.relative_to(runtime_root).as_posix())
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    if install_baseline:
        target = runtime_root / 'updater' / 'installed-manifest.json'
        target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
                          encoding='utf-8')
    return len(paths), output.stat().st_size


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', required=True)
    parser.add_argument('--output', type=Path,
                        default=ROOT / 'updater' / 'build' / 'JgodFly-update.zip')
    parser.add_argument('--install-baseline', action='store_true')
    parser.add_argument('--runtime-root', type=Path, default=ROOT,
                        help='Installed program directory, separate from this source checkout')
    options = parser.parse_args()
    count, size = build(options.version, options.output, options.install_baseline, options.runtime_root)
    print(f'files={count} bytes={size} archive={options.output}')
