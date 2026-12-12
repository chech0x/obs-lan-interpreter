# OBS LAN Interpreter: native release conformance checkpoint

Baseline: 5654f485df825dc9a968e0aad929a0b1b48515b8. The previous temporary CMS transport is excluded; its branch remains untouched.

## Problem

The existing `releases.yml` verifies three capture-only packages by filename and checksum, then publishes only the legacy Apple pilot, which is a different assembly. Both standalone legacy Mac workflows independently upload their old packages. A passing matrix and approval variable therefore do not prove that the candidate consists of the current product on three platforms. Do not enable INTERPRETER_PUBLIC_DISTRIBUTION_APPROVED with this workflow.

## Reachable replacement

1. Keep SemVer tags restricted to the default branch ancestry. Manual and PR runs read-only, run the same isolated package recipe as a tag and never export package files. Legacy model and capture jobs remain useful but are never providers for a product package.
2. Native providers: Windows x64 host runner uses normal -NativeThin, windows_thin_package.py and extracted libOBS; add full cold and cached offline Whisper and Argos proof on the exact ZIP. ARM64 uses check-native-ci.sh with thin, source receipt, Whisper and Argos. Intel uses check-intel-ci.sh with pinned native wheel+sources, no Rosetta, both engines, and explicit review of the supported ONNX/Piper runtime. Neither Mac lane should substitute the old scripted pilot. Before staged public export, audit Qt linked from OBS and source/license inventories; if needed add official signing/notarization and check hashes afterward.
3. Each product provider returns a concrete build receipt containing platform, signed installer digest, source digest, exact commit, tag and run, product namespace, and per-scenario verdicts. Reject absent/duplicate receipts, private/synthetic provenance, incomplete scopes or mismatched content, instead of falling back to a capture-only file. Ensure archive inventory and linker tests precede the receipt and prove the installed bytes or extraction hashes are the final exported bytes.
4. Read-only gate runs on tag, requires explicit distribution approval, successful results and exactly one verified package/source pair for all platform jobs from the same run. A protected environment with contents:write only for final draft publication checks the approval and gate output again. Use strictly named installers/source + SHA256SUMS; verify server SHA and inventory before setting one draft release public for the tag. No older workflow artifact is accepted or referenced.
5. Operators manually validate a clean real Mac Intel/ARM and Windows OBS setup, local phone, physical mic, and macOS security prompts. These are separate from automated libOBS/headless assertions.

This is an implementation checkpoint and not a recommendation to publish. The proposed scope of removing all publication permanently was not applied.

## Implemented locally

- `obs/rehearse-windows.ps1 -ObsRoot <official OBS> -Work <new scratch dir>`: production-mode ZIP plus sources, extraction, libOBS and real Rust HTTP/SSE. Build the locked Rust release pilot first. On AQUAMAN this passed on the 5654f48 product tree; real microphone, full package cold/warm Whisper+Argos, and hosted Windows were not established by this entry point.
- `python scripts/native_candidate.py <download-dir> --tag vX.Y.Z --commit <40-hex> --run <run-id> --output SHA256SUMS.txt`: tested candidate gate for the three trusted native provider jobs. It is not wired into GitHub Actions yet. The receipts are assertions from those jobs, not independent cryptographic attestations; accept only exact artifacts from the same protected tag run, not an arbitrary upload. Per-package receipts must include the complete `passed` list, both file hashes, and exact native runner and source commit. Source receipts embedded in the archive match the same commit. No dummy receipt, older private package, or older approval can qualify.

### Full Windows package speech proof

Only run on an isolated Windows x64 lab or runner, with OBS closed or with no active
listener on Interpreter ports 8765/8766. Do not install the test ZIP. Build an
external, headless feeder with `obs/test-windows.ps1 -NativeThin -BuildStagedFeeder`.
This flag only creates the external feeder; the ZIP must still come from plain normal
mode and use the pin-verified official OBS host. Pass the verified normal ZIP and its
adjacent SHA-256 file to:

    python -B pilot/check_windows_product_zip.py <zip> <.obs-lab/bin/feed-native.exe> <new OS LocalAppData subdirectory>

The audio is synthetic. The proof uses a key-protected native listener, requires
both English WAVs, preserves original PCM and the QR while changing engines, and
expects cleanup of both private session controls and listener ports. Its warm run
uses invalid HTTP(S) proxies and a cache size/mtime check, not an OS firewall or
physical network disconnect. Never rerun against a used cache directory when
claiming a cold test. No test feed/fixture flags end up inside the installer.

### Recorded Windows native result

Product/test commit `bbce17e52d040323e28ed9537c045799c859ead0` ran from a new,
short OS LocalAppData subdirectory. Cold ran against upstream with no seeded
runtime, voice, Whisper or Argos; warm ran with no working upstream proxy and
the same cache fingerprints.

| Session | Whisper English PCM WAV | Argos English PCM WAV |
| --- | ---: | ---: |
| Cold | 127,532 bytes | 112,172 bytes |
| Offline-proxy warm | 131,628 bytes | 117,804 bytes |

Both phases used the tracked synthetic Spanish fixture, compared all original
PCM blocks, retained the same listen URL and QR while switching engines, and
left no session QR, link or ready marker and no bound listener ports after OBS
shutdown. This exact test did not force a watchdog replacement and did not
exercise the OBS desktop dock; those claims need separate evidence.

- `obs-lan-interpreter-windows-x64-private.zip` (459,250 B):
  `a66d8e29df59c9c059957db72003e7f852b2d929181e087fd2efaf91393f38d6`
- `obs-lan-interpreter-windows-x64-private-source.tar.gz` (13,393,467 B):
  `1ab658ebddc30c41f4a47833b66226995de2f73a09cf8b9bba0721fae7230ac9`

The comparison uses the adjacent per-file `.sha256` sidecars. The earlier
product tree encountered a real sharing race when replacing `model.json`:
a reader could keep the JSON open and a model thread could fail with WinError 5.
The native regression holds the destination open to reproduce that failure
before the fix. An unnecessarily deep lab path also failed relocation in ONNX,
so the procedure uses a deliberately short local test path; no system policy
or permanent path setting was changed.

## Hosted native rehearsal before any release change

Run **Full native product rehearsal** from the PR targeting `main` (code/build
paths) or dispatch it on a branch once GitHub knows the workflow. It is separate
from the legacy release job: no tags, upload, cache export, signing credentials or
release permission. It builds the actual normal Windows ZIP and uses the exact
extracted ARM64 and Intel thin PKG recipes on native hosted runners. An official
pinned dependency or network failure fails its lane; it is never a substitute
for a passed end-to-end check or a real-user desktop/macOS Gatekeeper test.

Windows uses a browser-independent, key-locked synthetic audio feed against the
extracted package. macOS exercises both engines and the extracted dock fixture.
Runner logs and results are the only outputs; the PKG, ZIP, sources and model
test caches stay in disposable scratch. The workflow does not emit the public
release gate receipts or enable the approval variable.

## Hosted evidence: green on all three architectures

[Read-only rehearsal 48909432774](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48909432774)
completed successfully for PR head `4f9e9ad1ec9e8ecb8ed51f029f026340459aa63d`
(GitHub checked out PR #3’s merge ref), with **zero**
uploaded artifacts. It did not create a tag, release or working installer
handoff. Package/source matching was verified on the native runners.

| Hosted job | Cold Whisper / Argos WAV | Warm Whisper / Argos WAV |
| --- | ---: | ---: |
| [Windows x64](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48909432774/job/150420830319) | 129,580 / 116,268 bytes | 133,164 / 118,828 bytes |
| [macOS ARM64](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48909432774/job/150420830300) | 127,020 / 133,676 bytes | 131,116 / 112,172 bytes |
| [macOS Intel](https://github.com/chech0x/obs-lan-interpreter/actions/runs/48909432774/job/150420829895) | 132,140 / 117,804 bytes | 130,092 / 118,828 bytes |

Both Mac jobs exercised the exact extracted thin bundle's dock registration,
one-time auto-float and removal through real Qt/libOBS and a frontend ABI
fixture; recovered the companion with the same keyed/keyless QR; kept
original PCM; and closed the owned processes. Windows exercised the exact
normal ZIP at SHA-256
`6a9c74fffb45c234889dfe8debc2d13aae297f4c8cd840faccfeea3765f9d59a`:
original PCM, stable QR while switching engines, preserved warm cache
with upstream proxies disabled, and released both owned ports. This hosted
run did not force Windows watchdog recovery or exercise the exact extracted
Windows dock. It is not an OBS desktop, physical microphone or phone test.

This proves the baseline native product recipes on the three hosted runners.
It excludes experimental CUDA and Silero. The protected release process still
needs both missing exact Windows scenarios, per-platform native evidence
bound to tag and package/source bytes, signing/redistribution decisions, and
operator approval before publishing a single complete release.


### Exact local Windows closure cases

The normal ZIP of test commit `5cd88c2e29192ef7da7b9efe860cb5c29c4a1e4f`
(SHA-256 `a879a75f98afc135d3a6f64ed0c655eecdfe80afe03a63b900008991bc762b8e`)
was expanded in the lab, not installed. Real libOBS and Qt in minimal mode
loaded that DLL, registered and detached the dock, toggled always-on-top both
ways, closed it, then unregistered it exactly once on OBS shutdown via the
external OBS frontend ABI adapter. This is not a full desktop UI run.

The same cold native ZIP emitted English Whisper WAV (133,164 bytes). The
fixture retired only the uniquely identified packaged radio process under
its own libOBS feeder, checking the process image path by the held handle.
The production supervisor restored it in a different PID with unchanged QR
bytes, URL and model readiness. No OBS desktop or user profile was accessed.
Rerun this exact-package acceptance path on hosted Windows with the new
tests before treating it as hosted release evidence; neither this entry nor
the existing read-only workflow exports release artifacts.
