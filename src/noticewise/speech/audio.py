"""PCM input and output, resampling, framing and noise mixing, in numpy only.

- **Files:** WAV (PCM 16, 24 or 32 bit) through the standard library. FLAC, MP3 and Opus are
  decoded with ``miniaudio`` (MIT; installed with mlx-audio on Apple silicon) when present.
- **Resampling:** a polyphase windowed-sinc filter (Kaiser window), so no librosa or scipy.
- **Mixing:** noise is scaled so that the ratio of the clean signal's RMS to the noise's RMS
  over the utterance is the target SNR (a global SNR, silences included). If the sum would
  clip, both parts are scaled down together, which keeps the SNR. The noise segment and its
  offset come from a seeded generator, so a mix is reproducible from its seed.
"""

from __future__ import annotations

import io
import math
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import numpy as np

from noticewise.speech.schema import FRAME_MS, Audio, Samples

HALF_TAPS: Final = 16  # filter half-length in output periods of the slower rate
KAISER_BETA: Final = 8.6
CHUNK_OUT: Final = 16_384
PEAK_LIMIT: Final = 0.99
_PCM_WIDTHS: Final = {2: ("<i2", 32767.0), 4: ("<i4", 2147483647.0)}
_EPS: Final = 1e-12


class AudioError(ValueError):
    """Audio that cannot be read, or an impossible operation on it."""


# ------------------------------------------------------------------------- files


def _from_pcm(raw: bytes, width: int, channels: int) -> Samples:
    if width == 3:  # 24-bit PCM has no numpy dtype
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        ints = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8)) | (
            b[:, 2].astype(np.int8).astype(np.int32) << 16
        )
        data = ints.astype(np.float32) / float(1 << 23)
    elif width in _PCM_WIDTHS:
        dtype, scale = _PCM_WIDTHS[width]
        data = (np.frombuffer(raw, dtype=dtype).astype(np.float64) / scale).astype(np.float32)
    else:
        raise AudioError(f"unsupported PCM sample width: {width} bytes")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data.astype(np.float32)


def read_wav(source: Path | bytes) -> Audio:
    """A WAV file (or its bytes) as mono float audio; stereo is averaged."""
    try:
        with wave.open(io.BytesIO(source) if isinstance(source, bytes) else str(source), "rb") as w:
            raw = w.readframes(w.getnframes())
            width, channels, rate = w.getsampwidth(), w.getnchannels(), w.getframerate()
    except (wave.Error, EOFError) as exc:
        raise AudioError(f"not a PCM WAV file: {exc}") from exc
    return Audio(_from_pcm(raw, width, channels), rate)


def read_audio(path: Path) -> Audio:  # pragma: no cover - compressed formats need miniaudio
    """WAV through ``read_wav``; anything else through miniaudio, at its own rate."""
    if path.suffix.lower() == ".wav":
        return read_wav(path)
    try:
        import miniaudio
    except ImportError as exc:
        raise AudioError(
            f"{path.suffix} audio needs miniaudio (installed with the models extra)"
        ) from exc
    decoded = miniaudio.decode_file(str(path), output_format=miniaudio.SampleFormat.FLOAT32)
    data = np.asarray(decoded.samples, dtype=np.float32)
    if decoded.nchannels > 1:
        data = data.reshape(-1, decoded.nchannels).mean(axis=1)
    return Audio(data.astype(np.float32), decoded.sample_rate)


def to_pcm16(audio: Audio) -> bytes:
    clipped = np.clip(audio.samples, -1.0, 1.0)
    return (np.round(clipped * 32767.0)).astype("<i2").tobytes()


def from_pcm16(data: bytes, rate: int) -> Audio:
    return Audio(np.frombuffer(data, dtype="<i2").astype(np.float32) / 32767.0, rate)


def wav_bytes(audio: Audio) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(audio.rate)
        w.writeframes(to_pcm16(audio))
    return buf.getvalue()


def write_wav(path: Path, audio: Audio) -> None:
    """16-bit mono WAV, written atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".wav.partial")
    tmp.write_bytes(wav_bytes(audio))
    tmp.replace(path)


# ------------------------------------------------------------------------- resampling


def _kernel(t: np.ndarray, cutoff: float, half: float, gain: float) -> np.ndarray:
    """Windowed-sinc low-pass taps at offsets ``t`` (upsampled-grid samples)."""
    inside = np.abs(t) <= half
    ratio = np.where(inside, t / half, 0.0)
    window = np.i0(KAISER_BETA * np.sqrt(np.clip(1.0 - ratio**2, 0.0, 1.0))) / np.i0(KAISER_BETA)
    taps = 2.0 * cutoff * np.sinc(2.0 * cutoff * t) * window * gain
    return np.where(inside, taps, 0.0)


def resample(audio: Audio, rate: int) -> Audio:
    """Polyphase resampling to ``rate``; the output has ``ceil(n * rate / audio.rate)`` samples."""
    if rate <= 0:
        raise AudioError("the target rate must be positive")
    if rate == audio.rate or len(audio.samples) == 0:
        return Audio(audio.samples.astype(np.float32), rate)
    g = math.gcd(audio.rate, rate)
    up, down = rate // g, audio.rate // g
    cutoff = 0.5 / max(up, down)
    half = float(HALF_TAPS * max(up, down))
    x = audio.samples.astype(np.float64)
    n_in = len(x)
    n_out = -(-n_in * up // down)
    span = int(2 * half // up) + 2
    out = np.empty(n_out, dtype=np.float64)
    for start in range(0, n_out, CHUNK_OUT):
        m = np.arange(start, min(n_out, start + CHUNK_OUT))
        center = m * down
        first = np.ceil((center - half) / up).astype(np.int64)
        idx = first[:, None] + np.arange(span)[None, :]
        offsets = center[:, None] - idx * up
        valid = (idx >= 0) & (idx < n_in)
        taps = _kernel(offsets.astype(np.float64), cutoff, half, float(up))
        values = np.where(valid, x[np.clip(idx, 0, n_in - 1)], 0.0)
        out[m] = (values * taps).sum(axis=1)
    return Audio(out.astype(np.float32), rate)


# ------------------------------------------------------------------------- frames, levels


def frames(audio: Audio, ms: int = FRAME_MS) -> Iterator[Audio]:
    """Consecutive frames of ``ms`` milliseconds; the last one is zero-padded."""
    size = audio.rate * ms // 1000
    if size <= 0:
        raise AudioError("frame too short for this sample rate")
    for start in range(0, len(audio.samples), size):
        chunk = audio.samples[start : start + size]
        if len(chunk) < size:
            chunk = np.pad(chunk, (0, size - len(chunk)))
        yield Audio(chunk.astype(np.float32), audio.rate)


def rms(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)))) if len(samples) else 0.0


def dbfs(samples: np.ndarray) -> float:
    return 20.0 * math.log10(max(rms(samples), _EPS))


def clipped_fraction(samples: np.ndarray, level: float = PEAK_LIMIT) -> float:
    return float(np.mean(np.abs(samples) >= level)) if len(samples) else 0.0


# ------------------------------------------------------------------------- mixing


def noise_segment(noise: Audio, length: int, rng: np.random.Generator) -> Samples:
    """``length`` samples of ``noise`` from a random offset, looping a short file."""
    if len(noise.samples) == 0:
        raise AudioError("empty noise file")
    reps = -(-length // len(noise.samples)) + 1
    looped = np.tile(noise.samples, reps)
    offset = int(rng.integers(0, len(noise.samples)))
    return looped[offset : offset + length].astype(np.float32)


def mix_at_snr(clean: Audio, noise: Audio, snr_db: float, seed: int) -> tuple[Audio, float]:
    """(noisy audio, measured SNR in dB). The noise must already be at the clean audio's rate."""
    if noise.rate != clean.rate:
        raise AudioError(f"noise at {noise.rate} Hz, speech at {clean.rate} Hz: resample first")
    signal = clean.samples.astype(np.float64)
    seg = noise_segment(noise, len(signal), np.random.default_rng(seed)).astype(np.float64)
    s_rms, n_rms = rms(signal), rms(seg)
    if s_rms <= _EPS or n_rms <= _EPS:
        raise AudioError("cannot set an SNR for silent speech or silent noise")
    seg *= s_rms / (n_rms * 10.0 ** (snr_db / 20.0))
    mixed = signal + seg
    peak = float(np.max(np.abs(mixed)))
    if peak > PEAK_LIMIT:
        scale = PEAK_LIMIT / peak
        signal, seg, mixed = signal * scale, seg * scale, mixed * scale
    measured = 20.0 * math.log10(rms(signal) / max(rms(seg), _EPS))
    return Audio(mixed.astype(np.float32), clean.rate), round(measured, 3)
