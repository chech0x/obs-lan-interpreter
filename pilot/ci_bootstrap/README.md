# Apple Silicon upstream-runtime prototype

No release gate change, no installer was published or cleared for release.
There is now a separate, explicitly selected GitHub Actions thin-package
fixture. It builds an unsigned scratch PKG, verifies that the expanded
bundle contains no third-party Python runtime or wheels, and runs real
headless OBS cold followed by warm with external proxies forced closed.
This remains a test fixture, not a candidate to publish.

A future single user-home PKG would carry our OBS filter, Rust radio, owned
bootstrap, shell, signed lock manifests, helper scripts/docs, and the required
project and compiled header/toolchain notices. It would not ship wheels,
CPython, model weights or test audio. Runtime bytes are fetched directly from
official upstream URLs, not mirrored from our release. That distinction
does not clear distribution of our own compiled payload automatically; preserve
notices and obtain an explicit release review and first-use download disclosure.

On first 48 kHz filter use, a future separate native mode would spawn owner.c
instead of expecting Python in Resources. The prototype starts stock /bin/sh and
owns its group and OBS pipe. runtime.json exposes preparing, ready and error;
retry-runtime requests a new attempt only after failure. OBS EOF cancels the
exact group and prevents handoff. The group is bounded to 300 seconds, with a
240-second download window. The owner finally execs the pinned interpreter on
the same OBS pipe. The launch requires no Terminal, user Python, root, or
networking on the audio callback thread.

The stock-shell prototype uses a validated lock with the exact official Astral
3.12.16 20261208 archive and 18 PyPI ARM64/universal2/pure wheels from audit
75143ce, native run 48878838417 / job 150314674278. Official requires-dist
metadata defines the minimal default closure for the WAV candidate. No ffmpeg
or optional Argos wheels are installed by default. macOS 14+ is the actual
floor due to ONNX Runtime and NumPy; capture-only compatibility is separate.
It verifies archive and wheel SHA-256, tar paths, loaded interpreter identity,
and local wheel installation with resolution/indexes disabled and hashes
required. It publishes a staged directory under a user-owned mode-0700 cache
atomically. The lock-keyed cache can be verified without network. The file and
symlink inventory detects accidental changes, not deliberate modification by
another process running as the same user.

Optional provenance: arm64-argos-extra.lock lists nine additional exact audited
wheels. It is metadata, not active. A separate opt-in private dependency layer
with verified native imports and the currently supported 285 MB model-download
flow is needed before claiming Argos support in bootstrapped mode.

The test-only plugin can now spawn the owned bootstrap with a per-user fcntl
preparation lock and separate runtime preparing/error/retry controls. Runtime
files are still cached outside the app bundle. Still needed: a green hosted
ARM64 cold/warm-offline and actual extracted OBS E2E run, a separate explicit
repair policy, and licensing/disclosure review. The script
fails closed on damaged published cache instead of overwriting it. Do not use
protected directories or treat the current bundled CI package as using this
route. No signing, notarization, physical Mac or phone playback was tested.

Local stock-shell integrity and POSIX owner fixtures: test_bootstrap.sh and
test_owner.py.


### Thin Argos test candidate

Base thin mode downloads no Argos wheels or weights. The opt-in filter action
downloads and hash-verifies nine audited wheels in an owned helper, installs
them offline into a separate versioned site overlay, tests pinned imports from
that overlay, and then verifies the separately downloaded model. It announces
the path only after both are intact. The live base Python stays unchanged.
For native testing choose with_thin_argos. The scratch harness exercises the
actual filter button and selection from fresh state, asserts an English WAV
with translation_engine=argos, and reruns warm with external proxies closed.
This has not been physically tested on an M2. No wheel or weight is shipped.
