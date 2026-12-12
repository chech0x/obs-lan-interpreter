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

### Extended local scorecard (F06)

Add `--benchmark-spanish-voice <es_ES-davefx-medium.onnx>` to the smoke
command above, with the verified voice and adjacent `.onnx.json` already
available locally. This scorecard prints JSON lines; it reports known failures
instead of treating them as passing assertions. It checks acoustic admission
separately from end-to-end Spanish keyword, English meaning and audio output.
Piper synthesizes the Spanish samples with stochastic noise disabled. Other
fixtures are seeded noise, generated instruments, and formant-weighted vowels
with vibrato (a proxy, not recorded singing). It uses no user audio.

Baseline on Windows native runtime, Whisper Base CPU, both translation paths:

| Fixture group | Acoustic gate | Complete worker |
| --- | --- | --- |
| Digital silence and quiet colored noise | Rejected 2/2 | No audio 2/2 |
| Modulated noise, moving instruments, synthetic singing proxy with and without instruments | Admitted 4/4 | False audio 4/4 in both paths |
| Standalone “Gracias”, RMS 72/145/1200 (over voiced fixture) | Rejected 72, admitted 145/1200 | Miss at 72; misrecognized twice |
| Quiet “Muchas gracias por escuchar la radio” at RMS 145 | Admitted | Correct Spanish and English in both paths |
| “La familia escucha la radio local”, quiet or over instruments | Admitted 2/2 | Audio in both paths, but “familia” misrecognized as “media” |

Do not bump the energy threshold or block “gracias” based on this scorecard:
the rejected conditions include some of the quietest real speech, while the
instrument and vowel-like false positives can be louder than speech. Test a
noise-specific guard and separate music/singing evidence with real,
freely reusable recordings and a holdout before changing production defaults.
The “familia” error occurs in the shared Spanish transcription, before Argos.
These counts are per synthetic fixture, not population rates; the scorecard
does not measure microphone behavior, chunk segmentation, OBS or LAN delivery.

### Independently licensed holdout: experimental second VAD

This is a **benchmark-only** option, not part of the plugin or installer.
Save the original files locally under these names (the script checks SHA-256):

- `solo.ogg`: [Gracias (español)](https://commons.wikimedia.org/wiki/File:Gracias_(espa%C3%B1ol).ogg), Poniol60, CC BY-SA 3.0.
- `context.wav`: [Muchas gracias](https://commons.wikimedia.org/wiki/File:LL-Q1321_(spa)-Mentxuwiki-muchas_gracias.wav), Mentxuwiki/Lingua Libre, CC0.
- `piano.ogg`: [E-flat major piano](https://commons.wikimedia.org/wiki/File:Eb_major_piano.ogg), ROUX, CC0.
- `silero_vad.onnx`: Obtain the exact [Silero v6.2.3 official repository file](https://github.com/snakers4/silero-vad/blob/5cd7945676eb32225748052e2e6a0580e4686a08/src/silero_vad/data/silero_vad.onnx), MIT, SHA-256 pinned in the benchmark.

Append `--holdout <directory-of-audio> --silero-holdout-model <silero_vad.onnx>`
to the local smoke command, without the synthetic Spanish voice flag. The
script requires ffmpeg to read the public samples, uses the staged Piper
ONNX runtime on one CPU thread, and does not download anything. The trial
adds a second check only for chunks the current gate admits, requiring two
consecutive 32 ms frames with probability at least 0.55. The real worker is
run once per input/engine; because the candidate acts only as a veto and
does not edit audio, the comparison derives candidate output by masking the
real worker decision. No audio is redistributed in this repository.

| Independent fixture | Current gate + real worker (both paths) | With experimental veto |
| --- | --- | --- |
| Acoustic piano, first 4 s | False audio | Suppressed |
| Same acoustic piano, next 4 s | False audio | False audio |
| Independent synthetic friction pulses | False audio | Suppressed |
| Standalone “Gracias”, normal | Correct | Correct |
| Standalone “Gracias”, quiet | No output | No output |
| “Muchas gracias”, quiet | Correct | Correct |
| “Gracias” over piano | No output | No output |
| “Muchas gracias” over piano | Correct | Correct |

That is **3→1 false emissions on 3 non-speech fixtures**, with **3/5**
correct speech clips in both conditions. Both acoustic gates admitted all
5 speech fixtures, so the two remaining misses occurred after admission.
In this run the second check took 2–5 ms when it found consecutive voice
frames early and 16–18 ms when checking a full four-second negative on the
Windows test CPU. This one performance datapoint excludes model load.

Keep the veto experimental: one piano passage still triggers it and an
earlier standalone Silero test also admitted a sustained synthetic chord.
There is no independent real singing in this holdout; two piano windows
come from one recording and are not independent samples. Next expand the
corpus to additional freely licensed speakers and music/singing, then
measure the two post-admission short-phrase failures separately.
