# -*- coding: utf-8 -*-
"""
blurb_compare.py - Klappentexte vergleichen (seit 2.5-beta1), ohne Oberfläche. Das Fenster dazu ist
ui/blurb_compare_window.py.

Eine Fassung ist ein Klappentext mit Herkunft:
    {"art": ART_*, "name": Anzeige, "text": Text, "quelle": was als Herkunft gespeichert wird, "sprache": "en"/""}
Gleiche Texte (Leerraum und Groß/klein egal) werden zu einer Fassung zusammengelegt, die Namen stehen dann
nebeneinander („In der Datei = Calibre“), damit man sieht, wer sich einig ist.

  vorhandene(b, cache, e)           Fassungen ohne Netz: Jetzt (nicht gespeichert), Datei, Calibre, Zwischenspeicher
  aus_treffern(treffer, sprache)    Fassungen aus core/meta_lookup.suchen (nur Treffer mit Klappentext)
  zusammenlegen(fassungen)          gleiche Texte zusammen, Reihenfolge der ersten Nennung
  sprachen(b, e)                    [(Sprache, abweichend)] zum Nachschlagen: die des Buchs und die eingestellte
  claude_profil(b, e)               passendes Quellprofil (core/blurbs) oder None
  claude_schluessel(b, sprache)     Schlüssel im Zwischenspeicher wie core/blurb_lookup.schluessel
  unterschiede(alt, neu)            [(art, text)] wortweise, art "=", "+" (nur in neu), "-" (nur in alt)
  aehnlichkeit(alt, neu)            0.0 … 1.0 (wortweise)
"""
import difflib
import re

from bookbench.core import blurbs
from bookbench.core import library as kd
from bookbench.core import markers as km
from bookbench.core import meta_lookup as kml
from bookbench.core import settings as kei
from bookbench.i18n import N_, _

ART_JETZT, ART_DATEI, ART_CALIBRE, ART_SPEICHER, ART_FREI, ART_CLAUDE = \
    "jetzt", "datei", "calibre", "speicher", "frei", "claude"
NAMEN = {ART_JETZT: N_("Not yet saved"), ART_DATEI: N_("In the file"), ART_CALIBRE: N_("Calibre"),
         ART_SPEICHER: N_("Earlier look-up"), ART_CLAUDE: N_("Claude")}


def norm(text):
    return " ".join((text or "").split()).casefold()


def _fassung(art, text, quelle="", sprache="", name=None):
    return {"art": art, "name": name or _(NAMEN[art]), "text": (text or "").strip(), "quelle": quelle,
            "sprache": sprache}


def _cache_sprache(schl, b):
    """Sprache eines Zwischenspeicher-Schlüssels "Titel|Autor[|de]"; ohne Zusatz die des Buchs."""
    teile = schl.split("|")
    return teile[2] if len(teile) > 2 else kme_sprache(b)


def kme_sprache(b):
    from bookbench.core import metadata as kme
    w = km.meta_aktuell(b)
    return kme.sprache_kurz(w.get("sprache", "") or getattr(b, "sprache", "") or "").lower().split("-")[0]


def vorhandene(b, cache, e):
    erg = []
    aktuell = km.klappentext_aktuell(b) or ""
    if aktuell.strip() and norm(aktuell) != norm(b.klappentext):
        erg.append(_fassung(ART_JETZT, aktuell, b.klappentext_quelle))
    if (b.klappentext or "").strip():
        erg.append(_fassung(ART_DATEI, b.klappentext, b.klappentext_quelle_datei))
    if b.calibre and e.get("calibre_an", True):
        text = kd.html_zu_text(b.calibre.get("comments") or "")
        if text.strip():
            erg.append(_fassung(ART_CALIBRE, text, "Calibre"))
    praefix = f"{b.titel}|{b.autor}"
    for schl, eintrag in (cache or {}).items():
        if not isinstance(eintrag, dict) or not eintrag.get("blurb"):
            continue
        if schl != praefix and not schl.startswith(praefix + "|"):
            continue
        quelle = eintrag.get("source", "")
        sp = _cache_sprache(schl, b)
        name = _("Earlier look-up") + (f" ({blurbs.source_name(quelle)})" if quelle else "")
        erg.append(_fassung(ART_SPEICHER, eintrag["blurb"], quelle, sp, name))
    return erg


def aus_treffern(treffer, sprache=""):
    erg = []
    for t in treffer or []:
        text = (t.get("klappentext") or "").strip()
        if not text:
            continue
        sp = (t.get("werte") or {}).get("sprache", "") or sprache
        name = t.get("quelle", "?") + (f" ({sp})" if sp else "")
        erg.append(_fassung(ART_FREI, text, t.get("link", "") or t.get("quelle", ""), sp, name))
    return erg


def zusammenlegen(fassungen):
    erg, nach_text = [], {}
    for f in fassungen:
        if not f["text"]:
            continue
        k = norm(f["text"])
        if k in nach_text:
            ziel = nach_text[k]
            if f["name"] not in ziel["namen"]:
                ziel["namen"].append(f["name"])
                ziel["name"] = " = ".join(ziel["namen"])
            ziel.setdefault("arten", []).append(f["art"])
            if not ziel["quelle"] and f["quelle"]:
                ziel["quelle"] = f["quelle"]
            continue
        neu = dict(f, namen=[f["name"]], arten=[f["art"]])
        nach_text[k] = neu
        erg.append(neu)
    return erg


def sprachen(b, e):
    """Die Sprache des Buchs und, wenn eingestellt, die bevorzugte Nachschlage-Sprache (core/meta_lookup)."""
    buch = kme_sprache(b)
    erg = [(buch, False)]
    wahl = (e or {}).get("nachschlag_sprache", "buch")
    if wahl and wahl != "buch" and wahl != buch:
        erg.append((wahl, True))
    return erg


def mit_sprache(b, sprache):
    """(sprache, abweichend) für eine im Fenster gewählte Sprache ("" = die des Buchs)."""
    return kml.sprache_fuer(kme_sprache(b), sprache or "buch")


def claude_profil(b, e):
    return blurbs.profile_for(kei.klappentext_profile(e), b.verlag, b.reihe, b.autor)


def claude_schluessel(b, sprache):
    abweichend = bool(sprache) and sprache != kme_sprache(b)
    return f"{b.titel}|{b.autor}" + (f"|{sprache}" if abweichend else "")


_WORT = re.compile(r"\n[ \t]*\n\s*|\S+")
ABSATZ = "\n\n"


def _woerter(text):
    """Wörter; ein Absatz (Leerzeile) ist ein eigenes Stück ABSATZ, damit die Anzeige ihn behält."""
    return [ABSATZ if not w.strip() else w for w in _WORT.findall((text or "").strip())]


def unterschiede(alt, neu):
    """Wortweiser Vergleich: Liste (art, text) mit art "=", "+", "-"; Wörter mit Leerzeichen dazwischen."""
    a, n = _woerter(alt), _woerter(neu)
    sm = difflib.SequenceMatcher(None, [w.casefold() for w in a], [w.casefold() for w in n], autojunk=False)
    erg = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            erg.append(("=", " ".join(n[j1:j2])))
            continue
        if i2 > i1:
            erg.append(("-", " ".join(a[i1:i2])))
        if j2 > j1:
            erg.append(("+", " ".join(n[j1:j2])))
    return erg


def aehnlichkeit(alt, neu):
    a, n = [w.casefold() for w in _woerter(alt)], [w.casefold() for w in _woerter(neu)]
    if not a and not n:
        return 1.0
    return difflib.SequenceMatcher(None, a, n, autojunk=False).ratio()
