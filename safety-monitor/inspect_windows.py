"""Read-only window/capture capability probe. No screenshot file is written."""
import ctypes
import json
import sys
from ctypes import wintypes

import psutil
from PIL import Image

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
user32.SetProcessDPIAware()
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                           ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]


class RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


class POINT(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', ctypes.c_long),
                ('biHeight', ctypes.c_long), ('biPlanes', wintypes.WORD),
                ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', ctypes.c_long),
                ('biYPelsPerMeter', ctypes.c_long), ('biClrUsed', wintypes.DWORD),
                ('biClrImportant', wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [('bmiHeader', BITMAPINFOHEADER), ('bmiColors', wintypes.DWORD * 3)]


def windows():
    result = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            process = psutil.Process(pid.value)
            name = process.name()
        except psutil.Error:
            return True
        if ('Flyff' not in name and '飞飞' not in name and 'JgodFly' not in name
                and name != 'msedgewebview2.exe'):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        result.append({'hwnd': int(hwnd), 'pid': int(pid.value), 'name': name,
                       'title': title.value, 'width': rect.right-rect.left,
                       'height': rect.bottom-rect.top,
                       'minimized': bool(user32.IsIconic(hwnd))})
        return True
    keep = callback(visit)
    user32.EnumWindows(keep, 0)
    return result


def capture(hwnd, width, height):
    if width < 50 or height < 50 or width * height > 8000000:
        return None
    screen = user32.GetDC(0)
    mem = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
    previous = gdi32.SelectObject(mem, bitmap)
    try:
        ok = user32.PrintWindow(hwnd, mem, 2)
        if not ok:
            ok = user32.PrintWindow(hwnd, mem, 0)
        if not ok:
            return None
        info = BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = 0
        buffer = ctypes.create_string_buffer(width * height * 4)
        count = gdi32.GetDIBits(mem, bitmap, 0, height, buffer, ctypes.byref(info), 0)
        if count != height:
            return None
        return Image.frombuffer('RGBA', (width, height), buffer, 'raw', 'BGRA', 0, 1).convert('RGB')
    finally:
        gdi32.SelectObject(mem, previous)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(0, screen)


def capture_viewport(item):
    """Capture only the client area, omitting title bar and window borders."""
    hwnd = item['hwnd']
    client = RECT()
    window = RECT()
    origin = POINT(0, 0)
    if not (user32.GetClientRect(hwnd, ctypes.byref(client)) and
            user32.ClientToScreen(hwnd, ctypes.byref(origin)) and
            user32.GetWindowRect(hwnd, ctypes.byref(window))):
        return None
    width = client.right - client.left
    height = client.bottom - client.top
    if width < 400 or height < 250:
        return None
    full = capture(hwnd, item['width'], item['height'])
    if full is None:
        return None
    left = origin.x - window.left
    top = origin.y - window.top
    if left < 0 or top < 0 or left + width > full.width or top + height > full.height:
        return None
    return full.crop((left, top, left + width, top + height))


if __name__ == '__main__':
    for item in windows():
        image = None if item['minimized'] else capture(item['hwnd'], item['width'], item['height'])
        if image:
            small = image.resize((32, 18))
            from PIL import ImageStat
            stat = ImageStat.Stat(small)
            item['capture_ok'] = True
            item['capture_color_stddev'] = [round(x, 1) for x in stat.stddev]
        else:
            item['capture_ok'] = False
        if '--titles' not in sys.argv:
            item['title_class'] = ('console' if '控制台' in item['title'] else
                                   'manager' if '助手' in item['title'] else 'game_candidate')
            del item['title']
        print(json.dumps(item, ensure_ascii=False), flush=True)
