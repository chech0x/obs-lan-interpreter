use obs_lan_interpreter_core::pilot::{wav_16k, downsample_48k, PhraseInput};
#[test]
fn wav_header_has_expected_rate_and_data() {
    let wav = wav_16k(&[1,-2,3]);
    assert_eq!(&wav[..4],b"RIFF"); assert_eq!(&wav[24..28],&16000u32.to_le_bytes());
    assert_eq!(&wav[40..44],&6u32.to_le_bytes()); assert_eq!(&wav[44..],&[1,0,254,255,3,0]);
}
#[test]
fn downsampling_preserves_dc_and_clips_without_nan() {
    assert_eq!(downsample_48k(&[0.5,0.5,0.5,10.0,10.0,10.0,f32::NAN,0.0,0.0]),vec![16383,32767,0]);
}
#[test]
fn flushes_one_phrase_and_never_emits_silence() {
    let mut p=PhraseInput::new(600,7_000,90);
    for _ in 0..20 { assert!(p.push(&[0.0;960]).is_empty()); }
    for _ in 0..15 { assert!(p.push(&[0.05;960]).is_empty()); }
    for _ in 0..29 { assert!(p.push(&[0.0;960]).is_empty()); }
    let out=p.push(&[0.0;960]);assert_eq!(out.len(),1);
    assert_eq!(out[0].len(),4800);
    assert!(p.finish().is_empty());
}
