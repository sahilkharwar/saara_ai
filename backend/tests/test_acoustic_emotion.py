from __future__ import annotations

from io import BytesIO
from wave import open as open_wave

import numpy as np
import pytest

from app.services.acoustic_emotion_service import (
    MAX_ANALYSIS_SECONDS,
    _classify_features,
    _decode_audio_to_pcm,
    _extract_features,
    analyze_vocal_delivery,
    sanitize_vocal_cue,
)
from app.services.acoustic_emotion_service import (
    SAMPLE_RATE as ANALYSIS_SAMPLE_RATE,
)

SAMPLE_RATE = 8000


def _make_pcm(
    seconds: float,
    frequency_hz: float = 150,
    amplitude: int = 9000,
) -> np.ndarray:
    sample_count = int(SAMPLE_RATE * seconds)
    time_axis = np.arange(sample_count, dtype=np.float64) / SAMPLE_RATE
    signal = amplitude * np.sin(2 * np.pi * frequency_hz * time_axis)
    return np.rint(signal).astype("<i2")


def _make_varied_pcm(seconds: float = 1.0) -> np.ndarray:
    sample_count = int(SAMPLE_RATE * seconds)
    time_axis = np.arange(sample_count, dtype=np.float64) / SAMPLE_RATE
    segment_ids = np.arange(sample_count) // (SAMPLE_RATE // 4) % 3
    frequencies = np.array([120, 180, 260], dtype=np.float64)
    amplitudes = np.array([2500, 10000, 16000], dtype=np.float64)
    signal = amplitudes[segment_ids] * np.sin(
        2 * np.pi * frequencies[segment_ids] * time_axis
    )
    return np.rint(signal).astype("<i2")


def _make_wav(pcm_samples: np.ndarray) -> bytes:
    buffer = BytesIO()
    with open_wave(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm_samples.tobytes())
    return buffer.getvalue()


def test_audio_shorter_than_point_eight_seconds_has_no_cue():
    features = _extract_features(_make_pcm(0.79))

    assert features is None
    assert analyze_vocal_delivery(_make_wav(_make_pcm(0.79))) is None


def test_audio_decode_is_capped_to_two_seconds():
    decoded = _decode_audio_to_pcm(_make_wav(_make_pcm(3.0)))

    assert decoded is not None
    assert decoded.size == ANALYSIS_SAMPLE_RATE * MAX_ANALYSIS_SECONDS


def test_silence_and_clipped_audio_are_rejected():
    silence = np.zeros(SAMPLE_RATE, dtype="<i2")
    clipped = np.full(SAMPLE_RATE, 32767, dtype="<i2")

    assert _extract_features(silence) is None
    assert _extract_features(clipped) is None


def test_steady_voice_extracts_acoustic_features_and_tentative_cue():
    pcm_samples = _make_pcm(1.5)

    features = _extract_features(pcm_samples)
    cue = _classify_features(features)

    assert features is not None
    assert features.voiced_frame_ratio == pytest.approx(1.0)
    assert 100 <= features.spectral_brightness_hz <= 300
    assert cue is not None
    assert cue["cue"] == "steady_low_variation"
    assert cue["confidence"] == "moderate"
    assert "rms_variation" in cue


def test_varying_pitch_and_energy_produce_only_a_delivery_cue():
    cue = _classify_features(_extract_features(_make_varied_pcm()))

    assert cue is not None
    assert cue["cue"] == "elevated_variation"
    assert cue["confidence"] == "moderate"
    assert "emotion" not in cue


def test_background_silence_does_not_hide_sustained_voiced_audio():
    silence = np.zeros(SAMPLE_RATE // 2, dtype="<i2")
    voice = _make_pcm(1.0)
    features = _extract_features(np.concatenate((silence, voice)))

    assert features is not None
    assert features.voiced_frame_ratio < 1.0
    assert _classify_features(features) is not None


def test_invalid_or_undecodable_audio_is_skipped_with_warning(caplog):
    with caplog.at_level("WARNING"):
        assert analyze_vocal_delivery(b"not an audio container") is None

    assert "Acoustic audio decoding failed" in caplog.text


@pytest.mark.parametrize(
    ("input_cue", "expected"),
    [
        (
            {
                "cue": "elevated_variation",
                "confidence": "moderate",
                "diagnosis": "must not escape",
            },
            {
                "cue": "elevated_variation",
                "confidence": "moderate",
            },
        ),
        (
            {"cue": "unknown", "confidence": "moderate"},
            None,
        ),
        (
            {"cue": "steady_low_variation", "confidence": "high"},
            None,
        ),
        (
            {"cue": [], "confidence": "moderate"},
            None,
        ),
    ],
)
def test_vocal_cue_metadata_is_allowlisted(input_cue, expected):
    assert sanitize_vocal_cue(input_cue) == expected


def test_non_mapping_vocal_cue_metadata_is_ignored():
    assert sanitize_vocal_cue(["elevated_variation"]) is None
