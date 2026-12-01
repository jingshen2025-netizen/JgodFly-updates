"""Loopback-only control for the local console panel; no image leaves this PC."""
import json
import ctypes
import os
import psutil
import secrets
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from ctypes import wintypes
from urllib.parse import parse_qs, urlparse
from urllib.error import URLError

from inspect_windows import windows, capture_viewport
from white_box import roi_bounds
from auto_close import AutoCloseStore
from monster_library import MonsterLibraryStore
from monster_templates import MonsterTemplateStore
from update_engine import UpdateManager

VISUAL_PORT = 38743


def start_bridge(root: Path, root_pid: int, template, auto_close_store=None):
    token = secrets.token_urlsafe(32)
    sample = root / 'samples' / 'shared-latest.png'
    target = root / 'templates' / 'current-template.png'
    disabled = root / 'disabled.flag'
    lock = threading.Lock()
    visual_lines = {}
    visual_default = {'visible': True}
    visual_applied = {}
    dashboard_sessions = {}
    dashboard_launch_intents = []
    dashboard_commands = {}
    dashboard_results = {}
    timer_store = auto_close_store or AutoCloseStore(root)
    monster_store = MonsterLibraryStore(root.parent)
    monster_templates = MonsterTemplateStore(root.parent)
    updates = UpdateManager(root.parent, root_pid)

    def available_games():
        process = psutil.Process(root_pid)
        allowed = {root_pid} | {p.pid for p in process.children(recursive=True)}
        found = [w for w in windows() if w['pid'] in allowed]
        consoles = {w['title'].split('·', 1)[0].strip()
                    for w in found if '控制台' in w['title']}
        games = {}
        for window in found:
            title = window['title']
            if ('控制台' in title or '助手' in title or
                    window['width'] < 400 or window['height'] < 250):
                continue
            role = title.split('·', 1)[0].strip()
            if role in consoles and role not in games:
                games[role] = window
        return games

    def console_for_session(session):
        with lock:
            entry = dashboard_sessions.get(session)
        if not entry:
            raise ValueError('dashboard session not found')
        process = psutil.Process(root_pid)
        allowed = {root_pid} | {child.pid for child in process.children(recursive=True)}
        matches = [window for window in windows()
                   if window['pid'] in allowed and '控制台' in window['title'] and
                   window['title'].split('·', 1)[0].strip() == entry['role']]
        if len(matches) != 1:
            raise ValueError('role console window is not unique')
        return entry, matches[0]

    def stop_session(session):
        entry, console = console_for_session(session)
        command = [r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe',
                   '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                   str(root / 'pause-role.ps1'), '-Role', entry['role'],
                   '-ConsoleHwnd', str(console['hwnd'])]
        result = subprocess.run(command, capture_output=True, text=True, timeout=10,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        stopped = result.returncode == 0 and any(
            marker in result.stdout for marker in ('STOP_CONFIRMED', 'ALREADY_STOPPED'))
        if stopped:
            with lock:
                if session in dashboard_sessions:
                    dashboard_sessions[session]['running'] = False
                    dashboard_sessions[session]['status'] = '已停止运行'
        return stopped

    def focus_console(session):
        _, console = console_for_session(session)
        hwnd = wintypes.HWND(console['hwnd'])
        win32 = ctypes.windll.user32
        win32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
        win32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, wintypes.UINT]
        win32.SetForegroundWindow.argtypes = [wintypes.HWND]
        win32.GetForegroundWindow.restype = wintypes.HWND
        win32.ShowWindowAsync(hwnd, 9)
        flags = 0x0001 | 0x0002 | 0x0040
        win32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, flags)
        win32.SetWindowPos(hwnd, wintypes.HWND(-2), 0, 0, 0, 0, flags)
        win32.SetForegroundWindow(hwnd)
        return bool(win32.GetForegroundWindow() == console['hwnd'])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, status, payload):
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Access-Control-Allow-Headers', 'X-Flyff-Safety-Token, Content-Type')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self):
            return (self.client_address[0] == '127.0.0.1' and
                    self.headers.get('X-Flyff-Safety-Token') == token)

        def do_OPTIONS(self):
            if (self.path != '/visual-line' and
                    self.headers.get('Origin') not in ('null', 'file://',
                                                       'https://ff-ui.local', None)):
                self._send(403, {'ok': False})
                return
            self._send(200, {'ok': True})

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == '/visual-line':
                session = parse_qs(parsed.query).get('session', [''])[0]
                role = parse_qs(parsed.query).get('role', [''])[0]
                applied = parse_qs(parsed.query).get('applied', [''])[0]
                if (self.client_address[0] != '127.0.0.1' or
                        len(session) > 128 or len(role) > 128 or
                        applied not in ('', 'visible', 'hidden')):
                    self._send(400, {'ok': False, 'error': 'invalid session'})
                    return
                with lock:
                    visible = visual_lines.get('session:' + session,
                              visual_lines.get('role:' + role, visual_default['visible']))
                    keys = (('session:' + session) if session else '',
                            ('role:' + role) if role else '', 'global')
                    if applied and not self._authorized():
                        for key in ([key for key in keys[:2] if key] or ['global']):
                            visual_applied[key] = (applied, time.monotonic())
                    recent = [visual_applied[key][0] for key in keys
                              if key in visual_applied and
                              time.monotonic() - visual_applied[key][1] <= 5]
                expected = 'visible' if visible else 'hidden'
                self._send(200, {'ok': True, 'visible': visible,
                                 'gameConnected': bool(recent),
                                 'gameApplied': expected in recent})
                return
            if not self._authorized():
                self._send(403, {'ok': False})
                return
            if parsed.path in ('/update/status', '/update/check'):
                try:
                    result = updates.status() if parsed.path.endswith('/status') else updates.check()
                    self._send(200, {'ok': True, **result})
                except (ValueError, OSError, URLError) as exc:
                    self._send(502, {'ok': False, 'error': str(exc)[:180]})
                return
            if parsed.path == '/auto-close':
                role = parse_qs(parsed.query).get('role', [''])[0]
                if not role or len(role) > 100:
                    self._send(400, {'ok': False, 'error': 'invalid role'})
                    return
                self._send(200, {'ok': True, **timer_store.status(role)})
                return
            if parsed.path == '/dashboard/sessions':
                with lock:
                    expired = [key for key, entry in dashboard_sessions.items()
                               if time.time() - entry['updatedAt'] > 120]
                    for key in expired:
                        dashboard_sessions.pop(key, None)
                        dashboard_commands.pop(key, None)
                    sessions = list(dashboard_sessions.values())
                self._send(200, {'ok': True, 'sessions': sessions})
                return
            if parsed.path == '/dashboard/commands':
                session = parse_qs(parsed.query).get('session', [''])[0]
                if not session or len(session) > 128:
                    self._send(400, {'ok': False, 'error': 'invalid dashboard session'})
                    return
                with lock:
                    commands = dashboard_commands.pop(session, [])
                self._send(200, {'ok': True, 'commands': commands})
                return
            if parsed.path == '/dashboard/command-result':
                command_id = parse_qs(parsed.query).get('id', [''])[0]
                if not command_id or len(command_id) > 64:
                    self._send(400, {'ok': False, 'error': 'invalid dashboard command'})
                    return
                with lock:
                    result = dashboard_results.get(command_id)
                self._send(200, {'ok': True, 'done': result is not None,
                                 'result': result})
                return
            if parsed.path == '/monster-templates':
                try:
                    self._send(200, {'ok': True, 'entries': monster_templates.get()})
                except (ValueError, OSError) as exc:
                    self._send(500, {'ok': False, 'error': str(exc)[:120]})
                return
            if parsed.path == '/monster-library':
                try:
                    self._send(200, {'ok': True, **monster_store.get()})
                except (ValueError, OSError) as exc:
                    self._send(500, {'ok': False, 'error': str(exc)[:120]})
                return
            if self.path != '/state':
                self._send(404, {'ok': False})
                return
            self._send(200, {'ok': True, 'enabled': not disabled.exists(),
                             'roles': list(available_games()),
                             'visualPortAvailable': server.server_port == VISUAL_PORT,
                             'sampleSaved': sample.exists(),
                             'templateMode': template.mode,
                             'sampleTime': sample.stat().st_mtime if sample.exists() else None})

        def do_POST(self):
            if not self._authorized() or self.path not in ('/toggle', '/capture', '/apply', '/visual-line', '/auto-close', '/monster-library', '/monster-templates', '/update/start', '/dashboard/register', '/dashboard/remove', '/dashboard/command', '/dashboard/ack', '/dashboard/launch-intent', '/dashboard/stop', '/dashboard/focus-console'):
                self._send(403, {'ok': False})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if length < 0 or length > 1024:
                    raise ValueError('invalid request length')
                body = json.loads(self.rfile.read(length) or b'{}')
                if self.path == '/update/start':
                    if available_games():
                        raise ValueError('请先关闭游戏和角色控制台，再安装更新')
                    self._send(200, {'ok': True, **updates.start()})
                elif self.path == '/dashboard/stop':
                    session = body.get('session')
                    if not isinstance(session, str) or not 1 <= len(session) <= 128:
                        raise ValueError('invalid dashboard session')
                    stopped = stop_session(session)
                    self._send(200, {'ok': True, 'stopped': stopped})
                elif self.path == '/dashboard/focus-console':
                    session = body.get('session')
                    if not isinstance(session, str) or not 1 <= len(session) <= 128:
                        raise ValueError('invalid dashboard session')
                    focused = focus_console(session)
                    self._send(200, {'ok': True, 'focused': focused})
                elif self.path == '/dashboard/launch-intent':
                    role = body.get('role')
                    mode = body.get('mode')
                    realm = body.get('realm')
                    if (not isinstance(role, str) or not 1 <= len(role) <= 100 or
                            mode not in ('support', 'combat', 'craft') or
                            realm not in ('cn', 'intl')):
                        raise ValueError('invalid dashboard launch intent')
                    with lock:
                        dashboard_launch_intents[:] = [item for item in dashboard_launch_intents
                                                       if time.time() - item['at'] < 120]
                        dashboard_launch_intents.append({
                            'role': role, 'mode': mode, 'realm': realm, 'at': time.time()
                        })
                    self._send(200, {'ok': True})
                elif self.path == '/dashboard/register':
                    session = body.get('session')
                    role = body.get('role')
                    mode = body.get('mode')
                    realm = body.get('realm')
                    if (not isinstance(session, str) or not 1 <= len(session) <= 128 or
                            not isinstance(role, str) or not 1 <= len(role) <= 100 or
                            mode not in ('support', 'combat', 'craft') or
                            realm not in ('cn', 'intl')):
                        raise ValueError('invalid dashboard session')
                    status = body.get('status', '')
                    if not isinstance(status, str) or len(status) > 160:
                        raise ValueError('invalid dashboard status')
                    running = body.get('running')
                    elapsed = body.get('elapsed')
                    if running is not None and not isinstance(running, bool):
                        raise ValueError('invalid dashboard running state')
                    if elapsed is not None and (not isinstance(elapsed, (int, float)) or
                                                isinstance(elapsed, bool) or not 0 <= elapsed <= 1e8):
                        raise ValueError('invalid dashboard elapsed time')
                    with lock:
                        prior = dashboard_sessions.get(session, {})
                        if not prior:
                            for index in range(len(dashboard_launch_intents) - 1, -1, -1):
                                intent = dashboard_launch_intents[index]
                                if (intent['role'] == role and intent['mode'] == mode and
                                        time.time() - intent['at'] < 120):
                                    realm = intent['realm']
                                    dashboard_launch_intents.pop(index)
                                    break
                        else:
                            realm = prior['realm']
                        dashboard_sessions[session] = {
                            'session': session, 'role': role, 'mode': mode,
                            'realm': realm, 'status': status or prior.get('status', ''),
                            'running': running if running is not None else prior.get('running', False),
                            'elapsed': elapsed if elapsed is not None else prior.get('elapsed', 0),
                            'updatedAt': time.time(),
                            'createdAt': prior.get('createdAt', time.time()),
                        }
                        entry = dashboard_sessions[session].copy()
                    self._send(200, {'ok': True, 'entry': entry, 'new': not prior})
                elif self.path == '/dashboard/command':
                    session = body.get('session')
                    command_id = body.get('id')
                    desired = body.get('running')
                    if (not isinstance(session, str) or not 1 <= len(session) <= 128 or
                            not isinstance(command_id, str) or not 1 <= len(command_id) <= 64 or
                            not isinstance(desired, bool)):
                        raise ValueError('invalid dashboard command')
                    with lock:
                        if session not in dashboard_sessions:
                            raise ValueError('dashboard session not found')
                        for key, result in list(dashboard_results.items()):
                            if time.time() - result['at'] > 120:
                                dashboard_results.pop(key, None)
                        if command_id in dashboard_results or any(
                                item['id'] == command_id
                                for queue in dashboard_commands.values() for item in queue):
                            raise ValueError('duplicate dashboard command')
                        if len(dashboard_commands.get(session, [])) >= 3:
                            raise ValueError('dashboard command queue busy')
                        dashboard_commands.setdefault(session, []).append(
                            {'id': command_id, 'running': desired})
                    self._send(200, {'ok': True, 'queued': True})
                elif self.path == '/dashboard/ack':
                    command_id = body.get('id')
                    session = body.get('session')
                    success = body.get('success')
                    message = body.get('message', '')
                    running = body.get('running')
                    if (not isinstance(command_id, str) or not 1 <= len(command_id) <= 64 or
                            not isinstance(session, str) or not 1 <= len(session) <= 128 or
                            not isinstance(success, bool) or not isinstance(message, str) or
                            len(message) > 160 or not isinstance(running, bool)):
                        raise ValueError('invalid dashboard acknowledgement')
                    with lock:
                        dashboard_results[command_id] = {
                            'success': success, 'message': message, 'running': running,
                            'session': session, 'at': time.time(),
                        }
                        if session in dashboard_sessions:
                            dashboard_sessions[session]['running'] = running
                            dashboard_sessions[session]['status'] = message
                    self._send(200, {'ok': True})
                elif self.path == '/dashboard/remove':
                    session = body.get('session')
                    if not isinstance(session, str) or not 1 <= len(session) <= 128:
                        raise ValueError('invalid dashboard session')
                    with lock:
                        removed = dashboard_sessions.pop(session, None) is not None
                        dashboard_commands.pop(session, None)
                    self._send(200, {'ok': True, 'removed': removed})
                elif self.path == '/auto-close':
                    role = body.get('role')
                    config = timer_store.set(role, body.get('enabled'), body.get('hours'))
                    self._send(200, {'ok': True, **config})
                elif self.path == '/monster-templates':
                    if body.get('action') == 'sync':
                        self._send(200, {'ok': True, **monster_templates.sync(body.get('capture') is True)})
                    elif body.get('action') == 'apply':
                        result = monster_templates.apply(body.get('name'), body.get('mode'), body.get('text', ''))
                        self._send(200, {'ok': True, 'entries': result})
                    else:
                        raise ValueError('未知的模板操作')
                elif self.path == '/monster-library':
                    result = monster_store.set(body.get('name'), body.get('group'), body.get('alias'))
                    self._send(200, {'ok': True, 'entry': result})
                elif self.path == '/visual-line':
                    session = body.get('session')
                    role = body.get('role', '')
                    visible = body.get('visible')
                    if (not isinstance(session, str) or not 1 <= len(session) <= 128 or
                            not isinstance(role, str) or len(role) > 128 or
                            not isinstance(visible, bool)):
                        raise ValueError('invalid visual-line setting')
                    with lock:
                        visual_lines['session:' + session] = visible
                        if role:
                            visual_lines['role:' + role] = visible
                        visual_default['visible'] = visible
                    self._send(200, {'ok': True, 'visible': visible})
                elif self.path == '/toggle':
                    if not isinstance(body.get('enabled'), bool):
                        raise ValueError('enabled must be boolean')
                    if body['enabled']:
                        disabled.unlink(missing_ok=True)
                    else:
                        disabled.touch()
                    self._send(200, {'ok': True, 'enabled': not disabled.exists()})
                elif self.path == '/capture':
                    role = body.get('role')
                    if not isinstance(role, str) or len(role) > 100:
                        raise ValueError('invalid role')
                    game = available_games().get(role)
                    if game is None or game['minimized']:
                        raise ValueError('game window unavailable')
                    image = capture_viewport(game)
                    if image is None:
                        raise ValueError('game viewport capture failed')
                    x1, y1, x2, y2 = roi_bounds(*image.size)
                    crop = image.crop((x1, y1, x2, y2))
                    sample.parent.mkdir(exist_ok=True)
                    with lock:
                        temporary = sample.with_suffix('.tmp')
                        crop.save(temporary, format='PNG')
                        os.replace(temporary, sample)
                    self._send(200, {'ok': True, 'width': crop.width,
                                     'height': crop.height, 'shared': True})
                else:
                    if not sample.exists():
                        raise ValueError('no shared screenshot saved')
                    with lock:
                        temporary = target.with_suffix('.tmp')
                        with sample.open('rb') as source, temporary.open('wb') as output:
                            shutil.copyfileobj(source, output)
                        os.replace(temporary, target)
                    self._send(200, {'ok': True, 'applied': True})
            except (ValueError, OSError, psutil.Error, URLError, subprocess.TimeoutExpired) as exc:
                self._send(400, {'ok': False, 'error': str(exc)[:120]})

    try:
        server = ThreadingHTTPServer(('127.0.0.1', VISUAL_PORT), Handler)
    except OSError:
        # Keep the existing safety monitor running if another app owns this port.
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    script = root.parent / 'web' / 'safety-bridge-config.js'
    def dashboard_state(role):
        with lock:
            matches = [entry for entry in dashboard_sessions.values()
                       if entry['role'] == role and time.time() - entry['updatedAt'] < 12]
        return matches[0]['running'] if len(matches) == 1 else None

    def dashboard_realm(role):
        with lock:
            matches = [entry for entry in dashboard_sessions.values()
                       if entry['role'] == role and time.time() - entry['updatedAt'] < 12]
        return matches[0]['realm'] if len(matches) == 1 else None

    def dashboard_stop(role):
        with lock:
            matches = [entry for entry in dashboard_sessions.values()
                       if entry['role'] == role and time.time() - entry['updatedAt'] < 12]
            if len(matches) != 1:
                return False
            session = matches[0]['session']
            command_id = secrets.token_hex(16)
            dashboard_commands.setdefault(session, []).append(
                {'id': command_id, 'running': False})
        deadline = time.monotonic() + 7.5
        while time.monotonic() < deadline:
            with lock:
                result = dashboard_results.get(command_id)
            if result is not None:
                return result['success'] and not result['running']
            time.sleep(.1)
        return False

    server.dashboard_state = dashboard_state
    server.dashboard_realm = dashboard_realm
    server.dashboard_stop = dashboard_stop
    server.auto_close_store = timer_store
    script.write_text('window.__flyffSafetyBridge = ' + json.dumps(
        {'port': server.server_port, 'token': token}) + ';\n', encoding='utf-8')
    threading.Thread(target=server.serve_forever, name='safety-bridge', daemon=True).start()
    return server
