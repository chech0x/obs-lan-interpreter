use obs_lan_interpreter_core::{Segment, Segmenter};

#[test]
fn silence_never_emits() {
    let mut sut = Segmenter::new(600, 7_000);
    assert!(sut.push(false, 10_000).is_empty());
}

#[test]
fn closes_once_at_pause_and_keeps_short_internal_pauses() {
    let mut sut = Segmenter::new(600, 7_000);
    assert!(sut.push(false, 200).is_empty());
    assert!(sut.push(true, 1_000).is_empty());
    assert!(sut.push(false, 200).is_empty());
    assert!(sut.push(true, 800).is_empty());
    assert!(sut.push(false, 599).is_empty());
    assert_eq!(sut.push(false, 1), vec![Segment { start_ms: 200, end_ms: 2_200 }]);
    assert!(sut.push(false, 1_000).is_empty());
}

#[test]
fn sustained_speech_splits_without_gaps_and_is_chunk_independent() {
    let mut sut = Segmenter::new(600, 7_000);
    let mut result = sut.push(true, 15_000);
    result.extend(sut.push(false, 600));
    assert_eq!(result, vec![
        Segment { start_ms: 0, end_ms: 7_000 },
        Segment { start_ms: 7_000, end_ms: 14_000 },
        Segment { start_ms: 14_000, end_ms: 15_000 },
    ]);
    let mut granular = Segmenter::new(600, 7_000);
    let mut actual = Vec::new();
    for _ in 0..750 {
        actual.extend(granular.push(true, 20));
    }
    actual.extend(granular.push(false, 600));
    assert_eq!(actual, result);
}
