"""Offline translation routing for the macOS speech worker."""

from mac_argos import admissible_translation


def translate(engine, source, decode, argos, rejected, *, on_original=None):
    """Return source and translation, or None for empty/rejected speech."""
    original, source_probability = decode(False)
    if not original or rejected(original, source_probability):
        return None
    if on_original is not None:
        on_original(original)
    if engine == "argos":
        if source != "es":
            raise ValueError("Argos requires explicit Spanish to English")
        if argos is None:
            raise RuntimeError("Argos model is not installed")
        translated = argos(original)
        if not admissible_translation(original, translated):
            return None
        # Argos receives verified transcript text; use source confidence for filtering.
        probability = source_probability
    elif engine == "whisper":
        translated, probability = (original, source_probability) if source == "en" else decode(True)
    else:
        raise ValueError("Unsupported translation engine")
    if not any(ch.isalpha() for ch in translated) or rejected(translated, probability):
        return None
    return original, translated
