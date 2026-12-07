"""Builds the webOS package (.ipk) for com.keith.tvdash from app/ and service/, and points latest.json at it.

    python3 build_ipk.py

The version comes from app/appinfo.json (keep service/package.json the same). The layout matches what LG's
ares-package makes: an ar archive of debian-binary, control.tar.gz and data.tar.gz, with the app, its
packageinfo and the service under usr/palm/.
"""
import io, json, os, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
APP, SVC = 'com.keith.tvdash', 'com.keith.tvdash.service'


def tar_gz(entries):
    """entries: [(path, bytes or None for a directory)]"""
    buf = io.BytesIO()
    now = int(time.time())
    with tarfile.open(fileobj=buf, mode='w:gz', format=tarfile.GNU_FORMAT) as t:
        for path, data in entries:
            info = tarfile.TarInfo(path)
            info.mtime, info.uid, info.gid = now, 0, 0
            if data is None:
                info.type, info.mode = tarfile.DIRTYPE, 0o777
                t.addfile(info)
            else:
                info.size, info.mode = len(data), 0o644
                t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def ar(members):
    out = [b'!<arch>\n']
    now = str(int(time.time())).encode()
    for name, data in members:
        head = name.encode().ljust(16) + now.ljust(12) + b'0'.ljust(6) + b'0'.ljust(6) + b'100644'.ljust(8) \
            + str(len(data)).encode().ljust(10) + b'`\n'
        out += [head, data, b'\n' if len(data) % 2 else b'']
    return b''.join(out)


def main():
    version = json.load(open(os.path.join(HERE, 'app', 'appinfo.json')))['version']
    svc_version = json.load(open(os.path.join(HERE, 'service', 'package.json')))['version']
    assert svc_version == version, 'service/package.json says {}, app/appinfo.json says {}'.format(svc_version, version)
    files = []
    for d in ['usr', 'usr/palm', 'usr/palm/applications', 'usr/palm/packages', 'usr/palm/services',
              'usr/palm/applications/' + APP, 'usr/palm/packages/' + APP, 'usr/palm/services/' + SVC]:
        files.append((d, None))
    for name in sorted(os.listdir(os.path.join(HERE, 'app'))):
        files.append(('usr/palm/applications/{}/{}'.format(APP, name), open(os.path.join(HERE, 'app', name), 'rb').read()))
    pkg = {'id': APP, 'version': version, 'app': APP, 'services': [SVC]}
    files.append(('usr/palm/packages/{}/packageinfo.json'.format(APP), json.dumps(pkg, indent=2).encode()))
    for name in sorted(os.listdir(os.path.join(HERE, 'service'))):
        files.append(('usr/palm/services/{}/{}'.format(SVC, name), open(os.path.join(HERE, 'service', name), 'rb').read()))
    size = sum(len(d) for _, d in files if d)
    control = ('Package: {}\nVersion: {}\nSection: misc\nPriority: optional\nArchitecture: all\nInstalled-Size: {}\n'
               'Maintainer: N/A <nobody@example.com>\nDescription: This is a webOS application.\n'
               'webOS-Package-Format-Version: 2\nwebOS-Packager-Version: x.y.x\n').format(APP, version, size)
    ipk = ar([('debian-binary', b'2.0\n'), ('control.tar.gz', tar_gz([('control', control.encode())])),
              ('data.tar.gz', tar_gz(files))])
    name = '{}_{}_all.ipk'.format(APP, version)
    open(os.path.join(HERE, name), 'wb').write(ipk)
    json.dump({'version': version, 'ipk': name}, open(os.path.join(HERE, 'latest.json'), 'w'), indent=2)
    open(os.path.join(HERE, 'latest.json'), 'a').write('\n')
    print('built', name, len(ipk), 'bytes')


if __name__ == '__main__':
    main()
