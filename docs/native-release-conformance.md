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
