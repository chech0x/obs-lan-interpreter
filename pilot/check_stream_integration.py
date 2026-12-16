"""Exercise an extracted Windows runtime through PCM and real SSE consumers."""
import argparse, base64, http.client, io, json, math, os, queue, socket, struct, subprocess, sys, tempfile, threading, time, wave
from pathlib import Path


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--runtime', type=Path, required=True)
    p.add_argument('--python', type=Path, required=True)
    p.add_argument('--cache', type=Path, required=True)
    p.add_argument('--models', type=Path, required=True)
    p.add_argument('--model', default='large-v3-turbo')
    p.add_argument('--expect-backend', choices=('cuda','metal','cpu'), default='cuda')
    p.add_argument('--short', type=Path, required=True)
    p.add_argument('--long', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    session = a.output
    settings = session/'settings.json'
    settings.write_text(json.dumps({'whisper_model':a.model, 'source_language':'es', 'target_language':'en',
        'translation_engine':'argos', 'experimental_silero':True, 'experimental_smart_turn':True}), encoding='utf8')
    (session/'argos-ready').touch()
    site = next((a.cache/'argos-overlay').glob('*/site'))
    (session/'argos-overlay').write_text(str(site.resolve()), encoding='utf8')
    ports = []
    while len(ports) < 2:
        candidate = free_port()
        if candidate not in (8765, 8766) and candidate not in ports:
            ports.append(candidate)
    env = dict(os.environ, OBS_LAN_PILOT_KEY='a'*32, OBS_LAN_PILOT_SETTINGS=str(settings),
        OBS_LAN_PILOT_PCM_PORT=str(ports[1]), OBS_LAN_PILOT_MODEL_STATE=str(session/'model.json'),
        OBS_LAN_MAC_PCM_WAV='1', OBS_LAN_PILOT_TRACE='1', OBS_LAN_MAC_ARGOS=str(a.cache/'argos-v1/argos-es-en-1.9'),
        OBS_LAN_MAC_ARGOS_READY=str(session/'argos-ready'), HTTPS_PROXY='http://127.0.0.1:1')
    args = [a.runtime/('pilot.exe' if os.name == 'nt' else 'pilot'), f'127.0.0.1:{ports[0]}', a.python, '-EsB',
        a.runtime/'scripts/worker_macos.py', '--models', a.models,
        '--voice', a.cache/'voice-ljspeech/en_US-ljspeech-medium.onnx']
    events = queue.Queue()
    event_ids = {'original': [], 'translated': [], 'audio': []}
    with (session/'pilot.log').open('wb') as log:
      child = subprocess.Popen([str(x) for x in args], env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
      connections=[]
      threads=[]
      try:
        deadline=time.monotonic()+150
        while time.monotonic()<deadline:
            if child.poll() is not None: raise RuntimeError('pilot exited during startup')
            try:
                state=json.loads((session/'model.json').read_text())
                if state.get('state')=='ready' and state.get('active')==a.model: break
            except (OSError, ValueError): pass
            time.sleep(.25)
        else: raise TimeoutError('model not ready')
        print('MODEL', json.dumps(state), flush=True)
        if state.get('backend') != a.expect_backend: raise AssertionError(f"Unexpected backend: {state.get('backend')}")
        for kind,path in [('original','/captions/original/stream'),('translated','/captions/translated/stream'),('audio','/stream')]:
            c=http.client.HTTPConnection('127.0.0.1',ports[0],timeout=120)
            c.request('GET',path+'?key='+'a'*32);r=c.getresponse();assert r.status==200
            connections.append(c)
            def consume(kind=kind,r=r):
                tag=None
                event_id=None
                try:
                    while line:=r.readline():
                        line=line.decode('utf8').strip()
                        if line.startswith('id: '): event_id=int(line[4:])
                        elif line.startswith('event: '): tag=line[7:]
                        elif line.startswith('data: ') and tag in ('caption','audio'):
                            event_ids[kind].append(event_id)
                            events.put((kind,time.monotonic(),json.loads(line[6:])))
                except (OSError,ValueError): pass
            thread = threading.Thread(target=consume, daemon=True)
            threads.append(thread)
            thread.start()
        clips=[]
        for name, source_path in [('short', a.short), ('long', a.long)]:
            with wave.open(str(source_path),'rb') as w:
                assert (w.getnchannels(), w.getsampwidth()) == (1, 2)
                rate=w.getframerate()
                raw=w.readframes(w.getnframes())
            source=struct.unpack('<%dh'%(len(raw)//2),raw)
            samples=tuple(round(source[int(i*rate/16000)]*(1-(i*rate/16000)%1) + source[int(i*rate/16000)+1]*((i*rate/16000)%1)) for i in range(int((len(source)-1)*16000/rate)))
            active=[i for i,x in enumerate(samples) if abs(x)>100]
            clips.append((name,samples[active[0]:active[-1]+1]))
        with socket.create_connection(('127.0.0.1',ports[1]),timeout=5) as pcm:
            for name,clip in clips:
                while not events.empty(): events.get_nowait()
                expanded=[x/32768 for x in clip for _ in range(3)]
                expanded += [0.0]*((-len(expanded))%960)
                blocks=[struct.pack('<960f',*expanded[i:i+960]) for i in range(0,len(expanded),960)]
                tick=time.monotonic()
                for block in blocks:
                    pcm.sendall(block);tick+=.020;time.sleep(max(0,tick-time.monotonic()))
                end=time.monotonic()
                for _ in range(65):
                    pcm.sendall(bytes(3840));tick+=.020;time.sleep(max(0,tick-time.monotonic()))
                found={}
                early=[]
                deadline=time.monotonic()+90
                while len(found)<3 and time.monotonic()<deadline:
                    kind,at,payload=events.get(timeout=max(.1,deadline-time.monotonic()))
                    if at < end:
                        early.append(kind)
                        continue
                    if kind in found: continue
                    if kind=='audio':
                        assert payload.get('translation_engine')=='argos' and payload.get('codec')=='pcm-wav'
                        assert payload.get('es') and payload.get('en')
                        wav=base64.b64decode(payload['audio'],validate=True)
                        (session/(name+'.wav')).write_bytes(wav)
                        with wave.open(io.BytesIO(wav)) as w:
                            data=w.readframes(w.getnframes())
                            assert any(data) and w.getnframes()>0
                    else: assert payload.get('text')
                    found[kind]=round((at-end)*1000,1)
                assert len(found)==3,found
                print(name,json.dumps({'after_end_ms':found,'events_before_end':early}),flush=True)
                time.sleep(1)
        silero=json.loads((session/'worker-status.json').read_text())
        smart=json.loads((session/'smart-turn.json').read_text())
        assert silero.get('silero')=='active', silero
        assert smart.get('state')=='ready', smart
        for kind, ids in event_ids.items():
            assert len(ids) >= 2 and all(isinstance(value, int) for value in ids), (kind, ids)
            assert all(b == a + 1 for a, b in zip(ids, ids[1:])), (kind, ids)
        print('silero', silero['silero'], 'smart-turn', smart['state'], 'sequences', event_ids, flush=True)
      finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=8)
        for c in connections:
            c.close()
        for thread in threads:
            thread.join(timeout=2)

if __name__=='__main__': main()
