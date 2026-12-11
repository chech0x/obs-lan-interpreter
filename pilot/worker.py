"""Windows lab adapter: existing WSL Whisper Docker and a local Piper voice."""
import argparse
import base64
import json
import os
import struct
import subprocess
import sys
import tempfile
import wave

from piper import PiperVoice

WHISPER = r"""
import base64, io, json, sys, wave
import numpy as np
import whisper
model = whisper.load_model('small', device='cuda')
print('READY',flush=True)
for line in sys.stdin:
    try:
        params=json.loads(line)
        with wave.open(io.BytesIO(base64.b64decode(params['wav'],validate=True))) as w:
            if (w.getnchannels(),w.getsampwidth(),w.getframerate())!=(1,2,16000):
                raise ValueError('expected WAV PCM16 mono at 16k')
            audio=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768.
        hint=params.get('hint') or None
        kwargs=dict(language='es',temperature=0.0, initial_prompt=hint,verbose=None,
                    condition_on_previous_text=False)
        es=model.transcribe(audio,task='transcribe',**kwargs)['text'].strip()
        en=model.transcribe(audio,task='translate',**kwargs)['text'].strip() if es else ''
        print(json.dumps(dict(es=es,en=en)),flush=True)
    except Exception as exc:
        print(json.dumps(dict(error=type(exc).__name__)),flush=True)
"""

def read_exact(stream,n):
    data=bytearray()
    while len(data)<n:
        chunk=stream.read(n-len(data))
        if not chunk:
            if not data:return None
            raise EOFError("partial frame")
        data.extend(chunk)
    return bytes(data)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--voice",required=True)
    a.add_argument("--hint",default="ENFA.")
    args=a.parse_args()
    voice=PiperVoice.load(args.voice)
    with subprocess.Popen(
        ["wsl.exe","--exec","docker","exec","-i","local-whisper-ui","/app/.venv/bin/python","-u","-c",WHISPER],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf-8", bufsize=1
    ) as proc:
        if proc.stdout.readline().strip()!="READY": raise RuntimeError("Local Whisper did not start")
        print("READY",flush=True)
        while raw := read_exact(sys.stdin.buffer,4):
            n=struct.unpack("<I",raw)[0]
            if n<44 or n>256000:raise ValueError("invalid WAV length")
            wav=read_exact(sys.stdin.buffer,n)
            if wav is None:raise EOFError("missing WAV")
            try:
                proc.stdin.write(json.dumps({"wav":base64.b64encode(wav).decode("ascii"),"hint":args.hint})+"\n")
                proc.stdin.flush()
                result=json.loads(proc.stdout.readline())
                if result.get("en"):
                    import io
                    buf=io.BytesIO()
                    with wave.open(buf,"wb") as result_wav: voice.synthesize_wav(result["en"],result_wav)
                    audio=subprocess.run(["ffmpeg.exe","-nostdin","-v","error","-i","pipe:0",
                        "-c:a","libmp3lame","-b:a","64k","-write_xing","0","-f","mp3","pipe:1"],
                        input=buf.getvalue(),capture_output=True,check=True,timeout=8).stdout
                    if not audio:raise ValueError("no synthesized audio")
                    result["mp3"]=base64.b64encode(audio).decode("ascii")
                print(json.dumps(result),flush=True)
            except Exception as exc:
                print(json.dumps({"error":type(exc).__name__}),flush=True)
        proc.stdin.close()

if __name__=="__main__":main()
