"""Bildprüfung. Jedes Bild wird neu kodiert, damit GPS-Daten und andere Metadaten verschwinden."""

from __future__ import annotations

import hashlib
import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps

from . import ImportFehler

FORMATS = ("JPEG", "PNG", "WEBP")
MAX_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 60_000_000
MIN_EDGE, MAX_EDGE = 400, 2400


@dataclass
class CleanImage:
    data: bytes
    source_sha256: str
    width: int
    height: int


def clean(data: bytes, label: str) -> CleanImage:
    if len(data) > MAX_BYTES:
        raise ImportFehler(f"{label}: größer als 25 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=FORMATS) as im:
                if im.width * im.height > MAX_PIXELS:
                    raise ImportFehler(f"{label}: mehr als 60 Megapixel.")
                im.load()
                im = ImageOps.exif_transpose(im)
                if min(im.size) < MIN_EDGE:
                    raise ImportFehler(f"{label}: zu klein ({im.width} × {im.height}), nötig sind {MIN_EDGE} Pixel je Seite.")
                if im.mode in ("RGBA", "LA", "PA", "P"):
                    im = im.convert("RGBA")
                    base = Image.new("RGB", im.size, "white")
                    base.paste(im, mask=im.getchannel("A"))
                    im = base
                else:
                    im = im.convert("RGB")
                im.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
                out = io.BytesIO()
                im.info.clear()
                im.save(out, "JPEG", quality=90)
    except ImportFehler:
        raise
    except Exception:  # Pillow meldet kaputte Dateien mit sehr verschiedenen Fehlern
        raise ImportFehler(f"{label}: kein lesbares JPG-, PNG- oder WebP-Bild.") from None
    return CleanImage(out.getvalue(), hashlib.sha256(data).hexdigest(), im.width, im.height)
