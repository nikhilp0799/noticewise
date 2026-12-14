"""The main process's side of a subprocess worker that speaks JSON lines.

``WorkerProcess`` starts the worker, waits for its ``ready`` line (checking the protocol
version and the worker's name), then sends one request at a time and waits for the reply
with a timeout. stderr is kept (the last lines) for error messages. A worker that dies or
stops answering is killed and reported as ``WorkerError``; the next request starts a fresh
one. The Voxtral worker (``noticewise.speech.voxtral_worker``) is the first user; Step 12's
worker pools can reuse it.
"""

from __future__ import annotations

import contextlib
import json
import queue
import subprocess
import threading
from collections import deque
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import IO, Any, Final, NoReturn, Self

STDERR_LINES: Final = 40
STOP_WAIT_S: Final = 5.0
_EOF: Final = object()


class WorkerError(Exception):
    """The worker failed to start, crashed, timed out or refused a request."""


class WorkerProcess:
    def __init__(
        self,
        command: Sequence[str],
        *,
        worker: str,
        protocol: int,
        startup_timeout_s: float,
        request_timeout_s: float,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.command = list(command)
        self.worker = worker
        self.protocol = protocol
        self.startup_timeout_s = startup_timeout_s
        self.request_timeout_s = request_timeout_s
        self.cwd = cwd
        self.env = None if env is None else dict(env)
        self.ready: dict[str, Any] | None = None
        self.starts = 0
        self._proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[object] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=STDERR_LINES)
        self._next_id = 0

    # ---------------------------------------------------------------------- life cycle

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self) -> dict[str, Any]:
        """Start the worker and return its ``ready`` message."""
        self.close()
        self._lines = queue.Queue()
        self._stderr = deque(maxlen=STDERR_LINES)
        try:
            proc = subprocess.Popen(  # noqa: S603 - a fixed command from the configuration
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
                cwd=self.cwd,
                env=self.env,
            )
        except OSError as exc:
            raise WorkerError(f"cannot start the {self.worker} worker: {exc}") from exc
        self._proc = proc
        self.starts += 1
        if proc.stdout is None or proc.stderr is None:  # pragma: no cover - PIPE always set
            self._fail("the worker's pipes are missing")
        threading.Thread(target=self._pump, args=(proc.stdout, self._lines), daemon=True).start()
        threading.Thread(target=self._drain, args=(proc.stderr, self._stderr), daemon=True).start()
        ready = self._receive(self.startup_timeout_s, "start")
        if (
            ready.get("type") != "ready"
            or ready.get("protocol") != self.protocol
            or ready.get("worker") != self.worker
        ):
            self.close()
            raise WorkerError(
                f"expected a ready {self.worker} worker speaking protocol {self.protocol}, "
                f"got {ready!r}"
            )
        self.ready = ready
        return ready

    def close(self) -> None:
        """Ask the worker to stop; kill it if it does not."""
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if proc.poll() is None:
            try:
                if proc.stdin is None:  # pragma: no cover - PIPE always set
                    raise ValueError("no stdin")
                proc.stdin.write(json.dumps({"op": "shutdown"}) + "\n")
                proc.stdin.flush()
                proc.stdin.close()
                proc.wait(timeout=STOP_WAIT_S)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait()
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None:
                pipe.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # ---------------------------------------------------------------------- requests

    def request(self, message: Mapping[str, Any]) -> dict[str, Any]:
        """Send ``message`` (an ``id`` is added) and return the worker's reply."""
        if not self.alive:
            self.start()
        proc = self._proc
        if proc is None or proc.stdin is None:  # pragma: no cover - start() set both
            self._fail(f"the {self.worker} worker is not running")
        self._next_id += 1
        request_id = self._next_id
        try:
            proc.stdin.write(json.dumps({**message, "id": request_id}, ensure_ascii=False) + "\n")
            proc.stdin.flush()
        except (OSError, ValueError) as exc:
            self._fail(f"the {self.worker} worker is gone ({exc})")
        reply = self._receive(self.request_timeout_s, "answer")
        if reply.get("id") != request_id:
            self._fail(f"reply {reply.get('id')!r} does not answer request {request_id}")
        if not reply.get("ok"):
            raise WorkerError(f"the {self.worker} worker refused: {reply.get('error')}")
        return reply

    # ---------------------------------------------------------------------- internals

    @staticmethod
    def _pump(stream: IO[str], lines: queue.Queue[object]) -> None:
        for line in stream:
            lines.put(line)
        lines.put(_EOF)

    @staticmethod
    def _drain(stream: IO[str], tail: deque[str]) -> None:
        for line in stream:
            tail.append(line.rstrip("\n"))

    def stderr_tail(self) -> str:
        return "\n".join(self._stderr)

    def _fail(self, reason: str) -> NoReturn:
        proc = self._proc
        code = None if proc is None else proc.poll()
        self.close()
        detail = f" (exit code {code})" if code is not None else ""
        tail = self.stderr_tail()
        raise WorkerError(f"{reason}{detail}" + (f"; stderr:\n{tail}" if tail else ""))

    def _receive(self, timeout_s: float, what: str) -> dict[str, Any]:
        try:
            item = self._lines.get(timeout=timeout_s)
        except queue.Empty:
            self._fail(f"the {self.worker} worker did not {what} within {timeout_s:g} s")
        if item is _EOF:
            proc = self._proc
            if proc is not None:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=STOP_WAIT_S)
            self._fail(f"the {self.worker} worker exited")
        try:
            message = json.loads(str(item))
        except ValueError:
            self._fail(f"the {self.worker} worker wrote a line that is not JSON: {item!r}")
        if not isinstance(message, dict):
            self._fail(f"the {self.worker} worker wrote {message!r}, not an object")
        return message
