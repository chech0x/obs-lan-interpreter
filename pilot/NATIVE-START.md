# Native first-use prototype (Apple Silicon only)

This branch is a prototype, not the public release. The Windows and Intel Mac
packages remain unchanged. No launch agent, login item, terminal command, or
runtime package installation is needed by a user of the **opt-in prototype
package** if a compatible runtime is ultimately cleared and bundled. This branch builds only a test bundle in a disposable runner.

- On first creation of the 48 kHz LAN Interpreter filter, OBS launches the
  private packaged helper with POSIX spawn (not a shell). An already-running
  manual fixture with OBS_LAN_PILOT=1 is not interfered with.
- The helper verifies the bundled or cached Piper voice, uses the existing
  checked model-on-demand state machine, and enables optional verified Argos
  only when its Python dependencies and either bundled or cached data exist.
- The private-LAN listener is port 8765, and the PCM input remains loopback
  8766. Network or bind failure is visible in filter properties, without
  terminating another listener. The radio is announced only after authenticated
  HTTP checks. The QR uses the actual LAN IP (not dependent on Bonjour lookup)
  and stays in a private per-session directory until shutdown.
- OBS owns a close-on-exec pipe, so ordinary close or unexpected OBS death
  causes EOF. The companion withdraws Bonjour, signals only its starting child
  process groups, bounds waits, and deletes its private QR and ready marker.
  Cutoff is by ownership, not elapsed session time. Hard crashes of the helper
  still require native OS verification of orphan cleanup.
- Existing macOS local-network permissions and firewall prompts still apply.

## Build-time contract (not a user prerequisite)

The opt-in build input **OBS_LAN_MAC_BUNDLED_RUNTIME** points at a vetted
relocatable arm64 runtime directory containing:

- python/bin/python3.12 and its private standard library and wheels;
- `pilot` (the Rust arm64 release binary built with --locked);
- `voice/en_US-ljspeech-medium.onnx` and `.onnx.json` (existing SHA-256/size
  verification, no alternate download);
- optionally `argos/` with a verified ES→EN asset tree, plus the requisite
  pinned Python wheels already in the private runtime.

The package build copies the companion scripts, rejects external symlinks,
tests runtime relocatability, verifies key binary architectures and voice
integrity, then signs nested Mach-O files before the OBS bundle. This branch
does **not** provision release CI with that payload. Public release CI needs a trusted
pinned standalone Python 3.12 arm64 distribution, a locked/hash-checked wheel
set and associated redistribution notices. Review Piper voice rights and
FFmpeg GPL/source obligations before shipping binaries. Do not ship this
prototype before a clean macOS M2 test of load/signed runtime libraries,
starting OBS normally, first-use Whisper download/progress/error/retry,
optional Argos, listening from a phone, port conflict, disable/remove-filter
semantics, OBS close/crash, and repeated restart. Actual signing and
notarization need the normal Apple release credentials.

The isolated tests run with `python -B pilot/test_native_start.py`. The native
POSIX pipe integration test can run on a local Unix fixture with
`python -B pilot/test_native_spawn.py`; it does not load OBS or prove Darwin
signing, process flags, or permissions. It uses no existing GUI application.

## Private CI recipe

The opt-in manual workflow runs only on native Apple Silicon. It fetches
[Astral CPython 3.12.16 (2026-12-08)](https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261208)
`aarch64-apple-darwin-install_only`, SHA-256
`2489be68bae32f9537f3eea1942f975db9dde5d7b75da35e94adca97657e3c90`.
The test voice, [Piper LJSpeech Medium](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/en/en_US/ljspeech/medium/MODEL_CARD),
has a public-domain training source. The upstream model bytes and config are
both size- and SHA-256-pinned in `native_voice.py`; only the runner downloads
them, and no voice file is shipped here. This is not clearance to redistribute
voice weights: read [Piper’s licensing guidance](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md)
and [the training-chain list](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/COMMERCIAL_USE.md).
The experimental native smoke never selects or stages Lessac.

`OBS_LAN_CI_NATIVE_SMOKE=1 bash pilot/check-native-ci.sh` resolves binary wheels
only against PyPI and records their SHA-256s, installs them offline from that
wheelhouse, and moves the runtime before testing imported libraries and actual
Piper/FFmpeg synthesis. The direct dependencies are pinned; transitive hashes
are an audit log, not yet a lock. Set `OBS_LAN_CI_NATIVE_ARGOS=1` to check the
optional Argos preparation as well. Afterwards, the runner compiles/signs
ad hoc and loads the bundle headlessly, with the capture-only override to
avoid starting a LAN service. Native process fixtures separately verify the
OBS-owner EOF contract. No PKG, uploads, release, credentials, real user data,
or microphone are involved.

A signed distributable, real first-use OBS on an M2, phone experience and
runtime dependency redistribution remain separate go/no-go gates. The usual
non-native package/ZIP and its existing manual trial paths are unchanged.

## Transport recovery

The Apple Silicon companion probes the already authenticated radio HTTP
listener with a separate capability for each owned child. Silence, missing
chunks, and a busy or not-yet-loaded model do not count as failures. Three
consecutive misses (or a child exit) trigger recovery only while the OBS
owner pipe is still open. The old child is retired and its media heartbeat
cleared; four attempts use 0.5, 1, 2 and 4 second backoffs. A stable run
replenishes that retry budget. If a different process takes the port, the
companion does not evict it or change ports.

The listening URL, QR file bytes and Bonjour announcement remain unchanged
through a successful recovery. A terminal failure removes the QR and media
heartbeat and stops the companion's announcement. The same per-session
access key is kept; only the private health capability changes. The QR will
need to change if the Mac changes IP or an OBS session is restarted, which
is outside this recovery scope.

The native CI smoke runs policy tests and a real ephemeral-loopback Rust
process fixture. It tests replacement after an owned process exits,
including browser authorization and transport without model readiness.
There is no microphone, live OBS session, or external Bonjour registration.


## Private package proof (not a release)

The hosted Apple Silicon test runs pkgbuild and productbuild under an opt-in
CI guard, expands the result under private scratch via pkgutil, checks the
home-domain metadata and exact plugin path, distinguishes the embedded
architecture, verifies the ad-hoc sealed module, and loads the extracted
bundle in libOBS without opening a radio. OBS must discover native-runtime
via the loaded module's resources. The runtime inside the expanded package
must run its own Python/Piper/FFmpeg pipeline from the new path with verified
LJSpeech loaded from a separate downloaded cache. Optional Argos assets
likewise stay outside the package. Neither voice weights nor Whisper weights
travel in this payload.

The test package is unsigned and intentionally never installs, publishes,
exports a package, or requests notarization. The scratch directory is removed
even on failure. The CI voice cache simulates a separately fetched model; it is
not evidence of a public license or a Mac Gatekeeper/install test.


### English voice on first use

Once a private network and the OBS session owner are established, the companion
checks the private per-user voice-ljspeech cache. An intact, hash-verified
cache needs no voice download on later runs. On first use it downloads just
the two pinned Piper LJSpeech Medium files upstream (approximately 64 MB) to
private staging. The OBS filter displays the preparation state; the radio and
its watchdog do not start until both files are verified. The companion waits
at most 90 seconds per download attempt, then retires its child and displays
the Retry control. Closing OBS cancels the attempt, removes partial staging,
and prevents activation or retry. The separately fetched model is not added to
the installer. Voice downloading does not decide whether Whisper needs its own
first-use model download.


### Optional Argos ES to EN

Whisper remains the default and keeps running during Argos preparation.
When the test runtime has the pinned CTranslate2, Sacremoses and subword-nmt
dependencies, choose "Preparar Argos ES a EN" in the filter's settings to fetch
the pinned 285 MB archive. The companion checks the archive and the extracted
files before committing them to the private cache. A missing dependency or a
failed download is not reported as ready. A failed or timed-out preparation
can be explicitly retried, and closing OBS stops the owned download.

Select Argos after the filter shows it is ready, with source Spanish and
destination English. There is no restart of OBS or its network listener;
the same process loads Argos only when selected. A validated previous cache
does not download again. The package does not contain Argos model weights.
An ARM64 test runtime built without the optional wheels will not offer
preparation, and this is not a statement about redistribution rights.


### Extracted filter to radio, in private CI

After the normal package expansion and signature verification, the native smoke
recipe makes a disposable copy at the exact home-relative plugin path under a
synthetic HOME. The only substituted scripts in that resealed copy are CI
observers: bind two ephemeral loopback ports, suppress Bonjour, expose the test
link only inside scratch, and suspend only the first owned Rust process. The
compiled filter and the speech service code are unchanged. Whisper Base and the
English Piper voice are verified caches outside the bundle. Test code, ports and
fault controls are absent from the actual package.

A headless libOBS host creates the filter and feeds the same prerecorded
Spanish clip twice. The browser-equivalent client checks 403 without the key,
then authenticates, receives private loopback SSE audio and verifies the
Piper MP3 before and after the owned transport is recovered. The test asserts
the listening address and QR bytes are unchanged, the original PCM is intact,
and closing libOBS releases both listening ports and leaves no owned Rust or
speech worker. This is a local CI test, not a test of physical capture, Bonjour,
a real installation, or phone playback.
