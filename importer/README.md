# Bookah Profile Importer

Übernimmt Profile, deren Anbieterin zugestimmt und ihre Daten und Originalbilder selbst bereitgestellt hat. Das Programm liest nur Dateien. Es ruft keine Webseiten ab und kopiert keine Profile von anderen Plattformen.

**Dieses Repository ist öffentlich.** Echte Profildaten, Bilder, Einwilligungen und Importpakete gehören nicht hinein. `daten/`, `pakete/` und ZIP-Dateien sind deshalb in `.gitignore`.

## Ablauf

1. Die Anbieterin gibt ihre Einwilligung (Muster: `vorlagen/einwilligung.md`), ihre Exportdatei (JSON oder CSV) und ihre Bilder.
2. `build` ordnet die Felder Bookah zu, prüft die Bilder, entfernt GPS- und andere Metadaten und schreibt je Profil ein ZIP-Paket.
3. Im Admin-Bereich der Seite unter „Importer“ wird das Paket hochgeladen. Es entsteht ein unveröffentlichter Entwurf mit Freigabe-Code.
4. Die Anbieterin prüft den Entwurf mit ihrem Code unter „Anmelden“ → „Importiertes Profil bestätigen“. Online geht er erst nach ihrer Bestätigung und der Zahlung.

## Persönlicher Termin

Für die Übernahme gemeinsam mit der Anbieterin braucht es dieses Programm nicht. Im Admin-Bereich unter „Importer“ → „Persönlicher Termin“ führt die Seite durch vier Schritte: persönliche Prüfung festhalten, Zustimmung unterschreiben, Profiltext und Fotos übernehmen, freigeben. Die Schritte lassen sich nicht überspringen. Ausweisnummern oder Ausweiskopien werden nicht gespeichert. Profiltexte werden eingefügt, die Seite ruft keine fremden Webseiten ab. Neue Feldnamen gehören in `mapping.py` und in `TEXT_FIELDS` in `index.html`.

## Benutzung

Benötigt Python 3.11 oder neuer.

```
cd importer
pip install -e ".[test]"
bookah-importer build vorlagen/beispiel_export.json --images daten/bilder --out pakete
bookah-importer check pakete/bookah_import_00001.zip
pytest
```

Bilder liegen je Profil in einem Unterordner mit der Profil-ID, zum Beispiel `daten/bilder/demo-1/`. Bei nur einem Profil genügt der Ordner selbst. `profile.jpg` wird das Profilbild, sonst das erste Bild. Unbekannte Spalten lassen sich mit `--mapping` zuordnen, etwa `{"Mein Feld": "bio"}`.

## Importpaket

```
bookah_import_00001.zip
  profile.json    Profildaten in der Bookah-Struktur
  consent.json    Einwilligung: wer, wann, wozu, Ablageort des Nachweises
  manifest.json   Herkunft, Prüfsummen, Hinweise aus der Zuordnung
  images/         profile.jpg, image_001.jpg, image_002.jpg …
```

Der Aufbau steht verbindlich in `bookah_importer/schema.py`. Abgelehnt wird ein Paket unter anderem bei fehlender, widerrufener oder über zwölf Monate alter Einwilligung, bei einem Alter unter 18 und wenn sich Dateien nach dem Erstellen geändert haben.

Der Admin-Bereich nimmt auch JSON (`{"profile": …, "consent": …}`) und CSV mit den Bookah-Feldnamen an, dann ohne Bilder (Muster: `vorlagen/admin_import.csv`).

## Grenzen

- Die Seite ist ein Prototyp ohne Server: Entwürfe liegen nur im Browser, der Admin-Zugang ist ein offener Demo-Zugang, und der Browserspeicher fasst nur wenige Megabyte.
- Selbst angelegte Sprachen, Interessen und Leistungen aus dem Admin-Bereich kennt das Python-Programm nicht. Es lässt solche Einträge weg und meldet sie als Hinweis.
- Ein Server mit FastAPI, PostgreSQL und echter Admin-Anmeldung ist noch nicht gebaut. Er kann `package.read` direkt verwenden.
