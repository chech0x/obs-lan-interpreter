import base64,json,os,subprocess,sys,time,urllib.request
runtime,fixture=sys.argv[1:]
http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
with http.open("http://127.0.0.1:8767/stream",timeout=5) as stream:
    assert stream.headers.get_content_type()=="text/event-stream"
    # Establish the subscriber before the real OBS source emits frames.
    with subprocess.Popen([os.path.join(runtime,"feed-obs.exe"),fixture],cwd=runtime,env={**os.environ,"OBS_LAN_PILOT":"1"},stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True, encoding="utf-8", errors="replace") as obs:
        started=time.monotonic()
        received=[]
        for line in stream:
            if line.startswith(b"data: "):
                segment=json.loads(line[6:])
                raw=base64.b64decode(segment["mp3"],validate=True)
                assert segment["es"] and segment["en"]
                subprocess.run(["ffmpeg.exe","-nostdin","-v","error","-i","pipe:0","-f","null","-"],input=raw,check=True,timeout=8)
                received.append(segment)
                print(f"Browser-equivalent SSE chunk {len(received)}: {len(raw)} MP3 bytes, received {time.monotonic()-started:.2f}s after OBS input start",flush=True)
                if len(received)==2:break
            if time.monotonic()-started>25:break
        logs,_=obs.communicate(timeout=14)
        print(next((line for line in logs.splitlines() if "OBS original verified" in line),logs[-900:]))
        assert obs.returncode==0 and received
        print(f"Confirmed actual OBS PCM -> Rust segments -> Whisper/Piper -> SSE: {len(received)} chunks.",flush=True)
