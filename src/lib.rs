//! Pure segmentation policy. Runs on the worker, never in the OBS callback.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Segment {
    pub start_ms: u64,
    pub end_ms: u64,
}

pub struct Segmenter {
    pause_ms: u64,
    max_ms: u64,
    clock_ms: u64,
    pending: Option<Segment>,
}

impl Segmenter {
    pub fn new(pause_ms: u64, max_ms: u64) -> Self {
        assert!(pause_ms > 0 && max_ms > 0);
        Self { pause_ms, max_ms, clock_ms: 0, pending: None }
    }

    pub(crate) fn preview(&self, minimum_quiet_ms:u64) -> Option<Segment> {
        self.pending.filter(|p| self.clock_ms-p.end_ms>=minimum_quiet_ms)
    }

    pub(crate) fn take_early(&mut self, exact: Segment, min_quiet: u64) -> Option<Segment> {
        if self.preview(min_quiet) == Some(exact) { self.pending.take() } else { None }
    }

    /// Classifies a contiguous interval on the audio timeline, not wall-clock time.
    pub fn push(&mut self, voiced: bool, duration_ms: u64) -> Vec<Segment> {
        let mut cursor = self.clock_ms;
        self.clock_ms = cursor.saturating_add(duration_ms);
        let mut emitted = Vec::new();
        if !voiced {
            let should_close = self.pending.is_some_and(|pending| {
                let silence = self.clock_ms - pending.end_ms;
                let span = self.clock_ms - pending.start_ms;
                silence >= self.pause_ms || span >= self.max_ms
            });
            if should_close {
                emitted.extend(self.pending.take());
            }
            return emitted;
        }

        while cursor < self.clock_ms {
            let pending = self.pending.get_or_insert(Segment {
                start_ms: cursor,
                end_ms: cursor,
            });
            let cap = pending.start_ms.saturating_add(self.max_ms);
            cursor = self.clock_ms.min(cap);
            pending.end_ms = cursor;
            if cursor == cap {
                emitted.extend(self.pending.take());
            }
        }
        emitted
    }
}

pub mod pilot;
