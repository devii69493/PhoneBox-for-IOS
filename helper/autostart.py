"""Starting the helper when you log in, on macOS, Linux and Windows.

    macOS    a launchd agent:        ~/Library/LaunchAgents/net.phonebox-web.helper.plist (restarted if it stops)
    Linux    a systemd user service: ~/.config/systemd/user/phonebox-web.service (restarted if it stops);
             without systemd, an XDG autostart entry: ~/.config/autostart/phonebox-web.desktop
    Windows  a script in the Startup folder that starts the helper without a console window:
             %APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup\\PhoneBox Web.vbs

Each takes `home` (and `env` on Windows) so the tests can point it at a temporary folder; `run` is replaced in the
tests too, so nothing is started there.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

LABEL = 'net.phonebox-web.helper'
UNIT = 'phonebox-web.service'


def _system():
    if sys.platform == 'darwin':
        return 'mac'
    if os.name == 'nt':
        return 'windows'
    return 'linux'


def _uid():
    return str(os.getuid()) if hasattr(os, 'getuid') else '0'


def _run(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=20).returncode
    except (OSError, subprocess.SubprocessError):
        return -1


class Autostart:
    def __init__(self, script, python=None, log=None, system=None, home=None, env=None, run=_run):
        self.script = str(Path(script).resolve())
        self.workdir = str(Path(self.script).parent.parent)
        self.python = python or sys.executable
        self.log = log
        self.system = system or _system()
        self.home = Path(home or Path.home())
        self.env = env if env is not None else os.environ
        self.run = run

    # ----------------------------------------------------------------------------------------- where
    def path(self):
        if self.system == 'mac':
            return self.home / 'Library' / 'LaunchAgents' / (LABEL + '.plist')
        if self.system == 'windows':
            appdata = Path(self.env.get('APPDATA') or self.home / 'AppData' / 'Roaming')
            return appdata / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / 'Startup' / 'PhoneBox Web.vbs'
        if self._systemd():
            return self.home / '.config' / 'systemd' / 'user' / UNIT
        return self.home / '.config' / 'autostart' / 'phonebox-web.desktop'

    def _systemd(self):
        return self.system == 'linux' and shutil.which('systemctl') is not None and self.run(['systemctl', '--user', 'show-environment']) == 0

    def enabled(self):
        return self.path().exists()

    def _args(self):
        args = [self.python, self.script, '--no-browser']
        if self.log:
            args += ['--log', self.log]
        return args

    # ----------------------------------------------------------------------------------------- on / off
    def enable(self, now=True):
        """Writes the login item and, with `now`, starts the helper through it (the installer). Without `now` (the
        setup page, served by a helper that is already running) it only takes effect at the next login. Returns a
        sentence for the person."""
        path = self.path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if not now:
            path.write_text({'mac': self._plist, 'windows': self._vbs}.get(self.system, self._unit if path.suffix == '.service' else self._desktop)(),
                            encoding='utf-8')
            if path.suffix == '.service':
                self.run(['systemctl', '--user', 'daemon-reload'])
                self.run(['systemctl', '--user', 'enable', UNIT])
            return 'PhoneBox Web will start when you log in.'
        if self.system == 'mac':
            path.write_text(self._plist(), encoding='utf-8')
            uid = _uid()
            self.run(['launchctl', 'bootout', 'gui/%s/%s' % (uid, LABEL)])
            if self.run(['launchctl', 'bootstrap', 'gui/' + uid, str(path)]) != 0:
                self.run(['launchctl', 'load', str(path)])
        elif self.system == 'windows':
            path.write_text(self._vbs(), encoding='utf-8')
            self.run(['wscript.exe', str(path)])
        elif path.suffix == '.service':
            path.write_text(self._unit(), encoding='utf-8')
            self.run(['systemctl', '--user', 'daemon-reload'])
            self.run(['systemctl', '--user', 'enable', '--now', UNIT])
            self.run(['systemctl', '--user', 'restart', UNIT])
        else:
            path.write_text(self._desktop(), encoding='utf-8')
        return 'PhoneBox Web now starts when you log in.'

    def disable(self, now=True):
        """Removes the login item; with `now` it also stops a helper that the login item started."""
        path = self.path()
        if not now:
            if path.suffix == '.service':
                self.run(['systemctl', '--user', 'disable', UNIT])
            if path.exists():
                path.unlink()
            return 'PhoneBox Web will no longer start when you log in (it keeps running until then).'
        if self.system == 'mac':
            self.run(['launchctl', 'bootout', 'gui/%s/%s' % (_uid(), LABEL)])
        elif path.suffix == '.service':
            self.run(['systemctl', '--user', 'disable', '--now', UNIT])
        if path.exists():
            path.unlink()
        if path.suffix == '.service':
            self.run(['systemctl', '--user', 'daemon-reload'])
        return 'PhoneBox Web no longer starts when you log in.'

    # ----------------------------------------------------------------------------------------- the files
    def _plist(self):
        items = ''.join('\n    <string>%s</string>' % escape(a) for a in self._args())
        return """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>%s</string>
  <key>ProgramArguments</key>
  <array>%s
  </array>
  <key>WorkingDirectory</key><string>%s</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string>%s</string>
</dict>
</plist>
""" % (LABEL, items, escape(self.workdir), escape(self.log or '/dev/null'))

    def _unit(self):
        quote = lambda a: '"%s"' % a.replace('\\', '\\\\').replace('"', '\\"')
        return """[Unit]
Description=PhoneBox Web helper (the PhoneBox panel for an iPhone)
After=network-online.target

[Service]
ExecStart=%s
WorkingDirectory=%s
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
""" % (' '.join(quote(a) for a in self._args()), self.workdir)

    def _desktop(self):
        quote = lambda a: '"%s"' % a.replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$')
        return """[Desktop Entry]
Type=Application
Name=PhoneBox Web
Comment=The PhoneBox panel for an iPhone
Exec=%s
Terminal=false
X-GNOME-Autostart-enabled=true
""" % ' '.join(quote(a) for a in self._args())

    def _vbs(self):
        # pythonw.exe runs without a console window; the doubled quotes are VBScript's escaping
        python = self.python
        if python.lower().endswith('python.exe'):
            windowless = python[:-len('python.exe')] + 'pythonw.exe'
            if os.path.exists(windowless):
                python = windowless
        line = ' '.join('""%s""' % a.replace('"', '') for a in [python] + self._args()[1:])
        return ('\' Starts the PhoneBox Web helper at login, without a window. Delete this file to stop that.\r\n'
                'CreateObject("WScript.Shell").Run "%s", 0, False\r\n' % line)
