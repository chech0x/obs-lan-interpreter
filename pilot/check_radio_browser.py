"""Drive the extracted Rust radio through two real tabs and a loopback fault proxy."""
import argparse
import base64
from contextlib import ExitStack, closing
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import wave


def until(check, label, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(.1)
    raise AssertionError(label)


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def terminate(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=8)


class Driver:
    def __init__(self, stack, browser, binary):
        number = port()
        self.base = f"http://127.0.0.1:{number}"
        safari = browser == "safari"
        executable = shutil.which("safaridriver" if safari else "chromedriver")
        if not executable:
            raise RuntimeError(f"Missing WebDriver for {browser}")
        flags = ["-p", str(number)] if safari else [f"--port={number}"]
        child = subprocess.Popen([executable, *flags], stdout=subprocess.DEVNULL)
        stack.callback(terminate, child)

        def started():
            try:
                return self.call("GET", "/status")
            except OSError:
                return False
        until(started, "WebDriver did not start")
        caps = {"browserName": browser}
        if not safari:
            options = {"args": ["--headless=new", "--disable-background-networking", "--mute-audio"]}
            if binary:
                options["binary"] = binary
            caps["goog:chromeOptions"] = options
        session = self.call("POST", "/session", {"capabilities": {"alwaysMatch": caps}})
        self.base += "/session/" + session["sessionId"]
        stack.callback(self.call, "DELETE", "")

    def call(self, method, path, data=None):
        request = Request(self.base + path, None if data is None else json.dumps(data).encode(),
                          {"Content-Type": "application/json"}, method=method)
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response)["value"]
        except HTTPError as exc:
            raise RuntimeError(exc.read().decode()[:1500]) from exc

    def js(self, code):
        return self.call("POST", "/execute/sync", {"script": code, "args": []})

    def click(self, selector):
        elem = self.call("POST", "/element", {"using": "css selector", "value": selector})
        self.call("POST", "/element/" + next(iter(elem.values())) + "/click", {})

    def switch(self, handle):
        self.call("POST", "/window", {"handle": handle})


class Relay(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        s = self.server
        try:
            with closing(http.client.HTTPConnection("127.0.0.1", s.upstream, timeout=10)) as upstream:
                upstream.request("GET", self.path)
                r = upstream.getresponse()
                self.send_response(r.status)
                self.send_header("Content-Type", r.getheader("Content-Type", "text/plain"))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if not r.getheader("Content-Type", "").startswith("text/event-stream"):
                    self.wfile.write(r.read())
                    return
                index = len(s.streams)
                s.streams.append(self.path)
                # Keep the obsolete TCP connection open but drop its events.
                # Re-inject the most recent audio ID once on its replacement.
                if index == 2 and s.last_audio:
                    self.wfile.write(s.last_audio)
                while True:
                    lines = []
                    while line := r.readline():
                        lines.append(line)
                        if not line.strip():
                            break
                    if not line:
                        return
                    event = b"".join(lines)
                    if b"event: audio\n" in event:
                        s.last_audio = event
                    if index != s.frozen and not (index == 2 and s.hold):
                        self.wfile.write(event)
        except (OSError, http.client.HTTPException):
            return


def send_speech(pcm):
    with socket.create_connection(("127.0.0.1", pcm), 3) as sock:
        sock.sendall(struct.pack("<960f", *([.3] * 960)) * 55 + bytes(960 * 4 * 36))


def exercise(d, relay, pcm, url):
    first = d.call("GET", "/window")

    def listen():
        d.call("POST", "/url", {"url": url})
        d.js("""
          window.tabStates=[]; window.sounds=0;
          document.addEventListener('visibilitychange',()=>tabStates.push(document.visibilityState));
          const Original=window.AudioContext||window.webkitAudioContext;
          window.AudioContext=class extends Original {
            constructor(){super();window.testAudio=this;}
            createBufferSource(){
              const node=super.createBufferSource(),start=node.start.bind(node);
              node.start=(...args)=>{if(node.buffer.length>1) ++window.sounds; return start(...args);};
              return node;
            }
          };
        """)
        d.click("#play")

    listen()
    until(lambda: len(relay.streams)==1, "First listener did not subscribe")
    second = d.call("POST", "/window/new", {"type":"tab"})["handle"]
    d.switch(second)
    listen()
    until(lambda: len(relay.streams)==2, "Second listener did not subscribe")
    d.switch(first)
    until(lambda: d.js("return tabStates.includes('hidden') && !document.hidden"), "No real tab transition")
    time.sleep(8)  # Several heartbeat intervals without voice.
    assert len(relay.streams)==2, "Healthy silent connection was replaced"
    send_speech(pcm)
    until(lambda: d.js("return sounds===1"), "Initial synthetic audio did not play")
    relay.frozen = 0
    relay.hold = True
    d.switch(second)
    until(lambda: d.js("return sounds===1"), "Independent listener lost first packet")
    d.switch(first)
    def wake():
        d.js("window.dispatchEvent(new Event('pageshow'));window.dispatchEvent(new Event('focus'));")
    wake()
    until(lambda: len(relay.streams)==3, "Frozen SSE was never replaced after returning")
    assert relay.streams[0] == relay.streams[2] and relay.streams[2].endswith("?key="+"a"*32)
    wake()
    assert d.js("return document.querySelector('#state').textContent")== "Reconectando…"
    relay.hold = False
    until(lambda: d.js("return document.querySelector('#state').textContent.startsWith('En vivo')"),
          "Replacement never confirmed")
    assert d.js("return sounds===1"), "Replayed old packet"
    send_speech(pcm)
    until(lambda: d.js("return sounds===2"), "New audio after reconnect did not play")
    d.switch(second)
    until(lambda: d.js("return sounds===2"), "Other listener was interrupted")
    d.switch(first)
    d.js("""window.originalResume=testAudio.resume.bind(testAudio);
            testAudio.resume=()=>Promise.reject(new DOMException('gesture required','NotAllowedError'));
            void testAudio.suspend();""")
    until(lambda: d.js("return testAudio.state==='suspended'"), "Audio did not suspend")
    wake()
    until(lambda: d.js("return [...document.querySelectorAll('button')].some(b=>!b.hidden && b.textContent==='Reanudar audio')"),
          "Missing manual audio recovery")
    d.js("testAudio.resume=originalResume")
    d.click("#resumeAudio")
    until(lambda: d.js("return testAudio.state==='running'"), "Gesture did not restart audio")
    d.click("#play")
    d.switch(second)
    send_speech(pcm)
    until(lambda: d.js("return sounds===3"), "Other listener lost audio during manual pause")
    d.switch(first)
    wake()
    time.sleep(8)
    assert d.js("return sounds===2 && document.querySelector('#state').textContent==='En pausa'")
    assert len(relay.streams)==3, "Repeated wake or manual pause opened another stream"

    # Web Audio can stop making progress while EventSource heartbeats remain healthy.
    d.click("#play")
    until(lambda: len(relay.streams)==4 and d.js("return testAudio.state==='running'"),
          "Manual continue did not establish a new healthy listener")
    d.js("""window.frozenAudio=testAudio; const frozenTime=testAudio.currentTime;
            Object.defineProperty(testAudio,'currentTime',{get:()=>frozenTime});""")
    d.switch(second)
    time.sleep(3)
    d.switch(first)
    wake()
    until(lambda: d.js("return testAudio!==frozenAudio && testAudio.state==='running'"),
          "A healthy SSE hid the frozen audio clock after going to the background")
    send_speech(pcm)
    until(lambda: d.js("return sounds===3"), "Audio did not recover with the same stream")
    assert len(relay.streams)==4, "A bad audio graph tore down a healthy SSE"
    d.switch(second)
    until(lambda: d.js("return sounds===4"), "Other listener was interrupted by audio recovery")

    # Simulate WebKit's interrupted state and a resume promise that never settles.
    d.switch(first)
    d.js("""window.interruptedAudio=testAudio;
            Object.defineProperty(testAudio,'state',{get:()=> 'interrupted'});
            testAudio.resume=()=>new Promise(()=>{});""")
    wake()
    until(lambda: d.js("return !document.querySelector('#resumeAudio').hidden"),
          "A pending resume left no gesture option")
    until(lambda: d.js("return testAudio!==interruptedAudio && testAudio.state==='running'"),
          "An interrupted context with pending resume was not replaced automatically")
    send_speech(pcm)
    until(lambda: d.js("return sounds===4"), "Replacement could not play after Safari-like interruption")
    assert len(relay.streams)==4, "Interrupted audio tore down a healthy SSE"




def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("--browser", choices=("safari","chrome"), default="chrome")
    parser.add_argument("--binary")
    args=parser.parse_args()
    with ExitStack() as stack:
        work=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        data=io.BytesIO()
        with wave.open(data,"wb") as wav:
            wav.setparams((1,2,16000,0,"NONE",""))
            wav.writeframes(struct.pack("<hh",300,-300)*1600)
        packet=dict(en="Test radio", es="Radio de prueba", codec="pcm-wav",
                    audio=base64.b64encode(data.getvalue()).decode())
        worker=work/"voice.py"
        worker.write_text("import sys,struct\nprint('READY',flush=True)\n"
                          "while header:=sys.stdin.buffer.read(4):\n"
                          " sys.stdin.buffer.read(struct.unpack('<I',header)[0])\n"
                          f" print({json.dumps(packet)!r},flush=True)\n")
        http_port, pcm = port(), port()
        while pcm==http_port:
            pcm=port()
        key="a"*32
        env={k:v for k,v in os.environ.items() if not k.startswith("OBS_LAN_")}
        env.update(OBS_LAN_PILOT_KEY=key, OBS_LAN_PILOT_PCM_PORT=str(pcm))
        pilot=subprocess.Popen([args.pilot.resolve(), f"127.0.0.1:{http_port}",sys.executable,worker],
                               env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        stack.callback(terminate,pilot)
        relay=ThreadingHTTPServer(("127.0.0.1",0),Relay)
        relay.upstream=http_port
        relay.streams=[]
        relay.frozen=None
        relay.hold=False
        relay.last_audio=None
        threading.Thread(target=relay.serve_forever,daemon=True).start()
        stack.callback(relay.server_close)
        stack.callback(relay.shutdown)
        driver=Driver(stack,args.browser,args.binary)
        exercise(driver,relay,pcm,f"http://127.0.0.1:{relay.server_port}/?key={key}")
        print(f"{args.browser}: healthy and frozen tabs, replacement, audio recovery, deduplication, pause and second listener passed.")


if __name__=="__main__":
    main()
