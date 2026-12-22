import copy
import io
import json
import re
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from PIL import Image

from bookah_importer import ImportFehler, cli, images, mapping, package
from bookah_importer import schema as s

ROOT = Path(__file__).parents[1]


def consent(**kw):
    return {"provider_name": "Test", "contact_email": "test@example.com", "source_platform": "Beispiel",
            "granted_at": datetime.now(timezone.utc).isoformat(), "method": "email", "evidence_ref": "Nr. 1",
            "text_version": "2026-12", "confirms_adult": True, "confirms_profile_data": True,
            "confirms_image_rights": True, "confirms_sensitive_data": True, **kw}


def record(**kw):
    return {"name": "Test", "alter": 30, "bezirk": "7", "sprachen": "de", "bio": "Beispieltext", "consent": consent(), **kw}


def jpg(size=(800, 600), color="navy", **kw):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG", **kw)
    return out.getvalue()


def zip_of(data, change):
    """Packt ein Paket neu, change bekommt den Inhalt als dict."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        content = {n: z.read(n) for n in z.namelist()}
    change(content)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n, d in content.items():
            z.writestr(n, d)
    return out.getvalue()


@pytest.fixture
def built():
    m = mapping.map_record(record())
    return package.build(m.profile, m.consent, [("a.jpg", jpg()), ("b.jpg", jpg(color="red"))], external_id="7")


def test_lists_match_the_site():
    html = (ROOT.parent / "index.html").read_text("utf-8")

    def const(name):
        return re.search(rf"const {name}=(.+?);\n", html)[1]

    def strings(text):
        return re.findall(r"'([^']+)'", text)

    names = strings(const("districts"))[0].split("|")
    assert [d[5:] for d in s.DISTRICTS] == names
    for js, py in (("languages", s.LANGUAGES), ("words", s.INTERESTS), ("services", s.SERVICES), ("slots", s.RATE_SLOTS),
                   ("cups", s.CUPS), ("meetings", s.MEETINGS), ("days", s.DAYS)):
        assert strings(const(js)) == py, js
    block = re.search(r"const erotics=\[\n(.+?)\n\];", html, re.S)[1]
    assert [x for g in re.findall(r"\['\w+',\[(.+?)\]\]", block) for x in strings(g)] == s.EROTICS


def test_mapping_of_foreign_fields():
    rec = record(**{"Größe (cm)": "1,68 m", "Gewicht in kg": "54 kg", "BH": "75C", "Tarif 1 Std": "1.200 €",
                    "preise": {"overnight": 1500, "Woche": 9}, "Besuchsart": "beides",
                    "Arbeitszeiten": "Mo-Mi 18-23; So frei; irgendwann", "Lieblingsfarbe": "blau",
                    "interessen": "Kunst, Angeln"})
    m = mapping.map_record(rec)
    p = m.profile
    assert (p.area, p.langs, p.meeting) == ("1070 Neubau", ["Deutsch"], "Empfang und Hausbesuch")
    assert p.body.model_dump() == {"h": 168, "w": 54, "cup": "C"}
    assert p.rates == {"1 Std": 1200, "Nacht": 1500}
    assert p.hours == [("18:00", "23:00")] * 3 + [None] * 4
    notes = " ".join(m.notes)
    assert all(x in notes for x in ("Lieblingsfarbe", "Angeln", "Woche", "irgendwann"))


@pytest.mark.parametrize("change,message", [
    ({"alter": 17}, "unter 18"),
    ({"geburtsdatum": "2010-01-01"}, "unter 18"),
    ({"bezirk": "Graz"}, "kein Wiener Bezirk"),
    ({"consent": None}, "Einwilligung fehlt"),
    ({"consent": consent(confirms_image_rights=False)}, "Bildrechte"),
    ({"consent": consent(confirms_adult=False)}, "Volljährigkeit"),
    ({"consent": consent(provider_name="Andere")}, "anderen Namen"),
    ({"consent": consent(revoked_at="2026-01-01")}, "widerrufen"),
    ({"consent": consent(granted_at=(datetime.now(timezone.utc) - timedelta(days=400)).isoformat())}, "zwölf Monate"),
    ({"consent": consent(evidence_ref="")}, "Ablageort"),
])
def test_rejected_records(change, message):
    with pytest.raises(ImportFehler, match=message):
        mapping.map_record(record(**change))


def test_missing_confirmation_counts_as_no():
    c = consent()
    del c["confirms_sensitive_data"]
    with pytest.raises(ImportFehler, match="Sexualleben"):
        mapping.map_record(record(consent=c))


def test_eighteenth_birthday():
    rec = record(geburtsdatum="22.12.2008")
    del rec["alter"]
    assert mapping.map_record(rec, today=date(2026, 12, 22)).profile.age == 18
    with pytest.raises(ImportFehler, match="unter 18"):
        mapping.map_record(rec, today=date(2026, 12, 21))


def test_images_lose_metadata():
    exif = Image.Exif()
    exif[0x010F] = "Geheimkamera"
    raw = jpg(exif=exif)
    assert b"Geheimkamera" in raw
    img = images.clean(raw, "a.jpg")
    assert b"Geheimkamera" not in img.data
    assert not Image.open(io.BytesIO(img.data)).getexif()
    for bad in (b"kein Bild", raw[:300], jpg((100, 100))):
        with pytest.raises(ImportFehler):
            images.clean(bad, "x.jpg")


def test_package_roundtrip(built):
    p = package.read(built)
    assert p.profile.name == "Test"
    assert [e.path for e, _ in p.images] == ["images/profile.jpg", "images/image_001.jpg"]
    assert p.manifest.external_id == "7"


def test_duplicate_picture_is_dropped():
    m = mapping.map_record(record())
    p = package.read(package.build(m.profile, m.consent, [("a.jpg", jpg()), ("b.jpg", jpg())]))
    assert len(p.images) == 1 and "doppeltes Bild" in p.manifest.notes[0]


@pytest.mark.parametrize("change,message", [
    (lambda c: c.update({"profile.json": c["profile.json"].replace(b"Beispieltext", b"Anderer Text")}), "verändert"),
    (lambda c: c.update({"../boese.txt": b"x"}), "Unerwartete Datei"),
    (lambda c: c.pop("consent.json"), "fehlt: consent.json"),
    (lambda c: c.pop("images/image_001.jpg"), "manifest.json passt nicht"),
])
def test_tampered_packages(built, change, message):
    with pytest.raises(ImportFehler, match=message):
        package.read(zip_of(built, change))


def test_broken_zip():
    with pytest.raises(ImportFehler, match="beschädigt"):
        package.read(b"PK kaputt")


def test_command_line(tmp_path, capsys):
    (tmp_path / "bilder" / "demo-1").mkdir(parents=True)
    (tmp_path / "bilder" / "demo-1" / "b.jpg").write_bytes(jpg())
    (tmp_path / "bilder" / "demo-1" / "Profile.jpg").write_bytes(jpg(color="red"))
    example = json.loads((ROOT / "vorlagen/beispiel_export.json").read_text("utf-8"))
    example["profiles"][0]["consent"]["granted_at"] = datetime.now(timezone.utc).isoformat()
    broken = copy.deepcopy(example["profiles"][0])
    del broken["consent"]
    example["profiles"].append(broken)
    source = tmp_path / "export.json"
    source.write_text(json.dumps(example), "utf-8")
    out = tmp_path / "pakete"
    assert cli.main(["build", str(source), "--images", str(tmp_path / "bilder"), "--out", str(out)]) == 1
    text = capsys.readouterr().out
    assert "1 von 2 Profilen verpackt" in text and "Einwilligung fehlt" in text
    target = out / "bookah_import_00001.zip"
    assert len(package.read(target.read_bytes()).images) == 2
    assert cli.main(["check", str(target)]) == 0


def test_csv_example():
    path = ROOT / "vorlagen/beispiel_export.csv"
    rec = mapping.read_records(path.read_bytes(), path.name)[0]
    rec["consent_granted_at"] = datetime.now(timezone.utc).isoformat()
    m = mapping.map_record(rec)
    assert (m.external_id, m.profile.area, m.profile.rates) == ("demo-2", "1010 Innere Stadt", {"1 Std": 180})
