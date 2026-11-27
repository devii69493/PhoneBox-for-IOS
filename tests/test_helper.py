"""Tests for the helper against a stand-in agent:  python3 -m unittest discover -s tests -v"""
import gzip
import http.client
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'helper'))
sys.path.insert(0, str(ROOT / 'tests'))
import phonebox_web as pbw  # noqa: E402
from fake_agent import FakeAgent, make_certificate  # noqa: E402

PHONE_HOST = '192.168.1.20'  # what an iPhone on the network puts in the Host header


class PairLinkTests(unittest.TestCase):
    FP = 'ab' * 32

    def link(self, **over):
        f = {'v': '1', 'fp': self.FP, 'port': '8766', 'c': 'A' * 20, 'h': '192.168.1.5,100.80.1.2,8.8.8.8', 'pc': 'My%20Mac'}
        f.update(over)
        return 'https://ersinkoc.github.io/phonebox/pair/#' + '&'.join('%s=%s' % kv for kv in f.items())

    def test_both_forms(self):
        a = pbw.PairLink.parse(self.link())
        self.assertEqual((a.name, a.port, a.fingerprint, a.hosts), ('My Mac', 8766, self.FP, ['192.168.1.5', '100.80.1.2']))
        b = pbw.PairLink.parse('phonebox://pair?v=1&fp=%s&port=1&c=%s&h=10.0.0.1' % (self.FP.upper(), 'b' * 16))
        self.assertEqual((b.fingerprint, b.hosts, b.name), (self.FP, ['10.0.0.1'], 'your computer'))

    def test_refused(self):
        for bad in ('', 'hello', 'https://example.com/phonebox/pair/#v=1', self.link(v='2'), self.link(fp='zz'),
                    self.link(port='0'), self.link(port='70000'), self.link(c='short'), self.link(c='has space' * 3)):
            with self.assertRaises(ValueError, msg=bad):
                pbw.PairLink.parse(bad)

    def test_private_addresses(self):
        for good in ('10.1.2.3', '172.16.0.1', '172.31.255.255', '192.168.0.9', '100.64.0.1', '100.127.9.9'):
            self.assertTrue(pbw.is_private_address(good), good)
        for bad in ('8.8.8.8', '172.32.0.1', '100.128.0.1', '127.0.0.1', '192.168.1', '192.168.1.256', 'mac.local', ''):
            self.assertFalse(pbw.is_private_address(bad), bad)

    def test_check_code(self):
        self.assertEqual(pbw.check_code('a1b2c3d4' + '0' * 56), 'A1B2 C3D4')

    def test_agent_path(self):
        ok = pbw.agent_path
        self.assertEqual(ok('GET', '/agent/api/state?x=1', True), '/api/state?x=1')
        self.assertEqual(ok('GET', '/agent/api/art?t=3', False), '/api/art?t=3')
        self.assertIsNone(ok('GET', '/agent/api/state', False))           # no panel header, not an image
        self.assertIsNone(ok('POST', '/agent/api/art', False))            # images are GET only
        for bad in ('/agent/api/../settings', '/agent//api/state', '/agent/api/%2e%2e/settings', '/agent/api/%2Fx',
                    '/agent/api\\x', '/agent/', '/api/state', '/agent/api/a\x00b'):
            self.assertIsNone(ok('GET', bad, True), bad)
        self.assertIsNone(ok('DELETE', '/agent/api/state', True))


@unittest.skipUnless(shutil.which('openssl'), 'openssl is needed to make the test certificate')
class HelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.cert = make_certificate(cls.tmp)
        cls.other = make_certificate(cls.tmp, 'other')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.agent = FakeAgent(*self.cert)
        self.config = Path(tempfile.mkdtemp(dir=self.tmp)) / 'config.json'
        self.start()

    def start(self):
        self.app = pbw.App(pbw.Store(self.config), ROOT / 'panel', 0)
        self.server = pbw.serve(self.app, '127.0.0.1')
        self.app.port = self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        if self.app.agent:
            self.app.agent.close()
        self.server.shutdown()
        self.server.server_close()

    def tearDown(self):
        self.stop()
        self.agent.close()

    def call(self, method, path, body=None, headers=None, host=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        send = {'Host': host or '%s:%d' % (PHONE_HOST, self.port)}
        send.update(headers or {})
        if isinstance(body, dict):
            body = json.dumps(body)
            send.setdefault('Content-Type', 'application/json')
        conn.request(method, path, body=body, headers=send)
        reply = conn.getresponse()
        data = reply.read()
        conn.close()
        return reply, data

    def local(self, method, path, body=None, headers=None):
        send = {'X-PhoneBox-Setup': '1'} if method == 'POST' else {}
        send.update(headers or {})
        return self.call(method, path, body, send, host='127.0.0.1:%d' % self.port)

    def pair(self):
        reply, data = self.local('POST', '/setup/pair', {'link': self.agent.link()})
        self.assertEqual(reply.status, 200, data)

    def connect(self):
        code, _ = self.app.current_code()
        reply, data = self.call('POST', '/connect/claim', {'code': code, 'name': 'iPhone (Safari)'}, {'X-PhoneBox-Web': '1'})
        self.assertEqual(reply.status, 200, data)
        return reply.getheader('Set-Cookie').split(';')[0]

    # ----- linking the helper to the agent
    def test_pairing_stores_the_key_privately(self):
        self.pair()
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved['agent']['token'], self.agent.token)
        self.assertEqual(saved['agent']['name'], 'Test Mac')
        if os.name != 'nt':
            self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)
        claim = self.agent.seen('/api/pair/claim')[0]
        self.assertEqual(claim[2].get('X-PhoneBox-Platform'), 'ios')
        reply, data = self.local('GET', '/setup/status')
        status = json.loads(data)
        self.assertTrue(status['reachable'])
        self.assertNotIn(self.agent.token, data.decode())  # the key never leaves the helper
        # the reachability check must not look like a phone to the agent
        self.assertNotIn('X-PhoneBox-App', self.agent.seen('/api/state')[0][2])

    def test_wrong_certificate_sends_nothing(self):
        reply, data = self.local('POST', '/setup/pair', {'link': self.agent.link(fingerprint=self.other[2])})
        self.assertEqual(reply.status, 400)
        self.assertIn('certificate', json.loads(data)['error'])
        self.assertEqual(self.agent.requests, [])
        self.assertFalse(self.config.exists())

    def test_used_code_is_refused(self):
        link = self.agent.link()
        self.pair()
        reply, data = self.local('POST', '/setup/pair', {'link': link})
        self.assertEqual(reply.status, 400)
        self.assertIn('one-time code', json.loads(data)['error'])
        self.assertEqual(json.loads(self.config.read_text())['agent']['token'], self.agent.token)  # the first pairing stays

    def test_pairing_survives_a_restart(self):
        self.pair()
        cookie = self.connect()
        self.stop()
        self.start()
        reply, data = self.call('GET', '/agent/api/state', headers={'Cookie': cookie, 'X-PhoneBox-Panel': '1'})
        self.assertEqual((reply.status, json.loads(data)), (200, {'ok': True}))

    # ----- the setup page is for this computer only
    def test_setup_is_local_only(self):
        self.assertEqual(self.local('GET', '/setup')[0].status, 200)
        self.assertEqual(self.call('GET', '/setup')[0].status, 403)                        # asked for by LAN address
        self.assertEqual(self.call('GET', '/setup/status', host='evil.example')[0].status, 403)  # DNS rebinding
        self.assertEqual(self.call('POST', '/setup/pair', {'link': self.agent.link()}, host='127.0.0.1:%d' % self.port)[0].status, 403)
        self.assertEqual(self.local('POST', '/setup/pair', {'link': self.agent.link()}, {'Origin': 'https://evil.example'})[0].status, 403)
        self.assertEqual(self.agent.requests, [])

    # ----- connecting an iPhone
    def test_panel_needs_a_connected_phone(self):
        reply, _ = self.call('GET', '/')
        self.assertEqual((reply.status, reply.getheader('Location')), (302, '/connect'))
        self.assertEqual(self.call('GET', '/connect')[0].status, 200)
        reply, data = self.call('GET', '/agent/api/state', headers={'X-PhoneBox-Panel': '1'})
        self.assertEqual((reply.status, reply.getheader('X-PhoneBox-Web')), (401, 'connect'))
        cookie = self.connect()
        reply, data = self.call('GET', '/', headers={'Cookie': cookie})
        self.assertEqual(reply.status, 200)
        self.assertIn(b'ios-shell.js', data)
        self.assertEqual(json.loads(self.call('GET', '/connect/state', headers={'Cookie': cookie})[1])['connected'], True)

    def test_a_code_connects_one_phone(self):
        code, _ = self.app.current_code()
        self.connect()
        reply, _ = self.call('POST', '/connect/claim', {'code': code}, {'X-PhoneBox-Web': '1'})
        self.assertEqual(reply.status, 403)

    def test_wrong_codes_lock_entry(self):
        code, _ = self.app.current_code()
        wrong = '%06d' % ((int(code) + 1) % 1000000)
        for _ in range(pbw.CODE_ATTEMPTS):
            self.assertEqual(self.call('POST', '/connect/claim', {'code': wrong}, {'X-PhoneBox-Web': '1'})[0].status, 403)
        # the right code no longer works: it was replaced, and entry is paused
        reply, data = self.call('POST', '/connect/claim', {'code': code}, {'X-PhoneBox-Web': '1'})
        self.assertEqual(reply.status, 403)
        self.assertIn('Wait', json.loads(data)['error'])
        self.assertEqual(self.app.store.data['phones'], {})

    def test_claim_needs_the_page(self):
        code, _ = self.app.current_code()
        self.assertEqual(self.call('POST', '/connect/claim', {'code': code})[0].status, 403)  # no header: a plain form post
        self.assertEqual(self.call('POST', '/connect/claim', {'code': code}, {'X-PhoneBox-Web': '1', 'Origin': 'http://evil.example'})[0].status, 403)

    def test_forget_and_remove(self):
        self.pair()
        cookie = self.connect()
        self.assertEqual(self.call('POST', '/connect/forget', b'', {'Cookie': cookie, 'X-PhoneBox-Web': '1'})[0].status, 200)
        self.assertEqual(self.call('GET', '/agent/api/state', headers={'Cookie': cookie, 'X-PhoneBox-Panel': '1'})[0].status, 401)
        cookie = self.connect()
        phone = json.loads(self.local('GET', '/setup/status')[1])['phones'][0]['id']
        self.assertEqual(self.local('POST', '/setup/phones/remove', {'id': phone})[0].status, 200)
        self.assertEqual(self.call('GET', '/agent/api/state', headers={'Cookie': cookie, 'X-PhoneBox-Panel': '1'})[0].status, 401)

    # ----- passing the panel's requests on
    def test_forwarding(self):
        self.pair()
        cookie = self.connect()
        headers = {'Cookie': cookie, 'X-PhoneBox-Panel': '1'}
        reply, data = self.call('GET', '/agent/api/echo?a=1&b=two', headers=headers)
        self.assertEqual((reply.status, json.loads(data)['query']), (200, 'a=1&b=two'))
        seen = self.agent.seen('/api/echo')[0][2]
        self.assertEqual(seen['Authorization'], 'Bearer ' + self.agent.token)
        self.assertEqual(seen['X-PhoneBox-Platform'], 'ios')
        self.assertEqual(seen['X-PhoneBox-Device'], 'iphone')  # one device to PhoneBox, for its own pages
        self.assertTrue(seen['X-PhoneBox-Model'].startswith('iPhone'))
        self.assertNotIn('Cookie', seen)
        self.assertNotIn('Origin', seen)

        reply, data = self.call('POST', '/agent/api/echo', '{"x":1}', {**headers, 'Content-Type': 'application/json',
                                                                         'Origin': 'http://%s:%d' % (PHONE_HOST, self.port)})
        self.assertEqual((reply.status, json.loads(data)), (200, {'method': 'POST', 'body': '{"x":1}', 'query': ''}))
        self.assertEqual(len([r for r in self.agent.seen('/api/echo') if r[0] == 'POST']), 1)  # sent once

        reply, data = self.call('GET', '/agent/api/art', headers={'Cookie': cookie})  # an <img>: no panel header
        self.assertEqual((reply.status, reply.getheader('Content-Type'), data), (200, 'image/png', b'\x89PNG fake'))
        self.assertEqual(self.call('GET', '/agent/api/nothing', headers=headers)[0].status, 404)  # the agent's own status

    def test_forwarding_refusals(self):
        self.pair()
        cookie = self.connect()
        headers = {'Cookie': cookie, 'X-PhoneBox-Panel': '1'}
        before = len(self.agent.requests)
        self.assertEqual(self.call('GET', '/agent/api/state', headers={'Cookie': cookie})[0].status, 403)       # no panel header
        self.assertEqual(self.call('GET', '/agent/api/../api/settings', headers=headers)[0].status, 403)
        self.assertEqual(self.call('GET', '/agent/api/%2e%2e/settings', headers=headers)[0].status, 403)
        self.assertEqual(self.call('PUT', '/agent/api/state', b'x', headers)[0].status, 405)
        self.assertEqual(self.call('POST', '/agent/api/echo', b'x', {**headers, 'Origin': 'http://evil.example'})[0].status, 403)
        self.assertEqual(self.call('GET', '/agent/api/state', headers={'Cookie': 'pbw=abc.def', 'X-PhoneBox-Panel': '1'})[0].status, 401)
        self.assertEqual(len(self.agent.requests), before)  # none of them reached the agent

    def test_unlinked_and_unreachable(self):
        cookie = self.connect()
        headers = {'Cookie': cookie, 'X-PhoneBox-Panel': '1'}
        self.assertEqual(self.call('GET', '/agent/api/state', headers=headers)[0].status, 503)
        self.pair()
        self.agent.close()
        self.assertEqual(self.call('GET', '/agent/api/state', headers=headers)[0].status, 502)
        self.agent = FakeAgent(*self.cert)  # for tearDown

    def test_a_different_certificate_is_not_trusted_later(self):
        self.pair()
        cookie = self.connect()
        port = self.agent.port
        self.agent.close()
        impostor = FakeAgent(*self.other)
        try:
            self.app.agent.port = impostor.port
            self.app.agent.close()
            reply, _ = self.call('GET', '/agent/api/state', headers={'Cookie': cookie, 'X-PhoneBox-Panel': '1'})
            self.assertEqual(reply.status, 502)
            self.assertEqual(impostor.requests, [])  # the key was not sent to it
        finally:
            impostor.close()
        self.agent = FakeAgent(*self.cert)

    def test_default_theme(self):
        self.assertIn(b'"defaultTheme": "original"', self.call('GET', '/pbw/config.js')[1])
        self.assertEqual(self.local('POST', '/setup/theme', {'theme': 'megadeth'})[0].status, 200)
        self.assertIn(b'"defaultTheme": "megadeth"', self.call('GET', '/pbw/config.js')[1])
        self.assertEqual(self.local('POST', '/setup/theme', {'theme': 'pink'})[0].status, 400)
        self.assertEqual(self.call('POST', '/setup/theme', {'theme': 'original'}, {'X-PhoneBox-Setup': '1'})[0].status, 403)  # not from the iPhone
        self.assertEqual(json.loads(self.config.read_text())['settings']['theme'], 'megadeth')

    def test_cover_needs_a_connected_phone(self):
        self.assertEqual(self.call('GET', '/pbw/cover?n=3')[0].status, 401)
        cookie = self.connect()
        for bad in ('n=99', 'n=-1', 'n=x', ''):
            self.assertEqual(self.call('GET', '/pbw/cover?' + bad, headers={'Cookie': cookie})[0].status, 404, bad)
        self.assertEqual(len(self.app.store.data['phones']), 1)

    # ----- the panel's files
    def test_static_files(self):
        reply, data = self.call('GET', '/main.js', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual((reply.status, reply.getheader('Content-Encoding')), (200, 'gzip'))
        self.assertIn(b'__pbRegExp', gzip.decompress(data))
        etag = reply.getheader('ETag')
        self.assertEqual(self.call('GET', '/main.js', headers={'If-None-Match': etag})[0].status, 304)
        self.assertEqual(self.call('GET', '/widgets/basic.js')[0].status, 200)
        self.assertEqual(self.call('GET', '/apple-touch-icon.png')[0].getheader('Content-Type'), 'image/png')
        for bad in ('/../helper/phonebox_web.py', '/widgets/../../README.md', '/%2e%2e/README.md', '/nope.js', '/widgets/x/y.js'):
            self.assertEqual(self.call('GET', bad)[0].status, 404, bad)


if __name__ == '__main__':
    unittest.main()
