"""Experimental second opinion on audio already admitted by the speech gate."""
import hashlib
import math
from pathlib import Path

import numpy as np

SHA256 = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"
FRAME, CONTEXT, RATE = 512, 64, 16000


class SileroVeto:
    def __init__(self, model=None, *, session=None, threshold=.55):
        if session is None:
            import onnxruntime as ort
            asset=Path(model)
            if asset.is_symlink() or asset.stat().st_size>5_000_000:
                raise ValueError("invalid Silero model path")
            data=asset.read_bytes()
            if hashlib.sha256(data).hexdigest()!=SHA256:
                raise ValueError("unexpected Silero model digest")
            opt=ort.SessionOptions()
            opt.intra_op_num_threads=opt.inter_op_num_threads=1
            session=ort.InferenceSession(data,sess_options=opt,providers=["CPUExecutionProvider"])
        self.session=session
        self.threshold=threshold

    def passes(self, pcm):
        samples=np.frombuffer(pcm[:len(pcm)//2*2],dtype="<i2").astype(np.float32)/32768.
        if len(samples)<2*FRAME:
            return True # Insufficient evidence: leave the current decision alone.
        state=np.zeros((2,1,128),np.float32)
        value=np.zeros((1,CONTEXT+FRAME),np.float32)
        sr=np.array(RATE,dtype=np.int64)
        prior=False
        for offset in range(0,len(samples)-FRAME+1,FRAME):
            value[0,CONTEXT:]=samples[offset:offset+FRAME]
            confidence,state=self.session.run(None,dict(input=value,state=state,sr=sr))
            score=float(confidence.item())
            if not math.isfinite(score) or not 0<=score<=1:
                raise ValueError("invalid Silero score")
            hot=score>=self.threshold
            if prior and hot:
                return True
            prior=hot
            value[0,:CONTEXT]=value[0,-CONTEXT:]
        return False


class OptionalVeto:
    def __init__(self, model, report, *, factory=SileroVeto):
        self.detector=None
        self.report=report
        if model:
            try:
                self.detector=factory(model)
            except Exception:
                report("Silero experimental no disponible; se conserva el filtro habitual")

    def passes(self, pcm):
        if self.detector is None:
            return True
        try:
            return self.detector.passes(pcm)
        except Exception:
            self.detector=None
            self.report("Silero experimental falló; se conserva el filtro habitual")
            return True
