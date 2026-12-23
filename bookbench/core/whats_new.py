# -*- coding: utf-8 -*-
"""
whats_new.py - Neue Einstellungen nach Updates hervorheben (seit 3.1-beta1). Keine Oberfläche; die Markierung
selbst macht der Einstellungsdialog (ui/settings.py).

Jeder Eintrag in NEU nennt eine Einstellungsseite ("seite:<kennung>", für mehrere Neuigkeiten auf einer Seite
"seite:<kennung>#<zusatz>") oder einen Schlüssel ("feld:<schlüssel>"), die
Version, in der er neu ist, und einen kurzen Text (N_). Neu ist ein Eintrag, solange seine Version neuer ist als die
Basis und er noch nicht gesehen wurde. Die Basis ist die Version, mit der diese Funktion zum ersten Mal lief (bei
einer Neuinstallation die aktuelle: dann ist nichts neu); sie bleibt danach stehen, damit Einträge bis zum Ansehen
markiert bleiben, auch über mehrere Updates hinweg.

Einstellungen: "neu_markieren" (an/aus), "neu_basis", "neu_gesehen" (Liste der Kennungen).

  beim_start(e, version, vorhanden)   Basis einmalig setzen (vorhanden: Einstellungsdatei gab es schon)
  neu(e, kennung)                    Eintrag gerade neu?
  text(kennung)                      übersetzter Text oder ""
  seiten_kennungen(seite)            alle Einträge einer Seite
  gesehen(e, kennungen)              als gesehen merken
"""
from bookbench.core import updater
from bookbench.i18n import N_, _

# Ältere Benutzer ohne Basis gelten als von dieser Version kommend (die erste Version mit der Funktion ist 3.1-beta1)
VOR_DER_FUNKTION = "3.0"

# Neues bei jeder Version hier eintragen: (Kennung, Version, Text)
NEU = (
    ("seite:infopanel", "3.1-beta1", N_("Conditions in the templates work as in Bookends now: comparisons (= ≠ < > ≤ ≥), "
                                        "and/or/not and brackets, with a condition window and a list of the "
                                        "conditions of the line.")),
    ("seite:infopanel#vorlagen", "3.1-beta1", N_("Several templates: the panel can switch by itself (a condition per "
                                                   "template) or you choose one at the top of the panel.")),
    ("feld:neu_markieren", "3.1-beta1", N_("New: highlight new settings after updates.")),
    ("feld:bib_originale", "3.2-beta3", N_("New: Add books converts AZW3, AZW and MOBI to EPUB and keeps the original "
                                          "in this folder of the library.")),
)
_VERSION = {k: v for k, v, __ in NEU}
_TEXT = {k: t for k, __, t in NEU}


def beim_start(e, version, vorhanden):
    if not e.get("neu_basis"):
        e["neu_basis"] = VOR_DER_FUNKTION if vorhanden else version
    if not isinstance(e.get("neu_gesehen"), list):
        e["neu_gesehen"] = []


def neu(e, kennung):
    if not e.get("neu_markieren", True) or kennung not in _VERSION:
        return False
    if kennung in (e.get("neu_gesehen") or []):
        return False
    basis = e.get("neu_basis") or VOR_DER_FUNKTION
    try:
        return updater.neuer(_VERSION[kennung], basis)
    except (ValueError, TypeError, AttributeError):
        return False


def text(kennung):
    return _(_TEXT[kennung]) if kennung in _TEXT else ""


def gesehen(e, kennungen):
    liste = list(e.get("neu_gesehen") or [])
    for k in kennungen:
        if k in _VERSION and k not in liste:
            liste.append(k)
    e["neu_gesehen"] = liste


def seiten_kennungen(seite):
    return [k for k in _VERSION if k == "seite:" + seite or k.startswith("seite:" + seite + "#")]
