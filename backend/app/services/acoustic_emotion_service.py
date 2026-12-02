from __future__ import annotations

import logging
from dataclasses import dataclass
from io import BytesIO
from wave import open as open_wave

import av
import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 8000
FRAME_SAMPLES = 240
MIN_AUDIO_SECONDS = 0.8
MAX_ANALYSIS_SECONDS = 2
MAX_CLIPPED_SAMPLE_RATIO = 0.01
MIN_VALID_PITCH_FRAMES = 12

ALLOWED_VOCAL_CUES = frozenset({
    "elevated_variation",
    "steady_low_variation",
})


@dataclass(frozen=True)
class _AcousticFeatures:
    pitch_spread_semitones: float
    rms_variation: float
    voiced_frame_ratio: float
    spectral_brightness_hz: float


def _extract_features(pcm_samples: np.ndarray) -> _AcousticFeatures | None:
    if pcm_samples.size < int(SAMPLE_RATE * MIN_AUDIO_SECONDS):
        return None

    sample_magnitudes = np.abs(pcm_samples.astype(np.int32))
    clipped_ratio = float(np.mean(sample_magnitudes >= 32760))
    if clipped_ratio > MAX_CLIPPED_SAMPLE_RATIO:
        return None

    frame_count = pcm_samples.size // FRAME_SAMPLES
    if frame_count == 0:
        return None

    usable_samples = pcm_samples[:frame_count * FRAME_SAMPLES]
    frames = usable_samples.reshape(frame_count, FRAME_SAMPLES)
    frames = frames.astype(np.float32) / 32768.0
    frame_rms = np.sqrt(np.mean(np.square(frames), axis=1))
    max_rms = float(np.max(frame_rms))
    if max_rms <= 1e-8:
        return None

    energy_threshold = max(0.0025, max_rms * 0.08)
    zero_crossings = np.mean(
        (frames[:, 1:] >= 0) != (frames[:, :-1] >= 0),
        axis=1,
    )
    active_mask = (frame_rms >= energy_threshold) & (zero_crossings <= 0.40)
    active_frames = frames[active_mask]
    if active_frames.shape[0] < MIN_VALID_PITCH_FRAMES:
        return None

    centered_frames = active_frames - np.mean(
        active_frames,
        axis=1,
        keepdims=True,
    )
    fft_size = 1 << (2 * FRAME_SAMPLES - 1).bit_length()
    spectrum = np.fft.rfft(centered_frames, n=fft_size, axis=1)
    autocorrelation = np.fft.irfft(
        spectrum * np.conjugate(spectrum),
        n=fft_size,
        axis=1,
    )[:, :FRAME_SAMPLES]

    min_lag = int(SAMPLE_RATE / 350)
    max_lag = min(
        int(SAMPLE_RATE / 70),
        FRAME_SAMPLES // 2,
    )
    lags = np.arange(min_lag, max_lag + 1)
    zero_lag_energy = autocorrelation[:, 0]
    valid_energy = zero_lag_energy > 1e-10
    if not np.any(valid_energy):
        return None

    normalized_correlation = (
        autocorrelation[valid_energy][:, lags]
        / zero_lag_energy[valid_energy, np.newaxis]
    )
    best_indices = np.argmax(normalized_correlation, axis=1)
    best_scores = normalized_correlation[
        np.arange(normalized_correlation.shape[0]),
        best_indices,
    ]
    valid_pitch_mask = best_scores >= 0.35
    if np.count_nonzero(valid_pitch_mask) < MIN_VALID_PITCH_FRAMES:
        return None

    pitch_values = SAMPLE_RATE / lags[best_indices[valid_pitch_mask]]
    median_pitch = float(np.median(pitch_values))
    pitch_spread = float(
        np.std(12.0 * np.log2(pitch_values / median_pitch))
    )

    active_energies = frame_rms[active_mask]
    median_energy = float(np.median(active_energies))
    if median_energy <= 1e-8:
        return None
    rms_variation = float(np.std(active_energies) / median_energy)
    voiced_frame_ratio = float(active_frames.shape[0] / frame_count)

    window = np.hanning(FRAME_SAMPLES)
    magnitudes = np.abs(
        np.fft.rfft(active_frames * window, n=fft_size, axis=1)
    )
    frequencies = np.fft.rfftfreq(fft_size, d=1.0 / SAMPLE_RATE)
    spectral_energy = np.sum(magnitudes, axis=1)
    valid_spectrum = spectral_energy > 1e-10
    if not np.any(valid_spectrum):
        return None
    spectral_centroids = (
        magnitudes[valid_spectrum] @ frequencies
    ) / spectral_energy[valid_spectrum]

    return _AcousticFeatures(
        pitch_spread_semitones=pitch_spread,
        rms_variation=rms_variation,
        voiced_frame_ratio=voiced_frame_ratio,
        spectral_brightness_hz=float(np.median(spectral_centroids)),
    )


def _decode_audio_to_pcm(audio_data: bytes) -> np.ndarray | None:
    with av.open(BytesIO(audio_data), mode="r") as container:
        audio_stream = next(
            (
                stream
                for stream in container.streams
                if stream.type == "audio"
            ),
            None,
        )
        if audio_stream is None:
            return None

        resampler = av.AudioResampler(
            format="s16",
            layout="mono",
            rate=SAMPLE_RATE,
        )
        max_sample_count = SAMPLE_RATE * MAX_ANALYSIS_SECONDS
        decoded_chunks: list[np.ndarray] = []
        decoded_sample_count = 0

        for frame in container.decode(audio=audio_stream.index):
            for output_frame in resampler.resample(frame):
                samples = output_frame.to_ndarray().reshape(-1)
                available_count = max_sample_count - decoded_sample_count
                if available_count <= 0:
                    return np.concatenate(decoded_chunks)
                samples = samples[:available_count]
                decoded_chunks.append(samples)
                decoded_sample_count += samples.size
                if decoded_sample_count >= max_sample_count:
                    return np.concatenate(decoded_chunks)

        for output_frame in resampler.resample(None):
            samples = output_frame.to_ndarray().reshape(-1)
            available_count = max_sample_count - decoded_sample_count
            if available_count <= 0:
                break
            samples = samples[:available_count]
            decoded_chunks.append(samples)
            decoded_sample_count += samples.size

        if not decoded_chunks:
            return None
        return np.concatenate(decoded_chunks)


def warmup_audio_decoder() -> None:
    """Initialize the in-process decoder during app startup, not a user turn."""
    buffer = BytesIO()
    with open_wave(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(np.zeros(SAMPLE_RATE // 10, dtype="<i2").tobytes())

    try:
        _decode_audio_to_pcm(buffer.getvalue())
    except (av.error.FFmpegError, OSError, ValueError) as error:
        logger.warning(
            "Acoustic decoder warmup failed; optional cue analysis may be "
            "unavailable. error_type=%s",
            type(error).__name__,
        )


def sanitize_vocal_cue(
    vocal_cue: object,
) -> dict[str, str] | None:
    """Expose only allowlisted, non-diagnostic cue labels."""
    if not isinstance(vocal_cue, dict):
        return None

    cue = vocal_cue.get("cue")
    confidence = vocal_cue.get("confidence")
    if (
        not isinstance(cue, str)
        or cue not in ALLOWED_VOCAL_CUES
        or confidence != "moderate"
    ):
        return None

    return {
        "cue": cue,
        "confidence": confidence,
    }


def _classify_features(
    features: _AcousticFeatures | None,
) -> dict[str, str] | None:
    if features is None or features.voiced_frame_ratio < 0.20:
        return None

    if (
        features.pitch_spread_semitones >= 3.0
        and features.rms_variation >= 0.55
    ):
        cue = "elevated_variation"
    elif (
        features.pitch_spread_semitones <= 1.25
        and features.rms_variation <= 0.30
    ):
        cue = "steady_low_variation"
    else:
        return None

    return {
        "cue": cue,
        "confidence": "moderate",
        "pitch_spread_semitones": (
            f"{features.pitch_spread_semitones:.2f}"
        ),
        "rms_variation": f"{features.rms_variation:.2f}",
        "voiced_frame_ratio": f"{features.voiced_frame_ratio:.2f}",
        "spectral_brightness_hz": (
            f"{features.spectral_brightness_hz:.0f}"
        ),
    }


def analyze_vocal_delivery(
    audio_data: bytes,
) -> dict[str, str] | None:
    """
    Extract tentative acoustic delivery cues, never emotion diagnoses.

    Short, clipped, silent, weakly voiced, or undecodable input produces no
    cue. Only the first two seconds are sampled to bound per-turn cost.
    """
    if not audio_data:
        return None

    try:
        pcm_samples = _decode_audio_to_pcm(audio_data)
    except (av.error.FFmpegError, OSError, ValueError) as error:
        logger.warning(
            "Acoustic audio decoding failed; skipping optional cue analysis. "
            "error_type=%s",
            type(error).__name__,
        )
        return None

    if pcm_samples is None:
        return None

    features = _extract_features(pcm_samples)
    return _classify_features(features)
