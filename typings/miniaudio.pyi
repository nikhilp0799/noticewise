# Minimal type stubs for miniaudio 1.71, covering only what noticewise uses.
from enum import Enum
from typing import Any

class SampleFormat(Enum):
    FLOAT32 = ...

class DecodedSoundFile:
    samples: Any
    nchannels: int
    sample_rate: int

def decode_file(filename: str, output_format: SampleFormat = ...) -> DecodedSoundFile: ...
