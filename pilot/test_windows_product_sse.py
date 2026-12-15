"""Real loopback regression for Windows SSE reset semantics after an owned crash."""
import base64
import io
import json
import os
from pathlib import Path
import socket
import struct
import threading
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.request import ProxyHandler, build_opener
import wave

from check_windows_product_zip import receive_packet


@unittest.skipUnless(os.name=="nt","Windows WSAECONNRESET required")
class HostedReset(unittest.TestCase):
    def exercise(self,index,proof,reset_count,expected_ok):
        with TemporaryDirectory() as folder,socket.socket() as server:
            server.bind(("127.0.0.1",0))
            server.listen()
            server.settimeout(4)
            work=Path(folder)
            ack=work/f"packet-{index}"
            calls=[]
            seen=[]
            failures=[]
            audio=io.BytesIO()
            with wave.open(audio,"wb") as output:
                output.setparams((1,2,22050,0,"NONE","not compressed"))
                output.writeframes(bytes(44100))
            packet={"source_lang":"es","target_lang":"en","translation_engine":"argos",
                    "es":"familia prueba","en":"family test","codec":"pcm-wav",
                    "audio":base64.b64encode(audio.getvalue()).decode("ascii")}

            def peer():
                try:
                    for n in range(reset_count+int(expected_ok)):
                        conn,_=server.accept()
                        with conn:
                            conn.settimeout(2)
                            buf=b""
                            while b"\r\n\r\n" not in buf:
                                chunk=conn.recv(1024)
                                if not chunk:
                                    raise RuntimeError("Client disconnected before SSE")
                                buf+=chunk
                            seen.append(buf.split(b"\r\n",1)[0])
                            conn.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream\r\n\r\n")
                            deadline=time.monotonic()+3
                            fed=work/f"feed-{index}"
                            while not fed.exists() and time.monotonic()<deadline:
                                time.sleep(.01)
                            assert fed.exists(),"Subscriber never signalled the one-shot feeder"
                            if n<reset_count:
                                conn.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack("hh",1,0))
                            else:
                                conn.sendall(b"data: "+json.dumps(packet).encode()+b"\n\n")
                except BaseException as error:
                    failures.append(error)
            thread=threading.Thread(target=peer)
            thread.start()
            def verified():
                calls.append(1)
                return proof
            try:
                opener=build_opener(ProxyHandler({}))
                args=(opener,f"http://127.0.0.1:{server.getsockname()[1]}/stream?key=fixture",work,index,"argos")
                kwargs={"recovery_check":verified if proof is not None else None}
                if expected_ok:
                    self.assertGreater(receive_packet(*args,**kwargs),44100)
                    self.assertTrue(ack.exists())
                else:
                    with self.assertRaises(ConnectionResetError) as caught:
                        receive_packet(*args,**kwargs)
                    self.assertEqual(caught.exception.winerror,10054)
                    self.assertFalse(ack.exists())
            finally:
                thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(failures,[])
            self.assertEqual(len(seen),reset_count+int(expected_ok))
            self.assertTrue(all(b"?key=fixture" in req for req in seen))
            return calls

    def test_proven_recovery_reconnects_and_accepts_argos_packet_fixture(self):
        self.assertEqual(self.exercise(2,True,1,True),[1,1])

    def test_unproven_and_first_phase_reset_stay_failures(self):
        self.assertEqual(self.exercise(2,None,1,False),[])
        self.assertEqual(self.exercise(2,False,1,False),[1])
        self.assertEqual(self.exercise(1,True,1,False),[])

    def test_second_reset_is_not_ignored(self):
        self.assertEqual(self.exercise(2,True,2,False),[1])


if __name__=="__main__":
    unittest.main()
