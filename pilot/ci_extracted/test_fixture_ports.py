"""Cold and warm native fixtures must share the persisted HTTP listener."""
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from check import fixture_ports


class FixturePorts(unittest.TestCase):
    def test_warm_reuses_cold_listener_with_distinct_pcm(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); state = root / 'state'; state.mkdir()
            with patch('check.port', side_effect=[23451, 23452]):
                http, pcm = fixture_ports('thin-cold', state, root)
            self.assertEqual((http, pcm), (23451, 23452))
            (state/'http-port.json').write_text(json.dumps({'port': http}))
            with patch('check.port', side_effect=[23451, 23453]), patch('check.listen_closed', return_value=True):
                warm_http, warm_pcm = fixture_ports('thin-warm', state, root)
            self.assertEqual((warm_http, warm_pcm), (http, 23453))
            self.assertEqual(json.loads((state/'http-port.json').read_text())['port'], http)

    def test_warm_rejects_missing_or_changed_persisted_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); state = root / 'state'; state.mkdir()
            with patch('check.port', side_effect=[23451, 23452]):
                fixture_ports('thin-cold', state, root)
            with self.assertRaises((AssertionError, OSError, ValueError)):
                fixture_ports('thin-warm', state, root)
            (state/'http-port.json').write_text(json.dumps({'port': 23454}))
            with self.assertRaises((AssertionError, OSError, ValueError)):
                fixture_ports('thin-warm', state, root)

    def test_warm_does_not_displace_a_foreign_listener(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
            root = Path(tmp); state = root / 'state'; state.mkdir()
            listener.bind(('127.0.0.1', 0)); listener.listen()
            http = listener.getsockname()[1]
            (root/'cold-http-port').write_text(str(http))
            (state/'http-port.json').write_text(json.dumps({'port': http}))
            with self.assertRaises((AssertionError, OSError, ValueError)):
                fixture_ports('thin-warm', state, root)
            self.assertEqual(listener.getsockname()[1], http)

if __name__ == '__main__': unittest.main()
