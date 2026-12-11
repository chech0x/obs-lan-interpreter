# Private macOS Intel candidate

Use the separate private GitHub Actions workflow Private Intel Interpreter
validation on native macos-15-intel. It rejects Rosetta and verifies the runner,
Rust host, Python, compiled extension and extracted libOBS/plugin architecture.
OBS is the same pinned official 33.1.0-beta1 Intel DMG with the pinned universal
SDK dependencies. This is a headless test, not GUI or physical Intel Mac test.

The dependency audit found public exact Intel CPython 3.12.16, CTranslate2
4.9.2, Piper 1.9.0, NumPy 2.5.5 and other matching wheels. The newest official
CPython 3.12 Intel ONNX Runtime is 1.23.2 rather than 1.32.0; the older runtime
is candidate-only. It must load only the exact, hash-verified LJSpeech model.
Never accept arbitrary ONNX uploads or model paths. Microsoft's public ONNX
Runtime advisory page did not list an issue for this check, which is not proof
that the older binary is secure. Release needs an older-runtime security review.

Current upstream pywhispercpp 1.5.1 has no Intel CPython 3.12 wheel on PyPI.
Its last compatible 1.2.0 binary has no probability-bearing segment API. The
fixture does not weaken the shared confidence/admission checks or use that
obsolete wheel. It builds current 1.5.1 once on the Intel runner from the
pinned upstream source archive (bundles exact pybind11 and whisper.cpp),
with pinned build tools, an isolated CPU/static configuration and scrubbed
environment. The fixture verifies the Mach-O extension and its linked system
dependencies. It passes the built wheel and SHA-256 from that run externally
to the isolated cold bootstrap. The wheel is not embedded in the package.
All other base wheels and optional Argos dependencies are exact official HTTPS
downloads and install from their verified local hashes.

The native test expands the private Intel thin PKG, starts the real filter and
same worker, verifies cold runtime/voice/Base downloads, then checks Whisper
and Argos English WAV on the authenticated link while forcing a radio stall,
preserving the QR, original 48 kHz PCM, and OBS-owned shutdown. A second run
with external proxies closed must reuse the exact cache. No credentials,
model/voice weights, sources, wheels, install, or publication are uploaded.

A public Intel package is not yet approved: before embedding a source-built
wheel, preserve the complete exact source (including vendored source), separate
build tool/source flags, corresponding project source and notices. Do not ask
users to install Xcode, Python or a compiler. Review whether the verified package
installer has an approved exact copy of the built artifact before proposing
distribution. The current scratch test intentionally fails closed without
the same hosted runtime wheel and digest. Private hosted results are pending.

Primary package metadata: https://pypi.org/project/pywhispercpp/1.5.1/,
https://pypi.org/project/onnxruntime/1.23.2/,
https://pypi.org/project/ctranslate2/4.9.2/ and
https://github.com/astral-sh/python-build-standalone/releases/tag/20261208.
Runner labels: https://docs.github.com/en/actions/reference/runners/github-hosted-runners
Microsoft advisories: https://github.com/microsoft/onnxruntime/security/advisories

Hosted run 48894522156 measured 15.15 seconds for the first English packet (10.93 seconds
in the base-model worker). It reached verified Argos selection but the 20-second reader
deadline expired before the first Argos packet. The scratch Intel Argos phase now uses
a 75-second reader and a 90-second post-feed acknowledgement bound; timing is logged
per phase. This does not alter runtime inference or readiness, skip malformed or
mislabelled packets, or establish actual Argos performance until the native rerun.
