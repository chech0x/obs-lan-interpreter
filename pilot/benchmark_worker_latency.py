"""Compare baseline and candidate native workers on identical voiced WAV inputs.

Measurements start when a complete phrase is submitted to the worker; they
exclude capture, endpoint detection, HTTP, browser decoding and the speaker.
"""
import argparse
import base64
import io
import json
import math
import os
import queue
import statistics
import struct
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path


def measure(args, worker, phrases, events, recording):
    with tempfile.TemporaryDirectory(prefix="interpreter-latency-") as work:
        settings=Path(work,"settings.json")
        settings.write_text(json.dumps({"source_language": "es", "target_language": "en",
                                         "whisper_model": args.model, "translation_engine": "argos"}),
                            encoding="utf-8")
        env={**os.environ, "OBS_LAN_PILOT_SETTINGS":str(settings),
             "OBS_LAN_PILOT_MODEL_STATE":str(Path(work,"model.json")),
             "OBS_LAN_MAC_ARGOS":str(args.argos), "OBS_LAN_MAC_PCM_WAV":"1",
             "OBS_LAN_WHISPER_GPU":"cpu", "OBS_LAN_MAC_WHISPER_BACKEND":"cpu",
             "OBS_LAN_WORKER_EVENTS":"1" if events else "",
             "OBS_LAN_PILOT_TRACE":"1"}
        bootstrap=("import runpy,sys; worker,site,*args=sys.argv[1:]; "
                   "from pathlib import Path; sys.path[:0]=[str(Path(worker).parent),site]; "
                   "sys.argv=[worker,*args]; runpy.run_path(worker,run_name='__main__')")
        with Path(work,"trace.log").open("w+",encoding="utf-8",errors="replace") as trace:
            child=subprocess.Popen([str(args.python),"-B","-c",bootstrap,str(worker),str(args.argos_site),
                                    "--models",str(args.models),"--voice",str(args.voice),"--default-model",args.model],
                                   env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=trace)
            feed=queue.Queue()
            def pump():
                for raw in child.stdout:
                    feed.put((time.perf_counter(),raw))
                feed.put((time.perf_counter(),b""))
            threading.Thread(target=pump,daemon=True).start()
            try:
                _,line=feed.get(timeout=40)
                assert line.strip()==b"READY",line
                deadline=time.monotonic()+45
                while True:
                    if time.monotonic()>deadline:
                        raise TimeoutError("Whisper model not ready")
                    try:
                        if json.loads(Path(work,"model.json").read_text())["state"]=="ready":
                            break
                    except (OSError, ValueError):
                        pass
                    time.sleep(.05)
                if recording:
                    Path(work,"transcript-request.json").write_text(json.dumps(dict(
                        action="start", id="d"*32, stamp="20261216-120000-000", documents=work)),
                        encoding="utf-8")
                    while True:
                        if time.monotonic()>deadline:
                            raise TimeoutError("transcript recorder not running")
                        try:
                            if json.loads(Path(work,"transcript-status.json").read_text())["state"]=="recording":
                                break
                        except (OSError, ValueError):
                            pass
                        time.sleep(.05)
                rows=[]
                for name, data in [phrases[0],*phrases]:
                    sent=time.perf_counter()
                    child.stdin.write(struct.pack("<I",len(data))+data)
                    child.stdin.flush()
                    times={}
                    deadline=time.monotonic()+20
                    while True:
                        arrived,line=feed.get(timeout=max(.01,deadline-time.monotonic()))
                        if not line:
                            raise RuntimeError("worker exited")
                        packet=json.loads(line)
                        if packet.get("error"):
                            raise RuntimeError(packet["error"])
                        ms=(arrived-sent)*1000
                        kind=packet.get("event")
                        if kind in ("original","translated"):
                            times[kind]=ms
                        if packet.get("audio"):
                            if kind=="audio" and packet.get("stream_part")==1:
                                continue
                            assert packet["translation_engine"]=="argos", packet["translation_engine"]
                            with wave.open(io.BytesIO(base64.b64decode(packet["audio"]))) as wav:
                                assert wav.getnframes()>0
                            rows.append(dict(case=name, original=times.get("original",ms),
                                             translated=times.get("translated",ms), audio=ms,
                                             text=(packet["es"],packet["en"])))
                            break
                return rows[1:]
            except Exception:
                trace.seek(0)
                print(trace.read()[-14000:])
                raise
            finally:
                child.kill()
                child.wait(5)


def wav_variants(path):
    with wave.open(str(path),"rb") as wav:
        params=wav.getparams()
        assert params.nchannels==1 and params.sampwidth==2
        samples=[n for n, in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]
    rate=16000
    frames=[]
    for j in range((len(samples)-1)*rate//params.framerate):
        i,f=divmod(j*params.framerate,rate)
        frames.append(struct.pack("<h",round((samples[i]*(rate-f)+samples[i+1]*f)/rate)))
    params=params._replace(framerate=rate)
    lengths=(("short",min(len(frames),rate*2)),("medium",len(frames)))
    for name, length in lengths:
        parts=frames[:length]
        yield name, to_wav(parts,params)
    long=(frames+[b"\0\0"]*(rate//8)+frames)[:(256000-44)//2]
    if len(long)>len(frames):
        yield "long", to_wav(long,params)


def to_wav(parts,params):
    buf=io.BytesIO()
    with wave.open(buf,"wb") as wav:
        wav.setparams(params)
        wav.writeframes(b"".join(parts))
    return buf.getvalue()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("python","baseline","models","voice","argos","argos-site"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--model",default="small")
    p.add_argument("--repeats",type=int,default=3)
    args=p.parse_args()
    candidates=list(wav_variants(Path(__file__).with_name("fixtures")/"synthetic-es.wav"))
    phrases=candidates*args.repeats
    for recording in (False,True):
        baseline=measure(args,args.baseline,phrases,False,recording)
        candidate=measure(args,Path(__file__).resolve().with_name("worker_macos.py"),phrases,True,recording)
        for name,_ in candidates:
            left,right=([x for x in rows if x["case"]==name] for rows in (baseline,candidate))
            assert [x["text"] for x in left]==[x["text"] for x in right], (left,right)
            def metrics(rows):
                keys=("original","translated","audio")
                result={}
                for key in keys:
                    samples=sorted(x[key] for x in rows)
                    result[key]={"median_ms":round(statistics.median(samples),1),
                                 "p95_ms":round(samples[math.ceil(.95*len(samples))-1],1)}
                return result
            print(json.dumps(dict(case=name,recording=recording,n=len(left),
                                  baseline=metrics(left),candidate=metrics(right),same_text=True)),flush=True)


if __name__=="__main__":
    main()
