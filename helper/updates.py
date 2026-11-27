"""Whether a newer PhoneBox Web release exists on GitHub. Asked at most twice a day; only the release's version number
and address are read, and nothing about this computer is sent (a plain request to GitHub's public API)."""
import http.client
import json
import re
import ssl
import threading
import time

REPO = 'devii69493/PhoneBox-for-IOS'
RELEASES = 'https://github.com/%s/releases/latest' % REPO


def _numbers(version):
    m = re.match(r'^v?(\d+)\.(\d+)\.(\d+)', version or '')
    return tuple(int(x) for x in m.groups()) if m else None


def newer(latest, current):
    a, b = _numbers(latest), _numbers(current)
    return bool(a and b and a > b)


class UpdateCheck:
    def __init__(self, current, every=12 * 3600, fetch=None):
        self.current = current
        self.every = every
        self.fetch = fetch or self._fetch
        self.lock = threading.Lock()
        self.checked = 0.0
        self.latest = None

    def _fetch(self):
        conn = http.client.HTTPSConnection('api.github.com', timeout=6, context=ssl.create_default_context())
        try:
            conn.request('GET', '/repos/%s/releases/latest' % REPO,
                         headers={'User-Agent': 'PhoneBoxWeb', 'Accept': 'application/vnd.github+json'})
            reply = conn.getresponse()
            data = reply.read(1 << 20)
            if reply.status != 200:
                return None
            return json.loads(data).get('tag_name')
        except (OSError, ValueError, http.client.HTTPException):
            return None
        finally:
            conn.close()

    def state(self):
        """{'latest': 'v1.2.0' or None, 'available': bool, 'url': ...}. Refreshes in the background when stale."""
        with self.lock:
            stale = time.time() - self.checked > self.every
            if stale:
                self.checked = time.time()
        if stale:
            threading.Thread(target=self._refresh, daemon=True).start()
        return {'latest': self.latest, 'available': newer(self.latest, self.current), 'url': RELEASES}

    def _refresh(self):
        tag = self.fetch()
        if tag:
            self.latest = tag
