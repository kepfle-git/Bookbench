# -*- coding: utf-8 -*-
"""
ignored.py - Befunde ignorieren (seit 2.8-beta2): ein Piktogramm eines Buchs (kleines Cover, Kapitel ohne Namen,
EPUB-Problem …) bzw. einer Reihe (Lücke) für erledigt erklären, wenn es kein Problem ist oder keine Lösung gibt.

Ignoriert wird genau der Befund mit seinem Text: ändert er sich (anderes Cover, mehr fragwürdige Kapitel, neue
EPUB-Probleme), taucht er wieder auf. Gespeichert in <Bookbench-Daten>/ignoriert.json, unabhängig vom Ort des
Buchs (Rechner, E-Reader, Kopie):

  {"buecher": {buch_id: {kennung: text}}, "reihen": {reihe (klein): text}}

  buch_id(b)                    Calibre-UUID, sonst ISBN, sonst Titel|Autor (klein), sonst Dateiname
  laden() / anwenden(buecher)   b.ignoriert = {kennung: text} für jedes Buch
  setzen(buecher_marken)        [(b, kennung, text)] ignorieren; aufheben(buecher, kennung=None)
  reihe_setzen(name, text) / reihe_aufheben(name) / reihe_ignoriert(name, text)
  filtern(b, marken)            Marken ohne die ignorierten (nimmt core/markers)
  IGNORIERBAR                   Kennungen, die sich ignorieren lassen
"""
import json
import os
from pathlib import Path

IGNORIERBAR = ("unlesbar", "kapitel", "vorschlag", "klappentext", "cover", "cover_klein", "calibre", "angaben",
               "epub", "luecke")
_daten = None


def _datei():
    from bookbench.core import library as kd
    return Path(kd._datendatei("ignoriert.json"))


def laden(neu=False):
    global _daten
    if _daten is None or neu:
        try:
            d = json.loads(_datei().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        _daten = {"buecher": dict(d.get("buecher") or {}), "reihen": dict(d.get("reihen") or {})}
    return _daten


def _sichern():
    pfad = _datei()
    try:
        pfad.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(pfad) + ".tmp")
        tmp.write_text(json.dumps(laden(), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, pfad)
    except OSError:
        pass


def buch_id(b):
    if getattr(b, "uuid", ""):
        return "uuid:" + b.uuid
    meta = getattr(b, "meta", None) or {}
    isbn = (meta.get("isbn") or "").strip()
    if isbn:
        return "isbn:" + isbn
    titel = (meta.get("titel") or getattr(b, "titel", "") or "").strip().casefold()
    autor = (meta.get("autoren") or getattr(b, "autor", "") or "")
    autor = (", ".join(autor) if isinstance(autor, (list, tuple)) else str(autor)).strip().casefold()
    if titel:
        return f"titel:{titel}|{autor}"
    return "datei:" + Path(b.pfad).name.casefold()


def anwenden(buecher):
    d = laden()["buecher"]
    for b in buecher:
        b.ignoriert = dict(d.get(buch_id(b)) or {})


def setzen(eintraege):
    d = laden()["buecher"]
    for b, kennung, text in eintraege:
        k = buch_id(b)
        d.setdefault(k, {})[kennung] = text
        b.ignoriert = dict(d[k])
    _sichern()


def aufheben(buecher, kennung=None):
    d = laden()["buecher"]
    for b in buecher:
        k = buch_id(b)
        if kennung is None:
            d.pop(k, None)
        elif k in d:
            d[k].pop(kennung, None)
            if not d[k]:
                del d[k]
        b.ignoriert = dict(d.get(k) or {})
    _sichern()


def filtern(b, marken):
    if not hasattr(b, "ignoriert"):                  # neu gelesenes Buch (z. B. nach dem Speichern)
        anwenden([b])
    ign = getattr(b, "ignoriert", None)
    if not ign:
        return marken
    return [m for m in marken if ign.get(m[0]) != m[1]]


def reihe_ignoriert(name, text):
    return bool(name) and laden()["reihen"].get(name.strip().casefold()) == text


def reihe_setzen(name, text):
    laden()["reihen"][name.strip().casefold()] = text
    _sichern()


def reihe_aufheben(name):
    laden()["reihen"].pop(name.strip().casefold(), None)
    _sichern()
