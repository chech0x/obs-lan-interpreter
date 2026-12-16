"""A stalled SSE peer must not delay another listener or caption streams."""
import http.client, json, os, queue, socket, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); return sock.getsockname()[1]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); worker=root/'worker.py'; config=root/'settings.json'
        config.write_text('{}')
        worker.write_text('''import json, struct, sys
print("READY", flush=True)
n=0
while data:=sys.stdin.buffer.read(4):
 size=struct.unpack("<I",data)[0]
 data=sys.stdin.buffer.read(size)
 if len(data)!=size: break
 n+=1
 print(json.dumps({"event":"original", "es":f"original {n}"}),flush=True)
 print(json.dumps({"event":"translated", "en":f"translated {n}"}),flush=True)
 print(json.dumps({"event":"audio", "es":f"original {n}", "en":f"translated {n}", "mp3":"A"*250000}),flush=True)
 print("{}",flush=True)
''')
        http_port,pcm=port(),port()
        assert http_port!=pcm and http_port not in (8765,8766) and pcm not in (8765,8766)
        env=dict(os.environ, OBS_LAN_PILOT_SETTINGS=str(config),OBS_LAN_PILOT_PCM_PORT=str(pcm))
        child=subprocess.Popen([sys.argv[1],f'127.0.0.1:{http_port}',sys.executable,str(worker)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        readers=[]
        try:
            end=time.monotonic()+10
            while True:
                try: stalled=socket.create_connection(('127.0.0.1',http_port),.5);break
                except OSError:
                    if child.poll() is not None or time.monotonic()>end: raise
                    time.sleep(.05)
            stalled.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,1024)
            stalled.sendall(b'GET /stream HTTP/1.0\r\nHost: localhost\r\n\r\n')
            with stalled:
                events=queue.Queue()
                for kind,path in [('audio','/stream'),('original','/captions/original/stream'),('translated','/captions/translated/stream')]:
                    conn=http.client.HTTPConnection('127.0.0.1',http_port,timeout=20);conn.request('GET',path);response=conn.getresponse();assert response.status==200
                    readers.append(conn)
                    def read(kind=kind,response=response):
                        event=None
                        try:
                            while line:=response.readline():
                                if line.startswith(b'event: '): event=line[7:].strip()
                                if line.startswith(b'data: ') and event in (b'audio',b'caption'):
                                    events.put((kind,json.loads(line[6:])))
                        except (OSError,ValueError): pass
                    threading.Thread(target=read,daemon=True).start()
                with socket.create_connection(('127.0.0.1',pcm),2) as sender:
                    voiced=struct.pack('<960f',*([.3]*960)); silence=bytes(3840)
                    for n in range(1,17):
                        sender.sendall(voiced*55+silence*36)
                        found=set(); deadline=time.monotonic()+8
                        while len(found)<3:
                            kind,item=events.get(timeout=max(.1,deadline-time.monotonic()))
                            value=item.get('text') if kind!='audio' else item.get('es')
                            assert value==('translated ' if kind=='translated' else 'original ')+str(n),(n,kind,value)
                            found.add(kind)
                        print(f'phrase {n}: both captions and healthy audio received',flush=True)
                assert child.poll() is None
                print('16 sequential phrases passed with unread SSE peer and bounded socket receive buffer',flush=True)
        finally:
            for conn in readers: conn.close()
            if child.poll() is None: child.terminate(); child.wait(timeout=5)

if __name__=='__main__': main()
