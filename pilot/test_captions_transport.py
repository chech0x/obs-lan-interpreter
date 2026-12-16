"""Native pilot HTTP/SSE integration with deterministic local PCM and fake voice worker."""
from contextlib import closing
import http.client
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]

def get(port,path):
    connection=http.client.HTTPConnection("127.0.0.1",port,timeout=8)
    connection.request("GET",path)
    return connection,connection.getresponse()

def status(port,path,expected):
    connection,response=get(port,path)
    with closing(connection):
        assert response.status==expected,(path.partition("?")[0],response.status,expected)
        if not response.getheader("Content-Type","").startswith("text/event-stream"):
            return response.read().decode("utf-8")

def event(response,kind):
    tag=None
    for _ in range(30):
        line=response.readline().decode("utf-8").rstrip()
        if not line and response.closed:
            raise AssertionError("unexpected end of event stream")
        if line.startswith("event: "):
            tag=line[7:]
        if line.startswith("data: ") and tag==kind:
            return json.loads(line[6:])
    raise AssertionError("missing event type "+kind)

def pcm(port):
    samples=struct.pack("<960f",*([.30]*960))
    silence=bytes(len(samples))
    with socket.create_connection(("127.0.0.1",port),2) as sock:
        sock.sendall(samples*55+silence*36)

with tempfile.TemporaryDirectory() as directory:
    base=Path(directory)
    config=base/"settings.json"
    worker=base/"worker.py"
    worker.write_text("""import sys,json,struct,time
from pathlib import Path
print('READY',flush=True)
source=sys.stdin.buffer
while data:=source.read(4):
    source.read(struct.unpack('<I',data)[0])
    print(json.dumps(dict(event='original',es='<img src=x onerror=alert(1)>')),flush=True)
    print(json.dumps(dict(event='translated',en='English phrase')),flush=True)
    print('{}',flush=True)
    gate=Path(__file__).with_name('release-audio')
    end=time.monotonic()+12
    while not gate.is_file() and time.monotonic()<end:
        time.sleep(.01)
    assert gate.is_file(), 'captions did not arrive before voice was released'
    print(json.dumps(dict(event='audio',es='<img src=x onerror=alert(1)>',en='English phrase',mp3='AUDIO_FIXTURE')),flush=True)
""",encoding="utf-8")
    http_port=free_port()
    ingress=free_port()
    while ingress==http_port:
        ingress=free_port()
    key="a"*32
    suffix="?key="+key
    with subprocess.Popen([sys.argv[1],f"127.0.0.1:{http_port}",sys.executable,str(worker)],
        env={**os.environ,"OBS_LAN_PILOT_KEY":key,"OBS_LAN_PILOT_SETTINGS":str(config),
          "OBS_LAN_PILOT_PCM_PORT":str(ingress),"OBS_LAN_PILOT_HEALTH":"b"*32},
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as pilot:
        try:
            until=time.monotonic()+10
            while True:
                try:
                    status(http_port,"/",403)
                    break
                except OSError:
                    assert time.monotonic()<until
                    time.sleep(.05)
            config.write_text("{}",encoding="utf-8")
            assert "Radio" in status(http_port,"/",200)
            for path in ("/model","/_interpreter/health","/admin","/ingress"):
                status(http_port,path,403)
            assert status(http_port,"/_interpreter/health"+suffix,200)=="b"*32
            status(http_port,"/captions/original",200)
            status(http_port,"/captions/translated",200)
            config.write_text(json.dumps({"fixed_lan_access":"key"}),encoding="utf-8")
            status(http_port,"/",403)
            status(http_port,"/captions/original",403)
            status(http_port,"/captions/translated"+suffix,200)
            config.write_text(json.dumps({"fixed_lan_access":"overlays"}),encoding="utf-8")
            status(http_port,"/",403)
            status(http_port,"/stream",403)
            status(http_port,"/captions/original?key=wrong",403)
            a,orig=get(http_port,"/captions/original/stream")
            b,trans=get(http_port,"/captions/translated/stream")
            with closing(a),closing(b):
                assert orig.status==trans.status==200
                pcm(ingress)
                assert event(orig,"caption")=={"text":"<img src=x onerror=alert(1)>"}
                assert event(trans,"caption")=={"text":"English phrase"}
                (base/"release-audio").touch()
                assert event(trans,"clear")=={}
                config.write_text(json.dumps({"fixed_lan_access":"key"}),encoding="utf-8")
                revoke_started=time.monotonic()
                extra=trans.read()
                assert all(not line or line.startswith(b":") for line in extra.splitlines())
                assert time.monotonic()-revoke_started<3, "keyless revocation did not close SSE promptly"
            config.write_text(json.dumps({"fixed_lan_access":"radio-overlays"}),encoding="utf-8")
            # Keep a second SSE connection unread while the normal listener
            # receives audio from two independent clients.
            stalled,stalled_response=get(http_port,"/stream")
            audio,radio=get(http_port,"/stream")
            second,radio2=get(http_port,"/stream")
            with closing(stalled), closing(audio), closing(second):
                assert stalled_response.status==radio.status==radio2.status==200
                pcm(ingress)
                assert event(radio,"audio")["mp3"]=="AUDIO_FIXTURE"
                assert event(radio2,"audio")["mp3"]=="AUDIO_FIXTURE"
            config.write_text('{"fixed_lan_access": garbage}',encoding="utf-8")
            status(http_port,"/",403)
        finally:
            pilot.terminate()
            pilot.wait(timeout=5)
print("HTTP/SSE: keyless default, both access levels, private surfaces, text separation and expiry, revocation and listening passed.")
