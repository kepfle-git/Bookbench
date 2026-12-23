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
die Prüfsumme). Jede geänderte Datei kommt vorher in den Sicherungsordner; geht die Sicherung nicht, bleibt die Datei
unverändert (seit 3.2-beta4). Fehler bei einem Verweis brechen nichts ab (das Buch ist dann trotzdem verschoben;
KOReader findet seine .sdr ja daneben), stehen aber seit 3.2-beta4 als Teilfehler unter fehler (Kennung VERWEIS).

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

from bookbench.core import files, lua_data, sidecar
from bookbench.device import device as kg
from bookbench.i18n import _

LOG = "bookbench_rename.json"            # im Ordner settings von KOReader: letztes Umbenennen (Rückgängig)
VERWEIS = "KOReader"                     # Kennung in fehler für Teilfehler ohne eigenes Buch (seit 3.2-beta4)


def _ko(wurzel):
    return Path(wurzel) / kg.ko_ordner(kg.art_von(wurzel))


def laufwerk(wurzel):
    from bookbench.preview.plugins import LAUFWERK
    return LAUFWERK.get(kg.art_von(wurzel), "/mnt/onboard").rstrip("/")


def _abs(wurzel, rel):
    """Pfad, wie KOReader ihn auf dem Gerät sieht ("/mnt/onboard/…")."""
    return f"{laufwerk(wurzel)}/{rel}"


# ------------------------------------------------------------------------------- Verweise
def _docsettings(wurzel, paare):
    """Buchdaten im zentralen Ordner <ko>/docsettings/<voller Pfad ohne / vorne>/<Name>.sdr mitnehmen. Wie beim Buch
    über Zwischennamen (Tausch A ↔ B), und nur die Dateien dieses Formats, wenn zwei sich den Ordner teilen (seit
    3.2-beta4, core/sidecar)."""
    basis = _ko(wurzel) / "docsettings"
    if not basis.is_dir():
        return False
    marke = f".bookbench-umbenennen-{os.getpid()}-{int(time.time())}"
    haengt, unterwegs = [], []
    for i, (alt, neu) in enumerate(paare.items()):
        q = sidecar.ordner(basis / _abs(wurzel, alt).lstrip("/"))
        if not q.is_dir():
            continue
        namen = sidecar.eigene(q, alt, sidecar.geschwister(Path(wurzel) / alt))
        z = sidecar.ordner(basis / _abs(wurzel, neu).lstrip("/"))
        t = q.with_name(f"{marke}-{i}.sdr")
        try:
            if namen and sidecar.verschieben(q, t, namen):
                unterwegs.append((q, t, z))
        except OSError as e:
            haengt.append(f"{q.name}: {e}")
    bewegt = False
    for q, t, z in unterwegs:
        try:
            z.parent.mkdir(parents=True, exist_ok=True)
            sidecar.verschieben(t, z)
            bewegt = True
        except OSError as e:
            try:
                sidecar.verschieben(t, q)
                haengt.append(f"{q.name}: {e}")
            except OSError:                            # am alten Platz liegt schon ein anderes: Lage nennen
                haengt.append(f"{q.name}: {e} ({t.relative_to(basis).as_posix()})")
    if haengt:                                         # seit 3.2-beta4 gemeldet statt verschluckt
        raise OSError("; ".join(haengt))
    return bewegt


def _lua_datei_umhaengen(datei, umhaengen, sicherung):
    """Eine Lua-Datei lesen, umhängen(daten) -> geändert?, dann zurückschreiben (nur wenn geändert)."""
    if not datei.is_file():
        return False
    daten = _lesen(datei)
    if not umhaengen(daten):
        return False
    if sicherung:
        sicherung(datei)
    files.text_schreiben(datei, "return " + lua_data.schreiben(daten) + "\n")
    return True


def _lesen(datei):
    """Lua-Datei lesen; beschädigt → OSError (seit 3.2-beta4 gemeldet, vorher galt der Verweis still als erledigt)."""
    try:
        return lua_data.datei_lesen(datei)
    except (OSError, ValueError) as e:
        if isinstance(e, ValueError) and not datei.read_bytes().strip(b"\0 \r\n\t"):
            return {}
        raise OSError(_("{datei} could not be read: {fehler}").format(datei=datei.name, fehler=e)) from e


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
    daten = _lesen(datei)
    alt = daten.get("lastfile") if isinstance(daten, dict) else None
    if alt not in abs_paare:
        return False
    if sicherung:
        sicherung(datei)
    kv.einstellungen_anpassen(datei, raus=(), setzen={"lastfile": abs_paare[alt]})
    return True


def _sammlungen(wurzel, paare, sicherung):
    """collection.lua und bookbench_stories.lua über core/book_collections lesen, umhängen, schreiben."""
    from bookbench.core import book_collections as kbc
    liste = kbc.lua_lesen(wurzel)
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
        daten = _lesen(links)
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
    daten = _lesen(datei)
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
        try:
            tabellen = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()                              # sonst ließe sich der Reader unter Windows nicht auswerfen
    except sqlite3.Error as e:
        raise OSError(_("{datei} could not be read: {fehler}").format(datei=datei.name, fehler=e)) from e
    brauchbar = [(sql, w) for t, sql, w in befehle if t in tabellen]
    if not brauchbar:
        return False
    if sicherung:
        sicherung(datei)
    try:
        schritte = list(abs_paare.items())
        if set(abs_paare) & set(abs_paare.values()):     # Tausch, Nachrücken: sonst zöge A → B, B → C beide nach C
            schritte = [(a, a + ".bookbench-tmp") for a in abs_paare] + [(a + ".bookbench-tmp", n) for a, n in schritte]
        con = sqlite3.connect(str(datei), timeout=2)
        grund = None
        try:
            with con:
                for alt, neu in schritte:
                    for sql, werte in brauchbar:
                        try:
                            geaendert += con.execute(sql, werte(alt, neu)).rowcount
                        except sqlite3.Error as e:         # eine Tabelle sieht anders aus: die übrigen trotzdem
                            grund = grund or e
        finally:
            con.close()
        if grund:
            raise grund
    except sqlite3.Error as e:
        raise OSError(_("{datei} could not be changed: {fehler}").format(datei=datei.name, fehler=e)) from e
    return geaendert > 0


def _coverbrowser(wurzel, abs_paare, sicherung):
    def teile(p):
        ordner, __, name = p.rpartition("/")
        return ordner + "/", name                 # BookInfoManager speichert directory mit / am Ende
    befehle = [("bookinfo", "UPDATE OR IGNORE bookinfo SET directory = ?, filename = ? "
                "WHERE directory = ? AND filename = ?", lambda a, n: teile(n) + teile(a))]
    try:
        return _sqlite(_ko(wurzel) / "settings" / "bookinfo_cache.sqlite3", None, befehle, abs_paare)
    except OSError:                                  # nur Zwischenspeicher: KOReader baut ihn neu auf
        return False


def verweise_umhaengen(wurzel, paare, sicherung=None, probleme=None):
    """KOReader-Verweise für {alt: neu} (relativ zur Wurzel) nachziehen. Rückgabe: Liste der geänderten Teile.
    probleme (Liste, seit 3.2-beta4): bekommt (Teil, Text) für jeden Verweis, der nicht nachgezogen wurde - z. B.
    weil seine Sicherung scheiterte (sicherung wirft dann; die Datei bleibt unverändert)."""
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
        except Exception as e:                          # ein Verweis darf das Verschieben nie scheitern lassen
            if probleme is not None:
                probleme.append((name, str(e) or e.__class__.__name__))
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
        # seit 3.2-beta4: ohne Sicherung keine Änderung - der Fehler bricht nur diesen Verweis ab (siehe probleme)
        if sicherungsordner:
            try:
                kd.sicherung_anlegen(p, sicherungsordner, anzahl)
            except OSError as e:
                raise OSError(_("{datei}: backup failed ({fehler}), not changed").format(
                    datei=Path(p).name, fehler=e)) from e
    erledigt, fehler = kr.dateien_verschieben(wurzel, paare)
    if erledigt:
        probleme = []
        verweise_umhaengen(wurzel, dict(erledigt), sicherung, probleme)
        fehler += [(VERWEIS, _("KOReader references ({teil}) not updated: {text}").format(teil=teil, text=text))
                   for teil, text in probleme]
        if merken:
            log = _ko(wurzel) / "settings" / LOG
            try:
                files.json_schreiben(log, {"stand": time.strftime("%Y-%m-%d %H:%M"),
                                           "paare": [list(x) for x in erledigt]})
            except OSError as e:
                fehler.append((VERWEIS, _("Undo information could not be saved: {fehler}").format(fehler=e)))
    if ordner is not None and Path(ordner).resolve() != wurzel.resolve():
        o = Path(ordner).resolve()

        def rel(r):
            try:
                return (wurzel.resolve() / r).relative_to(o).as_posix()
            except ValueError:
                return r
        erledigt = [(rel(a), rel(n)) for a, n in erledigt]
        fehler = [(a if a == VERWEIS else rel(a), t) for a, t in fehler]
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
