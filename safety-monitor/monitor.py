"""Local visual safety monitor; only user-requested central crops are saved."""
import argparse
import ctypes
from ctypes import wintypes
import json
import subprocess
import sys
import threading
import time
import winsound
from pathlib import Path

import psutil
from PIL import ImageStat

from inspect_windows import windows, capture_viewport, user32
from white_box import StableBox, LiveTemplate
from bridge import start_bridge
from auto_close import AutoCloseStore
from update_engine import apply_plan

ROOT = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
EVENTS = ROOT / 'monitor-events.jsonl'
DISABLED = ROOT / 'disabled.flag'
WM_CLOSE = 0x0010
user32.PostMessageW.argtypes = [__import__('ctypes').wintypes.HWND, __import__('ctypes').wintypes.UINT,
                                __import__('ctypes').wintypes.WPARAM, __import__('ctypes').wintypes.LPARAM]
user32.SetWindowTextW.argtypes = [wintypes.HWND, ctypes.c_wchar_p]
user32.SetWindowTextW.restype = wintypes.BOOL
user32.LoadImageW.argtypes = [wintypes.HANDLE, ctypes.c_wchar_p, wintypes.UINT,
                              ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.LoadImageW.restype = wintypes.HANDLE
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = wintypes.LPARAM
WM_SETICON = 0x0080
LR_LOADFROMFILE = 0x0010
BRAND_ICON = ROOT / 'j-brand.ico'
_icons = None
_branded_windows = set()


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.UINT), ('dwTime', wintypes.DWORD)]


user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
user32.GetLastInputInfo.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND


def last_input_tick():
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    return int(info.dwTime) if user32.GetLastInputInfo(ctypes.byref(info)) else None


def input_acknowledged(hwnd, baseline_tick, current_tick, foreground_hwnd):
    return (baseline_tick is not None and current_tick is not None and
            current_tick != baseline_tick and foreground_hwnd == hwnd)


def game_window_touched(hwnd, baseline_tick):
    """Read only input timing and foreground window, never keys or passwords."""
    return input_acknowledged(hwnd, baseline_tick, last_input_tick(),
                              int(user32.GetForegroundWindow() or 0))


class RepeatingAlarm:
    """A distinct three-tone alarm, repeated until explicitly stopped."""
    def __init__(self):
        self.lock = threading.Lock()
        self.stop_event = None
        self.thread = None

    @staticmethod
    def _play(stop_event):
        while not stop_event.is_set():
            for frequency, duration, gap in ((1280, 260, .07),
                                             (760, 300, .07),
                                             (1280, 330, .45)):
                if stop_event.is_set():
                    break
                try:
                    winsound.Beep(frequency, duration)
                except (RuntimeError, OSError):
                    winsound.MessageBeep(winsound.MB_ICONHAND)
                if stop_event.wait(gap):
                    break

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive() and not self.stop_event.is_set():
                return
            self.stop_event = threading.Event()
            self.thread = threading.Thread(target=self._play, args=(self.stop_event,),
                                           name='captcha-alarm', daemon=True)
            self.thread.start()

    def stop(self):
        with self.lock:
            if self.stop_event:
                self.stop_event.set()


_alarm_speaker = RepeatingAlarm()
_bridge_server = None


def apply_window_branding(found):
    """Rename the manager caption and request dark native console title bars."""
    global _icons
    if _icons is None:
        _icons = (
            user32.LoadImageW(None, str(BRAND_ICON), 1, 16, 16, LR_LOADFROMFILE),
            user32.LoadImageW(None, str(BRAND_ICON), 1, 32, 32, LR_LOADFROMFILE),
        )
    _branded_windows.intersection_update(item['hwnd'] for item in found)
    dark = ctypes.c_int(1)
    for item in found:
        title = item['title']
        if (title.startswith(('爽歪歪', 'JgodFly')) or '控制台' in title) and item['hwnd'] not in _branded_windows:
            for size, icon in enumerate(_icons):
                if icon:
                    user32.SendMessageW(item['hwnd'], WM_SETICON, size, icon)
            _branded_windows.add(item['hwnd'])
        if title.startswith('爽歪歪') and '飞飞助手' in title:
            user32.SetWindowTextW(item['hwnd'], 'JgodFly 2.0.5 正式版')
        if '控制台' in title:
            try:
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    wintypes.HWND(item['hwnd']), 20,
                    ctypes.byref(dark), ctypes.sizeof(dark))
                if result != 0:
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        wintypes.HWND(item['hwnd']), 19,
                        ctypes.byref(dark), ctypes.sizeof(dark))
            except OSError:
                pass


def emit(kind, **fields):
    record = {'at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'event': kind, **fields}
    with EVENTS.open('a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False) + '\n')


def role_from(title):
    if '控制台' in title or '助手' in title:
        return None
    return title.split('·', 1)[0].strip()


def valid_image(image):
    if image is None:
        return False
    deviation = ImageStat.Stat(image.resize((32, 18))).stddev
    return max(deviation) >= 5


def pause(role, console_hwnd):
    script = ROOT / 'pause-role.ps1'
    command = [r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe',
               '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script), '-Role', role,
               '-ConsoleHwnd', str(console_hwnd)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=8,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except (subprocess.TimeoutExpired, OSError):
        return bool(_bridge_server and _bridge_server.dashboard_stop(role))
    if result.returncode == 0 and 'STOP_CONFIRMED' in result.stdout:
        return True
    # A minimized settings window can hide WebView controls from UI Automation.
    # The still-running console handles the same stop request through localhost.
    return bool(_bridge_server and _bridge_server.dashboard_stop(role))


def run_state(role, console_hwnd):
    """True: stop button ready; False: already stopped; None: probe failed."""
    script = ROOT / 'pause-role.ps1'
    command = [r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe',
               '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script), '-Role', role,
               '-ConsoleHwnd', str(console_hwnd), '-Probe']
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=8,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except (subprocess.TimeoutExpired, OSError):
        return _bridge_server.dashboard_state(role) if _bridge_server else None
    if result.returncode == 0 and 'STOP_BUTTON_READY' in result.stdout:
        return True
    if result.returncode == 0 and 'ALREADY_STOPPED' in result.stdout:
        return False
    return _bridge_server.dashboard_state(role) if _bridge_server else None


def sound(start):
    _alarm_speaker.start() if start else _alarm_speaker.stop()


def check_auto_close(hwnd, role, console_hwnd, now, config, last_attempt,
                     timer_store, dry_run):
    """Close this role at its activation deadline, independent of automation state."""
    started = config['startedAt']
    if not config['enabled'] or started is None:
        return False
    duration = config['hours'] * 3600
    if now - started < duration:
        return False
    if now - last_attempt.get(hwnd, -1e9) < 10:
        return False
    last_attempt[hwnd] = now
    emit('auto-close-limit', hwnd=hwnd, hours=config['hours'])
    if dry_run:
        timer_store.finish(role, started)
        return True
    state = run_state(role, console_hwnd)
    if state is None:
        emit('auto-close-stop-state-unknown', hwnd=hwnd)
        return True
    if state and not pause(role, console_hwnd):
        emit('auto-close-pause-failed-no-close', hwnd=hwnd)
        return True
    with timer_store.lock:
        latest = timer_store.config(role)
        if not latest['enabled'] or latest['startedAt'] != started:
            emit('auto-close-cancelled-before-close', hwnd=hwnd)
            return True
        if user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
            timer_store.finish(role, started)
            emit('auto-close-game-close-requested', hwnd=hwnd)
        else:
            emit('auto-close-window-close-failed', hwnd=hwnd)
    return True


def main(root_pid, dry_run=False):
    global _bridge_server
    root = psutil.Process(root_pid)
    if root.exe().lower() != str(ROOT.parent / 'JgodFly.Core.exe').lower():
        raise RuntimeError('Monitor root PID is not this privacy copy')
    trackers = {}
    template = LiveTemplate(ROOT / 'templates' / 'current-template.png')
    timer_store = AutoCloseStore(ROOT)
    try:
        bridge = start_bridge(ROOT, root_pid, template, timer_store)
        _bridge_server = bridge
        emit('console-bridge-ready', port=bridge.server_port)
    except OSError as exc:
        emit('console-bridge-error', error=type(exc).__name__)
    paused = set()
    alarm = set()
    alarm_input = {}
    acknowledged = set()
    clear_since = {}
    last_attempt = {}
    was_disabled = False
    emit('monitor-started', root_pid=root_pid, dry_run=dry_run)
    while root.is_running() and root.status() != psutil.STATUS_ZOMBIE:
        visual_enabled = not DISABLED.exists()
        if not visual_enabled:
            if not was_disabled:
                trackers.clear(); paused.clear(); alarm.clear()
                alarm_input.clear(); acknowledged.clear(); clear_since.clear()
                sound(False)
                emit('monitor-disabled')
                was_disabled = True
        elif was_disabled:
            emit('monitor-enabled')
            was_disabled = False
        had_alarm = bool(alarm)
        if visual_enabled:
            try:
                if template.reload():
                    trackers.clear(); paused.clear(); alarm.clear()
                    alarm_input.clear(); acknowledged.clear(); clear_since.clear()
                    sound(False)
                    emit('template-reloaded', mode=template.mode)
            except (OSError, ValueError) as exc:
                if trackers:
                    trackers.clear(); paused.clear(); alarm.clear(); sound(False)
                    alarm_input.clear(); acknowledged.clear(); clear_since.clear()
                emit('template-invalid', error=type(exc).__name__)
                visual_enabled = False
        allowed = {root_pid} | {p.pid for p in root.children(recursive=True)}
        found = [w for w in windows() if w['pid'] in allowed]
        apply_window_branding(found)
        consoles = [w for w in found if '控制台' in w['title']]
        games = [w for w in found if role_from(w['title']) and w['width'] >= 400 and w['height'] >= 250]
        active = set()
        for game in games:
            hwnd = game['hwnd']
            role = role_from(game['title'])
            related = [c for c in consoles if c['title'].split('·',1)[0].strip() == role]
            if len(related) != 1:
                continue
            active.add(hwnd)
            now=time.time()
            config = timer_store.config(role)
            if check_auto_close(hwnd, role, related[0]['hwnd'], now, config,
                                last_attempt, timer_store, dry_run):
                continue
            if not visual_enabled:
                continue
            if hwnd in alarm and game_window_touched(hwnd, alarm_input.get(hwnd)):
                alarm.discard(hwnd)
                alarm_input.pop(hwnd, None)
                acknowledged.add(hwnd)
                emit('alarm-acknowledged-by-game-input', hwnd=hwnd)
                if not alarm:
                    sound(False)
            tracker = trackers.setdefault(hwnd, StableBox())
            image = None if game['minimized'] else capture_viewport(game)
            good = valid_image(image)
            box = template.find(image) if good else None
            events = tracker.observe(box, time.monotonic(), valid=good)
            for event in events:
                if event == 'confirmed':
                    emit('template-confirmed', hwnd=hwnd, mode=template.mode,
                         confidence=box.get('white_fraction',box.get('score')))
                    if not dry_run and hwnd not in alarm and hwnd not in acknowledged:
                        sound(True); alarm.add(hwnd)
                        if pause(role, related[0]['hwnd']):
                            paused.add(hwnd); emit('automation-paused', hwnd=hwnd)
                        else:
                            emit('pause-failed-no-auto-close', hwnd=hwnd)
                        alarm_input[hwnd] = last_input_tick()
                elif event == 'persistent':
                    emit('white-box-persistent', hwnd=hwnd)
                    if not dry_run and hwnd in paused and hwnd not in acknowledged and user32.IsWindow(hwnd):
                        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                        emit('game-window-close-requested', hwnd=hwnd)
                        paused.discard(hwnd)
                elif event == 'cleared':
                    emit('white-box-cleared', hwnd=hwnd)
                    paused.discard(hwnd)
            if box is None and hwnd in acknowledged:
                clear_since.setdefault(hwnd, time.monotonic())
                if time.monotonic() - clear_since[hwnd] >= 10:
                    acknowledged.discard(hwnd); clear_since.pop(hwnd, None)
            elif box is not None:
                clear_since.pop(hwnd, None)
        for hwnd in set(trackers) | set(last_attempt):
            if hwnd not in active:
                trackers.pop(hwnd, None);paused.discard(hwnd);alarm.discard(hwnd)
                alarm_input.pop(hwnd, None);acknowledged.discard(hwnd);clear_since.pop(hwnd, None)
                last_attempt.pop(hwnd,None)
        if had_alarm and not alarm:
            sound(False)
        time.sleep(1)
    sound(False)
    emit('monitor-stopped', root_pid=root_pid)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root-pid', type=int)
    parser.add_argument('--apply-update')
    parser.add_argument('--dry-run', action='store_true')
    args=parser.parse_args()
    if args.apply_update:
        apply_plan(args.apply_update)
        sys.exit(0)
    if args.root_pid is None:
        parser.error('--root-pid is required for monitor mode')
    try:main(args.root_pid,args.dry_run)
    except Exception as exc:
        emit('monitor-error', error=type(exc).__name__ + ': ' + str(exc)[:120])
        raise
