"""PCM I/O, resampling, mixing, the tone fakes and voice activity / end of turn."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np
import pytest

from noticewise.speech.audio import (
    AudioError,
    clipped_fraction,
    dbfs,
    frames,
    from_pcm16,
    mix_at_snr,
    noise_segment,
    read_wav,
    resample,
    rms,
    to_pcm16,
    wav_bytes,
    write_wav,
)
from noticewise.speech.evals.toolkit import QuietTailTurnModel
from noticewise.speech.fake import ToneRecognizer, ToneSynthesizer, decode, encode
from noticewise.speech.schema import IN_RATE, OUT_RATE, Audio, Transcript, Word
from noticewise.speech.tts import split_sentences
from noticewise.speech.vad import EnergyDetector, TurnDetector, first_turn, silence_ms


def tone(freq: float, seconds: float, rate: int, amp: float = 0.5) -> Audio:
    t = np.arange(round(seconds * rate)) / rate
    return Audio((amp * np.sin(2 * np.pi * freq * t)).astype(np.float32), rate)


def peak_hz(audio: Audio) -> float:
    spectrum = np.abs(np.fft.rfft(audio.samples))
    return float(np.argmax(spectrum) * audio.rate / len(audio.samples))


# ------------------------------------------------------------------------- audio


def test_audio_basics() -> None:
    a = Audio.silence(0.5)
    assert a.seconds == 0.5
    assert a.concat(Audio.silence(0.25)).seconds == 0.75
    with pytest.raises(ValueError, match="cannot join"):
        a.concat(Audio.silence(0.1, OUT_RATE))
    with pytest.raises(ValueError, match="mono"):
        Audio(np.zeros((2, 3), dtype=np.float32), IN_RATE)
    with pytest.raises(ValueError, match="positive"):
        Audio(np.zeros(3, dtype=np.float32), 0)
    t = Transcript("a b", "en", words=(Word("a", probability=0.9), Word("b", probability=0.4)))
    assert t.confidence == 0.4
    assert Transcript("x", "en").confidence is None


def test_wav_round_trip(tmp_path: Path) -> None:
    a = tone(440, 0.3, IN_RATE)
    write_wav(tmp_path / "a.wav", a)
    back = read_wav(tmp_path / "a.wav")
    assert back.rate == IN_RATE
    assert np.max(np.abs(back.samples - a.samples)) < 1e-4
    assert read_wav(wav_bytes(a)).seconds == pytest.approx(0.3)
    pcm = to_pcm16(a)
    assert np.allclose(from_pcm16(pcm, IN_RATE).samples, a.samples, atol=1e-4)
    with pytest.raises(AudioError, match="not a PCM WAV"):
        read_wav(b"not a wav")


@pytest.mark.parametrize("width", [3, 4])
def test_wav_24_and_32_bit_stereo(width: int) -> None:
    ints = (np.array([0.5, -0.25, 0.25, -0.5]) * (2 ** (8 * width - 1) - 1)).astype(np.int64)
    raw = b"".join(int(v).to_bytes(width, "little", signed=True) for v in ints)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(width)
        w.setframerate(8000)
        w.writeframes(raw)
    audio = read_wav(buf.getvalue())
    assert np.allclose(audio.samples, [0.125, -0.125], atol=1e-4)  # stereo averaged


@pytest.mark.parametrize(
    ("src", "dst"), [(24000, 16000), (16000, 24000), (44100, 16000), (8000, 16000)]
)
def test_resampling_keeps_pitch_and_length(src: int, dst: int) -> None:
    a = tone(440, 0.5, src)
    out = resample(a, dst)
    assert out.rate == dst
    assert len(out.samples) == -(-len(a.samples) * dst // src)
    assert abs(peak_hz(out) - 440) < 3
    assert abs(rms(out.samples[200:-200]) - rms(a.samples)) < 0.02
    assert np.array_equal(resample(a, src).samples, a.samples)
    with pytest.raises(AudioError, match="positive"):
        resample(a, 0)


def test_resampling_removes_content_above_the_new_nyquist() -> None:
    high = tone(7000, 0.5, 24000)  # above 4 kHz, the Nyquist frequency of 8 kHz audio
    assert rms(resample(high, 8000).samples[100:-100]) < 0.02


def test_frames_levels_and_clipping() -> None:
    a = tone(300, 0.05, IN_RATE)
    chunks = list(frames(a, 20))
    assert len(chunks) == 3
    assert all(len(c.samples) == 320 for c in chunks)
    assert dbfs(np.zeros(10)) < -200
    assert clipped_fraction(np.array([1.0, 0.0])) == 0.5
    assert clipped_fraction(np.array([])) == 0.0
    with pytest.raises(AudioError, match="too short"):
        list(frames(Audio.silence(0.1, 10), 20))


@pytest.mark.parametrize("snr", [20.0, 10.0, 5.0, 0.0, -5.0])
def test_mixing_hits_the_target_snr(snr: float) -> None:
    clean = tone(300, 1.0, IN_RATE, amp=0.3)
    noise = Audio(np.random.default_rng(0).normal(0, 0.2, 7000).astype(np.float32), IN_RATE)
    mixed, measured = mix_at_snr(clean, noise, snr, seed=3)
    assert abs(measured - snr) < 0.1
    again, _ = mix_at_snr(clean, noise, snr, seed=3)
    assert np.array_equal(mixed.samples, again.samples)  # deterministic by seed
    other, _ = mix_at_snr(clean, noise, snr, seed=4)
    assert not np.array_equal(mixed.samples, other.samples)
    assert np.max(np.abs(mixed.samples)) <= 0.99 + 1e-6


def test_mixing_errors() -> None:
    clean = tone(300, 0.2, IN_RATE)
    with pytest.raises(AudioError, match="resample first"):
        mix_at_snr(clean, Audio.silence(1, OUT_RATE), 10, 0)
    with pytest.raises(AudioError, match="silent"):
        mix_at_snr(clean, Audio.silence(1, IN_RATE), 10, 0)
    with pytest.raises(AudioError, match="empty"):
        noise_segment(Audio(np.zeros(0, np.float32), IN_RATE), 5, np.random.default_rng(0))


def test_loud_mixes_are_scaled_down_without_changing_the_snr() -> None:
    clean = tone(300, 0.5, IN_RATE, amp=0.95)
    noise = Audio(np.random.default_rng(1).normal(0, 0.5, 8000).astype(np.float32), IN_RATE)
    mixed, measured = mix_at_snr(clean, noise, 0.0, seed=0)
    assert np.max(np.abs(mixed.samples)) <= 0.99 + 1e-6
    assert abs(measured) < 0.1


# ------------------------------------------------------------------------- tone fakes


def test_tone_codec_round_trips_through_resampling_padding_and_noise() -> None:
    text = "Su respuesta tiene que llegar a más tardar el jueves. ¿Puede repetirlo?"
    chunks = list(ToneSynthesizer().synthesize(text, "es"))
    assert len(chunks) == 2  # one per sentence
    audio = chunks[0].concat(*chunks[1:])
    padded = Audio.silence(0.33).concat(resample(audio, IN_RATE), Audio.silence(0.5))
    assert decode(padded) == text
    noise = Audio(np.random.default_rng(0).normal(0, 0.2, IN_RATE).astype(np.float32), IN_RATE)
    noisy, _ = mix_at_snr(padded, noise, 0.0, seed=1)
    assert decode(noisy) == text
    assert decode(Audio.silence(0.5)) == ""
    assert decode(Audio.silence(0.001)) == ""


def test_tone_recognizer_mishears_a_seeded_share() -> None:
    text = " ".join(f"word{i}" for i in range(200))
    audio = encode(text, IN_RATE)
    clean = ToneRecognizer(0.0).transcribe(audio, "en")
    assert clean.text == text
    assert clean.confidence == 0.97
    noisy = ToneRecognizer(0.2, name="x").transcribe(audio, "en")
    changed = sum(a != b for a, b in zip(noisy.text.split(), text.split(), strict=True))
    assert 20 < changed < 60
    assert noisy == ToneRecognizer(0.2, name="x").transcribe(audio, "en")
    assert split_sentences("One. Two? three") == ["One.", "Two?", "three"]


# ------------------------------------------------------------------------- VAD, end of turn


def question(speech_s: float = 1.0, pause_s: float = 0.0, tail_s: float = 1.5) -> Audio:
    lead = Audio.silence(0.3)
    part = tone(500, speech_s, IN_RATE, amp=0.3)
    gap = Audio.silence(pause_s) if pause_s else None
    pieces = [part, gap, part] if gap is not None else [part]
    return lead.concat(*pieces, Audio.silence(tail_s))


def test_turn_events_in_order_with_a_silence_rule() -> None:
    seg = first_turn(TurnDetector(EnergyDetector(), "silence_500"), question())
    assert [e.kind for e in seg.events] == ["speech_start", "speech_end", "turn_end"]
    assert seg.speech_start == pytest.approx(0.3, abs=0.03)
    assert seg.speech_end == pytest.approx(1.3, abs=0.03)
    assert seg.endpoint_wait_s == pytest.approx(0.5, abs=0.03)


def test_a_short_rule_cuts_a_pause_and_a_long_rule_waits() -> None:
    audio = question(speech_s=0.6, pause_s=0.4)  # "December... fourth"
    short = first_turn(TurnDetector(EnergyDetector(), "silence_300"), audio)
    long = first_turn(TurnDetector(EnergyDetector(), "silence_500"), audio)
    assert short.turn_end is not None
    assert short.turn_end < 1.3
    assert long.turn_end is not None
    assert long.turn_end > 1.9


def test_smart_turn_rule_with_a_turn_model() -> None:
    turns = TurnDetector(EnergyDetector(), "smart_turn", QuietTailTurnModel())
    seg = first_turn(turns, question())
    assert seg.endpoint_wait_s is not None
    assert 0.2 <= seg.endpoint_wait_s < 0.5
    assert turns.smart_calls >= 1


def test_a_turn_without_an_end_and_rule_errors() -> None:
    seg = first_turn(TurnDetector(EnergyDetector(), "silence_800"), question(tail_s=0.3))
    assert seg.turn_end is None
    assert seg.endpoint_wait_s is None
    assert first_turn(TurnDetector(EnergyDetector()), Audio.silence(1)).speech_start is None
    resampled = first_turn(TurnDetector(EnergyDetector()), resample(question(), OUT_RATE))
    assert resampled.turn_end is not None
    with pytest.raises(ValueError, match="unknown end-of-turn"):
        TurnDetector(EnergyDetector(), "wait_a_bit")
    with pytest.raises(ValueError, match="needs a turn model"):
        TurnDetector(EnergyDetector(), "smart_turn")
    assert silence_ms("silence_300") == 300
    assert silence_ms("smart_turn") is None
