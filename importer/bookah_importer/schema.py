"""Bookah-Datenstruktur: Auswahllisten und der Inhalt der drei JSON-Dateien im Importpaket.

Die Auswahllisten müssen denen in index.html entsprechen, tests/test_importer.py prüft das.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, field_validator

DISTRICTS = [
    f"{1010 + 10 * i} {name}"
    for i, name in enumerate(
        "Innere Stadt|Leopoldstadt|Landstraße|Wieden|Margareten|Mariahilf|Neubau|Josefstadt|Alsergrund|"
        "Favoriten|Simmering|Meidling|Hietzing|Penzing|Rudolfsheim-Fünfhaus|Ottakring|Hernals|Währing|"
        "Döbling|Brigittenau|Floridsdorf|Donaustadt|Liesing".split("|")
    )
]
LANGUAGES = ["Deutsch", "Englisch", "Französisch", "Italienisch", "Rumänisch", "Russisch", "Spanisch",
             "Ukrainisch", "Ungarisch"]
INTERESTS = ["Architektur", "Galerien", "Gespräche", "Jazz", "Kaffeehaus", "Kino", "Klassik", "Kulinarik",
             "Kunst", "Musik", "Oper", "Spaziergänge", "Theater"]
SERVICES = ["Dinner-Begleitung", "Kulturabend", "Hotelbesuch", "Empfang", "Hausbesuch", "Übernachtung",
            "Reisebegleitung", "Wochenende", "Massage", "Paare willkommen"]
EROTICS = [
    "Sex classic", "Blow job with Condom", "Zungenküsse", "Kuscheln",
    "Girlfriend Sex", "Deep Throat", "Cunnilingus", "Strip", "Toys (Dildos)", "High Heels", "For Couples",
    "Threesome MFF", "Facial (COF)", "Cum on Tits", "Service for disabled", "Sexual assistance",
    "Face Sitting", "Foot erotic", "Rimming active", "Rimming passive", "Strapon", "Rollenspiele",
    "Dessous & Latex",
    "Classic Massage", "Erotic Massage", "Relaxing Massage", "Thai-Massage", "Sakura Massage",
    "Prostata Massage",
]
RATE_SLOTS = ["30 Min", "1 Std", "2 Std", "Abend", "Nacht"]
MEETINGS = ["Empfang", "Hausbesuch", "Empfang und Hausbesuch"]
CUPS = ["A", "B", "C", "D", "E", "F", "G"]
DAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]

NAME_MAX, BIO_MAX, INTERESTS_MAX, AGE_MIN, AGE_MAX = 24, 400, 3, 18, 110
CONSENT_MAX_AGE = timedelta(days=365)

Time = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Body(Strict):
    h: int | None = Field(default=None, ge=140, le=210)
    w: int | None = Field(default=None, ge=35, le=150)
    cup: str | None = None

    @field_validator("cup")
    @classmethod
    def _cup(cls, v):
        if v is not None and v not in CUPS:
            raise ValueError("unbekannte Körbchengröße")
        return v


class Profile(Strict):
    """profile.json. Die Feldnamen sind die des Bookah-Prototyps."""

    name: str = Field(min_length=1, max_length=NAME_MAX)
    age: int = Field(ge=AGE_MIN, le=AGE_MAX)
    area: str
    langs: list[str] = Field(min_length=1)
    bio: str = Field(min_length=1, max_length=BIO_MAX)
    tags: list[str] = Field(default_factory=list, max_length=INTERESTS_MAX)
    services: list[str] = Field(default_factory=list)
    ero: list[str] = Field(default_factory=list)
    meeting: str = MEETINGS[0]
    rates: dict[str, Annotated[int, Field(gt=0, le=99_999)]] = Field(default_factory=dict)
    hours: list[tuple[Time, Time] | None] = Field(default_factory=lambda: [None] * 7, min_length=7, max_length=7)
    body: Body = Field(default_factory=Body)

    @field_validator("area", "meeting", "langs", "tags", "services", "ero", "rates")
    @classmethod
    def _known(cls, v, info):
        allowed = {"area": DISTRICTS, "meeting": MEETINGS, "langs": LANGUAGES, "tags": INTERESTS,
                   "services": SERVICES, "ero": EROTICS, "rates": RATE_SLOTS}[info.field_name]
        unknown = [x for x in ([v] if isinstance(v, str) else v) if x not in allowed]
        if unknown:
            raise ValueError("unbekannter Wert: " + ", ".join(unknown))
        return v


class Consent(Strict):
    """consent.json: wer wann wozu zugestimmt hat und wo der Nachweis liegt."""

    provider_name: str = Field(min_length=1, max_length=NAME_MAX)
    contact_email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    source_platform: str = Field(min_length=1, max_length=120)
    granted_at: AwareDatetime
    method: Literal["signed_form", "email", "online_form"]
    evidence_ref: str = Field(min_length=1, max_length=300)
    text_version: str = Field(min_length=1, max_length=40)
    confirms_adult: StrictBool
    confirms_profile_data: StrictBool
    confirms_image_rights: StrictBool
    confirms_sensitive_data: StrictBool
    revoked_at: AwareDatetime | None = None

    def problems(self, profile: Profile, now: datetime | None = None) -> list[str]:
        now = now or datetime.now(timezone.utc)
        out = []
        for field, label in [
            ("confirms_adult", "Bestätigung der Volljährigkeit"),
            ("confirms_profile_data", "Zustimmung zur Übernahme der Profildaten"),
            ("confirms_image_rights", "Bestätigung der Bildrechte"),
            ("confirms_sensitive_data", "ausdrückliche Zustimmung zu Angaben über das Sexualleben"),
        ]:
            if not getattr(self, field):
                out.append(f"Einwilligung unvollständig: {label} fehlt.")
        if self.revoked_at:
            out.append("Die Einwilligung wurde widerrufen.")
        if self.granted_at > now + timedelta(minutes=5):
            out.append("Das Datum der Einwilligung liegt in der Zukunft.")
        elif self.granted_at < now - CONSENT_MAX_AGE:
            out.append("Die Einwilligung ist älter als zwölf Monate, bitte neu einholen.")
        if self.provider_name.casefold() != profile.name.casefold():
            out.append("Die Einwilligung gehört zu einem anderen Namen als das Profil.")
        return out


class FileEntry(Strict):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(ge=0)


class ImageEntry(FileEntry):
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    width: int
    height: int


class Manifest(Strict):
    """manifest.json: Herkunft und Prüfsummen."""

    format: Literal["bookah-import"] = "bookah-import"
    version: Literal[1] = 1
    package_id: str
    created_at: AwareDatetime
    tool: str
    source_platform: str
    external_id: str | None = None
    files: list[FileEntry]
    images: list[ImageEntry]
    notes: list[str] = Field(default_factory=list)


LABELS = {"name": "Name", "age": "Alter", "area": "Bezirk", "langs": "Sprachen", "bio": "Beschreibung",
          "tags": "Interessen", "services": "Leistungen", "ero": "Erotics", "meeting": "Treffen",
          "rates": "Tarife", "hours": "Arbeitszeiten", "body": "Körpermaße",
          "provider_name": "Einwilligung: Name", "contact_email": "Einwilligung: E-Mail",
          "source_platform": "Einwilligung: Herkunftsplattform", "granted_at": "Einwilligung: Datum",
          "method": "Einwilligung: Form", "evidence_ref": "Einwilligung: Ablageort des Nachweises",
          "text_version": "Einwilligung: Textfassung"}


def explain(error) -> list[str]:
    """Pydantic-Fehler als kurze deutsche Meldungen."""
    out = []
    for e in error.errors():
        field = str(e["loc"][0]) if e["loc"] else ""
        label = LABELS.get(field, field or "Datei")
        kind = e["type"]
        if kind == "missing" or kind in ("string_too_short", "too_short"):
            text = f"{label}: Angabe fehlt."
        elif field == "age" and kind == "greater_than_equal":
            text = "Alter: unter 18 Jahren, Import nicht möglich."
        elif kind == "extra_forbidden":
            text = f"{label}: unbekanntes Feld."
        elif kind == "value_error":
            text = f"{label}: {e['ctx']['error']}."
        else:
            text = f"{label}: ungültiger Wert."
        if text not in out:
            out.append(text)
    return out
