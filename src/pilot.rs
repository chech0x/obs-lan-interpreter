//! Pilot bridge for 48 kHz mono f32 input in 20 ms blocks.
use crate::Segmenter;
use std::collections::VecDeque;

pub fn downsample_48k(input: &[f32]) -> Vec<i16> {
    input.chunks_exact(3).map(|group| {
        let value = group.iter().map(|x| if x.is_finite() { *x } else { 0. }).sum::<f32>() / 3.;
        (value.clamp(-1.,1.) * 32_767.) as i16
    }).collect()
}
pub fn wav_16k(samples: &[i16]) -> Vec<u8> {
    let size = u32::try_from(samples.len()*2).expect("pilot samples must be bounded");
    let mut out=Vec::with_capacity(44+size as usize);
    out.extend(b"RIFF");out.extend((36+size).to_le_bytes());out.extend(b"WAVEfmt ");
    out.extend(16u32.to_le_bytes());out.extend(1u16.to_le_bytes());out.extend(1u16.to_le_bytes());
    out.extend(16_000u32.to_le_bytes());out.extend(32_000u32.to_le_bytes());
    out.extend(2u16.to_le_bytes());out.extend(16u16.to_le_bytes());
    out.extend(b"data");out.extend(size.to_le_bytes());
    for sample in samples {out.extend(sample.to_le_bytes());}
    out
}

pub struct PhraseInput {
    detector: Segmenter, data: VecDeque<i16>, start_ms: u64, clock_ms: u64,
    retained_ms:u64, pause_ms:u64, threshold:f64,
}
impl PhraseInput {
    pub fn new(pause_ms:u64,max_ms:u64,threshold:i16)->Self {
        let retained_ms=pause_ms+max_ms+40;
        Self {detector:Segmenter::new(pause_ms,max_ms),data:VecDeque::with_capacity(retained_ms as usize*16),start_ms:0,clock_ms:0,retained_ms,pause_ms,threshold:f64::from(threshold)}
    }
    pub fn push(&mut self,block:&[f32])->Vec<Vec<i16>> {
        assert_eq!(block.len(),960);
        let samples=downsample_48k(block);
        let energy=samples.iter().map(|&x|f64::from(x).powi(2)).sum::<f64>()/320.;
        self.data.extend(samples);
        self.clock_ms+=20;
        let mut result=Vec::new();
        for segment in self.detector.push(energy>=self.threshold.powi(2),20) {
            let a=(segment.start_ms-self.start_ms) as usize*16;
            let b=(segment.end_ms-self.start_ms) as usize*16;
            if segment.end_ms-segment.start_ms>=180 { result.push(self.data.range(a..b).copied().collect()); }
        }
        if self.clock_ms-self.start_ms>self.retained_ms {
            self.data.drain(..320); self.start_ms+=20;
        }
        result
    }
    pub fn finish(&mut self)->Vec<Vec<i16>> {
        let mut result=Vec::new();
        for _ in 0..self.pause_ms.div_ceil(20) {result.extend(self.push(&[0.;960]));}
        result
    }
}
