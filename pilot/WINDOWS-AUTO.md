# Windows automatic native companion proof

Experimental, fixture-only x64 work. Do not use it against your main OBS
profile or distribute the fixture runtime.

From an isolated checkout use Windows PowerShell 5.1:

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\obs\test-windows.ps1 -NativeFixture
~~~

This compiles the native Windows owner bridge, the normal capture check, and
a staged feeder executable. The fixture switch cannot be combined with
PackageVersion. The production packaging path needs its separately verified
private Windows runtime bootstrap and is not enabled by this fixture.

For the synthetic end-to-end helper stage a verified native Python 3.12
environment and scripts under an ignored Resources/native-runtime tree, put
the exact Rust pilot.exe there and copy pilot/ci_extracted/observe_speech.py
into native-runtime/scripts for the fixture only. Pass the pinned LJSpeech pair and verified
Whisper Base to pilot/check_windows_auto.py. It never opens the OBS GUI or
connects to the actual production listener. It creates an isolated
LOCALAPPDATA and verifies the same private loopback URL and QR through recovery.

The filter itself spawns one companion using the normal OBS module resource
discovery. It puts only the exact suspended helper into a Windows Job Object,
then resumes it. The OBS owner pipe is private; closing OBS sends EOF. Each
radio generation has its own job and an inherited stdin gate, so no worker or
listener starts before the job is attached. A foreign port is never treated as
the owned radio and is not closed or stopped. No fixed session TTL. Runtime
logic defaults to port 8765 and loopback PCM 8766; fixture ephemeral ports are
allowed only in the dedicated test build. The authenticated browser radio,
speech-model status and shared PCM WAV format are exercised with synthetic
Spanish input and no microphone. Windows mDNS, actual phone reception, normal
OBS installation and package redistributability are not addressed here.

## Optional Argos

The actual filter can now opt into the package's pinned Windows Argos wheels
in a separate verified site overlay. The base Python is not modified. Model
preparation and dependency imports run in a separate bounded owned job; the
current worker loads Argos only after ready and selection. Whisper remains the
default. Pass the pinned public Argos archive as the final optional fixture
argument; the fixture copies and verifies it. Set ONLY_CI_ALLOW_UPSTREAM=1 only
for the private fixture when testing a clean wheel install. Windows x64 proof
used the actual filter property action, a clean base runtime, actual pinned
wheel download, and authenticated English WAV tagged argos.
