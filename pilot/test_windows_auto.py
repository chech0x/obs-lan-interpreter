"""Windows private listener/owner policy; no OBS and no LAN traffic."""
import os
import socket
import unittest

from supervise_windows import binding, ensure_free


class WindowsPolicy(unittest.TestCase):
    def test_fixture_binding_cannot_escape_loopback(self):
        link=binding("127.0.0.1","fixture",18765,18766,"a"*32,fixture=True)
        self.assertEqual(link.ip,"http://127.0.0.1:18765/?key="+"a"*32)
        for address in ("0.0.0.0","192.168.0.10","1.1.1.1"):
            with self.assertRaises(ValueError):
                binding(address,"fixture",18765,18766,"a"*32,fixture=True)

    def test_no_wildcard_or_conflicting_ports_in_native_mode(self):
        for address in ("0.0.0.0","127.0.0.1","1.1.1.1"):
            with self.assertRaises(ValueError):
                binding(address,"fixture",8765,8766,"a"*32)
        with self.assertRaises(ValueError):
            binding("192.168.0.10","fixture",8765,8765,"a"*32)

    def test_foreign_bound_listener_is_left_intact(self):
        with socket.socket() as outside:
            outside.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            outside.bind(("127.0.0.1",0))
            outside.listen()
            endpoint=outside.getsockname()
            with socket.socket() as reserve:
                reserve.bind(("127.0.0.1",0))
                spare=reserve.getsockname()[1]
            with self.assertRaises(OSError):
                ensure_free(endpoint[0],endpoint[1],spare)
            with socket.create_connection(endpoint,timeout=2):
                client,_=outside.accept()
                client.close()


if __name__=="__main__":
    unittest.main()
