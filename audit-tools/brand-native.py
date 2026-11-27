"""Build a branded core executable from the verified local patch."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path
import struct
import sys


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "Flyff_爽歪歪飞飞助手_2.0.5.exe"
TARGET = ROOT / "JgodFly.Core.exe"
ICON = ROOT / "safety-monitor" / "j-brand.ico"
OLD_TITLE = "爽歪歪——飞飞助手 2.0.5 正式版"
NEW_TITLE = "JgodFly 2.0.5 正式版"
LANGUAGE = 1033


def check(value: int, operation: str) -> None:
    if not value:
        raise ctypes.WinError(ctypes.get_last_error(), operation)


def build() -> None:
    original = SOURCE.read_bytes()
    old = OLD_TITLE.encode("utf-16le")
    new = NEW_TITLE.encode("utf-16le")
    assert len(new) < len(old)
    assert original.count(old) == 1, "Expected exactly one native window title"
    branded = original.replace(old, new + bytes(len(old) - len(new)))
    TARGET.write_bytes(branded)
    replace_icon(TARGET)


def replace_icon(target: Path) -> None:

    ico = ICON.read_bytes()
    reserved, icon_type, count = struct.unpack_from("<HHH", ico)
    assert (reserved, icon_type) == (0, 1)
    group = bytearray(struct.pack("<HHH", 0, 1, count))

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.BeginUpdateResourceW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
    kernel32.BeginUpdateResourceW.restype = wintypes.HANDLE
    kernel32.UpdateResourceW.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
        wintypes.WORD, ctypes.c_void_p, wintypes.DWORD,
    ]
    kernel32.UpdateResourceW.restype = wintypes.BOOL
    kernel32.EndUpdateResourceW.argtypes = [wintypes.HANDLE, wintypes.BOOL]
    kernel32.EndUpdateResourceW.restype = wintypes.BOOL

    update = kernel32.BeginUpdateResourceW(str(target), False)
    check(update, "BeginUpdateResourceW")
    try:
        for index in range(count):
            width, height, colors, reserved, planes, bits, size, offset = (
                struct.unpack_from("<BBBBHHII", ico, 6 + index * 16)
            )
            picture = ico[offset:offset + size]
            assert len(picture) == size
            data = ctypes.create_string_buffer(picture)
            check(kernel32.UpdateResourceW(
                update, ctypes.c_void_p(3), ctypes.c_void_p(index + 1),
                LANGUAGE, ctypes.cast(data, ctypes.c_void_p), size,
            ), "UpdateResourceW RT_ICON")
            group.extend(struct.pack(
                "<BBBBHHIH", width, height, colors, reserved,
                planes, bits, size, index + 1,
            ))

        group_data = ctypes.create_string_buffer(bytes(group))
        group_name = ctypes.c_wchar_p("IDI_APP")
        check(kernel32.UpdateResourceW(
            update, ctypes.c_void_p(14), ctypes.cast(group_name, ctypes.c_void_p),
            LANGUAGE, ctypes.cast(group_data, ctypes.c_void_p), len(group),
        ), "UpdateResourceW RT_GROUP_ICON")
        check(kernel32.EndUpdateResourceW(update, False), "EndUpdateResourceW")
    except BaseException:
        kernel32.EndUpdateResourceW(update, True)
        target.unlink(missing_ok=True)
        raise


def refresh_icon() -> Path:
    """Stage a new core icon without interrupting the running game session."""
    pending = ROOT / "JgodFly.Core.pending.exe"
    pending.write_bytes(TARGET.read_bytes())
    replace_icon(pending)
    return pending


if __name__ == "__main__":
    if sys.argv[1:] == ["--refresh-icon"]:
        print(refresh_icon())
    else:
        build()
        print(TARGET)
