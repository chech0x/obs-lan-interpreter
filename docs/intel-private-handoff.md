# Intel private handoff: open gates, no publication

**Not an installer or authorization.** This draft describes an evidence-based
path for the one source-built dependency. It changes neither the runtime
nor a hosted workflow.

1. The official pywhispercpp 1.5.1 PyPI project ships macOS arm64
   wheels, not Intel; do not on-demand compile on the operator's Mac, fall
   back to an older incompatible API or trust a third-party wheel. Keep the
   native macos-15-intel CPU-only build with exact official sdist and build-tool
   lock checked in, no Rosetta. Build offline once all input hashes pass.
2. Reuse the exact same-run checked wheel and complete PyPI sdist, with SHA-256
   5df897e5dd9d9f16804fc937bd85b9f5880a0b29a55f8843585e0e03d76195e5.
   The tar includes the built pybind11 headers, whisper.cpp and GGML source.
   Preserve byte-exact original MIT texts (pywhispercpp and whisper.cpp/GGML)
   and BSD-3-Clause pybind11 in installed Resources/Licenses; retain the
   original tagged sdist plus build inputs/config in corresponding source.
   Do not alter upstream copyright notices or repeat them as project ownership.
3. Run the draft wheel audit only on the known CI-built wheel and sdist. Its
   checks on identity, size, Intel Mach-O, hashes, notice bytes and manifests
   do not prove origin on their own. Capture actual native runner arch, clang,
   SDK, CMake config (CPU/static, no Metal/CoreML/OpenMP, baseline memory/SIMD),
   build flags and linked system-library output next to the receipt. Refuse
   unknown Mach-O dependency/foreign-architecture result.
4. Before handing off one private PKG, permit exactly one package-local
   wheel at a fixed path under signed resources. Compare its embedded
   SHA with the package receipt, source receipt and native CI evidence.
   Never accept an env-controlled wheel path/digest. Update native bootstrap
   to use only that member from the exact package and ship no CPython, other
   native wheels, FFmpeg, Whisper models, Piper assets, Argos data or user
   media. Other exact pinned upstream downloads happen on first use; no
   compiler/Xcode is needed by the operator. The installer itself does not
   download. Rerun cold/then offline warm; prove tests on the expanded actual
   PKG with no ONLY_CI_* wheel input or external source stubs. Refuse any
   other embedded wheels or a second native library inside the wheel.
5. Generalize the exact same-commit ARM receipt to real x86_64 runtime and
   include Rust std source, project GPL-3.0-or-later source, OBS/SIMDe headers,
   the exact embedded wheel's full upstream sources/patches/build recipe,
   notices and matching PKG/source SHA-256 checksums. Verify extracted
   signed resource contents before emitting sidecars. Ad-hoc signing is not
   notarization or independent trust. Protect actual artifact transport;
   a public repository's downloadable Actions artifact is not private.
6. Intel uses older ONNX Runtime 1.23.2 for Piper: review that pin before any
   public release; never load arbitrary models or accept unverified voice.
   Explicitly distinguish native hosted CPU/libOBS tests from physical
   Intel Mac performance, minimum macOS 14, microphone and mobile LAN use.

Primary: [PyPI release files](https://pypi.org/project/pywhispercpp/1.5.1/#files),
[upstream code](https://github.com/absadiki/pywhispercpp),
[ONNX 1.23.2](https://github.com/microsoft/onnxruntime/releases/tag/v1.23.2),
[Microsoft advisories](https://github.com/microsoft/onnxruntime/security/advisories).
