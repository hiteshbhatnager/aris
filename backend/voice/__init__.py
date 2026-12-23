"""backend.voice — Recording, STT, TTS, wake word & streaming transport selection."""

import backend  # noqa: F401
from nova_backend import (
    WaveInRecorder,
    choose_best_mic,
    get_muted_mic_prefixes,
    list_wavein_devices,
    measure_wav_peak,
    transcribe_wav_with_gemini,
)
from nova_engine import (
    WAKE_WORD_DISPLAY_LIST,
    WAKE_WORD_PRIMARY,
    WindowsTTS,
    extract_after_wake_word,
    strip_wake_prefix,
)
from nova_voice_stream import VoiceTransportInfo, select_voice_transport

__all__ = [
    "WaveInRecorder", "WindowsTTS", "list_wavein_devices", "get_muted_mic_prefixes",
    "choose_best_mic", "measure_wav_peak", "transcribe_wav_with_gemini",
    "WAKE_WORD_PRIMARY", "WAKE_WORD_DISPLAY_LIST", "extract_after_wake_word",
    "strip_wake_prefix", "VoiceTransportInfo", "select_voice_transport",
]
