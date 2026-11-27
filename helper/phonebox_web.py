#!/usr/bin/env python3
"""PhoneBox Web helper: puts the PhoneBox panel on an iPhone's Safari.

Run it on the computer that runs the PhoneBox desktop agent:

    python3 helper/phonebox_web.py

Why it exists: the PhoneBox agent only talks to phones over TLS with a self-signed certificate that the phone app
pins, and with the key it handed out at pairing. A web page cannot do either. This helper pairs with the agent the
way a phone does and keeps the key on the computer; the iPhone gets the panel from the helper over the home network
and its requests are passed on to the agent.

    iPhone Safari  --http, cookie-->  helper (this file)  --https, pinned certificate, key-->  PhoneBox agent

Only the Python standard library is used.
"""
import argparse
import gzip
import hashlib
import hmac
import http.client
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import qr  # noqa: E402
from autostart import Autostart  # noqa: E402
from local_agent import AgentError, LocalAgent  # noqa: E402
from updates import UpdateCheck  # noqa: E402

THEMES = ('original', 'megadeth')  # the iPhone's default look; each iPhone can still choose in its menu

VERSION = '1.0.0'
DEFAULT_PORT = 8780
DEFAULT_DEVICE = 'iphone'
COOKIE = 'pbw'
CODE_LIFETIME = 300          # seconds a connect code stays valid
CODE_ATTEMPTS = 5            # wrong codes before the code is replaced and entry pauses
LOCKOUT = 30                 # seconds
MAX_REQUEST_BODY = 8 << 20
MAX_REPLY_BODY = 64 << 20

# Image endpoints an <img> loads, which cannot carry the panel's header (the same list as the PhoneBox phone apps).
READ_ONLY_IMAGES = {
    '/api/art', '/api/procs/icon', '/api/controls/radio-logo', '/api/apps/icon', '/api/discord/img',
    '/api/shortcuts/icon', '/api/steam/cover', '/api/wallpaper',
}


# --------------------------------------------------------------------------------------------------- pairing link
class PairLink:
    """The link behind the QR code on the agent's settings page (Pair a phone over Wi-Fi)."""

    def __init__(self, name, fingerprint, port, hosts, code):
        self.name, self.fingerprint, self.port, self.hosts, self.code = name, fingerprint, port, hosts, code

    @staticmethod
    def parse(text):
        text = (text or '').strip()
        parts = urlsplit(text)
        scheme, host = parts.scheme.lower(), (parts.hostname or '').lower()
        if scheme == 'https' and host == 'ersinkoc.github.io' and parts.path.startswith('/phonebox/pair'):
            raw = parts.fragment
        elif scheme == 'phonebox' and host == 'pair':
            raw = parts.query
        else:
            raise ValueError('That is not a PhoneBox pairing link. Copy it from the agent\'s settings: '
                             'General, Wi-Fi & Tailscale, Pair a phone over Wi-Fi.')
        fields = dict(parse_qsl(raw, keep_blank_values=True))
        if fields.get('v') != '1':
            raise ValueError('This pairing link is from a PhoneBox version this helper does not know.')
        fingerprint = fields.get('fp', '').lower()
        if not re.fullmatch(r'[0-9a-f]{64}', fingerprint):
            raise ValueError('The pairing link has no valid certificate fingerprint.')
        try:
            port = int(fields.get('port', ''))
        except ValueError:
            port = 0
        if not 1 <= port <= 65535:
            raise ValueError('The pairing link has no valid port.')
        code = fields.get('c', '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{16,64}', code):
            raise ValueError('The pairing link has no valid one-time code.')
        hosts = [h.strip() for h in fields.get('h', '').split(',') if is_private_address(h.strip())][:8]
        name = ''.join(ch for ch in fields.get('pc', '') if ord(ch) >= 0x20)[:64].strip() or 'your computer'
        return PairLink(name, fingerprint, port, hosts, code)


def is_private_address(host):
    """LAN (10/8, 172.16/12, 192.168/16) and Tailscale (100.64/10) IPv4 addresses, like the phone apps accept."""
    if not re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', host or ''):
        return False
    o = [int(p) for p in host.split('.')]
    if any(p > 255 for p in o):
        return False
    return o[0] == 10 or (o[0] == 172 and 16 <= o[1] <= 31) or (o[0] == 192 and o[1] == 168) or (o[0] == 100 and 64 <= o[1] <= 127)


def check_code(fingerprint):
    head = fingerprint[:8].upper()
    return head[:4] + ' ' + head[4:]


# --------------------------------------------------------------------------------------------------- the agent
class PinMismatch(Exception):
    pass


class PinnedConnection(http.client.HTTPSConnection):
    """HTTPS to the agent. Its certificate is self-signed, so the only identity is the SHA-256 of the certificate
    from the pairing link: the connection is dropped before anything is sent unless it matches."""

    def __init__(self, host, port, pin, timeout):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # verified by the pin below, not by a certificate authority
        super().__init__(host, port, timeout=timeout, context=context)
        self.pin = pin

    def connect(self):
        super().connect()
        der = self.sock.getpeercert(binary_form=True)
        if not der or not hmac.compare_digest(hashlib.sha256(der).hexdigest(), self.pin):
            self.close()
            raise PinMismatch()


class AgentUnavailable(Exception):
    pass


class Agent:
    """The paired PhoneBox agent. Tries this computer first, then the addresses from the pairing link."""

    def __init__(self, record):
        self.name = record['name']
        self.port = int(record['port'])
        self.token = record['token']
        self.fingerprint = record['fingerprint']
        self.hosts = ['127.0.0.1'] + [h for h in record.get('hosts', []) if h != '127.0.0.1']
        self.lock = threading.Lock()
        self.idle = []          # keep-alive connections for GET
        self.good = None        # the host that answered last
        self.last_ok = 0.0
        self.last_error = ''

    def _order(self):
        with self.lock:
            good = self.good
        return ([good] if good else []) + [h for h in self.hosts if h != good]

    def _take(self, host):
        with self.lock:
            for i, (h, conn) in enumerate(self.idle):
                if h == host:
                    del self.idle[i]
                    return conn
        return None

    def _give(self, host, conn):
        with self.lock:
            if len(self.idle) < 8:
                self.idle.append((host, conn))
                return
        conn.close()

    def close(self):
        with self.lock:
            idle, self.idle = self.idle, []
        for _, conn in idle:
            conn.close()

    def request(self, method, path, body, headers):
        """Returns (status, content type, body). Raises AgentUnavailable when no address answers."""
        send = {'Authorization': 'Bearer ' + self.token, 'Accept-Encoding': 'identity', **headers}
        timeout = 30 if method == 'POST' else 8
        problem = 'not reachable'
        for host in self._order():
            # A POST is sent once, on a fresh connection: a kept-alive one may have been closed by the agent, and
            # repeating a command that may already have run is worse than failing.
            pooled = None if method == 'POST' else self._take(host)
            for conn in ([pooled, None] if pooled else [None]):
                reused = conn is not None
                if conn is None:
                    conn = PinnedConnection(host, self.port, self.fingerprint, timeout)
                sent = False
                try:
                    if conn.sock is None:
                        conn.connect()
                    else:
                        conn.sock.settimeout(timeout)
                    sent = True
                    conn.request(method, path, body=body, headers=send)
                    reply = conn.getresponse()
                    data = reply.read(MAX_REPLY_BODY + 1)
                    if len(data) > MAX_REPLY_BODY:
                        conn.close()
                        return 502, 'application/json', b'{"error":"reply too large"}'
                    status, ctype = reply.status, reply.getheader('Content-Type')
                    if method == 'GET' and not reply.will_close:
                        self._give(host, conn)
                    else:
                        conn.close()
                    with self.lock:
                        self.good, self.last_ok, self.last_error = host, time.time(), ''
                    if not 100 <= status <= 599 or 300 <= status < 400:
                        return 502, 'application/json', b'{"error":"unexpected response"}'
                    return status, ctype, data
                except PinMismatch:
                    conn.close()
                    problem = 'the certificate at %s is not the paired computer\'s' % host
                    break
                except (OSError, http.client.HTTPException) as e:
                    conn.close()
                    problem = '%s: %s' % (host, e.__class__.__name__)
                    if method == 'POST' and sent:
                        with self.lock:
                            self.last_error = problem
                        raise AgentUnavailable(problem)
                    if reused:
                        continue  # the kept-alive connection had gone stale; once more on a fresh one
                    break
        with self.lock:
            self.last_error = problem
        raise AgentUnavailable(problem)


def claim_pairing(link):
    """Trades the link's one-time code for the phone key, on a connection pinned to the link's certificate."""
    body = json.dumps({'code': link.code})
    headers = {'Content-Type': 'application/json', 'X-PhoneBox-Model': 'iPhone (Safari)', 'X-PhoneBox-App': VERSION,
               'X-PhoneBox-Platform': 'ios'}
    problem = ('Could not reach the PhoneBox agent. Check that it is running and that "Let the phone connect without '
               'the USB cable" is switched on (then Save and Restart to apply).')
    for host in ['127.0.0.1'] + link.hosts:
        conn = PinnedConnection(host, link.port, link.fingerprint, 8)
        try:
            conn.request('POST', '/api/pair/claim', body=body, headers=headers)
            reply = conn.getresponse()
            data = reply.read(1 << 16)
        except PinMismatch:
            problem = ('The computer\'s certificate does not match the pairing link, so nothing was saved. '
                       'Start pairing again from the agent\'s settings.')
            continue
        except (OSError, http.client.HTTPException):
            continue
        finally:
            conn.close()
        if reply.status == 403:
            raise ValueError('PhoneBox refused the one-time code. A code works once and expires after five minutes: '
                             'choose "Pair a phone over Wi-Fi" again and paste the new link.')
        if reply.status != 200:
            problem = 'PhoneBox answered with an unexpected status (%d).' % reply.status
            continue
        try:
            answer = json.loads(data)
            token = answer.get('token') or ''
            fingerprint = (answer.get('fingerprint') or '').lower()
            port = int(answer.get('port') or link.port)
        except (ValueError, AttributeError, TypeError):
            raise ValueError('PhoneBox sent an incomplete pairing answer, so nothing was saved.')
        if fingerprint != link.fingerprint:
            raise ValueError('The computer\'s certificate does not match the pairing link, so nothing was saved.')
        if not token or not 1 <= port <= 65535:
            raise ValueError('PhoneBox sent an incomplete pairing answer, so nothing was saved.')
        hosts = [h for h in (answer.get('hosts') or []) if isinstance(h, str) and is_private_address(h)]
        return {'name': link.name, 'hosts': hosts or link.hosts, 'port': port, 'token': token, 'fingerprint': fingerprint}
    raise ValueError(problem)


# --------------------------------------------------------------------------------------------------- state on disk
def default_config_path():
    if sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support' / 'PhoneBox Web'
    elif os.name == 'nt':
        base = Path(os.environ.get('APPDATA') or Path.home()) / 'PhoneBox Web'
    else:
        base = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'phonebox-web'
    return base / 'config.json'


class KeepAwake:
    """On a Mac, stops the computer sleeping while the helper runs, so the iPhone keeps its panel (the screen may still
    turn off). It is macOS's own `caffeinate -i`, tied to this process: it ends when the helper does."""

    def __init__(self):
        self.process = None

    available = property(lambda self: sys.platform == 'darwin' and shutil.which('caffeinate') is not None)

    def set(self, on):
        if on and self.available and (self.process is None or self.process.poll() is not None):
            self.process = subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())],
                                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif not on and self.process is not None:
            self.process.terminate()
            self.process = None

    @property
    def on(self):
        return self.process is not None and self.process.poll() is None


def default_log_path():
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Logs' / 'PhoneBox Web.log'
    return default_config_path().parent / 'helper.log'


def rotate_log(path, limit=1 << 20):
    """Sends this process's output to `path`, moving a file over `limit` to `path`.1 first."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.exists() and path.stat().st_size > limit:
            os.replace(str(path), str(path) + '.1')
    except OSError:
        pass
    stream = open(path, 'a', encoding='utf-8', buffering=1)
    sys.stdout = sys.stderr = stream
    print('--- %s PhoneBox Web %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), VERSION))


class Store:
    """The helper's settings: the agent pairing (with its key) and the iPhones that may use the panel."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data = {'agent': None, 'phones': {}, 'settings': {}}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding='utf-8'))
                if isinstance(loaded, dict):
                    self.data['agent'] = loaded.get('agent') if isinstance(loaded.get('agent'), dict) else None
                    self.data['phones'] = loaded.get('phones') if isinstance(loaded.get('phones'), dict) else {}
                    self.data['settings'] = loaded.get('settings') if isinstance(loaded.get('settings'), dict) else {}
            except (OSError, ValueError):
                print('The settings file could not be read and is ignored: %s' % self.path, file=sys.stderr)

    def save(self):
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            # the file holds the agent's phone key: readable by this user only, from the moment it exists
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, indent=1)
            os.replace(str(tmp), str(self.path))
            try:
                os.chmod(str(self.path), 0o600)
            except OSError:
                pass


class App:
    def __init__(self, store, panel_dir, port):
        self.store = store
        self.panel = Path(panel_dir).resolve()
        self.pages = HERE / 'pages'
        self.port = port
        self.lock = threading.RLock()
        self.agent = Agent(store.data['agent']) if store.data['agent'] else None
        self.code = None
        self.code_until = 0.0
        self.failures = 0
        self.locked_until = 0.0
        self.static_cache = {}
        self.reach_cache = None
        self.address = None  # --address: the name or IP the iPhone should use, when it cannot be worked out
        self.device_id = DEFAULT_DEVICE  # --device: the device name PhoneBox sees (Settings › Phones)
        self.covers = Covers(Path(store.path).parent / 'covers')
        self.local = LocalAgent(backups=str(Path(store.path).parent / 'backups'))
        self.updates = UpdateCheck(VERSION)
        self.autostart = None  # set by main(): starting at login on this computer
        self.keep_awake = KeepAwake()
        self.pages_cache = None

    # ----- the agent pairing
    def pair_agent(self, text):
        record = claim_pairing(PairLink.parse(text))
        with self.lock:
            if self.agent:
                self.agent.close()
            self.store.data['agent'] = record
            self.store.save()
            self.agent = Agent(record)
        return record

    def unpair_agent(self):
        with self.lock:
            if self.agent:
                self.agent.close()
            self.agent = None
            self.store.data['agent'] = None
            self.store.save()

    def auto_link(self):
        """Switches on PhoneBox's Wi-Fi pairing on this computer if needed and links the helper, without copying a
        link by hand."""
        try:
            link = self.local.pairing_link()
        except AgentError as e:
            raise ValueError(str(e))
        return self.pair_agent(link)

    @property
    def theme(self):
        value = self.store.data['settings'].get('theme')
        return value if value in THEMES else 'original'

    def set_theme(self, value):
        if value not in THEMES:
            raise ValueError('Unknown theme.')
        with self.lock:
            self.store.data['settings']['theme'] = value
            self.store.save()

    @property
    def awake_wanted(self):
        return self.store.data['settings'].get('keepAwake', True) is not False

    def set_awake(self, on):
        with self.lock:
            self.store.data['settings']['keepAwake'] = bool(on)
            self.store.save()
        self.keep_awake.set(bool(on))

    def pages_state(self):
        cached = self.pages_cache
        if cached and time.time() - cached[0] < 8:
            return cached[1]
        try:
            installed, _ = self.local.pages_state(self.device_id)
            state = {'installed': installed, 'agentHere': True}
        except (AgentError, ValueError, KeyError, TypeError):
            state = {'installed': False, 'agentHere': False}
        self.pages_cache = (time.time(), state)
        return state

    def install_pages(self, megadeth_names):
        try:
            titles = self.local.install_pages(self.device_id, megadeth_names,
                                              'Megadeth iPhone' if megadeth_names else 'iPhone')
        except AgentError as e:
            raise ValueError(str(e))
        self.pages_cache = None
        return titles

    # ----- iPhones
    def current_code(self):
        with self.lock:
            now = time.time()
            if self.code is None or now >= self.code_until:
                self.code = '%06d' % secrets.randbelow(1000000)
                self.code_until = now + CODE_LIFETIME
                self.failures = 0
            return self.code, self.code_until

    def connect_phone(self, code, label):
        """Returns (cookie value, None) or (None, why not)."""
        with self.lock:
            now = time.time()
            if now < self.locked_until:
                return None, 'Too many wrong codes. Wait %d seconds, then use the new code on the computer.' % (self.locked_until - now + 1)
            current, _ = self.current_code()
            if not hmac.compare_digest((code or '').encode(), current.encode()):
                self.failures += 1
                if self.failures >= CODE_ATTEMPTS:
                    self.code = None
                    self.locked_until = now + LOCKOUT
                    return None, 'Too many wrong codes. The computer now shows a new one; wait %d seconds.' % LOCKOUT
                return None, 'That code is not right. Check the six digits on the computer.'
            self.code = None  # a code connects one phone
            phone_id = secrets.token_hex(6)
            secret = secrets.token_urlsafe(32)
            self.store.data['phones'][phone_id] = {
                'key': hashlib.sha256(secret.encode()).hexdigest(), 'name': label[:40] or 'iPhone', 'added': int(now), 'seen': int(now),
            }
            self.store.save()
            return phone_id + '.' + secret, None

    def phone_for(self, cookie_header):
        """The phone id for a request's Cookie header, or None."""
        for part in (cookie_header or '').split(';'):
            name, _, value = part.strip().partition('=')
            if name != COOKIE:
                continue
            phone_id, _, secret = value.partition('.')
            with self.lock:
                phone = self.store.data['phones'].get(phone_id)
                if phone and hmac.compare_digest(phone.get('key', ''), hashlib.sha256(secret.encode()).hexdigest()):
                    phone['seen'] = int(time.time())  # kept in memory; written with the next real change
                    return phone_id
        return None

    def remove_phone(self, phone_id):
        with self.lock:
            if self.store.data['phones'].pop(phone_id, None) is not None:
                self.store.save()

    # ----- what the setup page shows
    def addresses(self):
        if self.address:
            return ['http://%s:%d/' % (self.address, self.port)]
        found = []
        name = socket.gethostname()
        if sys.platform == 'darwin' and name and not name.endswith('.local') and '.' not in name:
            name += '.local'
        for target in ('10.255.255.255', '192.168.255.255', '100.100.100.100'):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect((target, 9))  # no packet is sent; this only asks which interface would be used
                ip = s.getsockname()[0]
                if is_private_address(ip) and ip not in found:
                    found.append(ip)
            except OSError:
                pass
            finally:
                s.close()
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = info[4][0]
                if is_private_address(ip) and ip not in found:
                    found.append(ip)
        except OSError:
            pass
        urls = ['http://%s:%d/' % (ip, self.port) for ip in found]
        if name.endswith('.local'):
            urls.append('http://%s:%d/' % (name.lower(), self.port))
        return urls

    def status(self):
        code, until = self.current_code()
        with self.lock:
            summary = None
            if self.agent:
                summary = {'name': self.agent.name, 'check': check_code(self.agent.fingerprint), 'port': self.agent.port}
            phones = [{'id': k, 'name': v.get('name', 'iPhone'), 'added': v.get('added', 0), 'seen': v.get('seen', 0)}
                      for k, v in self.store.data['phones'].items()]
            locked = max(0, int(self.locked_until - time.time()))
        reachable, problem = None, ''
        cached = self.reach_cache
        if self.agent and cached and cached[0] is self.agent and time.time() - cached[1] < 6:
            reachable, problem = cached[2], cached[3]  # the setup page asks every few seconds
        elif self.agent:
            agent = self.agent
            try:
                # no phone headers: this check must not show up in PhoneBox as a phone that is connected
                status, _, _ = agent.request('GET', '/api/state', None, {})
                reachable = status == 200
                if not reachable:
                    problem = ('PhoneBox no longer accepts the saved key (status %d). Unlink, then link again.' % status
                               if status in (401, 403) else 'PhoneBox answered with status %d.' % status)
            except AgentUnavailable as e:
                reachable, problem = False, 'The PhoneBox agent is not answering (%s). Is it running, with Wi-Fi switched on?' % e
            self.reach_cache = (agent, time.time(), reachable, problem)
        urls = self.addresses()
        return {
            'version': VERSION, 'agent': summary, 'reachable': reachable, 'problem': problem, 'phones': phones,
            'code': code, 'codeSeconds': max(0, int(until - time.time())), 'locked': locked,
            'urls': urls, 'qr': qr.svg(urls[0]) if urls else '', 'panel': (self.panel / 'index.html').exists(),
            'theme': self.theme, 'pages': self.pages_state(), 'update': self.updates.state(),
            'autostart': bool(self.autostart and self.autostart.enabled()),
            'keepAwake': {'available': self.keep_awake.available, 'on': self.keep_awake.on},
        }

    def agent_headers(self, phone_id):
        # Every iPhone on this helper is the same device to PhoneBox ("iphone" unless --device says otherwise), so
        # Settings › Phones can give it pages of its own: the ones laid out for a small upright screen.
        return {'X-PhoneBox-App': VERSION, 'X-PhoneBox-Platform': 'ios', 'X-PhoneBox-Model': 'iPhone (Safari)',
                'X-PhoneBox-Device': self.device_id}


# --------------------------------------------------------------------------------------------------- album covers
# The Megadeth theme's album of the day shows the album's cover. Covers are not stored in this project: the helper looks
# each one up in Apple's public iTunes Search API the first time it is asked for, then keeps it in its settings folder.
# The list must match ALBUMS in web/shell/ios-shell.js (same order).
ALBUMS = [
    'Killing Is My Business... and Business Is Good!', "Peace Sells... but Who's Buying?", 'So Far, So Good... So What!',
    'Rust in Peace', 'Countdown to Extinction', 'Youthanasia', 'Cryptic Writings', 'Risk', 'The World Needs a Hero',
    'The System Has Failed', 'United Abominations', 'Endgame', 'Th1rt3en', 'Super Collider', 'Dystopia',
    'The Sick, the Dying... and the Dead!',
]


def _plain(text):
    return re.sub(r'[^a-z0-9]', '', text.lower().replace('\u2019', "'"))


class Covers:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.lock = threading.Lock()
        self.misses = {}  # album number -> time of the last failed lookup, so a missing cover is not asked for constantly

    def get(self, number):
        """The cover of album `number` as (content type, bytes), or None."""
        path = self.folder / ('%02d.jpg' % number)
        if path.exists():
            return 'image/jpeg', path.read_bytes()
        with self.lock:
            if path.exists():
                return 'image/jpeg', path.read_bytes()
            if time.time() - self.misses.get(number, 0) < 600:
                return None
            data = self._fetch(ALBUMS[number])
            if data is None:
                self.misses[number] = time.time()
                return None
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.tmp')
            tmp.write_bytes(data)
            os.replace(str(tmp), str(path))
            return 'image/jpeg', data

    @staticmethod
    def _get(url, limit):
        parts = urlsplit(url)
        if parts.scheme != 'https' or not (parts.hostname == 'itunes.apple.com' or (parts.hostname or '').endswith('.mzstatic.com')):
            return None
        conn = http.client.HTTPSConnection(parts.hostname, timeout=8, context=ssl.create_default_context())
        try:
            conn.request('GET', parts.path + ('?' + parts.query if parts.query else ''), headers={'User-Agent': 'PhoneBoxWeb/' + VERSION})
            reply = conn.getresponse()
            data = reply.read(limit + 1)
            return data if reply.status == 200 and len(data) <= limit else None
        except (OSError, http.client.HTTPException):
            return None
        finally:
            conn.close()

    MEGADETH = 488289  # Megadeth's artist number in Apple's catalogue

    def _catalogue(self):
        """Megadeth's albums from Apple (name, artwork address), from the artist lookup, which is complete where a
        keyword search is not; asked for at most once an hour."""
        if getattr(self, '_list', None) is not None and time.time() - self._list_at < 3600:
            return self._list
        raw = self._get('https://itunes.apple.com/lookup?id=%d&entity=album&limit=200&country=us' % self.MEGADETH, 2 << 20)
        try:
            rows = [r for r in json.loads(raw)['results'] if r.get('wrapperType') == 'collection'] if raw else []
        except (ValueError, KeyError, TypeError):
            rows = []
        self._list = [(r.get('collectionName', ''), r.get('artworkUrl100')) for r in rows if r.get('artworkUrl100')]
        self._list_at = time.time()
        return self._list

    def _fetch(self, album):
        want = _plain(album)
        best = None
        for name, art in self._catalogue():
            plain = _plain(name)
            # the album itself first, then an edition of it ("Dystopia (Bonus Track Version)"), shortest name winning
            score = (3 if plain == want else 2 if plain.startswith(want) else 0, -len(plain))
            if score[0] and (best is None or score > best[0]):
                best = (score, art)
        if best is None:
            return None
        return self._get(best[1].replace('100x100bb', '600x600bb'), 4 << 20)


def agent_path(method, target, has_panel_header):
    """The agent path for a panel request to /agent/..., or None when it must not be forwarded."""
    if method not in ('GET', 'POST') or not target.startswith('/agent/'):
        return None
    if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in target):
        return None
    path, sep, query = target.partition('?')
    path = path[len('/agent'):]
    if len(path) < 2 or '..' in path or '//' in path or '\\' in path:
        return None
    lower = path.lower()
    if '%2e' in lower or '%2f' in lower or '%5c' in lower:
        return None
    if not (has_panel_header or (method == 'GET' and path in READ_ONLY_IMAGES)):
        return None
    return path + (sep + query if sep else '')


# --------------------------------------------------------------------------------------------------- the web server
TEXT_TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
              '.json': 'application/json; charset=utf-8', '.webmanifest': 'application/manifest+json; charset=utf-8',
              '.svg': 'image/svg+xml', '.woff2': 'font/woff2'}


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'PhoneBoxWeb/' + VERSION
    sys_version = ''
    app = None  # set by serve()

    def log_message(self, fmt, *args):
        if self.server.verbose:
            sys.stderr.write('%s %s\n' % (self.address_string(), fmt % args))

    # ----- replies
    def reply(self, status, ctype, body, headers=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(status)
        if ctype:
            self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        if 'Cache-Control' not in (headers or {}):
            self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def reply_json(self, status, value, headers=None):
        self.reply(status, 'application/json; charset=utf-8', json.dumps(value), headers)

    def redirect(self, where):
        self.reply(302, None, b'', {'Location': where})

    def read_body(self, limit):
        if self.headers.get('Transfer-Encoding'):
            self.close_connection = True
            return None
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            length = -1
        if length < 0 or length > limit:
            self.close_connection = True
            return None
        return self.rfile.read(length) if length else b''

    def read_json(self):
        body = self.read_body(8192)
        if body is None:
            return None
        try:
            value = json.loads(body or b'{}')
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    def serve_file(self, path, extra=None):
        try:
            stat = path.stat()
        except OSError:
            return self.reply(404, 'text/plain; charset=utf-8', 'Not found')
        ctype = TEXT_TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        etag = '"%x-%x"' % (int(stat.st_mtime), stat.st_size)
        headers = {'ETag': etag, 'Cache-Control': 'no-cache', **(extra or {})}
        if self.headers.get('If-None-Match') == etag:
            return self.reply(304, None, b'', headers)
        gz = path.suffix in TEXT_TYPES and 'gzip' in (self.headers.get('Accept-Encoding') or '')
        key = (str(path), etag, gz)
        cache = self.app.static_cache
        body = cache.get(key)
        if body is None:
            body = path.read_bytes()
            if gz:
                body = gzip.compress(body, 6)
            cache[key] = body
        if gz:
            headers['Content-Encoding'] = 'gzip'
            headers['Vary'] = 'Accept-Encoding'
        self.reply(200, ctype, body, headers)

    # ----- who is asking
    def is_local(self):
        """The setup pages: only for a browser on this computer, and only when it asked for this computer by name
        (the Host check stops another website from reaching them through a DNS name that points here)."""
        try:
            if not ipaddress.ip_address(self.client_address[0].split('%')[0]).is_loopback:
                return False
        except ValueError:
            return False
        return self.headers.get('Host', '') in ('127.0.0.1:%d' % self.app.port, 'localhost:%d' % self.app.port)

    def same_origin(self):
        origin = self.headers.get('Origin')
        return origin is None or origin == 'http://' + self.headers.get('Host', '')

    # ----- routing
    def do_GET(self):
        self.route()

    def do_HEAD(self):
        self.route()

    def do_POST(self):
        self.route()

    def do_PUT(self):
        self.refuse()

    do_DELETE = do_PATCH = do_OPTIONS = do_PUT

    def refuse(self):
        self.close_connection = True
        self.reply(405, 'text/plain; charset=utf-8', 'Method not allowed')

    def route(self):
        try:
            self.dispatch()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout):
            self.close_connection = True

    def dispatch(self):
        app = self.app
        target = self.path
        path = urlsplit(target).path
        method = self.command

        if path.startswith('/agent/'):
            return self.forward(target)

        if path == '/setup' or path.startswith('/setup/'):
            if not self.is_local():
                self.close_connection = True
                return self.reply(403, 'text/plain; charset=utf-8', 'The setup page only opens on the computer itself.')
            return self.setup_page(path, method)

        if path == '/connect/claim' and method == 'POST':
            if not self.same_origin() or self.headers.get('X-PhoneBox-Web') != '1':
                return self.reply_json(403, {'error': 'Open this page in the browser on the iPhone.'})
            body = self.read_json()
            if body is None:
                return self.reply_json(400, {'error': 'The request was not understood.'})
            cookie, problem = app.connect_phone(str(body.get('code', '')).strip(), str(body.get('name', '')).strip())
            if problem:
                return self.reply_json(403, {'error': problem})
            return self.reply_json(200, {'ok': True}, {
                'Set-Cookie': '%s=%s; Path=/; Max-Age=315360000; HttpOnly; SameSite=Strict' % (COOKIE, cookie)})
        if path == '/connect/forget' and method == 'POST':
            if not self.same_origin() or self.headers.get('X-PhoneBox-Web') != '1':
                return self.reply_json(403, {'error': 'refused'})
            self.read_body(8192)
            phone = app.phone_for(self.headers.get('Cookie'))
            if phone:
                app.remove_phone(phone)
            return self.reply_json(200, {'ok': True}, {'Set-Cookie': '%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict' % COOKIE})

        if method not in ('GET', 'HEAD'):
            return self.refuse()

        if path == '/connect':
            return self.serve_file(app.pages / 'connect.html')
        if path == '/pbw/config.js':
            # what the iPhone's pages need to know before they draw: the default look (no secrets)
            config = {'defaultTheme': app.theme, 'version': VERSION}
            return self.reply(200, 'text/javascript; charset=utf-8', 'window.__PBW = %s;\n' % json.dumps(config))
        if path == '/pbw/cover':
            # album covers for the Megadeth theme: only for a connected iPhone (or this computer)
            if not self.is_local() and app.phone_for(self.headers.get('Cookie')) is None:
                return self.reply(401, 'text/plain; charset=utf-8', 'Not connected')
            query = dict(parse_qsl(urlsplit(target).query))
            number = query.get('n', '')
            if not number.isdigit() or not 0 <= int(number) < len(ALBUMS):
                return self.reply(404, 'text/plain; charset=utf-8', 'Not found')
            found = app.covers.get(int(number))
            if found is None:
                return self.reply(404, 'text/plain; charset=utf-8', 'No cover')
            return self.reply(200, found[0], found[1], {'Cache-Control': 'private, max-age=2592000'})
        if path == '/connect/state':
            return self.reply_json(200, {'connected': app.phone_for(self.headers.get('Cookie')) is not None,
                                         'computer': app.agent.name if app.agent else None})
        if path in ('/', '/index.html'):
            if self.is_local():
                return self.redirect('/setup')
            if app.phone_for(self.headers.get('Cookie')) is None:
                return self.redirect('/connect')
            # the panel frames its own sandboxed widgets; nothing else may frame the panel
            return self.serve_file(app.panel / 'index.html', {'X-Frame-Options': 'SAMEORIGIN'})

        # the panel's own files: public code, served to anyone on the network (iOS fetches the icon without the cookie)
        rel = unquote(path).lstrip('/')
        if not re.fullmatch(r'(widgets/)?[A-Za-z0-9_.-]+', rel) or '..' in rel:
            return self.reply(404, 'text/plain; charset=utf-8', 'Not found')
        self.serve_file(app.panel / rel)

    def setup_page(self, path, method):
        app = self.app
        if method in ('GET', 'HEAD'):
            if path == '/setup':
                return self.serve_file(app.pages / 'setup.html', {'X-Frame-Options': 'DENY'})
            if path == '/setup/status':
                return self.reply_json(200, app.status())
            return self.reply(404, 'text/plain; charset=utf-8', 'Not found')
        # a change: only from the setup page itself (a custom header cannot be sent by another site's form)
        if not self.same_origin() or self.headers.get('X-PhoneBox-Setup') != '1':
            return self.reply_json(403, {'error': 'refused'})
        body = self.read_json()
        if body is None:
            return self.reply_json(400, {'error': 'The request was not understood.'})
        if path == '/setup/pair':
            try:
                record = app.pair_agent(str(body.get('link', '')))
            except ValueError as e:
                return self.reply_json(400, {'error': str(e)})
            return self.reply_json(200, {'ok': True, 'name': record['name']})
        if path == '/setup/auto-link':
            try:
                record = app.auto_link()
            except ValueError as e:
                return self.reply_json(400, {'error': str(e)})
            return self.reply_json(200, {'ok': True, 'name': record['name']})
        if path == '/setup/pages':
            try:
                titles = app.install_pages(bool(body.get('megadeth')))
            except ValueError as e:
                return self.reply_json(400, {'error': str(e)})
            return self.reply_json(200, {'ok': True, 'titles': titles})
        if path == '/setup/theme':
            try:
                app.set_theme(str(body.get('theme', '')))
            except ValueError as e:
                return self.reply_json(400, {'error': str(e)})
            return self.reply_json(200, {'ok': True})
        if path == '/setup/autostart':
            if not app.autostart:
                return self.reply_json(400, {'error': 'Not available here.'})
            # this helper is the one answering: change the login item only, do not restart through it
            message = app.autostart.enable(now=False) if body.get('on') else app.autostart.disable(now=False)
            return self.reply_json(200, {'ok': True, 'message': message})
        if path == '/setup/keep-awake':
            app.set_awake(bool(body.get('on')))
            return self.reply_json(200, {'ok': True})
        if path == '/setup/unpair':
            app.unpair_agent()
            return self.reply_json(200, {'ok': True})
        if path == '/setup/phones/remove':
            app.remove_phone(str(body.get('id', '')))
            return self.reply_json(200, {'ok': True})
        if path == '/setup/code/new':
            with app.lock:
                app.code = None
            return self.reply_json(200, {'ok': True})
        self.reply(404, 'text/plain; charset=utf-8', 'Not found')

    def forward(self, target):
        """/agent/... from the panel on a connected iPhone, passed on to the PhoneBox agent."""
        app = self.app
        method = self.command
        if method == 'HEAD':
            return self.refuse()
        phone = app.phone_for(self.headers.get('Cookie'))
        if phone is None:
            self.read_body(MAX_REQUEST_BODY)
            return self.reply_json(401, {'error': 'this iPhone is not connected'}, {'X-PhoneBox-Web': 'connect'})
        if not self.same_origin():
            self.read_body(MAX_REQUEST_BODY)
            return self.reply_json(403, {'error': 'refused'})
        path = agent_path(method, target, self.headers.get('X-PhoneBox-Panel') is not None)
        body = self.read_body(MAX_REQUEST_BODY) if method == 'POST' else b''
        if path is None or body is None:
            return self.reply_json(403, {'error': 'refused'})
        agent = app.agent
        if agent is None:
            return self.reply_json(503, {'error': 'the helper is not paired with PhoneBox yet'})
        headers = app.agent_headers(phone)
        for name in ('Content-Type', 'Accept'):
            if self.headers.get(name):
                headers[name] = self.headers[name]
        try:
            status, ctype, data = agent.request(method, path, body if method == 'POST' else None, headers)
        except AgentUnavailable:
            return self.reply_json(502, {'error': 'the PhoneBox agent is not answering'})
        self.reply(status, ctype, data)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # an iPhone that locks, sleeps or leaves the Wi-Fi drops its connections: normal, not worth a traceback
        if isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError)):
            return
        super().handle_error(request, client_address)
    allow_reuse_address = True
    request_queue_size = 64
    verbose = False


def serve(app, bind, verbose=False):
    Handler.app = app
    server = Server((bind, app.port), Handler)
    server.verbose = verbose
    return server


def main():
    parser = argparse.ArgumentParser(description='Serves the PhoneBox panel to an iPhone\'s Safari.')
    parser.add_argument('--port', type=int, default=DEFAULT_PORT, help='port to listen on (default %d)' % DEFAULT_PORT)
    parser.add_argument('--bind', default='0.0.0.0', help='address to listen on (default: every interface)')
    parser.add_argument('--address', default=None, help='the address the iPhone should open, if the helper shows the wrong one')
    parser.add_argument('--device', default=DEFAULT_DEVICE,
                        help='the device name PhoneBox sees, for pages of its own (default "%s")' % DEFAULT_DEVICE)
    parser.add_argument('--config', default=None, help='settings file (default: in your user profile)')
    parser.add_argument('--panel', default=str(HERE.parent / 'panel'), help='the built panel directory')
    parser.add_argument('--pair', metavar='LINK', help='pair with the PhoneBox agent using this pairing link, then run')
    parser.add_argument('--no-browser', action='store_true', help='do not open the setup page')
    parser.add_argument('--verbose', action='store_true', help='log every request')
    parser.add_argument('--log', metavar='FILE', help='write output to FILE (kept under 1 MB; the previous one is FILE.1)')
    parser.add_argument('--theme', choices=THEMES, help='the iPhone\'s default look (saved; each iPhone can change it)')
    parser.add_argument('--autostart', choices=('on', 'off'), help='start the helper when you log in (or stop that), then exit')
    args = parser.parse_args()

    if args.log:
        rotate_log(args.log)
    config_path = Path(args.config or default_config_path())
    if args.autostart:
        log = args.log or str(default_log_path())
        starter = Autostart(Path(__file__), log=log)
        print(starter.enable() if args.autostart == 'on' else starter.disable())
        return 0

    store = Store(config_path)
    app = App(store, args.panel, args.port)
    app.autostart = Autostart(Path(__file__), log=args.log or str(default_log_path()))
    if args.theme:
        app.set_theme(args.theme)
    if not re.fullmatch(r'[A-Za-z0-9]{1,32}', args.device):
        print('--device takes letters and digits only, up to 32.', file=sys.stderr)
        return 1
    app.device_id = args.device
    if args.address:
        if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', args.address):
            print('--address takes a host name or an IP address, without http:// or a port.', file=sys.stderr)
            return 1
        app.address = args.address
    if not (app.panel / 'index.html').exists():
        print('The panel is missing at %s. See the README (tools/build.mjs builds it).' % app.panel, file=sys.stderr)
        return 1
    if args.pair:
        try:
            record = app.pair_agent(args.pair)
            print('Paired with %s (check code %s).' % (record['name'], check_code(record['fingerprint'])))
        except ValueError as e:
            print('Pairing failed: %s' % e, file=sys.stderr)
            return 1
    try:
        server = serve(app, args.bind, args.verbose)
    except OSError as e:
        print('Could not listen on port %d (%s). Is the helper already running? Try --port.' % (args.port, e), file=sys.stderr)
        return 1

    app.keep_awake.set(app.awake_wanted)
    setup_url = 'http://127.0.0.1:%d/setup' % args.port
    urls = app.addresses()
    print('PhoneBox Web helper %s' % VERSION)
    print('  Setup page (this computer):  %s' % setup_url)
    if app.agent:
        print('  Paired with:                 %s' % app.agent.name)
    else:
        print('  Not paired with PhoneBox yet: open the setup page.')
    if urls:
        print('  On the iPhone, open:         %s' % urls[0])
        for url in urls[1:]:
            print('                         or:   %s' % url)
        if sys.stdout.isatty():
            try:
                print('\n' + qr.terminal(urls[0]) + '\n')
            except (ValueError, UnicodeEncodeError):
                pass
    else:
        print('  No home-network address found. Is this computer on Wi-Fi? (--address sets it by hand.)')
    print('  The six-digit code for the iPhone is on the setup page. Stop with Ctrl+C.')
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(setup_url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
        store.save()
    return 0


if __name__ == '__main__':
    sys.exit(main())
