"""
tv_install.py: install the Dashboard app on an LG TV in Developer Mode, from Pythonista.

Before running:
  1. On the TV, open Developer Mode, sign in, turn Dev Mode Status ON (the TV reboots),
     then open it again and turn Key Server ON. Note the TV's IP and the Passphrase shown.
  2. Put the .ipk file in the same Pythonista folder as this script.
  3. Be on the same Wi-Fi as the TV.

It fetches the TV's dev key, uploads and installs the .ipk, launches the app, and
copies the Developer Mode renew link to the clipboard.

The key is saved next to this script as webos_rsa after the first run, so later
installs don't need Key Server at all. (The webos_rsa file Safari downloaded from
the TV works too: put it in this folder.)

Settings: TV_IP and PASSPHRASE can be filled in below; if left blank you'll be asked.
"""

import glob
import io
import json
import os
import socket
import time
import urllib.request

import paramiko

TV_IP = ''          # e.g. '192.168.1.42'
PASSPHRASE = ''     # 6 characters shown in the Developer Mode app
APP_ID = 'com.keith.tvdash'

SSH_PORT = 9922
KEY_URL = 'http://{}:9991/webos_rsa'
TEMP_DIR = '/media/developer/temp'
LUNA = '/usr/bin/luna-send-pub'
RENEW_URL = 'https://developer.lge.com/secure/ResetDevModeSession.dev?sessionToken={}'

HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILES = ('webos_rsa', 'webos_rsa.txt')


# ---------- small helpers (work in Pythonista and on a desktop) ----------
def ask(prompt, default=''):
    try:
        import console
        return console.input_alert(prompt, '', default).strip()
    except ImportError:
        val = input('{} [{}]: '.format(prompt, default)).strip()
        return val or default


def say(msg):
    print(msg)


def to_clipboard(text):
    try:
        import clipboard
        clipboard.set(text)
        return True
    except ImportError:
        return False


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


def main():
    ipks = sorted(glob.glob(os.path.join(HERE, '*.ipk')), key=os.path.getmtime)
    if not ipks:
        say('No .ipk found next to this script. Put com.keith.tvdash_*.ipk in the same folder.')
        return
    ipk = ipks[-1]

    ip = TV_IP or ask('TV IP address (shown in Developer Mode)', '192.168.0.168')
    pw = PASSPHRASE or ask('Passphrase (shown in Developer Mode)')
    if not ip or not pw:
        say('Need both the IP and the passphrase.')
        return

    say('1/5  Getting the TV key ...')
    try:
        key_text, where = get_key_text(ip)
    except Exception as e:
        say('   No saved key, and the key server at {} did not answer ({}).'.format(ip, e))
        say('   On the TV: open Developer Mode, turn Key Server ON and leave that app on screen, then run this again.')
        say('   Or put the webos_rsa file Safari downloaded earlier into this folder.')
        return
    say('   using the {} key'.format(where))
    try:
        key = paramiko.RSAKey.from_private_key(io.StringIO(key_text), password=pw)
    except Exception as e:
        say('   The passphrase did not unlock the key ({}). Check it in Developer Mode (it is case-sensitive).'.format(e))
        return

    say('2/5  Connecting ...')
    try:
        client = connect(ip, key)
    except paramiko.AuthenticationException:
        if where == 'saved':
            os.remove(saved_key_path())
            say('   The TV no longer accepts the saved key (Developer Mode was probably reset), so I deleted it.')
            say('   Turn Key Server ON in Developer Mode and run this again to fetch the new one.')
        else:
            say('   The TV rejected the key.')
        return
    except Exception as e:
        say('   SSH failed: {}'.format(e))
        return

    try:
        name = os.path.basename(ipk)
        remote = '{}/{}'.format(TEMP_DIR, name)
        with open(ipk, 'rb') as f:
            data = f.read()

        say('3/5  Uploading {} ({:.0f} KB) ...'.format(name, len(data) / 1024))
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
        param = json.dumps({'id': APP_ID})
        run(client, "{} -n 1 luna://com.webos.applicationManager/launch '{}'".format(LUNA, param))

        code, token, _ = run(client, '/bin/cat /var/luna/preferences/devmode_enabled')
        token = token.strip()
    finally:
        client.close()

    say('\nDone. The Dashboard app is on the TV.')
    if token:
        url = RENEW_URL.format(token)
        copied = to_clipboard(url)
        say('\nDeveloper Mode renew link{}:\n{}'.format(' (copied to clipboard)' if copied else '', url))
        say('Open it now and then to reset the Developer Mode timer, or put it in a Shortcuts automation.')


if __name__ == '__main__':
    main()
