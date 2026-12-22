"""Kommandozeile: Importpakete bauen und prüfen."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import ImportFehler, mapping, package

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def _pictures(folder: Path | None, external_id: str | None, single: bool, notes: list[str]) -> list[tuple[str, bytes]]:
    """Bilder eines Profils: Unterordner mit der Profil-ID, bei nur einem Profil auch der Ordner selbst."""
    if folder is None:
        return []
    chosen = None
    if external_id and re.fullmatch(r"[\w-]+", external_id) and (folder / external_id).is_dir():
        chosen = folder / external_id
    elif single:
        chosen = folder
    if chosen is None:
        notes.append("Kein Bildordner mit dieser Profil-ID gefunden, Paket ohne Bilder.")
        return []
    files = sorted(f for f in chosen.iterdir() if f.suffix.lower() in IMAGE_SUFFIXES)
    files.sort(key=lambda f: f.stem.lower() != "profile")
    return [(f.name, f.read_bytes()) for f in files]


def _next_number(out: Path) -> int:
    used = [int(m[1]) for f in out.glob("bookah_import_*.zip") if (m := re.fullmatch(r"bookah_import_(\d+)\.zip", f.name))]
    return max(used, default=0) + 1


def cmd_build(args) -> int:
    records = mapping.read_records(args.input.read_bytes(), args.input.name)
    consent = json.loads(args.consent.read_text("utf-8")) if args.consent else None
    if consent and len(records) > 1:
        raise ImportFehler("--consent gilt nur für eine Datei mit einem einzigen Profil. "
                           "Bei mehreren Profilen gehört die Einwilligung in jeden Datensatz.")
    custom = json.loads(args.mapping.read_text("utf-8")) if args.mapping else None
    args.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for i, record in enumerate(records, 1):
        try:
            m = mapping.map_record(record, consent=consent, mapping=custom, platform=args.platform)
            pictures = _pictures(args.images, m.external_id, len(records) == 1, m.notes)
            data = package.build(m.profile, m.consent, pictures, external_id=m.external_id, notes=m.notes)
        except ImportFehler as e:
            failed += 1
            print(f"Profil {i}: nicht übernommen")
            for text in e.messages:
                print(f"  - {text}")
            continue
        target = args.out / f"bookah_import_{_next_number(args.out):05d}.zip"
        target.write_bytes(data)
        print(f"Profil {i}: {target}")
        for text in package.read(data).manifest.notes:
            print(f"  Hinweis: {text}")
    print(f"{len(records) - failed} von {len(records)} Profilen verpackt.")
    return 1 if failed else 0


def cmd_check(args) -> int:
    p = package.read(args.package.read_bytes())
    print(f"Paket in Ordnung: {p.profile.name}, {p.profile.age}, {p.profile.area}, {len(p.images)} Bilder")
    print(f"Einwilligung vom {p.consent.granted_at:%d.%m.%Y}, Nachweis: {p.consent.evidence_ref}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bookah-importer", description="Bookah Profile Importer")
    sub = parser.add_subparsers(required=True)
    b = sub.add_parser("build", help="Importpakete aus einer Exportdatei bauen")
    b.add_argument("input", type=Path, help="Exportdatei der Anbieterin (.json oder .csv)")
    b.add_argument("--images", type=Path, help="Ordner mit Originalbildern")
    b.add_argument("--consent", type=Path, help="consent.json, falls nicht in der Exportdatei enthalten")
    b.add_argument("--mapping", type=Path, help='eigene Feldzuordnung, z. B. {"Mein Feld": "bio"}')
    b.add_argument("--platform", help="Name der bisherigen Plattform")
    b.add_argument("--out", type=Path, default=Path("pakete"), help="Zielordner (Standard: pakete)")
    b.set_defaults(run=cmd_build)
    c = sub.add_parser("check", help="ein Importpaket prüfen")
    c.add_argument("package", type=Path)
    c.set_defaults(run=cmd_check)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except ImportFehler as e:
        print("\n".join(e.messages), file=sys.stderr)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Datei nicht lesbar: {e}", file=sys.stderr)
    return 1
