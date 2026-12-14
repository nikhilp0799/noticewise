"""The end-to-end comparison: one audio-in, text-out model, then the cascade's TTS.

No small speech-in, speech-out model fits 16 GB with a permissive licence and Spanish
speech (plan section 3, a finding), so the comparison design is Voxtral-Mini-3B: it hears
the question and the notice's facts (as text) and writes the answer itself, dates and
amounts included. That text goes to the TTS unchanged: an end-to-end model has no
verbaliser between it and the voice.

``ToneAnswerer`` is the CI stand-in: it reads the tone-coded question, routes it with the
keyword matcher and writes the fact as printed, the way a model that copies the letter's
text would.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Final, Protocol

from noticewise.speech.answers import DUE_PREFIX, NOT_SHOWN, TEMPLATES
from noticewise.speech.asr import require_mlx_audio
from noticewise.speech.audio import write_wav
from noticewise.speech.config import SpeechModel
from noticewise.speech.fake import decode
from noticewise.speech.intent import KeywordIntent
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import Audio

E2E_MAX_TOKENS: Final = 160


class AudioAnswerer(Protocol):
    name: str

    def answer(self, audio: Audio, facts: str, instruction: str, lang: Lang) -> str: ...


def prompt_text(facts: str, instruction: str) -> str:
    return f"{instruction}\n\nFacts from the letter:\n{facts}"


class VoxtralAnswerer:  # pragma: no cover - needs Apple silicon and converted weights
    """Voxtral-Mini-3B through mlx-audio, prompted with the audio and the facts.

    mlx-audio's ``generate`` only builds transcription requests, so the chat prompt is
    built with the model's own processor (``apply_chat_template``, which needs
    mistral-common) and decoded with ``stream_generate``.
    """

    def __init__(self, key: str, model: SpeechModel, weights: Path | None = None) -> None:
        require_mlx_audio()
        from mlx_audio.stt import load

        self.name = key
        source = str(weights) if weights is not None else model.repo
        revision = None if weights is not None else model.revision
        self.model = load(source, revision=revision)
        self.last_latency_s = 0.0

    def answer(self, audio: Audio, facts: str, instruction: str, lang: Lang) -> str:
        import mlx.core as mx
        from mlx_audio.lm.sample_utils import make_sampler

        del lang  # the instruction is in the answer's language
        processor = self.model._processor
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "question.wav"
            write_wav(wav, audio)
            conversation = [
                {
                    "role": "user",
                    "content": [
                        {"type": "audio", "path": str(wav)},
                        {"type": "text", "text": prompt_text(facts, instruction)},
                    ],
                }
            ]
            inputs = processor.apply_chat_template(conversation, return_dict=True)
        started = time.perf_counter()
        tokens = [
            token
            for token, _ in self.model.stream_generate(
                input_ids=mx.array(inputs["input_ids"]),
                input_features=mx.array(inputs["input_features"]).transpose(0, 2, 1),
                max_tokens=E2E_MAX_TOKENS,
                sampler=make_sampler(0.0),
            )
        ]
        self.last_latency_s = time.perf_counter() - started
        return str(processor.decode([int(t) for t in tokens])).strip()


class ToneAnswerer:
    """CI stand-in for the end-to-end model (module docstring); it reads only the audio and
    the facts text, as the real model does."""

    name = "tone_e2e"

    def answer(self, audio: Audio, facts: str, instruction: str, lang: Lang) -> str:
        del instruction
        lines = dict(
            line[2:].split(": ", 1) for line in facts.splitlines() if line.startswith("- ")
        )
        documents = [k.removeprefix(DUE_PREFIX) for k in lines if k.startswith(DUE_PREFIX)]
        intent = KeywordIntent().classify(decode(audio), documents, lang)
        if intent.unclear:
            return TEMPLATES[lang]["unclear"]
        label = (
            f"{DUE_PREFIX}{intent.document}"
            if intent.question_type == "item_deadline"
            else intent.question_type.replace("_", " ")
        )
        fact = lines.get(label)
        if fact is None or fact == NOT_SHOWN:
            return TEMPLATES[lang]["not_on_notice"]
        return f"{label}: {fact}."


def convert_weights(model: SpeechModel, out: Path) -> Path:  # pragma: no cover - a model job
    """A local ``quantize_bits`` conversion of the published bf16 weights."""
    require_mlx_audio()
    from mlx_audio.convert import convert

    if model.quantize_bits is None:
        raise ValueError("this model needs no conversion")
    convert(
        hf_path=model.repo,
        mlx_path=str(out),
        quantize=True,
        q_bits=model.quantize_bits,
        revision=model.revision,
    )
    return out
