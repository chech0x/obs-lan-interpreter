"""Shared settings contract for the local OBS interpreter workers."""
import json
import subprocess
from pathlib import Path

DEFAULT_MODELS = ("tiny", "base", "small", "medium", "large-v3")


def _read(path):
    if path:
        try:
            config = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if isinstance(config, dict):
                return config
        except (OSError, ValueError):
            pass
    return {}


def settings(path, default_hint, spanish=False, models=DEFAULT_MODELS, *, default_model="small", allow_argos=None, allow_silero=False):
    values = dict(source_language="es", target_language="en", whisper_model=default_model,
                  keywords=default_hint, translation_engine="whisper")
    stored = _read(path)
    values.update({key: stored[key] for key in values if isinstance(stored.get(key), str)})
    source, target, model = (values[key] for key in ("source_language", "target_language", "whisper_model"))
    if source not in {"auto", "es", "en", "pt", "fr", "de", "it"}:
        raise ValueError("unsupported source language")
    if target not in ({"en", "es"} if spanish else {"en"}):
        raise ValueError("unsupported destination")
    if model not in models:
        raise ValueError("unsupported Whisper model")
    terms = list(dict.fromkeys(k.strip()[:80] for k in values["keywords"][:2000].split(",") if k.strip()))
    hint = ", ".join(terms[:24])
    if hint and not hint.endswith("."):
        hint += "."
    config = dict(source=source, target=target, model=model, hint=hint[:500])
    if allow_silero and stored.get("experimental_silero") is True:
        config["experimental_silero"] = True
    engine = values["translation_engine"]
    if engine == "argos":
        if allow_argos is False or (allow_argos is True and (source, target) != ("es", "en")):
            return config  # Keep translating with Whisper without waiting for Argos.
        if (source, target) != ("es", "en"):
            raise ValueError("Argos requires explicit Spanish to English")
        config["translation_engine"] = engine
    elif engine != "whisper":
        raise ValueError("unsupported translation engine")
    return config


def metal_allowed(system, machine, environment):
    if (system != "darwin" or machine.lower() not in ("arm64", "aarch64")
            or environment.get("OBS_LAN_MAC_WHISPER_BACKEND") == "cpu"
            or environment.get("GGML_METAL_DEVICES") == "0"):
        return False
    # A virtual Mac advertises a paravirtual Metal device. Use the CPU
    # before importing ggml so it never initializes that device's shaders.
    try:
        model = subprocess.check_output(["/usr/sbin/sysctl", "-n", "hw.model"],
                                        text=True, timeout=2).strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(model) and not model.startswith("VirtualMac")


def configure_cpu_whisper(platform_name, environment):
    """Set this before importing the native CPU-only worker's Whisper binding."""
    if platform_name == "darwin":
        # The pinned ggml registry enumerates Metal devices even with
        # use_gpu=False. With zero devices it never compiles Metal shaders.
        environment["GGML_METAL_DEVICES"] = "0"


def model_selection(path, models, default_model):
    """The loader reuses its declared default when the UI entry is absent or invalid."""
    if default_model not in models:
        raise ValueError("unsupported default Whisper model")
    config = _read(path)
    name = config.get("whisper_model")
    retry = config.get("model_retry", 0)
    return (name if name in models else default_model,
            retry if type(retry) is int and retry >= 0 else 0)
