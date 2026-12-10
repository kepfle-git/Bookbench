# -*- coding: utf-8 -*-
"""
move.py - Bücher auf einem E-Reader verschieben/umbenennen, ohne dass KOReader etwas verliert (seit 2.6-beta3).

KOReaders Dateimanager hält beim Umbenennen Verlauf, Sammlungen und Buchdaten selbst nach. Bookbench benennt über
USB um, während KOReader nicht läuft, und muss das deshalb selbst tun:

  .sdr neben dem Buch             mit verschoben (core/rename.dateien_verschieben)
  <ko>/docsettings/…/<Name>.sdr   Buchdaten zentral (document_metadata_folder "dir": voller Pfad auf dem Gerät)
  <ko>/history.lua                Verlauf: {file = "/mnt/onboard/…", time = …}
  <ko>/settings.reader.lua        lastfile (zuletzt geöffnet; Bookshelfs Hero-Karte)
  <ko>/settings/collection.lua    Sammlungen, dazu bookbench_stories.lua (Geschichten, core/book_collections)
  <ko>/settings/bookshelf/hardcover_links.lua    Bookshelf: Hardcover-Verknüpfung je Pfad
  <ko>/settings/bookshelf/settings.lua           Bookshelf: tabs[…].spine_poses (Buch hingelegt/Cover nach vorne, seit
                                                 Bookshelf 6.7) und spine_face_out.spine/.flat (älter), je Pfad
  <ko>/settings/bookshelf/book_facts.sqlite3     Bookshelf: book_facts.fp, finished_books.fp („fertig am“)
  <ko>/settings/bookinfo_cache.sqlite3           CoverBrowser/Bookshelf: Cover-Zwischenspeicher (directory, filename)

Nicht nötig: die Lesestatistik (statistics.sqlite3 kennt Bücher über die Prüfsumme), <ko>/hashdocsettings (über
die Prüfsumme). Jede geänderte Datei kommt vorher in den Sicherungsordner. Fehler bei einem Verweis brechen nichts
ab (das Buch ist dann trotzdem verschoben; KOReader findet seine .sdr ja daneben).

  verschieben(wurzel, paare, sicherungsordner, anzahl, ordner=None)   (erledigt, fehler); paare relativ zur Wurzel
  verweise_umhaengen(wurzel, paare, sicherung=None)                   nur die Verweise ({alt: neu} relativ)
  zuletzt(wurzel) / zuletzt_vergessen(wurzel)   letztes Umbenennen auf dem Reader (für Rückgängig)
"""
import copy
import json
import os
import sqlite3
import time
from pathlib import Path

from bookbench.core import lua_data
from bookbench.device import device as kg

LOG = "bookbench_rename.json"            # im Ordner settings von KOReader: letztes Umbenennen (Rückgängig)


def _ko(wurzel):
    return Path(wurzel) / kg.ko_ordner(kg.art_von(wurzel))


def laufwerk(wurzel):
    from bookbench.preview.plugins import LAUFWERK
    return LAUFWERK.get(kg.art_von(wurzel), "/mnt/onboard").rstrip("/")


def _abs(wurzel, rel):
    """Pfad, wie KOReader ihn auf dem Gerät sieht ("/mnt/onboard/…")."""
    return f"{laufwerk(wurzel)}/{rel}"


def _sdr_name(rel):
    name = Path(rel).name
    return name.rpartition(".")[0] + ".sdr"


# ------------------------------------------------------------------------------- Verweise
def _docsettings(wurzel, paare):
    """Buchdaten im zentralen Ordner <ko>/docsettings/<voller Pfad ohne / vorne>/<Name>.sdr mitnehmen."""
    basis = _ko(wurzel) / "docsettings"
    if not basis.is_dir():
        return
    for alt, neu in paare.items():
        q = basis / _abs(wurzel, alt).lstrip("/")
        q = q.with_name(_sdr_name(alt))
        if q.is_dir():
            z = (basis / _abs(wurzel, neu).lstrip("/")).with_name(_sdr_name(neu))
            if z.exists():
                continue
            try:
                z.parent.mkdir(parents=True, exist_ok=True)
                os.replace(q, z)
            except OSError:
                pass


def _lua_datei_umhaengen(datei, umhaengen, sicherung):
    """Eine Lua-Datei lesen, umhängen(daten) -> geändert?, dann zurückschreiben (nur wenn geändert)."""
    if not datei.is_file():
        return False
    try:
        daten = lua_data.datei_lesen(datei)
    except Exception:
        return False
    if not umhaengen(daten):
        return False
    if sicherung:
        sicherung(datei)
    datei.write_text("return " + lua_data.schreiben(daten) + "\n", encoding="utf-8")
    return True


def _verlauf(wurzel, abs_paare, sicherung):
    def umhaengen(daten):
        geaendert = False
        eintraege = daten.values() if isinstance(daten, dict) else daten
        for e in eintraege or []:
            if isinstance(e, dict) and e.get("file") in abs_paare:
                e["file"] = abs_paare[e["file"]]
                geaendert = True
        return geaendert
    return _lua_datei_umhaengen(_ko(wurzel) / "history.lua", umhaengen, sicherung)


def _einstellungen(wurzel, abs_paare, sicherung):
    from bookbench.preview import emulator as kv
    datei = _ko(wurzel) / "settings.reader.lua"
    if not datei.is_file():
        return False
    try:
        alt = lua_data.datei_lesen(datei).get("lastfile")
    except Exception:
        return False
    if alt not in abs_paare:
        return False
    if sicherung:
        sicherung(datei)
    kv.einstellungen_anpassen(datei, raus=(), setzen={"lastfile": abs_paare[alt]})
    return True


def _sammlungen(wurzel, paare, sicherung):
    """collection.lua und bookbench_stories.lua über core/book_collections lesen, umhängen, schreiben."""
    from bookbench.core import book_collections as kbc
    try:
        liste = kbc.lua_lesen(wurzel)
    except Exception:
        return False
    namen = []
    for s in liste:
        for e in s["eintraege"]:
            if e.get("rel") in paare:
                e["rel"] = paare[e["rel"]]
                if s["name"] not in namen:
                    namen.append(s["name"])
    if namen:
        kbc.lua_schreiben(wurzel, liste, namen, sicherung=sicherung)
    return bool(namen)


def _bookshelf(wurzel, abs_paare, sicherung):
    from bookbench.preview import plugins as kpl
    fertig = False
    ordner = _ko(wurzel) / "settings" / "bookshelf"
    links = ordner / "hardcover_links.lua"
    if links.is_file():
        try:
            daten = lua_data.datei_lesen(links)
        except Exception:
            daten = None
        if isinstance(daten, dict):
            setzen = {abs_paare[k]: v for k, v in daten.items() if k in abs_paare and abs_paare[k] not in daten}
            if setzen:
                if sicherung:
                    sicherung(links)
                kpl.einstellungen_schreiben(links, setzen, [k for k in daten if k in abs_paare])
                fertig = True
    fertig = _regal_haltungen(kpl.bookshelf_datei(_ko(wurzel)), abs_paare, sicherung) or fertig
    return _sqlite(ordner / "book_facts.sqlite3", sicherung, [
        ("book_facts", "UPDATE OR IGNORE book_facts SET fp = ? WHERE fp = ?", lambda a, n: (n, a)),
        ("finished_books", "UPDATE finished_books SET fp = ? WHERE fp = ?", lambda a, n: (n, a))], abs_paare) or fertig


def _umschluesseln(tabelle, abs_paare):
    """Kopie einer {pfad: wert}-Tabelle mit neuen Pfaden, oder None, wenn kein Pfad betroffen ist."""
    if not isinstance(tabelle, dict) or not any(k in abs_paare for k in tabelle):
        return None
    neu = {}
    for k, v in tabelle.items():
        ziel = abs_paare.get(k, k)
        if ziel not in neu or k == ziel:
            neu[ziel] = v
    return neu


def regale_umhaengen(tabs, abs_paare):
    """tabs (Bookshelfs Regal-Liste) mit umgehängten Haltungen; None, wenn nichts zu tun ist."""
    if not isinstance(tabs, (list, dict)):
        return None
    neu, geaendert = copy.deepcopy(tabs), False
    for tab in (neu.values() if isinstance(neu, dict) else neu):
        if not isinstance(tab, dict):
            continue
        posen = _umschluesseln(tab.get("spine_poses"), abs_paare)
        if posen is not None:
            tab["spine_poses"], geaendert = posen, True
        sfo = tab.get("spine_face_out")
        if isinstance(sfo, dict):
            for art in ("spine", "flat"):
                umgehaengt = _umschluesseln(sfo.get(art), abs_paare)
                if umgehaengt is not None:
                    sfo[art], geaendert = umgehaengt, True
    return neu if geaendert else None


def _regal_haltungen(datei, abs_paare, sicherung):
    if not datei.is_file():
        return False
    try:
        daten = lua_data.datei_lesen(datei)
    except Exception:
        return False
    if not isinstance(daten, dict):
        return False
    neu = regale_umhaengen(daten.get("tabs"), abs_paare)
    if neu is None:
        return False
    from bookbench.preview import plugins as kpl
    if sicherung:
        sicherung(datei)
    kpl.einstellungen_schreiben(datei, {"tabs": neu}, [])
    return True


def _sqlite(datei, sicherung, befehle, abs_paare):
    """Befehle (tabelle, sql, werte(alt, neu)) je Paar ausführen; Tabellen, die es nicht gibt, übergehen.
    Rückgabe: wurde etwas geändert?"""
    if not datei.is_file() or not abs_paare:
        return False
    geaendert = 0
    try:
        con = sqlite3.connect(str(datei), timeout=2)
        tabellen = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        con.close()
    except sqlite3.Error:
        return False
    brauchbar = [(sql, w) for t, sql, w in befehle if t in tabellen]
    if not brauchbar:
        return False
    if sicherung:
        sicherung(datei)
    try:
        con = sqlite3.connect(str(datei), timeout=2)
        with con:
            for alt, neu in abs_paare.items():
                for sql, werte in brauchbar:
                    try:
                        geaendert += con.execute(sql, werte(alt, neu)).rowcount
                    except sqlite3.Error:
                        pass
        con.close()
    except sqlite3.Error:
        pass
    return geaendert > 0


def _coverbrowser(wurzel, abs_paare, sicherung):
    def teile(p):
        ordner, __, name = p.rpartition("/")
        return ordner + "/", name                 # BookInfoManager speichert directory mit / am Ende
    befehle = [("bookinfo", "UPDATE OR IGNORE bookinfo SET directory = ?, filename = ? "
                "WHERE directory = ? AND filename = ?", lambda a, n: teile(n) + teile(a))]
    return _sqlite(_ko(wurzel) / "settings" / "bookinfo_cache.sqlite3", None, befehle, abs_paare)   # nur Zwischenspeicher


def verweise_umhaengen(wurzel, paare, sicherung=None):
    """KOReader-Verweise für {alt: neu} (relativ zur Wurzel) nachziehen. Rückgabe: Liste der geänderten Teile."""
    if not paare:
        return []
    abs_paare = {_abs(wurzel, a): _abs(wurzel, n) for a, n in paare.items()}
    erg = []
    for name, f in (("docsettings", lambda: _docsettings(wurzel, paare)),
                    ("history", lambda: _verlauf(wurzel, abs_paare, sicherung)),
                    ("lastfile", lambda: _einstellungen(wurzel, abs_paare, sicherung)),
                    ("sammlungen", lambda: _sammlungen(wurzel, paare, sicherung)),
                    ("bookshelf", lambda: _bookshelf(wurzel, abs_paare, sicherung)),
                    ("coverbrowser", lambda: _coverbrowser(wurzel, abs_paare, sicherung))):
        try:
            if f():
                erg.append(name)
        except Exception:                               # ein Verweis darf das Verschieben nie scheitern lassen
            pass
    return erg


# ------------------------------------------------------------------------------- Verschieben
def verschieben(wurzel, paare, sicherungsordner=None, anzahl=5, ordner=None, merken=True):
    """Bücher auf dem Reader verschieben: paare [(alt, neu)] relativ zur Wurzel. Datei + .sdr daneben, dann die
    Verweise; das Letzte wird für Rückgängig gemerkt (merken). ordner: geöffneter Ordner (Rückgabe relativ
    dazu, sonst zur Wurzel)."""
    from bookbench.core import library as kd
    from bookbench.core import rename as kr
    wurzel = Path(wurzel)

    def sicherung(p):
        if sicherungsordner:
            try:
                kd.sicherung_anlegen(p, sicherungsordner, anzahl)
            except OSError:
                pass
    erledigt, fehler = kr.dateien_verschieben(wurzel, paare)
    if erledigt:
        verweise_umhaengen(wurzel, dict(erledigt), sicherung)
        if merken:
            log = _ko(wurzel) / "settings" / LOG
            try:
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_text(json.dumps({"stand": time.strftime("%Y-%m-%d %H:%M"),
                                           "paare": [list(x) for x in erledigt]}, ensure_ascii=False, indent=1),
                               encoding="utf-8")
            except OSError:
                pass
    if ordner is not None and Path(ordner).resolve() != wurzel.resolve():
        o = Path(ordner).resolve()

        def rel(r):
            try:
                return (wurzel.resolve() / r).relative_to(o).as_posix()
            except ValueError:
                return r
        erledigt = [(rel(a), rel(n)) for a, n in erledigt]
        fehler = [(rel(a), t) for a, t in fehler]
    return erledigt, fehler


def zuletzt(wurzel):
    try:
        z = json.loads((_ko(wurzel) / "settings" / LOG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return z if isinstance(z, dict) and z.get("paare") else None


def zuletzt_vergessen(wurzel):
    try:
        (_ko(wurzel) / "settings" / LOG).unlink()
    except OSError:
        pass
