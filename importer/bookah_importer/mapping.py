"""Ordnet frei benannte Exportfelder der Bookah-Datenstruktur zu.

Was nicht eindeutig passt, wird weggelassen und als Hinweis gemeldet, nie geraten.
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from . import ImportFehler
from . import schema as s

VIENNA = ZoneInfo("Europe/Vienna")

ALIASES = {
    "name": "name anzeigename kuenstlername alias nickname displayname pseudonym",
    "age": "age alter",
    "birthdate": "birthdate geburtsdatum birthday dateofbirth dob",
    "area": "area bezirk district plz postalcode postleitzahl zip stadtteil",
    "langs": "langs languages sprachen language sprache",
    "bio": "bio beschreibung description about aboutme uebermich text profiltext",
    "tags": "tags interessen interests hobbies",
    "services": "services leistungen service angebot",
    "ero": "ero erotics erotik",
    "meeting": "meeting treffen incalloutcall besuchsart",
    "rates": "rates tarife preise prices",
    "hours": "hours arbeitszeiten oeffnungszeiten openinghours workinghours",
    "body": "body koerpermasse",
    "h": "h height groesse koerpergroesse",
    "w": "w weight gewicht",
    "cup": "cup koerbchen koerbchengroesse bh cupsize",
    "external_id": "externalid id profilid profileid",
}
RATE_ALIASES = {
    "30 Min": "30min 30minuten halbestunde rate30min tarif30min preis30min",
    "1 Std": "1std 1stunde 1h 60min 60minuten rate1h tarif1std preis1std",
    "2 Std": "2std 2stunden 2h 120min rate2h tarif2std preis2std",
    "Abend": "abend evening rateevening tarifabend preisabend",
    "Nacht": "nacht night overnight ratenight tarifnacht preisnacht",
}
VALUE_ALIASES = {
    "langs": {"german": "Deutsch", "de": "Deutsch", "english": "Englisch", "en": "Englisch",
              "french": "Französisch", "fr": "Französisch", "italian": "Italienisch", "it": "Italienisch",
              "romanian": "Rumänisch", "ro": "Rumänisch", "russian": "Russisch", "ru": "Russisch",
              "spanish": "Spanisch", "es": "Spanisch", "ukrainian": "Ukrainisch", "uk": "Ukrainisch",
              "hungarian": "Ungarisch", "hu": "Ungarisch"},
    "services": {"dinner": "Dinner-Begleitung", "dinnerbegleitung": "Dinner-Begleitung", "hotel": "Hotelbesuch",
                 "outcall": "Hausbesuch", "incall": "Empfang", "overnight": "Übernachtung",
                 "travel": "Reisebegleitung", "weekend": "Wochenende", "couples": "Paare willkommen",
                 "paare": "Paare willkommen"},
    "ero": {}, "tags": {},
}
MEETING_ALIASES = {"incall": 0, "empfang": 0, "outcall": 1, "hausbesuch": 1, "hausundhotelbesuch": 1,
                   "both": 2, "beides": 2, "incalloutcall": 2, "empfangundhausbesuch": 2}
DAY_KEYS = ["mo", "di", "mi", "do", "fr", "sa", "so"]
DAY_KEYS_EN = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CONSENT_FIELDS = set(s.Consent.model_fields)


def key(text: object) -> str:
    """'Körpergröße (cm)' und 'koerpergroesse_cm' werden vergleichbar."""
    t = str(text).lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = unicodedata.normalize("NFD", t)
    return re.sub(r"[^a-z0-9]", "", t)


FIELD_BY_ALIAS = {a: f for f, names in ALIASES.items() for a in names.split()}
RATE_BY_ALIAS = {a: f for f, names in RATE_ALIASES.items() for a in names.split()}
# Einheiten hinter Feldnamen, zum Beispiel "Größe (cm)" oder "Gewicht in kg"
UNIT = re.compile(r"[\s_]*(?:\(|in\s+|_)?(cm|kg|eur|€)\)?\s*$", re.I)


@dataclass
class Mapped:
    profile: s.Profile
    consent: s.Consent
    external_id: str | None
    notes: list[str] = field(default_factory=list)


def read_records(data: bytes, filename: str) -> list[dict]:
    """Liest eine Exportdatei. JSON: ein Objekt, eine Liste oder {"profiles": [...]}. CSV: eine Zeile je Profil."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    if filename.lower().endswith(".json"):
        try:
            content = json.loads(text)
        except (json.JSONDecodeError, RecursionError):
            raise ImportFehler("Die JSON-Datei ist beschädigt oder unvollständig.") from None
        if isinstance(content, dict) and isinstance(content.get("profiles"), list):
            content = content["profiles"]
        records = content if isinstance(content, list) else [content]
    elif filename.lower().endswith(".csv"):
        first = text.split("\n", 1)[0]
        delimiter = max(";,\t", key=first.count)
        try:
            rows = list(csv.DictReader(io.StringIO(text), delimiter=delimiter))
        except csv.Error:
            raise ImportFehler("Die CSV-Datei konnte nicht gelesen werden.") from None
        if any(None in r for r in rows):
            raise ImportFehler("Die CSV-Datei hat Zeilen mit mehr Spalten als die Kopfzeile.")
        records = [{k: v for k, v in r.items() if k and v not in (None, "")} for r in rows]
    else:
        raise ImportFehler("Nur JSON- und CSV-Dateien werden als Exportdatei gelesen.")
    if not records or not all(isinstance(r, dict) for r in records):
        raise ImportFehler("Die Datei enthält keine Profile.")
    return records


def _items(value) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[;,|\n]", value)
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def _choices(name: str, value, allowed: list[str], notes: list[str]) -> list[str]:
    lookup = {key(a): a for a in allowed} | VALUE_ALIASES[name]
    out, unknown = [], []
    for item in _items(value):
        hit = lookup.get(key(item))
        if hit is None:
            unknown.append(item)
        elif hit not in out:
            out.append(hit)
    if unknown:
        notes.append(f"{s.LABELS[name]}: nicht übernommen, weil Bookah den Eintrag nicht kennt: {', '.join(unknown)}.")
    return out


def _number(value) -> float | None:
    """Liest '1,68 m', '54 kg', '1.200 €' und '150,00'. Bei Spannen oder Text: None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.fullmatch(r"\s*(?:€|eur|ab)?\s*(\d[\d.,]*)\s*(?:cm|m|kg|€|eur|euro|jahre)?\s*", str(value), re.I)
    if not m:
        return None
    n = m[1].rstrip(".,")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", n):
        n = n.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", n):
        n = n.replace(",", "")
    try:
        return float(n.replace(",", "."))
    except ValueError:
        return None


def _district(value) -> str | None:
    text = str(value)
    if m := re.search(r"\b1(\d{2})0\b", text):
        i = int(m[1]) - 1
        return s.DISTRICTS[i] if 0 <= i < 23 else None
    if m := re.fullmatch(r"\s*(\d{1,2})\.?(?:\s*bezirk)?\s*", text, re.I):
        i = int(m[1]) - 1
        return s.DISTRICTS[i] if 0 <= i < 23 else None
    names = {key(d[5:]): d for d in s.DISTRICTS}
    return names.get(key(re.sub(r"\bwien\b|\d+\.|\bbezirk\b", "", text, flags=re.I)))


def _age_from_birthdate(value, today: date) -> int | None:
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            b = datetime.strptime(str(value).strip()[:10], fmt).date()
            return today.year - b.year - ((today.month, today.day) < (b.month, b.day))
        except ValueError:
            pass
    return None


def _span(value) -> tuple[str, str] | None:
    parts = value if isinstance(value, (list, tuple)) else re.split(r"\s*(?:-|–|bis)\s*", str(value).strip())
    if len(parts) != 2:
        return None
    out = []
    for p in parts:
        m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?\s*(?:uhr|h)?", str(p).strip(), re.I)
        if not m or int(m[1]) > 24 or int(m[2] or 0) > 59:
            return None
        out.append(f"{int(m[1]) % 24:02d}:{m[2] or '00'}")
    return out[0], out[1]


def _hours(value, notes: list[str]) -> list:
    out: list = [None] * 7
    if isinstance(value, list) and len(value) == 7:
        pairs = list(enumerate(value))
    elif isinstance(value, dict):
        pairs = [(_day(k), v) for k, v in value.items()]
    elif isinstance(value, str):
        pairs = []
        for part in filter(None, (p.strip() for p in re.split(r"[;,|\n]", value))):
            m = re.fullmatch(r"([A-Za-z]+)\.?(?:\s*(?:-|–|bis)\s*([A-Za-z]+)\.?)?:?\s+(.+)", part)
            a, b = (_day(m[1]), _day(m[2] or m[1])) if m else (None, None)
            if a is None or b is None:
                pairs.append((None, part))
            else:
                pairs += [((a + i) % 7, m[3]) for i in range((b - a) % 7 + 1)]
    else:
        pairs = [(None, value)]
    for i, v in pairs:
        if i is not None and (v is None or key(v) in ("", "frei", "geschlossen", "closed")):
            continue
        span = _span(v) if i is not None else None
        if span is None:
            notes.append(f"Arbeitszeiten: nicht lesbar und weggelassen: {v}.")
        else:
            out[i] = span
    return out


def _day(text) -> int | None:
    k = key(text)
    full = [key(d) for d in s.DAYS]
    for keys in (full, DAY_KEYS, DAY_KEYS_EN):
        if k in keys:
            return keys.index(k)
    return None


def _shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(" ,.;") + "…"


def _consent(raw, platform: str | None, notes: list[str]) -> s.Consent:
    if not isinstance(raw, dict) or not raw:
        raise ImportFehler("Einwilligung fehlt. Ohne dokumentierte Zustimmung der Anbieterin wird nichts übernommen.")
    data = {}
    for k, v in raw.items():
        if k in CONSENT_FIELDS:
            data[k] = v
        else:
            notes.append(f"Einwilligung: Feld „{k}“ ist unbekannt und wurde weggelassen.")
    for k in [k for k in data if k.startswith("confirms_")]:
        if isinstance(data[k], str):
            data[k] = key(data[k]) in ("ja", "true", "1", "yes", "x")
    for k in ("granted_at", "revoked_at"):
        if isinstance(data.get(k), str):
            data[k] = _moment(data[k])
    if platform:
        data.setdefault("source_platform", platform)
    missing = [k for k in CONSENT_FIELDS if k.startswith("confirms_") and k not in data]
    data.update(dict.fromkeys(missing, False))
    return s.Consent.model_validate(data)


def _moment(text: str):
    """Datum ohne Zeitzone gilt als Wiener Zeit."""
    text = text.strip()
    for parse in (datetime.fromisoformat, lambda t: datetime.strptime(t, "%d.%m.%Y"),
                  lambda t: datetime.strptime(t, "%d.%m.%Y %H:%M")):
        try:
            d = parse(text)
            return d if d.tzinfo else d.replace(tzinfo=VIENNA)
        except ValueError:
            pass
    return text


def map_record(record: dict, *, consent: dict | None = None, mapping: dict[str, str] | None = None,
               platform: str | None = None, today: date | None = None) -> Mapped:
    """Macht aus einem Datensatz ein geprüftes Profil mit Einwilligung. Wirft ImportFehler."""
    notes: list[str] = []
    record = dict(record)
    embedded = record.pop("consent", None)
    flat = {k[8:]: record.pop(k) for k in list(record) if str(k).startswith("consent_")}
    if isinstance(record.get("profile"), dict):
        record = {**record.pop("profile"), **record}
    custom = {key(k): v for k, v in (mapping or {}).items()}
    bad = [v for v in custom.values() if v not in ALIASES and v not in s.RATE_SLOTS]
    if bad:
        raise ImportFehler(f"Zuordnungsdatei: unbekanntes Zielfeld {', '.join(bad)}.")

    raw, rates, ignored = {}, {}, []
    for k, v in record.items():
        if v is None or v == "":
            continue
        name = UNIT.sub("", str(k))
        target = next((t for n in (key(k), key(name)) for t in (custom.get(n), FIELD_BY_ALIAS.get(n), RATE_BY_ALIAS.get(n)) if t),
                      None)
        if target is None:
            ignored.append(str(k))
        elif target in s.RATE_SLOTS:
            rates[target] = v
        elif target in raw:
            notes.append(f"Feld „{k}“ doppelt vorhanden, der erste Wert gilt.")
        else:
            raw[target] = v
    if ignored:
        notes.append(f"Nicht zugeordnete Felder: {', '.join(ignored)}.")

    out: dict = {}
    if "name" in raw:
        out["name"] = str(raw["name"])
    if "age" in raw:
        n = _number(raw["age"])
        out["age"] = int(n) if n is not None else raw["age"]
    if "birthdate" in raw:
        born = _age_from_birthdate(raw["birthdate"], today or datetime.now(VIENNA).date())
        if born is None:
            raise ImportFehler("Geburtsdatum: nicht lesbar.")
        # Bei Widerspruch zählt das niedrigere Alter, damit niemand unter 18 durchrutscht.
        if "age" in out and out["age"] != born:
            notes.append(f"Alter und Geburtsdatum widersprechen sich ({out['age']} und {born}), bitte klären.")
            born = min(born, out["age"]) if isinstance(out["age"], int) else born
        out["age"] = born
    if "area" in raw:
        out["area"] = _district(raw["area"])
        if out["area"] is None:
            raise ImportFehler(f"Bezirk: „{raw['area']}“ ist kein Wiener Bezirk.")
    for name, allowed in (("langs", s.LANGUAGES), ("tags", s.INTERESTS), ("services", s.SERVICES), ("ero", s.EROTICS)):
        if name in raw:
            out[name] = _choices(name, raw[name], allowed, notes)
    if len(out.get("tags", [])) > s.INTERESTS_MAX:
        notes.append(f"Interessen: nur die ersten {s.INTERESTS_MAX} übernommen.")
        out["tags"] = out["tags"][: s.INTERESTS_MAX]
    if "bio" in raw:
        bio = re.sub(r"[ \t]+", " ", str(raw["bio"])).strip()
        out["bio"] = _shorten(bio, s.BIO_MAX)
        if out["bio"] != bio:
            notes.append(f"Beschreibung: von {len(bio)} auf {s.BIO_MAX} Zeichen gekürzt.")
    if "meeting" in raw:
        i = MEETING_ALIASES.get(key(raw["meeting"]))
        if i is None:
            notes.append(f"Treffen: „{raw['meeting']}“ unbekannt, Standard „{s.MEETINGS[0]}“ gesetzt.")
        else:
            out["meeting"] = s.MEETINGS[i]

    if isinstance(raw.get("rates"), dict):
        for k, v in raw["rates"].items():
            slot = k if k in s.RATE_SLOTS else RATE_BY_ALIAS.get(key(k))
            if slot:
                rates.setdefault(slot, v)
            else:
                notes.append(f"Tarife: „{k}“ passt zu keinem Bookah-Zeitraum.")
    elif "rates" in raw:
        notes.append("Tarife: Format nicht lesbar, weggelassen.")
    for slot, v in rates.items():
        n = _number(v)
        if n is None or n != int(n) or not 0 < n <= 99_999:
            notes.append(f"Tarife: „{v}“ für {slot} nicht lesbar, weggelassen.")
        else:
            out.setdefault("rates", {})[slot] = int(n)
    if "hours" in raw:
        out["hours"] = _hours(raw["hours"], notes)

    body = raw["body"] if isinstance(raw.get("body"), dict) else {}
    body = {FIELD_BY_ALIAS.get(key(k)): v for k, v in body.items()} | {k: raw[k] for k in ("h", "w", "cup") if k in raw}
    measures = {}
    for k, label, low, high in (("h", "Größe", 140, 210), ("w", "Gewicht", 35, 150)):
        if body.get(k) is None:
            continue
        n = _number(body[k])
        if k == "h" and n is not None and n < 3:
            n *= 100
        if n is None or not low <= round(n) <= high:
            notes.append(f"{label}: „{body[k]}“ nicht plausibel, weggelassen.")
        else:
            measures[k] = round(n)
    if body.get("cup"):
        m = re.fullmatch(r"\s*(?:\d{2,3})?\s*([A-Ga-g])\s*", str(body["cup"]))
        if m:
            measures["cup"] = m[1].upper()
        else:
            notes.append(f"Körbchengröße: „{body['cup']}“ unbekannt, weggelassen.")
    out["body"] = measures

    problems: list[str] = []
    profile = given = None
    try:
        profile = s.Profile.model_validate(out)
    except ValidationError as e:
        problems += s.explain(e)
    try:
        given = _consent(consent or embedded or flat, platform, notes)
    except ImportFehler as e:
        problems += e.messages
    except ValidationError as e:
        problems += s.explain(e)
    if profile and given:
        problems += given.problems(profile)
    if problems:
        raise ImportFehler(*problems)
    ext = str(raw["external_id"]).strip()[:120] if "external_id" in raw else None
    return Mapped(profile, given, ext, notes)
