"""Exercise native OBS filter startup and delayed enable against extracted radio."""
import argparse,base64,http.client,io,json,os,queue,socket,struct,subprocess,sys,threading,time,wave
from pathlib import Path
from check_stream_integration import free_port

p=argparse.ArgumentParser()
for name in ('runtime','python','cache','models','feeder','fixture','output'):
 p.add_argument('--'+name,required=True,type=Path)
p.add_argument('--late',action='store_true'); a=p.parse_args()
a.output.mkdir(parents=True,exist_ok=False)
settings=a.output/'settings.json';settings.write_text(json.dumps({'whisper_model':'large-v3-turbo','source_language':'es','target_language':'en','translation_engine':'argos','experimental_silero':True,'experimental_smart_turn':True}),encoding='utf8')
(a.output/'argos-ready').touch();site=next((a.cache/'argos-overlay').glob('*/site'));(a.output/'argos-overlay').write_text(str(site.resolve()),encoding='utf8')
http_port,pcm=free_port(),free_port();assert http_port!=pcm and http_port not in (8765,8766) and pcm not in (8765,8766)
env=dict(os.environ,OBS_LAN_PILOT='1',OBS_LAN_NATIVE_CAPTURE_ONLY='1',OBS_LAN_PILOT_KEY='a'*32,OBS_LAN_PILOT_SETTINGS=str(settings),OBS_LAN_PILOT_PCM_PORT=str(pcm),OBS_LAN_PILOT_MODEL_STATE=str(a.output/'model.json'),OBS_LAN_MAC_PCM_WAV='1',OBS_LAN_PILOT_TRACE='1',OBS_LAN_MAC_ARGOS=str(a.cache/'argos-v1/argos-es-en-1.9'),OBS_LAN_MAC_ARGOS_READY=str(a.output/'argos-ready'),HTTPS_PROXY='http://127.0.0.1:1')
args=[a.runtime/'pilot.exe',f'127.0.0.1:{http_port}',a.python,'-EsB',a.runtime/'scripts/worker_macos.py','--models',a.models,'--voice',a.cache/'voice-ljspeech/en_US-ljspeech-medium.onnx']
with wave.open(str(a.fixture),'rb') as w:
 assert (w.getnchannels(),w.getsampwidth())==(1,2);rate=w.getframerate();raw=w.readframes(w.getnframes())
samples=struct.unpack('<%dh'%(len(raw)//2),raw)
output=a.output/'input.f32'
with output.open('wb') as f:
 f.write(bytes(48000*4//2))
 for i in range(int((len(samples)-1)*48000/rate)):
  x=i*rate/48000;k=int(x);f.write(struct.pack('<f',(samples[k]*(1-x%1)+samples[k+1]*(x%1))/32768))
 f.write(bytes(48000*4*2))
q=queue.Queue();cons=[];threads=[]
with (a.output/'pilot.log').open('wb') as log:
 child=subprocess.Popen([str(x) for x in args],env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
 try:
  deadline=time.monotonic()+120
  while time.monotonic()<deadline:
   if child.poll() is not None:raise RuntimeError('pilot exited')
   try:
    state=json.loads((a.output/'model.json').read_text())
    if state.get('state')=='ready' and state.get('active')=='large-v3-turbo':break
   except (OSError,ValueError):pass
   time.sleep(.2)
  else:raise TimeoutError('model startup')
  assert state.get('backend')=='cuda',state
  for kind,path in [('original','/captions/original/stream'),('translated','/captions/translated/stream'),('audio','/stream')]:
   c=http.client.HTTPConnection('127.0.0.1',http_port,timeout=60);c.request('GET',path+'?key='+'a'*32);r=c.getresponse();assert r.status==200;cons.append(c)
   def read(kind=kind,r=r):
    event=None
    try:
     while line:=r.readline():
      if line.startswith(b'event: '):event=line[7:].strip()
      elif line.startswith(b'data: ') and event in (b'caption',b'audio'):q.put((kind,json.loads(line[6:])))
    except (OSError,ValueError):pass
   thread=threading.Thread(target=read,daemon=True);threads.append(thread);thread.start()
  feedenv=dict(env, OBS_LAN_FIXTURE_MODEL='large-v3-turbo', OBS_LAN_FIXTURE_ENGINE='argos', OBS_LAN_FIXTURE_SPEECH_GATES='1')
  if a.late:feedenv['OBS_LAN_FIXTURE_ENABLE_LATE']='1'
  else:feedenv.pop('OBS_LAN_FIXTURE_ENABLE_LATE',None)
  with (a.output/'feeder.log').open('wb') as f:
   feed=subprocess.Popen([str(a.feeder),str(output)],cwd=a.feeder.parent,env=feedenv,stdout=f,stderr=f)
   try:
    found=set();deadline=time.monotonic()+60
    while len(found)<3:
     kind,item=q.get(timeout=max(.1,deadline-time.monotonic()))
     if kind=='audio':
      assert item.get('translation_engine')=='argos' and item.get('codec')=='pcm-wav'
      with wave.open(io.BytesIO(base64.b64decode(item['audio'],validate=True))) as wav:assert any(wav.readframes(wav.getnframes()))
     else:assert item.get('text')
     found.add(kind)
    code=feed.wait(timeout=20);assert code==0,code
   finally:
    if feed.poll() is None:feed.terminate();feed.wait(timeout=5)
  report=(a.output/'feeder.log').read_text(errors='replace')
  assert '0 mismatched block(s)' in report,report[-1500:]
  if a.late:assert 'enabled filter after 14 seconds' in report
  print('PASS', 'delayed enable' if a.late else 'enabled from start', 'native filter, Turbo CUDA, original/translated captions and non-silent WAV',flush=True)
 finally:
  for c in cons:c.close()
  if child.poll() is None:child.terminate();child.wait(timeout=5)
  for thread in threads:thread.join(timeout=2)
