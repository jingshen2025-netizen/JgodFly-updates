import json
import os
import subprocess
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import Request, urlopen

from PIL import Image
from bridge import start_bridge


class BridgeTests(unittest.TestCase):
    def test_shared_toggle_capture_and_apply(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            root = base / 'safety-monitor'
            (base / 'web').mkdir()
            (base / '怪物库').mkdir()
            (base / '怪物库' / 'test-monster.png').write_bytes(b'png')
            (root / 'templates').mkdir(parents=True)
            (base / 'updater').mkdir()
            (base / 'updater' / 'source.json').write_text('{"repository":""}')
            (base / 'updater' / 'installed-manifest.json').write_text(json.dumps({
                'schema':1, 'version':'2.0.5.1', 'files':{'JgodFly.exe':'0'*64}}))
            template = type('Template', (), {'mode':'white-box'})()
            game = {'pid':os.getpid(),'hwnd':1,'title':'test · 游戏',
                    'width':1000,'height':700,'minimized':False}
            console = {'pid':os.getpid(),'hwnd':2,'title':'test · 控制台',
                       'width':440,'height':700,'minimized':False}
            image = Image.new('RGB',(1000,700),'navy')
            with patch('bridge.VISUAL_PORT',0), \
                 patch('bridge.windows',return_value=[game,console]), \
                 patch('bridge.capture_viewport',return_value=image):
                server = start_bridge(root,os.getpid(),template)
                try:
                    content = (base/'web'/'safety-bridge-config.js').read_text()
                    config = json.loads(content.split('=',1)[1].strip().rstrip(';'))
                    url = 'http://127.0.0.1:'+str(config['port'])
                    headers = {'X-Flyff-Safety-Token':config['token'],
                               'Content-Type':'application/json'}
                    def call(path, body=None):
                        data = None if body is None else json.dumps(body).encode()
                        req = Request(url+path,data=data,headers=headers)
                        with urlopen(req,timeout=3) as response:
                            return json.load(response)
                    self.assertEqual(call('/state')['roles'],['test'])
                    self.assertEqual(call('/monster-templates')['entries'], {})
                    self.assertEqual(call('/monster-templates', {'action': 'sync'})['changed'], [])
                    from test_monster_templates import sample, png
                    original = png(sample())
                    (base/'怪物库'/'boss.png').write_bytes(original)
                    applied = call('/monster-templates', {'action': 'apply', 'name': 'boss',
                                                         'mode': 'prefix2', 'text': '皇家小丑术士'})
                    self.assertEqual(applied['entries']['boss']['mode'], 'prefix2')
                    self.assertNotEqual((base/'怪物库'/'boss.png').read_bytes(), original)
                    call('/monster-templates', {'action': 'apply', 'name': 'boss', 'mode': 'original'})
                    self.assertEqual((base/'怪物库'/'boss.png').read_bytes(), original)
                    self.assertEqual(call('/dashboard/sessions')['sessions'], [])
                    entry = call('/dashboard/register', {
                        'session':'cn-test-1', 'role':'test',
                        'mode':'support', 'realm':'cn', 'status':'待命'
                    })['entry']
                    self.assertEqual((entry['realm'], entry['mode']), ('cn', 'support'))
                    self.assertEqual(server.dashboard_realm('test'), 'cn')
                    self.assertEqual(call('/dashboard/register', {
                        'session':'intl-test-2', 'role':'test',
                        'mode':'combat', 'realm':'intl', 'status':'运行中'
                    })['entry']['status'], '运行中')
                    self.assertEqual(len(call('/dashboard/sessions')['sessions']), 2)
                    self.assertTrue(call('/dashboard/command', {
                        'session':'cn-test-1', 'id':'qa-command-1', 'running':True
                    })['queued'])
                    self.assertEqual(call('/dashboard/commands?session=cn-test-1')['commands'],
                                     [{'id':'qa-command-1','running':True}])
                    self.assertFalse(call('/dashboard/command-result?id=qa-command-1')['done'])
                    self.assertTrue(call('/dashboard/ack', {
                        'id':'qa-command-1', 'session':'cn-test-1', 'success':True,
                        'message':'已启动', 'running':True
                    })['ok'])
                    self.assertTrue(call('/dashboard/command-result?id=qa-command-1')['result']['running'])
                    self.assertTrue(next(item for item in call('/dashboard/sessions')['sessions']
                                         if item['session']=='cn-test-1')['running'])
                    self.assertTrue(server.dashboard_state('test') is None)  # same name on both realms
                    self.assertIsNone(server.dashboard_realm('test'))
                    self.assertTrue(call('/dashboard/remove', {'session':'intl-test-2'})['removed'])
                    self.assertTrue(server.dashboard_state('test'))
                    self.assertEqual(server.dashboard_realm('test'), 'cn')
                    stopped = []
                    worker = threading.Thread(target=lambda: stopped.append(server.dashboard_stop('test')))
                    worker.start()
                    for _ in range(30):
                        queued = call('/dashboard/commands?session=cn-test-1')['commands']
                        if queued: break
                        time.sleep(.05)
                    self.assertEqual(len(queued), 1)
                    self.assertFalse(queued[0]['running'])
                    call('/dashboard/ack', {'id':queued[0]['id'], 'session':'cn-test-1',
                                            'success':True, 'message':'已停止', 'running':False})
                    worker.join(timeout=2)
                    self.assertEqual(stopped, [True])
                    with patch('bridge.subprocess.run', return_value=
                               subprocess.CompletedProcess([], 0, 'ALREADY_STOPPED\n', '')):
                        self.assertTrue(call('/dashboard/stop', {'session':'cn-test-1'})['stopped'])
                    self.assertTrue(call('/dashboard/remove', {'session':'cn-test-1'})['removed'])
                    self.assertEqual(call('/dashboard/sessions')['sessions'], [])
                    self.assertTrue(call('/dashboard/launch-intent', {
                        'role':'overseas', 'mode':'combat', 'realm':'intl'
                    })['ok'])
                    paired = call('/dashboard/register', {
                        'session':'numeric-42', 'role':'overseas',
                        'mode':'combat', 'realm':'cn', 'running':False
                    })['entry']
                    self.assertEqual(paired['realm'], 'intl')
                    self.assertEqual(call('/dashboard/register', {
                        'session':'numeric-42', 'role':'overseas',
                        'mode':'combat', 'realm':'cn', 'running':True
                    })['entry']['realm'], 'intl')
                    self.assertTrue(call('/dashboard/remove', {'session':'numeric-42'})['removed'])
                    self.assertFalse(call('/update/status')['configured'])
                    self.assertFalse(call('/update/check')['available'])
                    self.assertEqual(call('/auto-close?role=test')['hours'], 2)
                    self.assertEqual(call('/auto-close', {
                        'role':'test', 'enabled':True, 'hours':5})['hours'], 5)
                    self.assertEqual(call('/auto-close?role=test')['hours'], 5)
                    self.assertEqual(call('/monster-library')['entries'], {})
                    self.assertEqual(call('/monster-library', {
                        'name':'test-monster', 'group':'1-60', 'alias':'测试怪物'
                    })['entry']['alias'], '测试怪物')
                    self.assertEqual(call('/monster-library')['entries']['test-monster']['group'], '1-60')
                    self.assertTrue((root/'auto-close-settings.json').exists())
                    preflight = Request(url+'/toggle',method='OPTIONS',headers={
                        'Origin':'https://ff-ui.local',
                        'Access-Control-Request-Method':'POST',
                        'Access-Control-Request-Headers':'x-flyff-safety-token,content-type'})
                    with urlopen(preflight,timeout=3) as response:
                        self.assertEqual(response.status,200)
                    visual_url = url + '/visual-line?session=test-session'
                    with urlopen(visual_url,timeout=3) as response:
                        self.assertTrue(json.load(response)['visible'])
                    game_preflight = Request(url+'/visual-line',method='OPTIONS',headers={
                        'Origin':'https://universe.flyff.com',
                        'Access-Control-Request-Method':'GET',
                        'Access-Control-Request-Private-Network':'true'})
                    with urlopen(game_preflight,timeout=3) as response:
                        self.assertEqual(response.status,200)
                    self.assertFalse(call('/visual-line',{'session':'test-session','visible':False})['visible'])
                    with urlopen(visual_url,timeout=3) as response:
                        self.assertFalse(json.load(response)['visible'])
                    self.assertFalse(call('/visual-line',{
                        'session':'console-session','role':'test','visible':False})['visible'])
                    with urlopen(url+'/visual-line?session=game-session&role=test',timeout=3) as response:
                        self.assertFalse(json.load(response)['visible'])
                    with urlopen(url+'/visual-line?session=game-session&role=test&applied=hidden',timeout=3) as response:
                        self.assertFalse(json.load(response)['visible'])
                    self.assertTrue(call('/visual-line?session=console-session&role=test')['gameApplied'])
                    with urlopen(url+'/visual-line',timeout=3) as response:
                        self.assertFalse(json.load(response)['visible'])
                    self.assertTrue(call('/state')['enabled'])
                    self.assertFalse(call('/toggle',{'enabled':False})['enabled'])
                    self.assertTrue((root/'disabled.flag').exists())
                    self.assertTrue(call('/toggle',{'enabled':True})['enabled'])
                    self.assertTrue(call('/capture',{'role':'test'})['shared'])
                    self.assertTrue((root/'samples'/'shared-latest.png').exists())
                    self.assertFalse((root/'templates'/'current-template.png').exists())
                    self.assertTrue(call('/apply',{})['applied'])
                    self.assertTrue((root/'templates'/'current-template.png').exists())
                finally:
                    server.shutdown()
                    server.server_close()


if __name__ == '__main__': unittest.main()
