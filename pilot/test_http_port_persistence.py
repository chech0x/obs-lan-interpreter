import json
import socket
import tempfile
import unittest
from pathlib import Path
from supervise_macos import Links, ProbePolicy, run


class Listener:
    def __init__(self, address, fail=False):
        self.sock = socket.socket()
        self.dead = fail
        if not fail:
            try:
                self.sock.bind(('127.0.0.1', int(address.rsplit(':', 1)[1])))
                self.sock.listen()
            except OSError:
                self.dead = True
        if self.dead:
            self.sock.close()

    def poll(self):
        return 1 if self.dead else None

    def stop(self):
        self.sock.close()
        self.dead = True


class PersistedPortTests(unittest.TestCase):
    def exercise(self, root, default, fail=False):
        work = root / ('session' + str(len(list(root.glob('session*')))))
        work.mkdir()
        seen = []
        clock = [0]
        def launch(args, env, log):
            if log == 'bonjour.log':
                seen.append(('announce', int(args[5])))
                return Listener('127.0.0.1:0')
            seen.append(('listen', int(args[1].rsplit(':', 1)[1])))
            return Listener(args[1], fail)
        def check(url, token):
            seen.append(('check', int(url.split(':')[2].split('/')[0])))
            return True
        def qr(url, path):
            seen.append(('qr', int(url.split(':')[2].split('/')[0])))
            path.write_bytes(b'qr')
        def delay(_): clock[0] += 1
        links = Links(default, f'http://fixture.local:{default}/?key='+'a'*32,
                      f'http://127.0.0.1:{default}/?key='+'a'*32)
        run(work, 'fixture', '127.0.0.1', 'a'*32, None, Path('pilot'), Path('python'),
            Path('worker'), root, Path('voice'), lambda: clock[0] >= 2,
            launch, check, lambda child: child.stop(), qr, lambda _: None, delay,
            policy=ProbePolicy(startup=1, interval=.1), external_links=links, state_dir=root)
        return seen

    def test_persisted_port_survives_new_session_and_releases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
            (root/'http-port.json').write_text(json.dumps({'port': port}))
            for _ in range(2):
                seen = self.exercise(root, 8765)
                self.assertEqual({v for _, v in seen}, {port})
                with socket.socket() as s: s.bind(('127.0.0.1', port))
            self.assertEqual(json.loads((root/'http-port.json').read_text())['port'], port)

    def test_no_state_uses_default_and_persists_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
            self.exercise(root, port)
            self.assertEqual(json.loads((root/'http-port.json').read_text())['port'], port)

    def test_conflict_preserves_state_and_foreign_listener(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as foreign:
            root = Path(tmp)
            foreign.bind(('127.0.0.1', 0)); foreign.listen()
            port = foreign.getsockname()[1]
            (root/'http-port.json').write_text(json.dumps({'port': port}))
            self.exercise(root, 8765)
            self.assertEqual(json.loads((root/'http-port.json').read_text())['port'], port)
            self.assertEqual(foreign.getsockname()[1], port)

    def test_failed_start_does_not_write_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.exercise(root, 8765, fail=True)
            self.assertFalse((root/'http-port.json').exists())
            (root/'http-port.json').write_text(json.dumps({'port': 8765}))
            self.exercise(root, 8765, fail=True)
            self.assertEqual(json.loads((root/'http-port.json').read_text())['port'], 8765)

if __name__ == '__main__': unittest.main()
