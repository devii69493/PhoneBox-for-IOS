"""Talking to the PhoneBox agent's local settings API (http://127.0.0.1:8765, this computer only), for the setup page's
one-click steps: switch on Wi-Fi pairing and link the helper, and create the iPhone's own pages.

The agent's settings page does the same through the same API; nothing here is hidden from it. Every change to the
settings is preceded by a backup of the settings as they were, in the helper's settings folder.
"""
import copy
import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_PORT = 8765
PAGE_PREFIX = 'iph-'


class AgentError(Exception):
    """A problem worth showing on the setup page as it is."""


class LocalAgent:
    def __init__(self, port=DEFAULT_PORT, backups=None):
        self.base = 'http://127.0.0.1:%d' % port
        self.backups = backups

    def _call(self, method, path, body=None, headers=None, timeout=10):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method,
                                         headers={'Content-Type': 'application/json', **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as reply:
                return reply.status, dict(reply.headers), reply.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), e.read()
        except OSError:
            raise AgentError('PhoneBox is not running on this computer (nothing answers at %s). Start it, then try again.'
                             % self.base)

    def running(self):
        try:
            return self._call('GET', '/api/info', timeout=3)[0] == 200
        except AgentError:
            return False

    def settings(self):
        status, headers, body = self._call('GET', '/api/settings')
        if status != 200:
            raise AgentError('PhoneBox did not hand over its settings (status %d).' % status)
        version = next((v for k, v in headers.items() if k.lower() == 'x-config-version'), None)
        return version, json.loads(body)

    def save(self, version, config, reason):
        self._backup(reason)
        status, _, body = self._call('PUT', '/api/settings', config, {'X-Config-Version': version} if version else {})
        if status != 200:
            try:
                why = json.loads(body).get('error')
            except (ValueError, AttributeError):
                why = None
            raise AgentError(why or 'PhoneBox refused the change (status %d).' % status)

    def _backup(self, reason):
        if not self.backups:
            return
        _, current = self.settings()
        os.makedirs(self.backups, exist_ok=True)
        path = os.path.join(self.backups, 'phonebox-settings-before-%s-%s.json' % (reason, time.strftime('%Y%m%d-%H%M%S')))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(current, f, indent=1)

    # ----------------------------------------------------------------------------------------- Wi-Fi pairing
    def pairing_link(self, wait=40):
        """Switches on PhoneBox's Wi-Fi listener if it is off (saving and restarting the agent), then starts a pairing
        and returns its link, which the helper claims at once."""
        version, config = self.settings()
        lan = config.get('lan') or {}
        if not lan.get('enabled'):
            config['lan'] = {**lan, 'enabled': True}
            self.save(version, config, 'wifi')
        answer = self._pair_start()
        if not answer.get('enabled'):
            # turned on but not yet listening: the agent applies it on a restart
            self._call('POST', '/api/restart')
            deadline = time.time() + wait
            time.sleep(1.5)
            while time.time() < deadline and not self.running():
                time.sleep(1)
            answer = self._pair_start()
        if not answer.get('enabled') or not answer.get('link'):
            raise AgentError('PhoneBox did not open its Wi-Fi pairing. In its settings, check General › Wi-Fi & Tailscale.')
        return answer['link']

    def _pair_start(self):
        status, _, body = self._call('POST', '/api/pair/start')
        if status != 200:
            raise AgentError('PhoneBox did not start a pairing (status %d).' % status)
        return json.loads(body)

    # ----------------------------------------------------------------------------------------- iPhone pages
    def pages_state(self, device):
        """(installed, profile name) for the device's page set."""
        _, config = self.settings()
        profile = next((p for p in config.get('phones') or [] if p.get('id') == device), None)
        ids = {p.get('id') for p in config.get('pages') or []}
        installed = bool(profile and profile.get('pages') and all(i in ids for i in profile['pages']))
        return installed, (profile or {}).get('name')

    def install_pages(self, device, megadeth_names=False, device_name='iPhone'):
        """Adds (or refreshes) the iPhone's pages and gives the device exactly those. Other pages are not touched.
        Returns the page titles."""
        version, config = self.settings()
        pages = iphone_pages(config, megadeth_names)
        ids = {p['id'] for p in pages}
        config['pages'] = [p for p in config.get('pages') or [] if p.get('id') not in ids] + pages
        phones = [p for p in config.get('phones') or [] if p.get('id') != device]
        phones.append({'id': device, 'name': device_name, 'pages': [p['id'] for p in pages], 'homePage': pages[0]['id']})
        config['phones'] = phones
        self.save(version, config, 'iphone-pages')
        return [p['title'] for p in pages]

    def remove_pages(self, device):
        version, config = self.settings()
        config['pages'] = [p for p in config.get('pages') or [] if not str(p.get('id', '')).startswith(PAGE_PREFIX)]
        config['phones'] = [p for p in config.get('phones') or [] if p.get('id') != device]
        self.save(version, config, 'remove-iphone-pages')


# Page names: plain, or Megadeth song titles for the fan theme.
TITLES = {
    'home': ('Home', 'Peace Sells'),
    'system': ('System', 'Symphony of Destruction'),
    'music': ('Music', 'Rust in Peace'),
    'ai': ('AI', 'Hangar 18'),
    'focus': ('Focus', 'Holy Wars'),
    'controls': ('Controls', 'Sweating Bullets'),
}


def _w(wid, kind, x, y, w, h, options=None):
    widget = {'id': wid, 'type': kind, 'x': x, 'y': y, 'w': w, 'h': h}
    if options is not None:
        widget['options'] = options
    return widget


def iphone_pages(config, megadeth_names=False):
    """Six pages drawn on PhoneBox's 12 x 6 grid so that, upright, they pack into the iPhone's 6 columns as 12 full
    rows: nothing cramped, nothing half empty. Sideways they are the usual landscape pages."""
    title = lambda key: TITLES[key][1 if megadeth_names else 0]
    # the AI quota card keeps the user's own settings where the default AI page has them, without Codex
    quota_options = next((copy.deepcopy(w.get('options') or {}) for p in config.get('pages') or [] for w in p.get('widgets') or []
                          if w.get('type') == 'quotas'), {})
    providers = [p for p in quota_options.get('providers') or ['claude', 'codex', 'antigravity', 'grok'] if p != 'codex'] or ['claude']
    quota_options.update({'providers': providers, 'pageSize': 1})
    clock = lambda status: {'status': status, 'weather': status, 'providers': providers}
    p = PAGE_PREFIX
    return [
        {'id': p + 'home', 'title': title('home'), 'icon': 'house', 'enabled': True, 'widgets': [
            _w('clock', 'clock', 0, 0, 6, 3, clock(True)), _w('media', 'media', 6, 0, 6, 3),
            _w('cpu', 'stat', 0, 3, 3, 3, {'metric': 'cpu'}), _w('gpu', 'stat', 3, 3, 3, 3, {'metric': 'gpu'}),
            _w('ram', 'stat', 6, 3, 3, 3, {'metric': 'ram'}), _w('net', 'stat', 9, 3, 3, 3, {'metric': 'net'})]},
        {'id': p + 'system', 'title': title('system'), 'icon': 'thermometer', 'enabled': True, 'widgets': [
            _w('cpu', 'chart', 0, 0, 6, 3, {'metrics': ['cpu']}), _w('gpu', 'chart', 6, 0, 6, 3, {'metrics': ['gpu']}),
            _w('meters', 'meters', 0, 3, 6, 3), _w('net', 'chart', 6, 3, 6, 3, {'metrics': ['down', 'up']})]},
        # music: now playing, what's next (Spotify), a sleep timer, shuffle and repeat
        {'id': p + 'music', 'title': title('music'), 'icon': 'music', 'enabled': True, 'widgets': [
            _w('media', 'media', 0, 0, 6, 4), _w('queue', 'media-queue', 6, 0, 6, 3, {'covers': True, 'title': 'Up next'}),
            _w('modes', 'media-modes', 6, 3, 6, 3, {'title': 'Shuffle & repeat'}),
            _w('sleep', 'media-sleep', 0, 4, 6, 2, {'minutes': 30, 'title': 'Sleep timer'})]},
        {'id': p + 'ai', 'title': title('ai'), 'icon': 'bot', 'enabled': True, 'widgets': [
            _w('quotas', 'quotas', 0, 0, 6, 6, quota_options), _w('sessions', 'sessions', 6, 0, 6, 6)]},
        {'id': p + 'focus', 'title': title('focus'), 'icon': 'target', 'enabled': True, 'widgets': [
            _w('pomodoro', 'pomodoro', 0, 0, 6, 6), _w('note', 'note', 6, 0, 6, 4, {'text': 'Today:\n• \n• \n• '}),
            _w('clock', 'clock', 6, 4, 6, 2, clock(False))]},
        {'id': p + 'controls', 'title': title('controls'), 'icon': 'keyboard', 'enabled': True, 'widgets': [
            _w('shortcuts', 'shortcuts', 0, 0, 6, 6, {'columns': 3}), _w('topprocs', 'topprocs', 6, 0, 6, 6)]},
    ]
