"""Package the portable JgodFly release without browser sessions or logs."""

from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent.parent
DESKTOP = Path.home() / "Desktop"
ARCHIVE = DESKTOP / "JgodFly_2.0.5_正式版_20261126.zip"
TEMPORARY = ARCHIVE.with_suffix(".zip.part")
PREFIX = "JgodFly_2.0.5"


def release_files() -> list[Path]:
    files = []
    for item in ROOT.iterdir():
        if item.is_dir():
            if item.name in {"profiles", "logs", "配置", "safety-monitor", "audit-tools"}:
                continue
            files.extend(
                path for path in item.rglob("*")
                if path.is_file() and not path.is_symlink()
                and not any(part.startswith(".") or part == "__pycache__"
                            for part in path.relative_to(ROOT).parts)
                and "updater/build" not in path.relative_to(ROOT).as_posix()
                and path.relative_to(ROOT).as_posix() not in {
                    "updater/status.json", "web/safety-bridge-config.js"}
            )
        elif item.is_file():
            if item.suffix.lower() == ".dll" or item.name in {
                "JgodFly.exe", "JgodFly.Core.exe", "FlyffCaptureWorker.exe",
                "README_LOCAL.md", "README_TRACKER_BLOCK.md",
            }:
                files.append(item)

    monitor = ROOT / "safety-monitor"
    for item in monitor.iterdir():
        if item.is_file() and item.name not in {
            "flyff-safety-monitor.exe", "flyff-safety-monitor-jgodfly.exe",
            "JgodFly.Monitor.exe",
            "monitor-events.jsonl", "dark-home-preview.png",
            "qa-preview.png", "qa-browser-result.json",
        } and item.suffix.lower() in {
            ".exe", ".py", ".ps1", ".cmd", ".js", ".cjs",
            ".css", ".html", ".md", ".ico",
        }:
            files.append(item)
    files.extend(path for path in (monitor / "templates").rglob("*")
                 if path.is_file() and not path.is_symlink())
    return sorted(set(files), key=lambda path: str(path.relative_to(ROOT)).lower())


def main() -> None:
    files = release_files()
    names = {path.relative_to(ROOT).as_posix() for path in files}
    required = {
        "JgodFly.exe", "JgodFly.Core.exe", "FlyffCaptureWorker.exe",
        "safety-monitor/JgodFly.VisualMonitor.exe",
        "safety-monitor/pause-role.ps1", "safety-monitor/j-brand.ico",
        "safety-monitor/templates/current-template.png",
        "web/index.html", "web/src/ui/manager-page.js",
    }
    assert required <= names, sorted(required - names)
    assert not any(
        name.startswith(("profiles/", "logs/", "配置/", "audit-tools/", "Flyff_"))
        or "start-with-tracker-block" in name for name in names
    )
    assert not ARCHIVE.exists(), f"Archive already exists: {ARCHIVE}"

    release = {
        name: sha256((ROOT / name).read_bytes()).hexdigest()
        for name in ("JgodFly.exe", "JgodFly.Core.exe",
                     "safety-monitor/JgodFly.VisualMonitor.exe")
    }
    note = (
        "JgodFly 2.0.5 portable package, 2026-11-26.\n"
        "Extract the folder and double-click JgodFly.exe.\n"
        "JgodFly.Core.exe and JgodFly.VisualMonitor.exe are internal components.\n"
        "Browser profiles and runtime logs are excluded to avoid carrying login sessions.\n"
        "Local game settings and role presets are excluded. Add roles after extraction.\n"
        "The current white-box detection template is a placeholder; see README_LOCAL.md.\n"
    )
    try:
        with ZipFile(TEMPORARY, "w", compression=ZIP_DEFLATED,
                     compresslevel=6, allowZip64=True) as archive:
            archive.writestr(PREFIX + "/PACKAGE_INFO.txt", note)
            archive.writestr(PREFIX + "/RELEASE_MANIFEST.json",
                             json.dumps(release, indent=2) + "\n")
            for path in files:
                archive.write(path, PREFIX + "/" + path.relative_to(ROOT).as_posix())
        os.replace(TEMPORARY, ARCHIVE)
    except BaseException:
        TEMPORARY.unlink(missing_ok=True)
        raise
    print(f"ZIP={ARCHIVE}")
    print(f"FILES={len(files)}")
    print(f"BYTES={ARCHIVE.stat().st_size}")
    print(f"SHA256={sha256(ARCHIVE.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
