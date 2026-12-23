# -*- coding: utf-8 -*-
"""
settings.py - Einstellungen von Bookbench laden und speichern (ohne Oberfläche).

Gespeichert als JSON: Windows %APPDATA%\\Bookbench\\einstellungen.json,
sonst ~/.config/bookbench/einstellungen.json (i18n.einstellungsordner). Neue Schlüssel bekommen einen
Standardwert, alte Dateien funktionieren weiter. Der Dialog steht in ui/settings.py.

  STANDARD            alle Schlüssel mit Standardwert (der Typ bestimmt das Eingabefeld im Dialog)
  laden(), speichern(e)
  klappentext_profile(e)   Quellprofile (gespeicherte oder die mitgelieferten)
  ordner_zeigen(ordner)    Ordner im Dateimanager öffnen
"""
import copy
import json
import os
import sys
from pathlib import Path

from bookbench.core import blurbs, files
from bookbench import i18n as ks
from bookbench.i18n import _

STANDARD = {
    "darstellung": "system", "grimdark_siegel": True, "tooltips": True, "status_liste": True, "cover": True, "fenster": "1200x760",
    "navi_ausgeklappt": True, "navi_offen": [], "leiste_aus": [],
    "ordner": "", "letzte_ordner": [],
    "sicherungsordner": str(Path.home() / "Bookbench Backups"), "sicherungen_anzahl": 5,
    "max_sub": 1, "caps": False,
    "api_key": "", "modell": "claude-haiku-5-5", "websuche": True,   # websuche: alt, steckt jetzt im Profil
    "kostenlos": True, "klappentext_profile": None,                  # None: mitgelieferte Profile
    "github_token": "",                                              # optional, für die Erweiterungen (2.7-beta1)
    "erweiterungen_pruefen": True,                                   # Updates beim Anstecken prüfen (2.7-beta1)
    "github_auto": True,          # Erweiterungen: von selbst bei GitHub fragen (aus = nur auf Knopfdruck, 2.8-beta4)
    "katalog_nur_latein": True,                                      # Katalog: nur lateinische Schrift (2.7-beta3)
    "google_key": "",                                                # eigener Google-Books-Schlüssel (1.3-beta5)
    "cover_max_hoehe": 0, "cover_qualitaet": 90, "cover_klein": 800, "cover_openlibrary": True, "cover_google": True,
    "cover_apple": True,                                       # seit 2.8
    "spalten": {}, "spalten_reihe": None, "sortierung": ["reihe", False],   # Bibliothek (ui/table_columns.py)
    "kobo_sicherungen_anzahl": 10, "kobo_teile": ["einstellungen", "settings", "buchdaten", "anpassungen"],
    "woerterbuch_quelle": "", "auswerfen_erinnern": True, "kobo_oeffnen": "auto",
    "abgleich_anstecken": "vergleichen", "speichern_uebernimmt": True,       # seit 2.8-beta4: beim Anstecken vergleichen / sicher übernehmen / aus
    "woerterbuecher": [], "woerterbuch_aktiv": "",
    "koreader_pfad": "", "vorschau_groesse": "passend", "sprache": "auto",
    "vorschau_geraet": "auto", "vorschau_eigen": [1264, 1680, 300, False],   # eigen: Breite, Höhe, ppi, Farbe
    "werkbank_modus": "lesen", "werkbank_details": False,           # Vorschau als Werkbank (seit 1.4)
    "start_ordner": True, "start_bereich": "bibliothek", "bereich_zuletzt": "bibliothek",
    "tooltip_verzoegerung": 600, "cover_kopf_hoehe": 96, "kt_min": 80, "kt_max": 4000, "kt_kosten": 0.015,
    "cover_min_hoehe": 300, "cover_anzahl": 8, "kobo_suche_sekunden": 3,
    # Bereich Metadaten (seit 1.3): eigene Felder [[Suchname in Calibre, Bezeichnung]], Calibre-Abgleich
    "meta_spalten": [], "meta_datum": True, "nachschlag_sprache": "buch", "kt_vergleich_markieren": True, "calibre_an": True, "calibre_bibliothek": "",
    # seit 1.3-beta5: abgeschaltete Status-Piktogramme je Ort (ui/markers.ORTE), Ziel des Doppelklicks
    "marken_aus": {}, "buch_oeffnen": "kapitel",
    # Updates (ui/updates.py): pruefen aus/start/taeglich/woechentlich, zuletzt/ausgelassen ohne Seite
    "update_pruefen": "taeglich", "update_vorab": False,     # Repo fest in core/updater.py (REPO)
    "update_zuletzt": "", "update_ausgelassen": "",
    # seit 2.1: Zwischenspeicher fürs Einlesen (core/scan_cache.py), Vorgabe-Ordnerschema für neue Bibliotheken
    "einlese_cache": True, "ordnerschema": "{author_sort}/[{series}/][{series_index:2} - ]{title}",
    "import_quelle": "",
    "bibliotheken": {},                         # seit 2.1: {Reader-Kennung: Bibliotheksordner} (core/sync.py)
    "cleaner_muster": ["OceanofPDF.com"],      # seit 2.1: Werbezeilen (core/cleaner.py), /…/ = Regex
    # seit 3.1-beta1: neue Einstellungen nach Updates hervorheben (core/whats_new.py)
    "neu_markieren": True, "neu_basis": "", "neu_gesehen": [],
}


def klappentext_profile(e):
    """Quellprofile für Klappentexte. Ohne gespeicherte die mitgelieferten; die alte Einstellung
    "websuche" (bis 0.20 global für das Lexicanum) geht dabei ins Lexicanum-Profil."""
    if isinstance(e.get("klappentext_profile"), list):
        return copy.deepcopy(e["klappentext_profile"])
    profile = copy.deepcopy(blurbs.STANDARD_PROFILE)
    for p in profile:
        if p["id"] == "lexicanum":
            p["websuche"] = bool(e.get("websuche", True))
        if p["id"] == "web":
            p["name"] = _("Web search")
    return profile


def pfad():
    return str(ks.einstellungsordner() / "einstellungen.json")


# Auswahl für das Modell (Klappentexte und Wörterbuch über Claude); "Liste laden" holt die aktuelle
# Liste von der API. Stand 24.12.2026, laut Anthropic die neuesten Modelle (Sonnet und Opus 5.6 seit 21.12.2026;
# wer 5.5 eingestellt hat, behält es - läuft laut Anthropic mindestens bis September 2027).
MODELLE = ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6", "claude-fable-5-2")


def laden():
    e = json.loads(json.dumps(STANDARD))                # tiefe Kopie
    try:
        e.update(files.json_lesen(pfad()))              # beschädigt: die vorige Fassung (.alt)
    except OSError:                                     # da, aber nicht lesbar: mit Vorgaben starten und die Datei
        e["_nicht_speichern"] = True                    # nicht mit ihnen überschreiben (seit 3.2-beta4)
    for alt in ("update_repo", "update_token"):          # bis 1.0.3 (Repo war privat); Token nicht liegen lassen
        e.pop(alt, None)
    alte_einstellungen(e)
    return e


def alte_einstellungen(e):
    """Einstellungen älterer Versionen umziehen: Untertitel aus 1.3-beta1 wird ein eigenes Feld."""
    if "meta_untertitel" in e or "meta_untertitel_spalte" in e:
        an, spalte = e.pop("meta_untertitel", False), e.pop("meta_untertitel_spalte", "") or "#subtitle"
        if an and not e.get("meta_spalten"):
            e["meta_spalten"] = [[spalte, _("Subtitle")]]


def speichern(e):
    if e.get("_nicht_speichern"):
        return
    files.json_schreiben(pfad(), e, indent=2, alt=True, sortieren=False)


def ordner_zeigen(ordner):
    """Ordner im Dateimanager öffnen (Explorer, Finder, xdg-open)."""
    import subprocess
    ordner = str(ordner)
    try:
        if sys.platform.startswith("win"):
            os.startfile(ordner)                       # noqa: S606 - nur ein Ordner
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", ordner],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except (OSError, AttributeError):
        pass
