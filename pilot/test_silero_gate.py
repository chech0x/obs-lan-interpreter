import unittest
import numpy as np
from silero_gate import FRAME,CONTEXT,OptionalVeto,SileroVeto
class Fixture:
    def __init__(self, values):
        self.values=iter(values)
        self.inputs=[]
    def run(self,outputs,input):
        self.inputs.append(input["input"].copy())
        return np.array([[next(self.values)]]),input["state"]
class TestSilero(unittest.TestCase):
    def test_run_requires_consecutive_voice_and_preserves_overlap(self):
        f=Fixture([.53,.80,.59])
        data=np.full(FRAME*3,1234,dtype="<i2").tobytes()
        self.assertTrue(SileroVeto(session=f).passes(data))
        self.assertEqual(len(f.inputs),3)
        self.assertFalse(f.inputs[0][0,:CONTEXT].any())
        self.assertTrue(np.all(f.inputs[1][0,:CONTEXT] == f.inputs[0][0,-CONTEXT:]))
    def test_noise_with_one_spike_does_not_pass(self):
        f=Fixture([.1,.95,.15])
        self.assertFalse(SileroVeto(session=f).passes(bytes(FRAME*3*2)))
    def test_not_enough_audio_defaults_to_current_gate(self):
        self.assertTrue(SileroVeto(session=Fixture([])).passes(bytes(FRAME*2)))
    def test_model_failure_disables_optional_detector(self):
        reports=[]
        v=OptionalVeto("fixture",reports.append,factory=lambda _:SileroVeto(session=Fixture([float("nan")])))
        self.assertTrue(v.passes(bytes(FRAME*3*2)))
        self.assertTrue(v.passes(bytes(FRAME*3*2)))
        self.assertEqual(len(reports),1)
if __name__=="__main__":
    unittest.main()
