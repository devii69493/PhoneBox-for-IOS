"""Tests for the release features: starting at login, the update check, and the PhoneBox automation (one-click link,
the iPhone's pages) against a stand-in for the agent's local settings API.  python3 -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'helper'))
import autostart  # noqa: E402
import local_agent  # noqa: E402
import updates  # noqa: E402


class AutostartTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.calls = []
        self.script = ROOT / 'helper' / 'phonebox_web.py'

    def make(self, system, **kw):
        return autostart.Autostart(self.script, python='/usr/bin/python3', log='/tmp/pbw log.txt', system=system,
                                   home=self.home, env={'APPDATA': str(self.home / 'Roaming')},
                                   run=lambda args: self.calls.append(args) or 0, **kw)

    def test_mac(self):
        a = self.make('mac')
        self.assertFalse(a.enabled())
        a.enable()
        text = a.path().read_text()
        self.assertIn('<string>%s</string>' % self.script.resolve(), text)
        self.assertIn('<string>--no-browser</string>', text)
        self.assertIn('<string>/tmp/pbw log.txt</string>', text)
        self.assertIn('<key>KeepAlive</key><true/>', text)
        self.assertTrue(any(c[:2] == ['launchctl', 'bootstrap'] for c in self.calls))
        a.disable()
        self.assertFalse(a.enabled())

    def test_mac_without_restart(self):
        a = self.make('mac')
        a.enable(now=False)
        self.assertTrue(a.enabled())
        self.assertEqual(self.calls, [])  # the running helper is not restarted
        a.disable(now=False)
        self.assertFalse(a.enabled())
        self.assertEqual(self.calls, [])

    def test_linux_systemd_and_desktop(self):
        with unittest.mock.patch('shutil.which', return_value='/bin/systemctl'):
            a = self.make('linux')
            self.assertEqual(a.path().name, 'phonebox-web.service')
            a.enable()
            unit = a.path().read_text()
            self.assertIn('Restart=always', unit)
            self.assertIn('"--no-browser"', unit)
            self.assertIn(['systemctl', '--user', 'enable', '--now', 'phonebox-web.service'], self.calls)
        with unittest.mock.patch('shutil.which', return_value=None):
            b = self.make('linux')
            self.assertEqual(b.path().name, 'phonebox-web.desktop')
            b.enable()
            self.assertIn('Exec="/usr/bin/python3"', b.path().read_text())

    def test_windows(self):
        a = self.make('windows')
        self.assertIn('Startup', str(a.path()))
        a.enable(now=False)
        vbs = a.path().read_text()
        self.assertIn('CreateObject("WScript.Shell").Run', vbs)
        self.assertIn('--no-browser', vbs)
        self.assertTrue(vbs.rstrip().endswith('0, False'))


class UpdateTests(unittest.TestCase):
    def test_newer(self):
        self.assertTrue(updates.newer('v1.0.1', '1.0.0'))
        self.assertTrue(updates.newer('v2.0.0', '1.9.9'))
        self.assertFalse(updates.newer('v1.0.0', '1.0.0'))
        self.assertFalse(updates.newer('v0.9.0', '1.0.0'))
        self.assertFalse(updates.newer(None, '1.0.0'))
        self.assertFalse(updates.newer('nightly', '1.0.0'))

    def test_state(self):
        check = updates.UpdateCheck('1.0.0', fetch=lambda: 'v1.1.0')
        check._refresh()
        state = check.state()
        self.assertTrue(state['available'])
        self.assertEqual(state['latest'], 'v1.1.0')


class FakeLocalAgent:
    """The agent's local settings API, as far as the setup page's automation uses it."""

    def __init__(self, lan_enabled=False):
        self.config = {'lan': {'enabled': lan_enabled, 'port': 8766}, 'phones': [],
                       'pages': [{'id': 'home', 'title': 'Home', 'widgets': []},
                                 {'id': 'ai', 'title': 'AI', 'widgets': [{'id': 'q', 'type': 'quotas',
                                                                          'options': {'providers': ['claude', 'codex'], 'rotate': True}}]}]}
        self.version = 1
        self.listening = lan_enabled
        self.restarts = 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, status, value, headers=None):
                body = json.dumps(value).encode()
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == '/api/info':
                    return self.send(200, {'ok': True})
                if self.path == '/api/settings':
                    return self.send(200, fake.config, {'X-Config-Version': str(fake.version)})
                self.send(404, {})

            def do_PUT(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if self.headers.get('X-Config-Version') != str(fake.version):
                    return self.send(409, {'error': 'changed elsewhere'})
                fake.config, fake.version = body, fake.version + 1
                self.send(200, {'version': fake.version})

            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length') or 0))
                if self.path == '/api/restart':
                    fake.restarts += 1
                    fake.listening = fake.config['lan']['enabled']
                    return self.send(200, {})
                if self.path == '/api/pair/start':
                    return self.send(200, {'enabled': fake.listening, 'link': 'https://ersinkoc.github.io/phonebox/pair/#v=1' if fake.listening else None})
                self.send(404, {})

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class LocalAgentTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeLocalAgent()
        self.backups = tempfile.mkdtemp()
        self.local = local_agent.LocalAgent(self.fake.port, backups=self.backups)

    def tearDown(self):
        self.fake.close()

    def test_pairing_link_switches_wifi_on(self):
        link = self.local.pairing_link(wait=5)
        self.assertTrue(link.startswith('https://ersinkoc.github.io/phonebox/pair/'))
        self.assertTrue(self.fake.config['lan']['enabled'])
        self.assertEqual(self.fake.config['lan']['port'], 8766)  # the rest of the Wi-Fi settings kept
        self.assertEqual(self.fake.restarts, 1)
        self.assertEqual(len(os.listdir(self.backups)), 1)  # backed up before the change

    def test_pairing_link_when_wifi_is_on(self):
        self.fake.config['lan']['enabled'] = self.fake.listening = True
        self.local.pairing_link(wait=5)
        self.assertEqual(self.fake.restarts, 0)
        self.assertEqual(os.listdir(self.backups), [])  # nothing changed, nothing backed up

    def test_install_pages(self):
        self.assertEqual(self.local.pages_state('iphone'), (False, None))
        titles = self.local.install_pages('iphone', megadeth_names=True, device_name='Megadeth iPhone')
        self.assertEqual(titles[0], 'Peace Sells')
        self.assertEqual(self.local.pages_state('iphone'), (True, 'Megadeth iPhone'))
        ids = [p['id'] for p in self.fake.config['pages']]
        self.assertEqual(ids[:2], ['home', 'ai'])  # the user's own pages first and untouched
        self.assertEqual(len([i for i in ids if i.startswith('iph-')]), 6)
        quotas = next(w for p in self.fake.config['pages'] if p['id'] == 'iph-ai' for w in p['widgets'] if w['type'] == 'quotas')
        self.assertNotIn('codex', quotas['options']['providers'])
        self.assertTrue(quotas['options']['rotate'])  # the user's other quota settings kept
        # every page packs into 12 full rows on an upright iPhone (6 columns)
        for page in self.fake.config['pages']:
            if page['id'].startswith('iph-'):
                cells = sum(min(6, w['w']) * w['h'] for w in page['widgets'])
                self.assertEqual(cells, 72, page['id'])
        # again: refreshed, not doubled
        self.local.install_pages('iphone')
        self.assertEqual(len([p for p in self.fake.config['pages'] if p['id'].startswith('iph-')]), 6)
        self.assertEqual(len(self.fake.config['phones']), 1)
        self.assertEqual(self.fake.config['pages'][2]['title'], 'Home')

    def test_not_running(self):
        self.fake.close()
        with self.assertRaises(local_agent.AgentError):
            self.local.settings()
        self.fake = FakeLocalAgent()  # for tearDown


import unittest.mock  # noqa: E402  (used above through unittest.mock.patch)

if __name__ == '__main__':
    unittest.main()
