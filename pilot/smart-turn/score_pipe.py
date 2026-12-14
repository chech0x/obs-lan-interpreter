"""Local Smart Turn CPU subprocess. No network, bounded PCM-only messages."""
import hashlib,struct,sys
from pathlib import Path
import numpy as np
import onnxruntime as ort
from whisper_features_upstream import compute_whisper_log_mel_features
MAX_BYTES=256000
SHA="2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"
model=Path(__file__).with_name("smart-turn-v3.2-cpu.onnx")
if hashlib.sha256(model.read_bytes()).hexdigest()!=SHA:
    raise RuntimeError("Smart Turn model integrity check failed")
opts=ort.SessionOptions()
opts.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
opts.inter_op_num_threads=opts.intra_op_num_threads=1
opts.add_session_config_entry("session.intra_op.allow_spinning","0")
session=ort.InferenceSession(str(model),opts,providers=["CPUExecutionProvider"])
r,w=sys.stdin.buffer,sys.stdout.buffer
warm = compute_whisper_log_mel_features(np.zeros(128000,dtype=np.float32),do_normalize=True)[None]
session.run(None,{"input_features":warm})
w.write(b"RDY1");w.flush()
while head:=r.read(4):
    if len(head)!=4: break
    n,=struct.unpack("<I",head)
    if n%2 or not 0<n<=MAX_BYTES: break
    pcm=r.read(n)
    if len(pcm)!=n:break
    try:
        x=np.frombuffer(pcm,dtype="<i2").astype(np.float32)/32768
        x=np.pad(x,(128000-len(x),0))
        f=compute_whisper_log_mel_features(x,do_normalize=True)[None]
        p=float(session.run(None,{"input_features":f})[0].item())
    except Exception: p=float("nan")
    w.write(struct.pack("<f",p));w.flush()
