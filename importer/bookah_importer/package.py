"""Schreibt und liest Importpakete (ZIP mit profile.json, consent.json, manifest.json und images/)."""

from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone

from pydantic import ValidationError

from . import ImportFehler, __version__, images
from . import schema as s

MAX_IMAGES = 30
MAX_ZIP = 100 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024
MAX_JSON = 1024 * 1024
JSON_FILES = ("profile.json", "consent.json", "manifest.json")
IMAGE_NAME = re.compile(r"^images/(profile|image_\d{3})\.jpg$")


@dataclass
class Package:
    profile: s.Profile
    consent: s.Consent
    manifest: s.Manifest
    images: list[tuple[s.ImageEntry, bytes]]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(profile: s.Profile, consent: s.Consent, pictures: list[tuple[str, bytes]], *,
          external_id: str | None = None, notes: list[str] | None = None) -> bytes:
    """Baut ein Paket. Das erste Bild wird das Profilbild."""
    if len(pictures) > MAX_IMAGES:
        raise ImportFehler(f"Höchstens {MAX_IMAGES} Bilder je Profil.")
    notes, entries, blobs, seen = list(notes or []), [], [], set()
    for label, data in pictures:
        img = images.clean(data, label)
        if img.source_sha256 in seen:
            notes.append(f"{label}: doppeltes Bild weggelassen.")
            continue
        path = f"images/image_{len(entries):03d}.jpg" if entries else "images/profile.jpg"
        seen.add(img.source_sha256)
        entries.append(s.ImageEntry(path=path, sha256=_sha(img.data), bytes=len(img.data),
                                    source_sha256=img.source_sha256, width=img.width, height=img.height))
        blobs.append(img.data)
    texts = {"profile.json": _json(profile), "consent.json": _json(consent)}
    manifest = s.Manifest(
        package_id=str(uuid.uuid4()), created_at=datetime.now(timezone.utc), tool=f"bookah-importer {__version__}",
        source_platform=consent.source_platform, external_id=external_id,
        files=[s.FileEntry(path=p, sha256=_sha(d), bytes=len(d)) for p, d in texts.items()],
        images=entries, notes=notes)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in {**texts, "manifest.json": _json(manifest)}.items():
            z.writestr(path, data)
        for entry, data in zip(entries, blobs):
            z.writestr(entry.path, data, zipfile.ZIP_STORED)
    return out.getvalue()


def _json(model) -> bytes:
    return (json.dumps(model.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n").encode()


def read(data: bytes) -> Package:
    """Prüft ein Paket vollständig und liest es in den Speicher. Wirft ImportFehler."""
    if len(data) > MAX_ZIP:
        raise ImportFehler("Das Importpaket ist größer als 100 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            names = [i.filename for i in infos]
            extra = [n for n in names if n not in JSON_FILES and not IMAGE_NAME.match(n)]
            if extra:
                raise ImportFehler(f"Unerwartete Datei im Paket: {', '.join(extra[:3])}.")
            if len(set(names)) != len(names):
                raise ImportFehler("Das Paket enthält eine Datei doppelt.")
            if missing := [n for n in JSON_FILES if n not in names]:
                raise ImportFehler(f"Im Paket fehlt: {', '.join(missing)}.")
            if len(names) - len(JSON_FILES) > MAX_IMAGES:
                raise ImportFehler(f"Höchstens {MAX_IMAGES} Bilder je Profil.")
            if sum(i.file_size for i in infos) > MAX_UNPACKED:
                raise ImportFehler("Das Paket ist entpackt zu groß.")
            content = {}
            for i in infos:
                limit = MAX_JSON if i.filename in JSON_FILES else images.MAX_BYTES
                with z.open(i) as f:
                    content[i.filename] = f.read(limit + 1)
                if len(content[i.filename]) > limit:
                    raise ImportFehler(f"{i.filename} ist zu groß.")
    except ImportFehler:
        raise
    except Exception:
        raise ImportFehler("Die ZIP-Datei ist beschädigt oder verschlüsselt.") from None

    problems, parsed = [], {}
    for name, model in (("profile.json", s.Profile), ("consent.json", s.Consent), ("manifest.json", s.Manifest)):
        try:
            parsed[name] = model.model_validate_json(content[name])
        except ValidationError as e:
            problems += [f"{name}: {m}" for m in s.explain(e)]
    if problems:
        raise ImportFehler(*problems)
    profile, consent, manifest = (parsed[n] for n in JSON_FILES)

    entries = [*manifest.files, *manifest.images]
    if sorted(e.path for e in entries) != sorted(n for n in content if n != "manifest.json"):
        raise ImportFehler("manifest.json passt nicht zum Inhalt des Pakets.")
    if changed := [e.path for e in entries if _sha(content[e.path]) != e.sha256]:
        raise ImportFehler(f"Nach dem Erstellen verändert: {', '.join(changed)}.")
    if problems := consent.problems(profile):
        raise ImportFehler(*problems)
    # Erneut kodieren: Auch ein von Hand gebautes Paket bringt so weder Metadaten noch fremde Inhalte mit.
    pictures = [(e, images.clean(content[e.path], e.path).data) for e in manifest.images]
    return Package(profile, consent, manifest, pictures)
