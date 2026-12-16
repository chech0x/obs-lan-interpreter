"""The integration fixture must keep the same PCM connection alive while results lag."""
import os
import socket
import struct
import threading
import time
import unittest

from check_stream_integration import PcmFeeder


class ContinuousPcm(unittest.TestCase):
    def test_slow_consumer_keeps_paced_silence_between_phrases(self):
        frames = []
        timestamps = []
        done = threading.Event()
        with socket.socket() as server:
            server.bind(('127.0.0.1', 0)); server.listen()
            def receive():
                conn, _ = server.accept()
                with conn:
                    buf = b''
                    while not done.is_set():
                        data = conn.recv(3840)
                        if not data: break
                        buf += data
                        while len(buf) >= 3840:
                            frames.append(buf[:3840]); timestamps.append(time.monotonic()); buf = buf[3840:]
            thread = threading.Thread(target=receive)
            thread.start()
            with socket.create_connection(server.getsockname()) as sock:
                feeder = PcmFeeder(sock)
                try:
                    feeder.send_blocks([b'\x01'*3840])
                    time.sleep(.36)  # A consumer waits without driving PCM.
                    feeder.send_blocks([b'\x02'*3840])
                    time.sleep(.06)
                finally:
                    feeder.close(); done.set()
            thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
        first = frames.index(b'\x01'*3840)
        last = frames.index(b'\x02'*3840)
        silent = frames[first+1:last]
        self.assertGreaterEqual(len(silent), 12)
        self.assertTrue(all(frame == bytes(3840) for frame in silent))
        self.assertGreaterEqual(timestamps[last]-timestamps[first], .32)
        self.assertLess(timestamps[last]-timestamps[first], .75)
        gaps = [b-a for a, b in zip(timestamps[first:last], timestamps[first+1:last+1])]
        self.assertLess(max(gaps), .18)

    def test_peer_reset_is_reported(self):
        with socket.socket() as server:
            server.bind(('127.0.0.1', 0)); server.listen()
            with socket.create_connection(server.getsockname()) as sock:
                peer, _ = server.accept()
                feeder = PcmFeeder(sock)
                peer.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('hh' if os.name == 'nt' else 'ii', 1, 0))
                peer.close()
                deadline = time.monotonic() + 3
                error = None
                while time.monotonic() < deadline:
                    try:
                        feeder.check()
                    except OSError as exc:
                        error = exc
                        break
                    time.sleep(.02)
                with self.assertRaises(OSError): feeder.close()
                self.assertIsNotNone(error, 'A closed PCM connection must fail the fixture')

if __name__ == '__main__': unittest.main()
