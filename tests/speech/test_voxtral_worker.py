"""The Voxtral worker boundary (decision 2 of the 2026-12-14 review): the main process and
a subprocess in another environment exchange audio and JSON. The worker script runs here
with ``--fake``, which answers with exactly what it received, so every byte of the
boundary is checked without the model or its environment."""

from __future__ import annotations

import ast
import hashlib
import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from noticewise.speech import voxtral_worker as vw
from noticewise.speech.config import load_speech_config
from noticewise.speech.e2e import WORKER_SCRIPT, VoxtralWorkerAnswerer, voxtral_command
from noticewise.speech.schema import IN_RATE, Audio
from noticewise.speech.worker_client import WorkerError, WorkerProcess
from tests.conftest import REPO_ROOT

FAKE = [sys.executable, "-I", str(WORKER_SCRIPT), "--fake"]
FACTS = "- premium: $613.63\n- due date for: Prueba de ingresos (últimos 30 días): 2026-07-09"


def answerer(**kw: float) -> VoxtralWorkerAnswerer:
    return VoxtralWorkerAnswerer(
        "voxtral_mini_3b",
        FAKE,
        startup_timeout_s=kw.get("startup_timeout_s", 30.0),
        request_timeout_s=kw.get("request_timeout_s", 30.0),
    )


def question(seconds: float = 1.5, rate: int = IN_RATE) -> Audio:
    t = np.arange(round(seconds * rate)) / rate
    return Audio((0.4 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), rate)


def pcm_sha(audio: Audio) -> str:
    return hashlib.sha256(
        vw.decode_audio(vw.encode_audio(audio.samples, audio.rate))[2]
    ).hexdigest()


# ------------------------------------------------------------------------- the worker file


def test_the_worker_needs_nothing_from_the_main_environment() -> None:
    """It runs in envs/voxtral, where noticewise is not installed: module-level imports are
    the standard library and numpy; the model's packages load inside functions only."""
    tree = ast.parse(Path(vw.__file__).read_text(encoding="utf-8"))
    top: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            top |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            top.add(node.module.split(".")[0])
    assert top - {"__future__", "numpy"} <= sys.stdlib_module_names
    everywhere: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            everywhere |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            everywhere.add(node.module or "")
    assert not any(m.startswith("noticewise") for m in everywhere)


def test_the_audio_codec_round_trips() -> None:
    audio = question()
    data = vw.encode_audio(audio.samples, audio.rate)
    samples, rate, raw = vw.decode_audio(data)
    assert rate == IN_RATE
    assert samples.dtype == np.float32
    assert np.max(np.abs(samples - audio.samples)) < 1 / vw.PCM16_MAX
    assert len(raw) == 2 * len(audio.samples)
    loud = vw.decode_audio(vw.encode_audio(np.array([2.0, -2.0], dtype=np.float32), 8000))[0]
    assert loud.tolist() == [1.0, -1.0]  # clipped, not wrapped
    with pytest.raises(ValueError, match="even number"):
        vw.decode_audio({"rate": 16000, "pcm16": "AA=="})  # one byte
    with pytest.raises(ValueError, match="positive"):
        vw.decode_audio({"rate": 0, "pcm16": ""})


def test_the_serve_loop_in_process(tmp_path: Path) -> None:
    audio = question(0.5)
    request = {
        "id": 7,
        "op": "answer",
        "audio": vw.encode_audio(audio.samples, IN_RATE),
        "facts": FACTS,
        "instruction": "Answer briefly.",
        "lang": "es",
        "max_tokens": 160,
    }
    lines = [
        json.dumps(request),
        "",
        "not json",
        "[1, 2]",
        json.dumps({"id": 8, "op": "dance"}),
        json.dumps({"id": 9, "op": "answer", "audio": {"rate": 16000, "pcm16": "@@"}}),
        json.dumps({"op": "shutdown"}),
        json.dumps(request),  # never read: the worker stopped
    ]
    out = io.StringIO()
    assert vw.serve(vw.FakeHandler(), io.StringIO("\n".join(lines) + "\n"), out) == 0
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    ready, answer, bad, not_object, unknown, broken = replies
    assert (ready["type"], ready["protocol"], ready["worker"]) == ("ready", 1, "voxtral")
    assert set(ready["packages"]) == set(vw.PACKAGES)
    assert ready["packages"]["numpy"] == np.__version__
    echoed = json.loads(answer["text"])
    assert answer["id"] == 7
    assert answer["ok"] is True
    assert echoed["samples"] == len(audio.samples)
    assert echoed["facts"] == FACTS
    assert "bad request" in bad["error"]
    assert "JSON object" in not_object["error"]
    assert unknown == {"id": 8, "ok": False, "error": "unknown op 'dance'"}
    assert broken["ok"] is False
    assert broken["id"] == 9
    # The end of input stops the worker too.
    assert vw.serve(vw.FakeHandler(), io.StringIO(""), io.StringIO()) == 0
    # The real handler's prompt and the 16-bit WAV it hands the processor.
    assert vw.prompt_text("Be brief.", "x").startswith("x\n\nFacts from the letter:\nBe brief.")
    wav = tmp_path / "q.wav"
    vw.write_wav16(wav, vw.decode_audio(request["audio"])[2], IN_RATE)  # type: ignore[arg-type]
    from noticewise.speech.audio import read_wav

    assert read_wav(wav).seconds == pytest.approx(0.5)


# ------------------------------------------------------------------------- the boundary


def test_audio_and_json_cross_the_process_boundary_intact() -> None:
    model = answerer()
    with model.worker:
        audio = question(rate=24_000)  # resampled to 16 kHz on the main side
        got = json.loads(model.answer(audio, FACTS, "Responda en español.", "es"))
        assert model.worker.ready is not None
        assert model.worker.ready["model"] == "fake"
        from noticewise.speech.audio import resample

        sent = resample(audio, IN_RATE)
        assert got["rate"] == IN_RATE
        assert got["samples"] == len(sent.samples)
        assert got["sha256"] == pcm_sha(sent)  # every sample, bit for bit
        assert got["facts"] == FACTS  # accents and newlines intact
        assert got["instruction"] == "Responda en español."
        assert (got["lang"], got["max_tokens"]) == ("es", 160)
        assert model.last_latency_s >= 0
        again = json.loads(model.answer(question(0.2), "x", "y", "en"))
        assert again["samples"] == round(0.2 * IN_RATE)
        assert model.worker.starts == 1  # one worker for many questions


def test_a_refused_request_leaves_the_worker_up() -> None:
    model = answerer()
    with model.worker:
        with pytest.raises(WorkerError, match="refused: RuntimeError: asked to fail"):
            model.answer(question(0.1), FACTS, "__error__", "en")
        assert model.worker.alive
        # A library printing on stdout cannot break the protocol: it goes to stderr.
        json.loads(model.answer(question(0.1), FACTS, "__print__", "en"))
        assert model.worker.starts == 1


def test_a_crashed_worker_is_reported_and_restarted() -> None:
    model = answerer()
    with model.worker:
        with pytest.raises(WorkerError, match=r"exited \(exit code 3\)"):
            model.answer(question(0.1), FACTS, "__crash__", "en")
        assert not model.worker.alive
        json.loads(model.answer(question(0.1), FACTS, "fine", "en"))
        assert model.worker.starts == 2


def test_a_hung_worker_is_killed_after_the_timeout() -> None:
    model = answerer(request_timeout_s=1.0)
    with model.worker:
        with pytest.raises(WorkerError, match="did not answer within 1 s"):
            model.answer(question(0.1), FACTS, "__hang__", "en")
        assert not model.worker.alive
    model.close()  # closing twice is fine


@pytest.mark.parametrize(
    ("command", "message"),
    [
        ([sys.executable, "-c", "import sys; print('boom', file=sys.stderr); sys.exit(2)"], "boom"),
        ([sys.executable, "-c", "print('hello')"], "not JSON"),
        ([sys.executable, "-c", "print('[1]')"], "not an object"),
        (
            [sys.executable, "-c", 'print(\'{"type": "ready", "protocol": 9}\')'],
            "protocol 1",
        ),
        ([sys.executable, "-c", "import time; time.sleep(30)"], "did not start within"),
        (["/nonexistent/python"], "cannot start"),
    ],
)
def test_a_worker_that_cannot_start_is_refused(command: list[str], message: str) -> None:
    worker = WorkerProcess(
        command, worker="voxtral", protocol=1, startup_timeout_s=2.0, request_timeout_s=2.0
    )
    with pytest.raises(WorkerError, match=message):
        worker.start()
    assert not worker.alive


def test_a_reply_to_another_request_is_a_protocol_error(tmp_path: Path) -> None:
    script = tmp_path / "liar.py"
    script.write_text(
        "import json, sys\n"
        "print(json.dumps({'type': 'ready', 'protocol': 1, 'worker': 'voxtral'}), flush=True)\n"
        "for line in sys.stdin:\n"
        "    print(json.dumps({'id': 999, 'ok': True}), flush=True)\n",
        encoding="utf-8",
    )
    worker = WorkerProcess(
        [sys.executable, str(script)],
        worker="voxtral",
        protocol=1,
        startup_timeout_s=10.0,
        request_timeout_s=10.0,
    )
    with worker, pytest.raises(WorkerError, match="does not answer request 1"):
        worker.request({"op": "answer"})


def test_the_configured_worker_command(tmp_path: Path) -> None:
    cfg = load_speech_config(root=REPO_ROOT)
    worker = cfg.e2e.worker
    assert worker.python == REPO_ROOT / "envs" / "voxtral" / ".venv" / "bin" / "python"
    # A venv's python is a symlink to the base interpreter: following it would run the
    # worker outside its environment, so the configured path is kept as written.
    from noticewise.config import ROOT_CONTEXT_KEY
    from noticewise.speech.config import WorkerSettings

    (tmp_path / "env" / "bin").mkdir(parents=True)
    (tmp_path / "env" / "bin" / "python").symlink_to(sys.executable)
    settings = WorkerSettings.model_validate(
        {"python": "env/bin/python", "startup_timeout_s": 1, "request_timeout_s": 1},
        context={ROOT_CONTEXT_KEY: tmp_path},
    )
    assert settings.python == tmp_path / "env" / "bin" / "python"
    assert settings.python.is_symlink()
    absolute = WorkerSettings(python=Path("/x/python"), startup_timeout_s=1, request_timeout_s=1)
    assert absolute.python == Path("/x/python")
    command = voxtral_command(worker.python, "mlx-community/x", "abc")
    assert command[1:3] == ["-I", str(WORKER_SCRIPT)]
    assert command[-4:] == ["--model", "mlx-community/x", "--revision", "abc"]
    assert voxtral_command(worker.python, "/models/x", None)[-2:] == ["--model", "/models/x"]
