"""
tv_install.py: install or update the Mode Helper app (com.keith.tvdash) on the LG TV, from Pythonista.

Just run it. It gets the newest version of the app from GitHub (keithmur82/LG,
tv-app/), checks what the TV has, and installs only when there's something
newer. There is nothing to download by hand, and this script never needs
replacing: it updates itself from GitHub too, then carries on.

It also makes sure the app's background helper is running (it switches the TV
to the dashboard when the mode changes). The helper survives the TV being
turned off, but not a full restart: after one, just run this again. It starts
the helper quietly, without leaving what's on screen.

First run only: it asks for the TV's IP and the Developer Mode passphrase, and
Key Server must be ON in the Developer Mode app so it can fetch the TV's key.
It saves all three next to this script (tv_settings.json, webos_rsa), so later
runs ask nothing. If the TV's IP changes, it asks again.

Every run also resets the Developer Mode timer.
"""

import glob
import io
import json
import os
import re
import socket
import time
import urllib.request

import paramiko

APP_ID = 'com.keith.tvdash'
SERVICE = 'com.keith.tvdash.service'
LATEST_URL = 'https://raw.githubusercontent.com/keithmur82/LG/main/tv-app/'
FORCE = False       # True reinstalls even when the TV already has the newest version

SSH_PORT = 9922
KEY_URL = 'http://{}:9991/webos_rsa'
TEMP_DIR = '/media/developer/temp'
LUNA = '/usr/bin/luna-send-pub'
INSTALLED_INFO = '/media/developer/apps/usr/palm/applications/{}/appinfo.json'
RENEW_URL = 'https://developer.lge.com/secure/ResetDevModeSession.dev?sessionToken={}'

HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILES = ('webos_rsa', 'webos_rsa.txt')
SETTINGS_FILE = os.path.join(HERE, 'tv_settings.json')
DEFAULT_IP = '192.168.0.18'          # the TV's wired address (Ethernet since Dec 3, 2026)


# ---------- small helpers (work in Pythonista and on a desktop) ----------
def ask(prompt, default=''):
    try:
        import console
        return console.input_alert(prompt, '', default).strip()
    except ImportError:
        val = input('{} [{}]: '.format(prompt, default)).strip()
        return val or default
    except KeyboardInterrupt:   # Pythonista's Cancel button
        return ''


def say(msg):
    print(msg)


def to_clipboard(text):
    try:
        import clipboard
        clipboard.set(text)
        return True
    except ImportError:
        return False


def load_settings():
    try:
        with open(SETTINGS_FILE) as f:
            return json.load(f)
    except (IOError, ValueError):
        return {}


def save_settings(s):
    with open(SETTINGS_FILE, 'w') as f:
        json.dump(s, f, indent=2)


def vtuple(v):
    return tuple(int(n) for n in re.findall(r'\d+', str(v or ''))[:3]) or (0,)


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={'Cache-Control': 'no-cache'})
    return urllib.request.urlopen(req, timeout=timeout).read()


def parse_json(text):
    try:
        return json.loads(text[text.index('{'):])
    except ValueError:
        return {}


# ---------- keeping this script current ----------
def self_update():
    """If GitHub has a newer tv_install.py, save it over this file and run that instead. True if it did."""
    if os.environ.get('TV_INSTALL_FRESH'):
        return False
    me = os.path.abspath(__file__)
    try:
        new = fetch(LATEST_URL + 'tv_install.py?t={}'.format(int(time.time())), timeout=20).decode('utf-8')
        with open(me, encoding='utf-8') as f:
            old = f.read()
        if new == old or 'def main(' not in new:
            return False
        compile(new, me, 'exec')            # never swap in something that won't run
    except Exception:
        return False
    with open(me, 'w', encoding='utf-8') as f:
        f.write(new)
    say('Updated this script from GitHub.')
    import runpy
    os.environ['TV_INSTALL_FRESH'] = '1'
    try:
        runpy.run_path(me, run_name='__main__')
    finally:
        os.environ.pop('TV_INSTALL_FRESH', None)   # Pythonista keeps this between runs
    return True


# ---------- the newest app package ----------
def newest_package():
    """(version, filename, bytes): from GitHub, or else the newest .ipk next to this script."""
    try:
        bust = '?t={}'.format(int(time.time()))
        info = json.loads(fetch(LATEST_URL + 'latest.json' + bust).decode())
        data = fetch(LATEST_URL + info['ipk'] + bust, timeout=120)
        return info['version'], info['ipk'], data, 'GitHub'
    except Exception as e:
        local = sorted(glob.glob(os.path.join(HERE, '*.ipk')), key=os.path.getmtime)
        if not local:
            raise RuntimeError('could not reach GitHub ({})'.format(e))
        name = os.path.basename(local[-1])
        m = re.search(r'_(\d+\.\d+\.\d+)_', name)
        with open(local[-1], 'rb') as f:
            return (m.group(1) if m else '0'), name, f.read(), 'this folder (GitHub unreachable)'


# ---------- talking to the TV ----------
def run(client, cmd, data=None, timeout=60):
    """Run a command on the TV. Optionally stream `data` to its stdin. Returns (code, stdout, stderr)."""
    chan = client.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    if data is not None:
        sent = 0
        while sent < len(data):
            sent += chan.send(data[sent:sent + 32768])
        chan.shutdown_write()
    out, err = b'', b''
    while True:
        if chan.recv_ready():
            out += chan.recv(65536)
        if chan.recv_stderr_ready():
            err += chan.recv_stderr(65536)
        if chan.exit_status_ready() and not chan.recv_ready() and not chan.recv_stderr_ready():
            break
        time.sleep(0.05)
    code = chan.recv_exit_status()
    chan.close()
    return code, out.decode('utf-8', 'replace'), err.decode('utf-8', 'replace')


def luna_install(client, ipk_remote, timeout=180):
    """Ask the TV to install the uploaded package and wait for a final state."""
    param = json.dumps({'id': APP_ID, 'ipkUrl': ipk_remote, 'subscribe': True})
    cmd = "{} -i luna://com.webos.appInstallService/dev/install '{}'".format(LUNA, param)
    chan = client.get_transport().open_session()
    chan.settimeout(5)
    chan.exec_command(cmd)
    buf, last_state, deadline = '', '', time.time() + timeout
    try:
        while time.time() < deadline:
            try:
                chunk = chan.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf += chunk.decode('utf-8', 'replace')
            while '\n' in buf:
                line, buf = buf.split('\n', 1)
                line = line.strip()
                if not line.startswith('{'):
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get('returnValue') is False:
                    return False, msg.get('errorText') or line
                details = msg.get('details') or {}
                state = str(details.get('state', ''))
                if state and state != last_state:
                    say('   ' + state)
                    last_state = state
                if 'FAILED' in state.upper():
                    return False, details.get('reason') or state
                if 'installed' in state.lower() or state.upper().startswith('SUCCESS'):
                    return True, state
        return False, 'timed out waiting for the TV (last state: {})'.format(last_state or 'none')
    finally:
        chan.close()   # ends the interactive luna-send


def installed_version(client):
    code, out, _ = run(client, '/bin/cat ' + INSTALLED_INFO.format(APP_ID), timeout=15)
    if code != 0:
        return None
    try:
        return json.loads(out).get('version')
    except ValueError:
        return None


def saved_key_path():
    for name in KEY_FILES:
        path = os.path.join(HERE, name)
        if os.path.exists(path):
            return path
    return None


def get_key_text(ip):
    """The saved key if there is one, otherwise the TV's key server (and save it)."""
    path = saved_key_path()
    if path:
        return open(path).read(), 'saved'
    text = urllib.request.urlopen(KEY_URL.format(ip), timeout=10).read().decode()
    with open(os.path.join(HERE, KEY_FILES[0]), 'w') as f:
        f.write(text)
    return text, 'downloaded'


def connect(ip, key):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kw = dict(hostname=ip, port=SSH_PORT, username='prisoner', pkey=key,
              look_for_keys=False, allow_agent=False, timeout=15)
    try:
        client.connect(**kw)
    except paramiko.AuthenticationException:
        # Newer paramiko signs with rsa-sha2; the TV may only accept classic ssh-rsa.
        # (Older paramiko, like Pythonista's, already uses ssh-rsa and has no such option.)
        try:
            client.connect(disabled_algorithms={'pubkeys': ['rsa-sha2-512', 'rsa-sha2-256']}, **kw)
        except TypeError:
            raise paramiko.AuthenticationException('the TV rejected the key')
    return client


def start_helper(client):
    """Start the app's background helper without changing what's on screen. Returns a line to show."""
    code, out, _ = run(client, "{} -n 1 luna://{}/start '{{}}'".format(LUNA, SERVICE), timeout=30)
    if parse_json(out).get('returnValue') is True:
        time.sleep(3)                       # let it check the mode once
        code, out, _ = run(client, "{} -n 1 luna://{}/status '{{}}'".format(LUNA, SERVICE), timeout=15)
        mode = parse_json(out).get('mode')
        return 'Helper is running' + (', mode {}'.format(mode) if mode else '') + '.'
    # The TV wouldn't let us start it directly; opening the app starts it too.
    run(client, "{} -n 1 luna://com.webos.applicationManager/launch '{}'".format(LUNA, json.dumps({'id': APP_ID})))
    return 'Started the helper by opening the Mode Helper app.'


def renew(token):
    """Reset the Developer Mode timer. Falls back to copying the link."""
    url = RENEW_URL.format(token)
    try:
        body = fetch(url, timeout=20).decode('utf-8', 'replace')
        if 'success' in body.lower():
            say('Developer Mode timer reset.')
            return
    except Exception:
        pass
    copied = to_clipboard(url)
    say('Could not reset the Developer Mode timer automatically. Renew link{}:\n{}'.format(
        ' (copied to clipboard)' if copied else '', url))


# ---------- main ----------
def main():
    if self_update():
        return
    s = load_settings()

    say('1/5  Checking GitHub for the newest version ...')
    try:
        version, name, data, source = newest_package()
    except RuntimeError as e:
        say('   ' + str(e) + '. Check the iPad is online and run this again.')
        return
    say('   {} from {}'.format(version, source))

    ip = s.get('ip') or ask('TV IP address (shown in Developer Mode)', DEFAULT_IP)
    pw = s.get('passphrase') or ask('Passphrase (shown in Developer Mode)')
    if not ip or not pw:
        say('Need both the IP and the passphrase.')
        return

    say('2/5  Connecting to the TV ...')
    try:
        key_text, where = get_key_text(ip)
    except Exception as e:
        say('   No saved key, and the key server at {} did not answer ({}).'.format(ip, e))
        say('   On the TV: open Developer Mode, turn Key Server ON and leave that app on screen, then run this again.')
        return
    key = None
    for attempt in range(2):
        try:
            key = paramiko.RSAKey.from_private_key(io.StringIO(key_text), password=pw)
            break
        except Exception:
            if attempt:
                say('   That passphrase did not unlock the key either. Check it in Developer Mode (it is case-sensitive).')
                return
            pw = ask('The saved passphrase did not work. Passphrase (shown in Developer Mode)')
            if not pw:
                return

    client = None
    for attempt in range(2):
        try:
            client = connect(ip, key)
            break
        except paramiko.AuthenticationException:
            if where == 'saved':
                os.remove(saved_key_path())
                say('   The TV no longer accepts the saved key (Developer Mode was probably reset), so I deleted it.')
                say('   Turn Key Server ON in Developer Mode and run this again to fetch the new one.')
            else:
                say('   The TV rejected the key.')
            return
        except Exception as e:
            if attempt:
                say('   Still could not reach the TV ({}). Is it on, with Developer Mode still active?'.format(e))
                return
            new_ip = ask('Could not reach the TV at {}. Is it on? Its IP may have changed: check Developer Mode.'.format(ip), ip)
            if not new_ip:
                return
            ip = new_ip
    s.update(ip=ip, passphrase=pw)
    save_settings(s)

    try:
        have = installed_version(client)
        if have and vtuple(have) >= vtuple(version) and not FORCE:
            say('3/5  The TV already has {}. Nothing to install.'.format(have))
        else:
            say('3/5  Uploading {} ({:.0f} KB){} ...'.format(
                name, len(data) / 1024, ' to replace {}'.format(have) if have else ''))
            remote = '{}/{}'.format(TEMP_DIR, name)
            run(client, '/usr/bin/test -d {0} || /bin/mkdir -p {0}'.format(TEMP_DIR))
            code, _, err = run(client, '/bin/cat > "{}"'.format(remote), data=data)
            if code != 0:
                say('   Upload failed: {}'.format(err.strip() or code))
                return

            say('4/5  Installing ...')
            ok, info = luna_install(client, remote)
            run(client, '/bin/rm -f "{}"'.format(remote))
            if not ok:
                say('   Install failed: {}'.format(info))
                return

            say('5/5  Launching ...')
            run(client, "{} -n 1 luna://com.webos.applicationManager/launch '{}'".format(
                LUNA, json.dumps({'id': APP_ID})))
            say('\nDone. Mode Helper {} is on the TV.'.format(version))

        say(start_helper(client))

        code, token, _ = run(client, '/bin/cat /var/luna/preferences/devmode_enabled')
        token = token.strip()
    finally:
        client.close()

    if token:
        renew(token)


if __name__ == '__main__':
    main()
