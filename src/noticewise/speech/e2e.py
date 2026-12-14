"""The end-to-end comparison: one audio-in, text-out model, then the cascade's TTS.

No small speech-in, speech-out model fits 16 GB with a permissive licence and Spanish
speech (plan section 3, a finding), so the comparison design is Voxtral-Mini-3B: it hears
the question and the notice's facts (as text) and writes the answer itself, dates and
amounts included. That text goes to the TTS unchanged: an end-to-end model has no
verbaliser between it and the voice.

Voxtral runs in a subprocess worker in its own Python 3.13 environment (``envs/voxtral``,
decided 2026-12-14): its processor needs mistral-common, and the main lock's numpy stays
as it is. ``VoxtralWorkerAnswerer`` is the main side.

``ToneAnswerer`` is the CI stand-in: it reads the tone-coded question, routes it with the
keyword matcher and writes the fact as printed, the way a model that copies the letter's
text would.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final, Protocol

from noticewise.speech import voxtral_worker
from noticewise.speech.answers import DUE_PREFIX, NOT_SHOWN, TEMPLATES
from noticewise.speech.audio import resample
from noticewise.speech.config import SpeechModel
from noticewise.speech.fake import decode
from noticewise.speech.intent import KeywordIntent
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import IN_RATE, Audio
from noticewise.speech.voxtral_worker import PROTOCOL, WORKER, encode_audio
from noticewise.speech.voxtral_worker import prompt_text as prompt_text  # built worker-side
from noticewise.speech.worker_client import WorkerProcess

E2E_MAX_TOKENS: Final = 160
WORKER_SCRIPT: Final = Path(voxtral_worker.__file__)


class AudioAnswerer(Protocol):
    name: str

    def answer(self, audio: Audio, facts: str, instruction: str, lang: Lang) -> str: ...


def voxtral_command(python: Path, source: str, revision: str | None) -> list[str]:
    """The worker's command line in its own environment (``envs/voxtral``)."""
    command = [str(python), "-I", str(WORKER_SCRIPT), "--model", source]
    return command + (["--revision", revision] if revision else [])


class VoxtralWorkerAnswerer:
    """Voxtral-Mini-3B, run by the worker in its own Python 3.13 environment.

    The main process sends the question's audio (16 kHz PCM16) and the facts as JSON and
    gets the answer text back (``noticewise.speech.voxtral_worker`` has the protocol). The
    worker starts on the first question and stays up until ``close``.
    """

    def __init__(
        self,
        key: str,
        command: list[str],
        *,
        startup_timeout_s: float,
        request_timeout_s: float,
        max_tokens: int = E2E_MAX_TOKENS,
    ) -> None:
        self.name = key
        self.max_tokens = max_tokens
        self.worker = WorkerProcess(
            command,
            worker=WORKER,
            protocol=PROTOCOL,
            startup_timeout_s=startup_timeout_s,
            request_timeout_s=request_timeout_s,
        )
        self.last_latency_s = 0.0

    def answer(self, audio: Audio, facts: str, instruction: str, lang: Lang) -> str:
        samples = resample(audio, IN_RATE).samples if audio.rate != IN_RATE else audio.samples
        reply = self.worker.request(
            {
                "op": "answer",
                "audio": encode_audio(samples, IN_RATE),
                "facts": facts,
                "instruction": instruction,
                "lang": lang,
                "max_tokens": self.max_tokens,
            }
        )
        self.last_latency_s = float(reply["latency_s"])
        return str(reply["text"])

    def close(self) -> None:
        self.worker.close()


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


def convert_weights(  # pragma: no cover - a model job
    python: Path, model: SpeechModel, out: Path
) -> Path:
    """A local ``quantize_bits`` conversion of the published bf16 weights, run by the worker
    in its own environment (its mlx-audio loads Voxtral with mistral-common)."""
    if model.quantize_bits is None:
        raise ValueError("this model needs no conversion")
    command = voxtral_command(python, model.repo, model.revision)
    subprocess.run(  # noqa: S603 - a fixed command from the configuration
        [*command, "--convert", str(out), "--bits", str(model.quantize_bits)], check=True
    )
    return out
