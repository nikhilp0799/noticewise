"""Load a photo as plain pixels: decoded, upright, sRGB, and with no metadata.

HEIC/HEIF (via pillow-heif), JPEG and PNG are accepted. The EXIF orientation is applied,
an embedded colour profile (iPhones use Display P3) is converted to sRGB, and the result is
a bare RGB array. Nothing else survives: not EXIF (GPS, device, time), XMP, ICC, maker notes
or HEIC auxiliary images. Curated images are written from that array only.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Final

import numpy as np
import pillow_heif
from PIL import Image, ImageCms, ImageOps

SUPPORTED_SUFFIXES: Final = frozenset({".heic", ".heif", ".jpg", ".jpeg", ".png"})
_SRGB: Final = ImageCms.createProfile("sRGB")


class PhotoLoadError(Exception):
    """The file could not be decoded as an image."""


def _register() -> None:
    pillow_heif.register_heif_opener()


def load_photo(path: Path) -> np.ndarray:
    """RGB uint8 array (height, width, 3): oriented, sRGB, metadata-free."""
    _register()
    try:
        with Image.open(path) as opened:
            opened.load()
            upright = ImageOps.exif_transpose(opened)
            icc = upright.info.get("icc_profile")
            if icc:
                try:
                    source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
                    converted = ImageCms.profileToProfile(upright, source, _SRGB, outputMode="RGB")
                    if converted is not None:
                        upright = converted
                except (OSError, ImageCms.PyCMSError):
                    pass  # unreadable profile: keep the pixels as they are
            return np.array(upright.convert("RGB"), dtype=np.uint8)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise PhotoLoadError(f"cannot decode image: {exc}") from exc


def save_clean_jpeg(rgb: np.ndarray, path: Path, quality: int) -> None:
    """Write pixels only: no EXIF, XMP or ICC; 4:4:4 chroma; deterministic bytes."""
    Image.fromarray(rgb).save(path, "JPEG", quality=quality, subsampling=0, optimize=False)
