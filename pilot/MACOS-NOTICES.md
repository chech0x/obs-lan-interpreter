# Third-party notices for the macOS pilot

- OBS Studio / libOBS: [OBS Studio source and license](https://github.com/obsproject/obs-studio/tree/33.1.0-beta1); this package uses the OBS already installed and does not redistribute it.
- Whisper Base weights: [OpenAI Whisper MIT license](https://github.com/openai/whisper/blob/main/LICENSE); weights converted by [whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) and loaded by [pywhispercpp](https://github.com/absadiki/pywhispercpp).
- Argos Translate ES→EN package 1.9: [official model index](https://github.com/argosopentech/argospm-index) and [Argos Translate source](https://github.com/argosopentech/argos-translate). The optional preparation command retrieves weights from the official model index. [CTranslate2](https://github.com/OpenNMT/CTranslate2), [Sacremoses](https://github.com/hplt-project/sacremoses) and [subword-nmt](https://github.com/rsennrich/subword-nmt) execute these weights directly. The full Argos Python app, Stanza and Torch are not included.
- Piper: [Piper GPL project](https://github.com/OHF-Voice/piper1-gpl), [Lessac Medium voice model card](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/lessac/medium/MODEL_CARD).
- FFmpeg: [imageio-ffmpeg packaging source](https://github.com/imageio/imageio-ffmpeg), [FFmpeg source and legal information](https://ffmpeg.org/legal.html).
- Python wheels include their package metadata and license notices when upstream supplies them. This experimental artifact is a test build, not a public release.
