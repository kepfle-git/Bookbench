# -*- coding: utf-8 -*-
"""
sidecar.py - KOReaders Buchdaten-Ordner <Name>.sdr verschieben (seit 3.2-beta4), ohne Oberfläche.

Der Ordner heißt wie das Buch ohne Endung. Liegt dasselbe Buch in zwei Formaten nebeneinander (Xenos.epub und
Xenos.pdf), teilen sich beide Xenos.sdr: metadata.epub.lua gehört dem EPUB, metadata.pdf.lua dem PDF. Wer nur eins der
beiden löscht oder umbenennt, darf deshalb nicht den ganzen Ordner mitnehmen (Befund: Lesestand des EPUBs weg).
custom_metadata.lua und cover.* gibt es nur einmal; bei einem PDF stehen darin Bookbenchs Metadaten (core/pdf_book),
also gehen sie mit dem PDF, sonst bleiben sie beim anderen Buch.

  ordner(buch)                        <Name>.sdr neben dem Buch
  geschwister(buch)                   Endungen (klein) anderer Formate desselben Buchs im selben Ordner
  eigene(sdr, buch, geschw)           Namen in sdr, die zum Buch gehören (ohne geschw: alle)
  verschieben(q, z, namen, bewegen)   diese Dateien von q nach z; ganzer Ordner, wenn das geht, sonst einzeln dazu.
                                      Nie überschreiben (OSError), bei einem Fehler zurück. Rückgabe: Namen
"""
import os
from pathlib import Path

from bookbench.i18n import _

# Formate, die KOReader öffnet (nur sie legen ein .sdr an; Xenos.jpg oder Xenos.opf zählen nicht)
FORMATE = ("epub", "kepub", "pdf", "azw3", "azw", "mobi", "prc", "fb2", "djvu", "cbz", "cbr", "cb7", "cbt", "doc", "docx",
           "rtf", "txt", "html", "htm", "chm", "pdb", "zip")


def ordner(buch):
    p = Path(buch)
    return p.with_name(p.name.rpartition(".")[0] + ".sdr")


def geschwister(buch):
    p = Path(buch)
    stamm, __, endung = p.name.rpartition(".")
    return [f for f in FORMATE if f != endung.lower() and p.with_name(f"{stamm}.{f}").is_file()]


def eigene(sdr, buch, geschw=()):
    namen = os.listdir(sdr)
    if not geschw:
        return namen
    endung = Path(buch).name.rpartition(".")[2].lower()
    vorne = (f"metadata.{endung}.lua",) + (("custom_metadata.lua", "cover.") if endung == "pdf" else ())
    return [n for n in namen if n.lower().startswith(vorne)]


def verschieben(q, z, namen=None, bewegen=None):
    q, z = Path(q), Path(z)
    bewegen = bewegen or os.replace
    alle = set(os.listdir(q))
    namen = alle if namen is None else alle & set(namen)
    if alle and not namen:
        return []
    if namen == alle and not z.exists():
        bewegen(q, z)
        return sorted(namen)
    for n in sorted(namen):
        if (z / n).exists():
            raise OSError(_("{name} exists").format(name=f"{z.name}/{n}"))
    neu = not z.exists()
    z.mkdir(parents=True, exist_ok=True)
    fertig = []
    try:
        for n in sorted(namen):
            bewegen(q / n, z / n)
            fertig.append(n)
    except OSError:
        for n in reversed(fertig):
            try:
                bewegen(z / n, q / n)
            except OSError:
                pass
        if neu:
            leer_weg(z)
        raise
    leer_weg(q)
    return sorted(namen)


def leer_weg(o):
    try:
        Path(o).rmdir()
    except OSError:
        pass
