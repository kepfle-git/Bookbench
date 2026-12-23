# -*- coding: utf-8 -*-
"""
files.py - Dateien sicher lesen und schreiben (seit 3.2-beta4), ohne Oberfläche.

Zwei Regeln, die vorher an vielen Stellen einzeln (oder gar nicht) galten:
  - „nicht lesbar“ ist nicht „leer“: json_lesen() gibt nur dann {} zurück, wenn es die Datei wirklich nicht gibt.
    Wer liest, ändert und zurückschreibt, verlöre sonst bei einem kurzen Lesefehler (Sync-Programm, Virenscanner)
    den ganzen Inhalt (Befund: library.json mit allen Sammlungen).
  - geschrieben wird immer erst nach <Name>.tmp, dann getauscht; scheitert etwas, verschwindet die .tmp wieder
    (sonst blieb sie z. B. auf einem vollen E-Reader liegen und hielt ihn voll).

  SPERRE                             Lesen-Ändern-Schreiben der Bibliotheksdateien nur unter dieser Sperre (Hilfsthread
                                     für den Lesestand und Oberfläche schreiben beide library.json)
  json_lesen(pfad, versuche=4)       dict; OSError, wenn die Datei da, aber nicht lesbar ist. Beschädigter Inhalt: die
                                     vorige Fassung (<Name>.alt), ohne sie {}; die beschädigte Datei wird als
                                     <Name>.defekt aufgehoben
  json_schreiben(pfad, daten, ...)   mit .tmp; alt=True: die bisherige Fassung bleibt als <Name>.alt;
                                     sortieren=False: Reihenfolge der Schlüssel bleibt
  text_schreiben(pfad, text)         Text (UTF-8, Zeilenende \\n) über .tmp
  kopieren(quelle, ziel)             copy2 über .tmp
  gleich(a, b)                       gleicher Inhalt
"""
import json
import os
import shutil
import threading
import time
from pathlib import Path

SPERRE = threading.RLock()


def weg(pfad):
    """Datei löschen, wenn es geht (für Reste)."""
    try:
        Path(pfad).unlink()
    except OSError:
        pass


def json_lesen(pfad, versuche=4):
    pfad = Path(pfad)
    for i in range(versuche):
        try:
            roh = pfad.read_bytes()
            break
        except (FileNotFoundError, NotADirectoryError):
            return {}
        except OSError:
            if i == versuche - 1:
                raise
            time.sleep(0.15)
    d = _json(roh)
    if d is not None:
        return d
    try:
        d = _json(pfad.with_name(pfad.name + ".alt").read_bytes())
    except OSError:
        d = None
    try:                                                    # Beschädigtes nie wegwerfen
        shutil.copyfile(pfad, pfad.with_name(pfad.name + ".defekt"))
    except OSError:
        pass
    return d or {}


def _json(roh):
    try:
        d = json.loads(roh.decode("utf-8"))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def json_schreiben(pfad, daten, indent=1, alt=False, sortieren=True):
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(daten, ensure_ascii=False, indent=indent, sort_keys=sortieren)
    try:
        roh = text.encode("utf-8")
    except UnicodeEncodeError:                              # Dateiname mit kaputter Kodierung (Linux): als \udcXX
        roh = json.dumps(daten, ensure_ascii=True, indent=indent, sort_keys=sortieren).encode("ascii")
    tmp = pfad.with_name(pfad.name + ".tmp")
    try:
        tmp.write_bytes(roh)
        if alt:
            try:
                if _json(pfad.read_bytes()) is not None:
                    shutil.copyfile(pfad, pfad.with_name(pfad.name + ".alt"))
            except OSError:
                pass
        os.replace(tmp, pfad)
    except BaseException:
        weg(tmp)
        raise


def text_schreiben(pfad, text):
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_name(pfad.name + ".tmp")
    try:
        tmp.write_bytes(text.encode("utf-8"))
        os.replace(tmp, pfad)
    except BaseException:
        weg(tmp)
        raise


def gleich(a, b):
    """Gleicher Inhalt? (Größe, dann Byte für Byte)"""
    a, b = Path(a), Path(b)
    if a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(1 << 20), fb.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def kopieren(quelle, ziel):
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(ziel.name + ".tmp")
    try:
        shutil.copy2(quelle, tmp)
        os.replace(tmp, ziel)
    except BaseException:
        weg(tmp)
        raise
