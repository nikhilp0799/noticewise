"""Environment report: what this machine can run (``noticewise doctor``)."""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Final

MIN_PYTHON: Final = (3, 11)
EXTERNAL_TOOLS: Final = ("nvidia-smi", "ffmpeg", "docker")
SYSCTL_PATH: Final = "/usr/sbin/sysctl"
SYSCTL_TIMEOUT_S: Final = 5


@dataclass(frozen=True)
class Check:
    """One line of the doctor report. ``ok`` is None for purely informational lines."""

    name: str
    value: str
    ok: bool | None = None


def is_apple_silicon() -> bool:
    """True on Apple Silicon hardware, including an x86_64 Python running under Rosetta 2."""
    if platform.system() != "Darwin":
        return False
    if platform.machine() == "arm64":
        return True
    try:
        result = subprocess.run(  # noqa: S603 - fixed absolute command, no user input
            [SYSCTL_PATH, "-n", "hw.optional.arm64"],
            capture_output=True,
            text=True,
            check=False,
            timeout=SYSCTL_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.stdout.strip() == "1"


def _yes_no(flag: bool, detail: str | None = None) -> str:
    answer = "yes" if flag else "no"
    return f"{answer} ({detail})" if detail else answer


def run_checks() -> list[Check]:
    """Collect the environment report."""
    python_ok = sys.version_info >= MIN_PYTHON
    checks = [
        Check(
            "python",
            f"{platform.python_version()} ({platform.python_implementation()})",
            python_ok,
        ),
        Check("os / arch", f"{platform.system()} {platform.release()} / {platform.machine()}"),
        Check("apple silicon", _yes_no(is_apple_silicon())),
    ]
    for tool in EXTERNAL_TOOLS:
        location = shutil.which(tool)
        checks.append(Check(tool, _yes_no(location is not None, location)))
    return checks
