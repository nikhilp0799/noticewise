"""The Voxtral-Mini-3B worker: a subprocess in its own Python 3.13 environment.

Voxtral's processor needs mistral-common, which the main environment cannot take without
moving its numpy pin, so the model runs in ``envs/voxtral`` (its own pinned lock) and talks
to the main process over stdin and stdout, like Step 12's worker pools will. The main side
is ``noticewise.speech.worker_client``; this file is the worker side, run by path:

    envs/voxtral/.venv/bin/python -I src/noticewise/speech/voxtral_worker.py --model <dir>

It imports nothing from noticewise and, at module level, only the standard library and
numpy (tests check both), so the main environment can import its codec and run it with
``--fake`` to test the boundary without the model.

**Protocol 1** (one JSON object per line, UTF-8):

- worker, once loaded: ``{"type": "ready", "protocol": 1, "worker": "voxtral", "model": ...,
  "python": ..., "packages": {...}}``;
- client: ``{"id": n, "op": "answer", "audio": {"rate": 16000, "pcm16": <base64>},
  "facts": ..., "instruction": ..., "lang": ..., "max_tokens": n}``;
- worker: ``{"id": n, "ok": true, "text": ..., "latency_s": ...}`` or
  ``{"id": n, "ok": false, "error": ...}`` (the worker stays up);
- client: ``{"op": "shutdown"}``, or end of input: the worker exits 0.

stdout carries protocol lines only: whatever a library prints goes to stderr, which the
client keeps for error messages.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.metadata
import json
import os
import platform
import sys
import tempfile
import time
import wave
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final, Protocol, TextIO

import numpy as np
import numpy.typing as npt

PROTOCOL: Final = 1
WORKER: Final = "voxtral"
PACKAGES: Final = ("mlx", "mlx-audio", "mistral-common", "transformers", "numpy")
PCM16_MAX: Final = 32767


# ------------------------------------------------------------------------- audio codec


def encode_audio(samples: npt.NDArray[np.float32], rate: int) -> dict[str, Any]:
    """Mono float audio as base64 PCM16 (little endian) with its rate."""
    pcm = np.round(np.clip(samples, -1.0, 1.0) * PCM16_MAX).astype("<i2")
    return {"rate": int(rate), "pcm16": base64.b64encode(pcm.tobytes()).decode("ascii")}


def decode_audio(data: Mapping[str, Any]) -> tuple[npt.NDArray[np.float32], int, bytes]:
    """(float samples, rate, the PCM16 bytes) from ``encode_audio``'s form."""
    raw = base64.b64decode(str(data["pcm16"]), validate=True)
    if len(raw) % 2:
        raise ValueError("PCM16 audio must have an even number of bytes")
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    samples /= PCM16_MAX
    rate = int(data["rate"])
    if rate <= 0:
        raise ValueError("the sample rate must be positive")
    return samples, rate, raw


def write_wav16(path: Path, raw: bytes, rate: int) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(raw)


# ------------------------------------------------------------------------- handlers


class Handler(Protocol):
    model: str

    def answer(
        self,
        samples: npt.NDArray[np.float32],
        rate: int,
        raw: bytes,
        facts: str,
        instruction: str,
        lang: str,
        max_tokens: int,
    ) -> str: ...


class FakeHandler:
    """The boundary test's stand-in for the model: it answers with what it received (the
    audio's length, rate and checksum, and the text fields), so the client can check every
    byte crossed intact. Some instructions make it misbehave on purpose."""

    model = "fake"

    def answer(
        self,
        samples: npt.NDArray[np.float32],
        rate: int,
        raw: bytes,
        facts: str,
        instruction: str,
        lang: str,
        max_tokens: int,
    ) -> str:
        if instruction == "__crash__":
            os._exit(3)
        if instruction == "__hang__":
            time.sleep(3600)
        if instruction == "__error__":
            raise RuntimeError("asked to fail")
        if instruction == "__print__":
            sys.stdout.write("a library talking on stdout\n")  # must not reach the protocol
        return json.dumps(
            {
                "samples": len(samples),
                "rate": rate,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "facts": facts,
                "instruction": instruction,
                "lang": lang,
                "max_tokens": max_tokens,
            },
            ensure_ascii=False,
            sort_keys=True,
        )


def prompt_text(facts: str, instruction: str) -> str:
    return f"{instruction}\n\nFacts from the letter:\n{facts}"


class VoxtralHandler:  # pragma: no cover - needs envs/voxtral, Apple silicon and the weights
    """Voxtral-Mini-3B through mlx-audio, prompted with the audio and the facts.

    mlx-audio's ``generate`` only builds transcription requests, so the chat prompt is
    built with the model's own processor (``apply_chat_template``, which needs
    mistral-common) and decoded greedily with ``stream_generate``.
    """

    def __init__(self, source: str, revision: str | None) -> None:
        from mlx_audio.stt import load

        self.model = source if revision is None else f"{source}@{revision}"
        self._model = load(source, revision=revision)

    def answer(
        self,
        samples: npt.NDArray[np.float32],
        rate: int,
        raw: bytes,
        facts: str,
        instruction: str,
        lang: str,
        max_tokens: int,
    ) -> str:
        import mlx.core as mx
        from mlx_audio.lm.sample_utils import make_sampler

        del samples, lang  # the instruction is in the answer's language
        processor = self._model._processor
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "question.wav"
            write_wav16(wav, raw, rate)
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
        tokens = [
            token
            for token, _ in self._model.stream_generate(
                input_ids=mx.array(inputs["input_ids"]),
                input_features=mx.array(inputs["input_features"]).transpose(0, 2, 1),
                max_tokens=max_tokens,
                sampler=make_sampler(0.0),
            )
        ]
        return str(processor.decode([int(t) for t in tokens])).strip()


def convert(source: str, revision: str | None, out: Path, bits: int) -> None:  # pragma: no cover
    """A local ``bits``-bit conversion of the published bf16 weights (a model job)."""
    from mlx_audio.convert import convert as mlx_convert

    mlx_convert(hf_path=source, mlx_path=str(out), quantize=True, q_bits=bits, revision=revision)


# ------------------------------------------------------------------------- the loop


def versions(names: Sequence[str] = PACKAGES) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for name in names:
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = None
    return out


def _send(out: TextIO, message: Mapping[str, Any]) -> None:
    out.write(json.dumps(message, ensure_ascii=False) + "\n")
    out.flush()


def _answer(handler: Handler, request: Mapping[str, Any]) -> dict[str, Any]:
    samples, rate, raw = decode_audio(request["audio"])
    started = time.perf_counter()
    text = handler.answer(
        samples,
        rate,
        raw,
        str(request["facts"]),
        str(request["instruction"]),
        str(request["lang"]),
        int(request["max_tokens"]),
    )
    return {"ok": True, "text": text, "latency_s": round(time.perf_counter() - started, 4)}


def serve(handler: Handler, stdin: TextIO, stdout: TextIO) -> int:
    """Answer requests until ``shutdown`` or the end of input (module docstring)."""
    _send(
        stdout,
        {
            "type": "ready",
            "protocol": PROTOCOL,
            "worker": WORKER,
            "model": handler.model,
            "python": platform.python_version(),
            "packages": versions(),
        },
    )
    for line in stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("a request is a JSON object")
        except ValueError as exc:
            _send(stdout, {"id": None, "ok": False, "error": f"bad request: {exc}"})
            continue
        op = request.get("op")
        if op == "shutdown":
            return 0
        reply: dict[str, Any]
        if op != "answer":
            reply = {"ok": False, "error": f"unknown op {op!r}"}
        else:
            try:
                reply = _answer(handler, request)
            except Exception as exc:
                reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        _send(stdout, {"id": request.get("id"), **reply})
    return 0


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - run as a process
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fake", action="store_true", help="answer with what was received")
    parser.add_argument("--model", help="weights folder or Hugging Face repo")
    parser.add_argument("--revision", help="the Hugging Face commit, for a repo")
    parser.add_argument("--convert", type=Path, help="write a quantised copy here and exit")
    parser.add_argument("--bits", type=int, default=4)
    args = parser.parse_args(argv)
    protocol_out = sys.stdout
    sys.stdout = sys.stderr  # a library's print can never corrupt the protocol
    if args.convert is not None:
        convert(args.model, args.revision, args.convert, args.bits)
        return 0
    handler: Handler = FakeHandler() if args.fake else VoxtralHandler(args.model, args.revision)
    return serve(handler, sys.stdin, protocol_out)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
