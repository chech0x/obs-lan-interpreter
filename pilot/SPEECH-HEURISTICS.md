# Speech admission in the local companion

The native Windows/macOS companion filters only the copy sent to the
translation worker. OBS audio, capture timing, the Rust transport and the
listener/overlay protocol are unchanged.

1. A 20 ms RMS floor (starting point -55 dBFS) rejects digital silence
   and nearly empty windows before WebRTC VAD. WebRTC positives must
   have energy and form a short cluster; the strongest local second
   counts even after a long pause.
2. A tightly scoped spectral-stability test rejects sustained almost
   invariant tones and chords even when WebRTC calls them voice.
   This is not general-purpose music detection, source separation or
   singing recognition. Optional multi-label event evidence has an
   explicit policy: independent strong speech can coexist with music.
3. Whisper decodes each accepted copied segment without reusing previous
   text or a temperature fallback. Its token probabilities are aggregated
   by duration, not by taking the highest score. This build exposes that
   geometric token probability, not an independent segment-level
   no-speech probability or average log-probability. Unavailable evidence
   remains unknown rather than being set to zero or inferred.
4. The post-decoder guard uses acoustics plus confidence and repetition.
   Common artifact phrases like "gracias" or subtitle credits are signals,
   not a vocabulary ban. Strong real speech can include these exact words.
   Rejected source text does not reach Argos; rejected output does not
   reach Piper or the radio.

Thresholds are initial ones calibrated on synthetic fixtures, not a guarantee
for every room, voice, recording level or music bed. Production does not log
PCM or rejected text. No new runtime download is required for this change.

### Local verification

From the repo root, with the already prepared native companion Python:

    cd pilot
    python -B -m unittest test_speech_gate test_mac_translation test_wav_packet test_settings_contract
    python -B check_speech_heuristics.py <verified-ggml-base.bin> <verified-voice-directory> --argos <verified-model-directory>

The smoke accepts already verified files and uses an isolated scratch copy
of the Whisper model. It feeds the real worker a checked-in synthetic voice,
silence, and generated instrumental tones. Keep a separate evaluation set
with speech over music, varied music-only, singing, quiet speech and pauses
before claiming recall, false-positive rates, or latency in a real venue.

A neural VAD for ambiguous segments and a music/singing classifier are separate
layers. Validate model integrity, license, latency and speech recall before
making either one a runtime default. In particular, VAD alone cannot
reliably distinguish singing from spoken words.
