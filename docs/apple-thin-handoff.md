# Apple Silicon thin PKG, private validation only

This path is not a public release. GitHub's read-only native smoke workflow
assembles a scratch PKG, expands it (without installing), checks the original
audio path, and exercises first launch, then warm operation from the prepared
runtime. No files are uploaded and temporary files are cleaned.

The installer consists of our C OBS filter, Rust radio, C bootstrap owner,
Python source and first-run dependency locks/scripts. OBS/libOBS and macOS
libraries are supplied by the host. CPython, wheels, FFmpeg, weights, vendor
binaries and real user media are not in the payload. Cold first use downloads
hash-pinned assets direct from upstream; it needs network and warm use still
depends on the verified cache. Avoid describing it as an offline first install.

## Exact corresponding source alongside the PKG

The private workflow requires the official Rust 1.100.1 aarch64 toolchain and
corresponding **rust-src** component. It writes the following into the same
scratch directory only:

- `native-private.pkg` and its SHA-256 sidecar after E2E.
- `obs-lan-interpreter-arm64-test-source.tar.gz` and its SHA-256 sidecar.
  This includes a Git archive of the exact tracked build commit (no workspace
  files or credentials), official rust-src, and snapshots of the exact OBS
  libobs and SIMDe source/header trees used during compilation. Installed OBS
  is not shipped. See `obs/buildspec.json` and official upstream release
  URLs for the full SDK and host app. The source archive retains the
  checked-in synthetic WAV fixture for repeatable tests.
- Package `Contents/Resources/Licenses` contains the GNU GPL v3 text, as used
  by GPL-3.0-or-later project code, the original Rust toolchain copyright
  document, and a build receipt with Git commit, Cargo.lock digest, toolchain,
  SDK pins and exact matching source filename/digest. The receipt is sealed
  with the package. The CI verifies the extracted receipt before checksums.

Rebuild using the tagged source or corresponding archive, the pinned compiler/
SDK inputs from the build receipt, and the private native smoke workflow.
Gzip source tar metadata is normalized. Apple package signing, build image,
toolchain and package timestamps are not promised to be byte-reproducible.
The local OBS app and system libraries are not included or relicensed.
Neither signing nor notarization is enabled. Before any approved handoff,
deliver the package **and** its same-run source and both checksum files.
