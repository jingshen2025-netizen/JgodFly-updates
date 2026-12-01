"""Local visual safety monitor; confirmed verification screenshots stay on disk."""
import argparse
import ctypes
import hashlib
from ctypes import wintypes
import json
import subprocess
import sys
import threading
import time
import winsound
from datetime import datetime
from pathlib import Path

import psutil
from PIL import ImageStat

from inspect_windows import windows, capture_viewport, user32
from white_box import StableBox, LiveTemplate
from health_bar import EmptyHealth, health_empty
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
VERIFICATION_SHOTS = ROOT / 'verification-screenshots'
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


class HealthTone:
    """Short, lower-pitched empty-health notice, independent of CAPTCHA alarm."""
    def __init__(self):
        self.lock = threading.Lock()
        self.active = {}

    @staticmethod
    def _play(stop_event):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and not stop_event.is_set():
            for frequency in (520, 660):
                if stop_event.is_set():
                    return
                try:
                    winsound.Beep(frequency, 170)
                except (RuntimeError, OSError):
                    winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                if stop_event.wait(.18):
                    return

    def start(self, hwnd):
        with self.lock:
            if hwnd in self.active:
                return
            event = threading.Event()
            self.active[hwnd] = event
            threading.Thread(target=self._play, args=(event,), daemon=True,
                             name='health-notice').start()

    def stop(self, hwnd):
        with self.lock:
            event = self.active.pop(hwnd, None)
            if event:
                event.set()

    def stop_all(self):
        with self.lock:
            for event in self.active.values():
                event.set()
            self.active.clear()


_alarm_speaker = RepeatingAlarm()
_health_tone = HealthTone()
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


def save_verification_screenshot(image, hwnd):
    VERIFICATION_SHOTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f')[:-3]
    target = VERIFICATION_SHOTS / f'{stamp}_{hwnd}.png'
    image.save(target, format='PNG')
    return target


def role_from(title):
    if '控制台' in title or '助手' in title:
        return None
    return title.split('·', 1)[0].strip()


def realm_from_config(role, config_root=None):
    """Recover a role's realm when its minimized console lost bridge registration."""
    config_root = config_root or ROOT.parent / '配置' / 'web'
    suffix = hashlib.sha256(role.encode('utf-8')).hexdigest()[:24]
    matches = [realm for realm in ('cn', 'intl')
               if (config_root / f'{realm}_{suffix}').is_dir()]
    return matches[0] if len(matches) == 1 else None


def realm_from_active_override(hwnd, role, root_pid, path=None):
    """Use a short-lived realm hint for an already-open game after monitor restart."""
    path = path or ROOT / 'active-realm-overrides.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('rootPid') != root_pid or time.time() > data.get('expiresAt', 0):
            return None
        entry = data.get('windows', {}).get(str(hwnd), {})
        digest = hashlib.sha256(role.encode('utf-8')).hexdigest()
        if entry.get('roleHash') == digest and entry.get('realm') in ('cn', 'intl'):
            return entry['realm']
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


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
    if result.returncode == 0 and ('STOP_CONFIRMED' in result.stdout or
                                   'ALREADY_STOPPED' in result.stdout):
        return True
    emit('pause-uia-failed', hwnd=console_hwnd, code=result.returncode,
         reason=(result.stdout.strip().splitlines() or ['no-output'])[-1][:100])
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
    health_trackers = {}
    health_close_attempts = {}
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
    pause_attempts = {}
    close_attempts = {}
    acknowledged = set()
    clear_since = {}
    last_attempt = {}
    was_disabled = False
    emit('monitor-started', root_pid=root_pid, dry_run=dry_run)
    while root.is_running() and root.status() != psutil.STATUS_ZOMBIE:
        visual_enabled = not DISABLED.exists()
        if not visual_enabled:
            if not was_disabled:
                trackers.clear(); health_trackers.clear(); health_close_attempts.clear()
                _health_tone.stop_all(); paused.clear(); alarm.clear()
                alarm_input.clear(); pause_attempts.clear(); close_attempts.clear()
                acknowledged.clear(); clear_since.clear()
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
                    alarm_input.clear(); pause_attempts.clear(); close_attempts.clear()
                    acknowledged.clear(); clear_since.clear()
                    sound(False)
                    emit('template-reloaded', mode=template.mode)
            except (OSError, ValueError) as exc:
                if trackers:
                    trackers.clear(); paused.clear(); alarm.clear(); sound(False)
                    alarm_input.clear(); pause_attempts.clear(); close_attempts.clear()
                    acknowledged.clear(); clear_since.clear()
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
                pause_attempts.pop(hwnd, None)
                close_attempts.pop(hwnd, None)
                acknowledged.add(hwnd)
                emit('alarm-acknowledged-by-game-input', hwnd=hwnd)
                if not alarm:
                    sound(False)
            tracker = trackers.setdefault(hwnd, StableBox())
            image = None if game['minimized'] else capture_viewport(game)
            good = valid_image(image)
            realm = ((bridge.dashboard_realm(role) if _bridge_server else None) or
                     realm_from_active_override(hwnd, role, root_pid) or realm_from_config(role))
            health_tracker = health_trackers.setdefault(hwnd, EmptyHealth())
            health_events = health_tracker.observe(health_empty(image, realm) if good else None,
                                                   time.monotonic())
            for health_event in health_events:
                if health_event == 'alert':
                    emit('health-empty-alert', hwnd=hwnd, realm=realm)
                    if not dry_run and not alarm:
                        _health_tone.start(hwnd)
                elif health_event == 'recovered':
                    _health_tone.stop(hwnd)
                    health_close_attempts.pop(hwnd, None)
                    emit('health-recovered', hwnd=hwnd)
                elif health_event == 'close':
                    emit('health-empty-five-minutes', hwnd=hwnd)
            if int(user32.GetForegroundWindow() or 0) == hwnd:
                _health_tone.stop(hwnd)
            health_count, health_last = health_close_attempts.get(hwnd, (0, -1e9))
            health_tick = time.monotonic()
            if (health_tracker.close_due and not dry_run and health_count < 3 and
                    health_tick - health_last >= 3 and user32.IsWindow(hwnd)):
                requested = bool(user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))
                health_close_attempts[hwnd] = (health_count + 1, health_tick)
                emit('health-game-close-requested' if requested else 'health-game-close-failed',
                     hwnd=hwnd, attempt=health_count + 1)
            box = template.find(image, realm=realm) if good else None
            events = tracker.observe(box, time.monotonic(), valid=good)
            for event in events:
                if event == 'confirmed':
                    emit('template-confirmed', hwnd=hwnd, realm=realm,
                         confidence=box.get('dialog_score',box.get('white_fraction',box.get('score'))))
                    if not dry_run and hwnd not in alarm and hwnd not in acknowledged:
                        alarm_input[hwnd] = last_input_tick()
                        _health_tone.stop(hwnd)
                        sound(True); alarm.add(hwnd)
                        try:
                            saved = save_verification_screenshot(image, hwnd)
                            emit('verification-screenshot-saved', hwnd=hwnd, file=saved.name)
                        except (OSError, ValueError) as exc:
                            emit('verification-screenshot-failed', hwnd=hwnd,
                                 error=type(exc).__name__)
                elif event == 'persistent':
                    emit('white-box-persistent', hwnd=hwnd)
                elif event == 'cleared':
                    emit('white-box-cleared', hwnd=hwnd)
                    paused.discard(hwnd)
                    pause_attempts.pop(hwnd, None)
                    close_attempts.pop(hwnd, None)
            if not dry_run and box is not None and hwnd in alarm and hwnd not in acknowledged:
                tick = time.monotonic()
                if hwnd not in paused and tick - pause_attempts.get(hwnd, -1e9) >= 3:
                    pause_attempts[hwnd] = tick
                    if pause(role, related[0]['hwnd']):
                        paused.add(hwnd)
                        emit('automation-paused', hwnd=hwnd)
                    else:
                        emit('automation-pause-retry-pending', hwnd=hwnd)
                count, last = close_attempts.get(hwnd, (0, -1e9))
                if tracker.persistent and count < 3 and tick - last >= 3 and user32.IsWindow(hwnd):
                    requested = bool(user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))
                    close_attempts[hwnd] = (count + 1, tick)
                    emit('game-window-close-requested' if requested else 'game-window-close-failed',
                         hwnd=hwnd, attempt=count + 1, pauseConfirmed=hwnd in paused)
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
                pause_attempts.pop(hwnd, None);close_attempts.pop(hwnd, None)
                health_trackers.pop(hwnd, None);health_close_attempts.pop(hwnd, None)
                _health_tone.stop(hwnd)
                last_attempt.pop(hwnd,None)
        if had_alarm and not alarm:
            sound(False)
        time.sleep(1)
    sound(False)
    _health_tone.stop_all()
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
