"""A stand-in for the PhoneBox agent's Wi-Fi port, for the helper's tests: TLS with a self-signed certificate, a
one-time pairing code, a phone key, and the same refusals (an Origin header, a wrong key, a path off the list)."""
import hashlib
import json
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def make_certificate(folder, name='agent'):
    key, cert = Path(folder) / (name + '.key'), Path(folder) / (name + '.crt')
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key), '-out', str(cert),
                    '-days', '2', '-subj', '/CN=PhoneBox test'], check=True, capture_output=True)
    der = ssl.PEM_cert_to_DER_cert(cert.read_text())
    return str(cert), str(key), hashlib.sha256(der).hexdigest()


class FakeAgent:
    def __init__(self, cert, key, fingerprint, replies=None):
        self.fingerprint = fingerprint
        self.token = 'phone-key-0123456789abcdef'
        self.code = 'ONETIMECODE0123456789'
        self.requests = []          # (method, path, headers dict, body)
        self.replies = replies or {}
        self.lock = threading.Lock()
        agent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def send(self, status, body, ctype='application/json'):
                if not isinstance(body, bytes):
                    body = json.dumps(body).encode()
                self.send_response(status)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def handle_any(self):
                body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
                with agent.lock:
                    agent.requests.append((self.command, self.path, dict(self.headers.items()), body))
                path = self.path.split('?')[0]
                if self.headers.get('Origin'):
                    return self.send(403, {})
                if self.command == 'POST' and path == '/api/pair/claim':
                    try:
                        code = json.loads(body).get('code')
                    except ValueError:
                        code = None
                    with agent.lock:
                        ok = code == agent.code
                        if ok:
                            agent.code = None  # works once
                    if not ok:
                        return self.send(403, {})
                    return self.send(200, {'token': agent.token, 'fingerprint': agent.fingerprint,
                                           'port': self.server.server_address[1], 'hosts': ['192.168.1.20']})
                if self.headers.get('Authorization') != 'Bearer ' + agent.token:
                    return self.send(403, {})
                if not path.startswith('/api/') or path.startswith('/api/settings'):
                    return self.send(403, {})
                if path in agent.replies:
                    ctype, data = agent.replies[path]
                    return self.send(200, data, ctype)
                if path == '/api/art':
                    return self.send(200, b'\x89PNG fake', 'image/png')
                if path == '/api/echo':
                    return self.send(200, {'method': self.command, 'body': body.decode(), 'query': self.path.partition('?')[2]})
                if path == '/api/state':
                    return self.send(200, {'ok': True})
                self.send(404, {})

            do_GET = do_POST = handle_any

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.handle_error = lambda request, address: None  # a refused certificate ends as a dropped connection
        self.server.daemon_threads = True
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def link(self, fingerprint=None, code=None, hosts='192.168.1.20'):
        return ('https://ersinkoc.github.io/phonebox/pair/#v=1&fp=%s&port=%d&c=%s&h=%s&pc=Test%%20Mac'
                % (fingerprint or self.fingerprint, self.port, code or self.code, hosts))

    def seen(self, path):
        with self.lock:
            return [r for r in self.requests if r[1].split('?')[0] == path]

    def close(self):
        self.server.shutdown()
        self.server.server_close()
