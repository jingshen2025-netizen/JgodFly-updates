"""Wrap a verified update snapshot for a clean first installation."""

import argparse
import json
import os
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'safety-monitor'))
from update_engine import read_manifest, validate_archive  # noqa: E402


def build(source: Path, output: Path) -> None:
    with ZipFile(source) as package:
        raw_manifest = package.read('update-manifest.json')
        manifest = read_manifest(raw_manifest)
        validate_archive(source, manifest['version'])
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(output.suffix + '.tmp')
        try:
            with ZipFile(temporary, 'w', compression=ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True) as installer:
                for member in package.infolist():
                    installer.writestr(member.filename, package.read(member))
                installer.writestr('updater/installed-manifest.json',
                                   json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
                for name in ('profiles/', 'logs/', '配置/', '怪物库/',
                             'safety-monitor/templates/'):
                    installer.writestr(name, b'')
            os.replace(temporary, output)
        finally:
            temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path,
                        default=ROOT / 'updater' / 'build' / 'JgodFly-update.zip')
    parser.add_argument('--output', type=Path,
                        default=ROOT / 'updater' / 'build' / 'JgodFly-first-install.zip')
    args = parser.parse_args()
    build(args.source, args.output)
    print(f'archive={args.output} bytes={args.output.stat().st_size}')
