# -*- coding: utf-8 -*-
"""
book_collections.py - Sammlungen (seit 2.4-beta2), Logik ohne Oberfläche: KOReaders Sammlungen lesen und schreiben,
Bookbenchs Hauptkopie in einer Bibliothek auf dem Rechner, Abgleich mit dem Reader.

KOReader (frontend/readcollection.lua, settings/collection.lua auf dem Reader):
    return { ["favorites"] = { settings = { order = 1 }, { file = "/mnt/onboard/a.epub", order = 1 }, … }, … }
Jede Sammlung ist eine Liste von Dateien mit absolutem Pfad auf dem Gerät; order gilt, wenn settings.collate fehlt
(manuell sortiert), settings.order ist die Stelle der Sammlung in KOReaders Liste. Einträge, deren Datei es nicht
gibt, verwirft KOReader beim Lesen. Ein Eintrag kann nur eine ganze Datei sein (Geschichten in Anthologien kommen
mit dem Patch in 2.4-beta3).

Sammlung (dict, so auch in library.json unter "sammlungen" und als Basis des Abgleichs):
    name          Name wie in KOReader ("favorites" = KOReaders Favoriten)
    eintraege     [Eintrag] in Lesereihenfolge; Eintrag = {"rel": Pfad relativ zur Wurzel} für ein Buch,
                  {"rel", "toc", "toc_nr", "titel", "buch"} für eine Geschichte in einer Anthologie (seit 2.4-beta3:
                  Eintrag im Inhaltsverzeichnis, toc_nr = wievielter mit diesem Titel; KOReader zeigt sie nur mit dem
                  Patch 2-bookbench-stories, sie stehen in settings/bookbench_stories.lua statt in collection.lua); dazu
                  optional "fremd": absoluter Pfad, der nicht unter der Wurzel liegt (z. B. SD-Karte) - bleibt
                  erhalten, Bookbench zeigt ihn nur. Platzhalter {"titel", "autor", "kuerzel"} aus „Leseordnung
                  einfügen“ (bis 2.5) verwirft laden() seit 2.6-beta1 (ohne_platzhalter)
    meta          {"reihe", "nummer", "klappentext", "cover"} (seit 2.4-beta4, alles freiwillig): Reihe der Sammlung
                  (Omnibusse einer Reihe), Nummer darin, Klappentext, Cover = Dateiname im Cover-Ordner
                  (Bibliothek: .bookbench/covers, E-Reader: settings/bookbench_covers); auf dem Reader in
                  settings/bookbench_collections.lua für den Patch 2-bookbench-collections
    settings      KOReaders settings-Tabelle (bleibt erhalten; Bookbench nimmt nur collate weg, wenn es die
                  Reihenfolge setzt)

  Ort: ort(ordner) -> ("bibliothek", wurzel) | ("reader", wurzel) | (None, None)
  laden(ordner) -> [Sammlung]; speichern(ordner, sammlungen, sicherung) - schreibt library.json bzw. collection.lua
  von_lua(daten, laufwerk) / nach_lua(sammlungen, laufwerk, alt)   Umwandlung (alt: vorhandene Tabelle)
  vergleichen(rechner, reader, basis) -> [(name, zustand)];  zusammenfuehren(...)   für core/sync
  toc_umbenennungen(b) -> {(alt, nr): (neu, nr)}   übernommene Namen gegenüber der Datei (vor dem Speichern)
  toc_nachziehen(sammlungen, rel, umb) -> {Namen}  Geschichten des Buchs auf die neuen Namen (seit 2.8-beta3)
  stand_nachziehen(wurzel, rel, umb)               Lesestand des Patches (bookbench_stories_state.lua) mitnehmen
"""
import os
import re
import unicodedata
from pathlib import Path


FAVORITEN = "favorites"
DATEI = "collection.lua"
GESCHICHTEN = "bookbench_stories.lua"           # für den Patch (seit 2.4-beta3)
GESCHICHTEN_STAND = "bookbench_stories_state.lua"
META = "bookbench_collections.lua"              # Reihe, Nummer, Klappentext, Cover der Sammlungen (seit 2.4-beta4)
COVER_READER = "bookbench_covers"               # neben collection.lua
COVER_BIB = "covers"                            # in .bookbench der Bibliothek
PATCH = "2-bookbench-collections.lua"
PATCH_ALT = "2-bookbench-stories.lua"           # bis 2.4-beta3


# ------------------------------------------------------------------------------- Ort
def reader_wurzel(ordner):
    from bookbench.core import reading
    return reading._wurzel(ordner) if ordner else None


def ort(ordner):
    """Wo leben die Sammlungen des geöffneten Ordners? Eine Bibliothek auf dem Rechner (library.json) oder der
    E-Reader selbst (collection.lua). Sonst (None, None): ein loser Ordner hat keine Sammlungen."""
    if not ordner:
        return None, None
    from bookbench.core import book_import as bi
    if bi.ist_bibliothek(ordner):
        return "bibliothek", Path(ordner)
    w = reader_wurzel(ordner)
    if w is not None:
        return "reader", Path(w)
    return None, None


def lua_pfad(wurzel):
    from bookbench.device import device as kg
    return Path(wurzel) / kg.ko_ordner(kg.art_von(wurzel)) / "settings" / DATEI


def geschichte(e):
    return bool(e.get("toc")) and bool(e.get("rel"))


def schluessel(e):
    """Vergleichsschlüssel eines Eintrags: Datei, bei Geschichten mit dem Inhaltsverzeichnis-Eintrag."""
    k = e.get("rel") or e.get("fremd")
    if k and e.get("toc"):
        k += f"#{e['toc']}#{int(e.get('toc_nr') or 1)}"
    return k


def laufwerk(wurzel):
    from bookbench.device import device as kg
    from bookbench.preview.plugins import LAUFWERK
    return LAUFWERK.get(kg.art_von(wurzel), "/mnt/onboard")


# ------------------------------------------------------------------------------- KOReader-Format
def _rel(pfad, lw):
    pfad = str(pfad or "")
    vorne = lw.rstrip("/") + "/"
    return pfad[len(vorne):] if pfad.startswith(vorne) else None


def von_lua(daten, lw):
    """[Sammlung] aus collection.lua (dict); Reihenfolge der Sammlungen nach settings.order."""
    erg = []
    for name, tab in (daten or {}).items():
        if not isinstance(name, str) or not isinstance(tab, (dict, list)):
            continue
        settings = dict(tab.get("settings") or {}) if isinstance(tab, dict) else {}
        posten = list(tab.values()) if isinstance(tab, dict) else list(tab)
        posten = [p for p in posten if isinstance(p, dict) and p.get("file")]
        if not settings.get("collate"):
            posten.sort(key=lambda p: (p.get("order") if isinstance(p.get("order"), (int, float)) else 1e9))
        eintraege = []
        for p in posten:
            r = _rel(p["file"], lw)
            e = {"rel": r} if r is not None else {"fremd": str(p["file"])}
            if isinstance(p.get("order"), (int, float)):
                e["_o"] = p["order"]                 # nur zum Einmischen der Geschichten, fällt danach weg
            eintraege.append(e)
        erg.append({"name": name, "eintraege": eintraege, "settings": settings})
    erg.sort(key=lambda s: (s["name"] != FAVORITEN, s["settings"].get("order", 1e9), s["name"].casefold()))
    return erg


def nach_lua(s, lw):
    """Tabelle einer Sammlung für collection.lua: settings und die Dateien (Geschichten stehen in der Datei des
    Patches; order zählt sie mit, damit KOReader die Bücher in derselben Folge zeigt wie Bookbench)."""
    tab = {"settings": dict(s.get("settings") or {})}
    manuell = not tab["settings"].get("collate")
    n = 0
    for i, e in enumerate(s.get("eintraege") or [], 1):
        if geschichte(e):                       # Geschichten: settings/bookbench_stories.lua
            continue
        datei = (lw.rstrip("/") + "/" + e["rel"]) if e.get("rel") else e.get("fremd")
        if not datei:
            continue
        n += 1
        tab[n] = {"file": datei, "order": i} if manuell else {"file": datei}
    return tab


def nach_geschichten(s, lw):
    """Liste für bookbench_stories.lua (eine Sammlung) oder None ohne Geschichten."""
    erg = []
    for i, e in enumerate(s.get("eintraege") or [], 1):
        if geschichte(e):
            g = {"file": lw.rstrip("/") + "/" + e["rel"], "order": i, "title": e.get("titel") or e["toc"],
                 "toc": e["toc"], "toc_nr": int(e.get("toc_nr") or 1)}
            if e.get("buch"):
                g["book"] = e["buch"]
            if e.get("toc_ende"):
                g["toc_end"], g["toc_end_nr"] = e["toc_ende"], int(e.get("toc_ende_nr") or 1)
            erg.append(g)
    return erg or None


def _geschichten_einmischen(sammlungen, daten, lw, umgestellt=None):
    """Geschichten aus bookbench_stories.lua an ihrem Platz (order) in die Sammlungen vom Reader einfügen;
    umgestellt = {Schlüssel im Patch: neue Stelle} aus dessen Stand-Datei (in KOReader umsortiert)."""
    for name, liste in (daten or {}).items():
        if not isinstance(liste, list):
            continue
        s = finden(sammlungen, name)
        if s is None:
            continue
        posten = [(e.get("_o", i + 1), e) for i, e in enumerate(s["eintraege"])]
        for g in liste:
            if not isinstance(g, dict) or not g.get("file") or not g.get("toc"):
                continue
            r = _rel(g["file"], lw)
            if r is None:
                continue
            e = {"rel": r, "toc": g["toc"], "toc_nr": int(g.get("toc_nr") or 1), "titel": g.get("title") or g["toc"]}
            if g.get("book"):
                e["buch"] = g["book"]
            if g.get("toc_end"):
                e["toc_ende"], e["toc_ende_nr"] = g["toc_end"], int(g.get("toc_end_nr") or 1)
            k = f"{g['file']}|{g['toc']}|{int(g.get('toc_nr') or 1)}"
            o = (umgestellt or {}).get(k, g.get("order"))
            posten.append((o if isinstance(o, (int, float)) else 1e9, e))
        if s["settings"].get("collate"):
            s["eintraege"] = [e for __, e in posten]
        else:
            s["eintraege"] = [e for __, e in sorted(posten, key=lambda x: (x[0], 0 if geschichte(x[1]) else 1))]
    return sammlungen


def geschichten_pfad(wurzel):
    return lua_pfad(wurzel).with_name(GESCHICHTEN)


def stand_pfad(wurzel):
    return lua_pfad(wurzel).with_name(GESCHICHTEN_STAND)


def geschichten_stand(wurzel):
    """{Schlüssel: Eintrag} aus der Stand-Datei des Patches (status, percent …) und die Umstellungen."""
    from bookbench.preview.plugins import einstellungen_lesen
    d = einstellungen_lesen(stand_pfad(wurzel))
    order = d.get("order") if isinstance(d.get("order"), dict) else {}
    return d.get("stories") if isinstance(d.get("stories"), dict) else {}, order


def stand_schluessel(wurzel, e):
    return f"{laufwerk(wurzel).rstrip('/')}/{e['rel']}|{e['toc']}|{int(e.get('toc_nr') or 1)}"


def lua_lesen(wurzel):
    """[Sammlung] vom Reader. OSError bei einer beschädigten collection.lua oder bookbench_stories.lua (seit
    3.2-beta4; vorher galt sie als leer, und der Abgleich zeigte alle Sammlungen als „auf dem Reader gelöscht“)."""
    from bookbench.preview import plugins as kpl
    from bookbench.preview.plugins import einstellungen_lesen
    lw = laufwerk(wurzel)
    sammlungen = von_lua(kpl.einstellungen_lesen(lua_pfad(wurzel), streng=True), lw)
    __, order = geschichten_stand(wurzel)
    stamp_ok = bool(order)                       # Umstellungen gelten nur zur gleichen Fassung (Patch prüft stamp)
    try:
        mt = int(geschichten_pfad(wurzel).stat().st_mtime)
        stamp_ok = stamp_ok and int(order.get("stamp") or -1) == mt
    except OSError:
        stamp_ok = False
    _geschichten_einmischen(sammlungen, kpl.einstellungen_lesen(geschichten_pfad(wurzel), streng=True), lw,
                            order if stamp_ok else None)
    metas = einstellungen_lesen(lua_pfad(wurzel).with_name(META))
    for s in sammlungen:
        for e in s["eintraege"]:
            e.pop("_o", None)
        m = von_meta(metas.get(s["name"]))
        if m:
            s["meta"] = m
    return sammlungen


def lua_schreiben(wurzel, sammlungen, geaendert=None, geloescht=(), sicherung=None):
    """Nur die geänderten Sammlungen ersetzen (geaendert = Namen, None = alle), der Rest der Datei bleibt stehen.
    sicherung(pfad) wird vorher mit der alten Datei gerufen."""
    from bookbench.preview.plugins import einstellungen_schreiben
    p = lua_pfad(wurzel)
    if sicherung and p.exists():
        sicherung(p)
    lw = laufwerk(wurzel)
    neu = [s for s in sammlungen if geaendert is None or s["name"] in geaendert]
    setzen = {s["name"]: nach_lua(s, lw) for s in neu}
    einstellungen_schreiben(p, setzen, list(geloescht))
    for datei, wandeln in ((geschichten_pfad(wurzel), lambda s: nach_geschichten(s, lw)),
                           (lua_pfad(wurzel).with_name(META), nach_meta)):
        werte = {s["name"]: wandeln(s) for s in neu}
        if datei.exists() or any(v for v in werte.values()):
            if sicherung and datei.exists():
                sicherung(datei)
            einstellungen_schreiben(datei, werte, list(geloescht))


# ------------------------------------------------------------------------------- Laden und speichern
def laden(ordner):
    art, w = ort(ordner)
    if art == "bibliothek":
        from bookbench.core import book_import as bi
        return [_sauber(s) for s in bi.bibliothek_lesen(w, streng=True).get("sammlungen") or [] if isinstance(s, dict)]
    if art == "reader":
        return lua_lesen(w)
    return []


def ist_platzhalter(e):
    """Platzhalter aus „Leseordnung einfügen“ (bis 2.5): weder Datei noch fremder Pfad. Seit 2.6-beta1 verworfen."""
    return not e.get("rel") and not e.get("fremd")


def _sauber(s):
    erg = {"name": str(s.get("name") or ""), "settings": dict(s.get("settings") or {}),
           "eintraege": [dict(e) for e in s.get("eintraege") or [] if isinstance(e, dict) and not ist_platzhalter(e)]}
    meta = {k: v for k, v in (s.get("meta") or {}).items() if v not in (None, "")}
    if meta:
        erg["meta"] = meta
    return erg


def cover_ordner(art, wurzel):
    """Ordner der Sammlungs-Cover: Bibliothek .bookbench/covers, E-Reader settings/bookbench_covers."""
    from bookbench.core import book_import as bi
    if art == "bibliothek":
        return Path(wurzel) / bi.ORDNER / COVER_BIB
    return lua_pfad(wurzel).parent / COVER_READER


def cover_name(name, daten):
    """Dateiname für das Cover einer Sammlung (aus dem Namen, Endung nach dem Bildformat)."""
    import hashlib
    endung = "png" if daten[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
    stamm = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower())
    stamm = stamm.strip("-")[:40] or "collection"
    return f"{stamm}-{hashlib.sha1(daten).hexdigest()[:8]}.{endung}"


def nach_meta(s):
    """Tabelle für bookbench_collections.lua (eine Sammlung) oder None ohne Metadaten."""
    m = s.get("meta") or {}
    erg = {}
    if m.get("reihe"):
        erg["series"] = m["reihe"]
        try:
            n = float(str(m.get("nummer") or "").replace(",", "."))
            erg["series_index"] = int(n) if n == int(n) else n
        except ValueError:
            pass
    if m.get("klappentext"):
        erg["description"] = m["klappentext"]
    if m.get("cover"):
        erg["cover"] = f"{COVER_READER}/{m['cover']}"
    return erg or None


def von_meta(t):
    m = {}
    if not isinstance(t, dict):
        return m
    if t.get("series"):
        m["reihe"] = str(t["series"])
        if isinstance(t.get("series_index"), (int, float)):
            n = t["series_index"]
            m["nummer"] = str(int(n)) if float(n) == int(n) else str(n)
    if t.get("description"):
        m["klappentext"] = str(t["description"])
    if t.get("cover"):
        m["cover"] = str(t["cover"]).rsplit("/", 1)[-1]
    return m


def speichern(ordner, sammlungen, geaendert=None, geloescht=(), sicherung=None):
    art, w = ort(ordner)
    if art == "bibliothek":
        from bookbench.core import book_import as bi
        bi.bibliothek_aendern(w, lambda d: d.update(sammlungen=[_sauber(s) for s in sammlungen]))
    elif art == "reader":
        lua_schreiben(w, sammlungen, geaendert, geloescht, sicherung)
    else:
        raise OSError("no library or e-reader")


# ------------------------------------------------------------------------------- Bearbeiten
def finden(sammlungen, name):
    return next((s for s in sammlungen if s["name"] == name), None)


def neu(sammlungen, name, eintraege=()):
    """Neue Sammlung (manuell sortiert) hinten anhängen; settings.order nach der bisher letzten."""
    letzte = max([s["settings"].get("order", 0) for s in sammlungen if isinstance(s["settings"].get("order"), (int, float))]
                 or [0])
    s = {"name": name, "settings": {"order": int(letzte) + 1}, "eintraege": [dict(e) for e in eintraege]}
    sammlungen.append(s)
    return s


def manuell(s):
    """Bookbench setzt die Reihenfolge: KOReader soll sie so zeigen (collate weg = manuell)."""
    s["settings"].pop("collate", None)


def rels(s):
    return [e["rel"] for e in s["eintraege"] if e.get("rel")]


def hinzufuegen(s, rel_liste):
    """Bücher hinten anhängen (schon enthaltene nicht doppelt). Anzahl neuer."""
    da = set(rels(s))
    n = 0
    for r in rel_liste:
        if r not in da:
            s["eintraege"].append({"rel": r})
            da.add(r)
            n += 1
    return n


def name_frei(sammlungen, wunsch):
    namen = {s["name"].casefold() for s in sammlungen}
    if wunsch.casefold() not in namen:
        return wunsch
    i = 2
    while f"{wunsch} ({i})".casefold() in namen:
        i += 1
    return f"{wunsch} ({i})"


def _toc_titel(b):
    """[(Titel wie in der Datei bzw. übernommen, Tiefe, Nummer des Vorkommens)] des Inhaltsverzeichnisses."""
    neu = getattr(b, "neu", None) or {}
    erg, zaehl = [], {}
    for tiefe, titel, __, schl in getattr(b, "zeilen", None) or []:
        t = " ".join((neu.get(schl) or titel or "").split())
        zaehl[t] = zaehl.get(t, 0) + 1
        erg.append((t, tiefe, zaehl[t]))
    return erg


def toc_umbenennungen(b):
    """Was das Speichern im Inhaltsverzeichnis umbenennt: {(Titel in der Datei, Nr): (übernommener Titel, Nr)}.
    Ebenen ändern die Einträge nicht, die Zahl bleibt gleich - Zuordnung über die Position."""
    neu = _toc_titel(b)
    alt, zaehl = [], {}
    for tiefe, titel, __, __ in getattr(b, "zeilen", None) or []:
        t = " ".join((titel or "").split())
        zaehl[t] = zaehl.get(t, 0) + 1
        alt.append((t, zaehl[t]))
    if len(alt) != len(neu):
        return {}
    return {a: (n[0], n[2]) for a, n in zip(alt, neu) if a != (n[0], n[2])}


def toc_nachziehen(sammlungen, rel, umb):
    """Geschichten im Buch rel auf umbenannte Einträge umstellen (Anfang und Ende); ein Titel, der dem alten Namen
    glich, folgt mit. Rückgabe: Namen der geänderten Sammlungen."""
    geaendert = set()
    if not umb:
        return geaendert
    for s in sammlungen:
        for e in s.get("eintraege") or []:
            if e.get("rel") != rel or not e.get("toc"):
                continue
            k = (e["toc"], int(e.get("toc_nr") or 1))
            if k in umb:
                e["toc"], e["toc_nr"] = umb[k]
                if (e.get("titel") or k[0]) == k[0]:
                    e["titel"] = umb[k][0]
                geaendert.add(s["name"])
            if e.get("toc_ende"):
                k = (e["toc_ende"], int(e.get("toc_ende_nr") or 1))
                if k in umb:
                    e["toc_ende"], e["toc_ende_nr"] = umb[k]
                    geaendert.add(s["name"])
    return geaendert


def stand_nachziehen(wurzel, rel, umb):
    """Lesestand der Geschichten (vom Patch geschrieben, Schlüssel Datei|Eintrag|Nr) auf die neuen Namen."""
    from bookbench.preview.plugins import einstellungen_lesen, einstellungen_schreiben
    pfad = stand_pfad(wurzel)
    if not umb or not pfad.is_file():
        return False
    d = einstellungen_lesen(pfad)
    stories = d.get("stories") if isinstance(d.get("stories"), dict) else {}
    datei = f"{laufwerk(wurzel).rstrip('/')}/{rel}"
    neu, anders = {}, False
    for k, v in stories.items():
        f, __, rest = str(k).partition("|")
        toc, __, nr = rest.rpartition("|")
        ziel = umb.get((toc, int(nr) if nr.isdigit() else 1)) if f == datei else None
        if ziel:
            k, anders = f"{f}|{ziel[0]}|{ziel[1]}", True
        neu[k] = v
    if anders:
        einstellungen_schreiben(pfad, {"stories": neu})
    return anders


def toc_eintraege(b):
    """Einträge des Inhaltsverzeichnisses für die Auswahl einer Geschichte: [(index, titel, tiefe, nr)]."""
    return [(i, t, tiefe, nr) for i, (t, tiefe, nr) in enumerate(_toc_titel(b))]


def geschichte_eintrag(b, toc, nr, wurzel, titel=None, ende=None):
    """Eintrag für eine Geschichte im Buch b (Inhaltsverzeichnis-Eintrag toc, nr-tes Vorkommen)."""
    rel = Path(b.pfad).resolve().relative_to(Path(wurzel).resolve()).as_posix()
    e = {"rel": rel, "toc": toc, "toc_nr": int(nr or 1), "titel": titel or toc, "buch": b.titel or b.name}
    if ende:
        e["toc_ende"], e["toc_ende_nr"] = ende[0], int(ende[1] or 1)
    return e


# ------------------------------------------------------------------------------- Abgleich
def _da(e, vorhanden):
    if e.get("fremd"):
        return True
    return bool(e.get("rel")) and (vorhanden is None or e["rel"] in vorhanden)


def _meta_schluessel(s, cover_dir=None):
    """Metadaten als Vergleichsschlüssel (Cover über Dateinamen: der Name enthält eine Prüfsumme)."""
    import json
    m = s.get("meta") or {}
    return "meta:" + json.dumps({k: m[k] for k in sorted(m) if m[k]}, ensure_ascii=False, sort_keys=True) if m else None


def dateien(s, vorhanden=None):
    """Was KOReader von einer Sammlung sieht (zum Vergleichen): Dateien in Reihenfolge; Platzhalter und Bücher, die
    nicht auf dem Reader liegen (vorhanden = Menge der rel dort), fallen weg - KOReader verwirft solche Einträge
    beim Lesen, sie dürfen deshalb nicht als „auf dem Reader gelöscht“ gelten."""
    if s is None:
        return None
    erg = [schluessel(e) for e in s["eintraege"] if _da(e, vorhanden)]
    m = _meta_schluessel(s)
    return erg + [m] if m else erg


def vergleichen(rechner, reader, basis, vorhanden=None):
    """[(name, zustand)] wie core/sync.ZUSTAENDE; basis {name: [Dateien]} vom letzten Abgleich. Gleiche Sammlungen
    ohne Basis bekommen still eine (Rückgabe 2: geänderte Basis oder None)."""
    a = {s["name"]: dateien(s, vorhanden) for s in rechner}
    b = {s["name"]: dateien(s, vorhanden) for s in reader}
    basis = dict(basis or {})
    erg, geaendert = [], False
    for name in sorted(set(a) | set(b) | set(basis), key=lambda n: (n != FAVORITEN, n.casefold())):
        x, y, z = a.get(name), b.get(name), basis.get(name)
        if x is None and y is None:
            if z is not None:
                del basis[name]
                geaendert = True
            continue
        if x is not None and y is not None:
            if x == y:
                if z != x:
                    basis[name] = x
                    geaendert = True
                continue
            if z is None:
                erg.append((name, "konflikt"))
            elif x != z and y != z:
                erg.append((name, "konflikt"))
            else:
                erg.append((name, "rechner_geaendert" if x != z else "reader_geaendert"))
            continue
        if x is not None:
            erg.append((name, "reader_geloescht" if z is not None else "neu_rechner"))
        else:
            erg.append((name, "rechner_geloescht" if z is not None else "neu_reader"))
    return erg, (basis if geaendert else None)


def uebernehmen_vom_reader(alt, reader_s, vorhanden=None):
    """Sammlung auf dem Rechner nach der Fassung vom Reader: Dateien und Reihenfolge vom Reader; Platzhalter und
    Bücher, die (noch) nicht auf dem Reader liegen, bleiben hinter dem Eintrag, hinter dem sie vorher standen."""
    if alt is None:
        return _sauber(reader_s)
    nach = {}
    vorher = None
    for e in alt["eintraege"]:
        if _da(e, vorhanden):
            vorher = schluessel(e)
        else:
            nach.setdefault(vorher, []).append(e)
    neu_e = list(nach.get(None, []))
    for e in reader_s["eintraege"]:
        neu_e.append(dict(e))
        neu_e += nach.get(schluessel(e), [])
    erg = {"name": alt["name"], "settings": dict(reader_s.get("settings") or alt["settings"]), "eintraege": neu_e}
    if reader_s.get("meta"):
        erg["meta"] = dict(reader_s["meta"])
    return erg


def unterschiede(a, b, vorhanden=None):
    """[(Art, [Dateinamen])] für die Anzeige: was hat die eine Fassung, was die andere nicht, Reihenfolge anders?
    a = Rechner. Art: "rechner", "reader", "reihenfolge"."""
    x, y = dateien(a, vorhanden) or [], dateien(b, vorhanden) or []
    erg = []
    nur_a = [p for p in x if p not in y]
    nur_b = [p for p in y if p not in x]
    def name(k):
        if k.startswith("meta:"):
            return "(" + "metadata" + ")"
        return k.split("#")[1] if "#" in k else os.path.basename(k)
    if nur_a:
        erg.append(("rechner", [name(p) for p in nur_a]))
    if nur_b:
        erg.append(("reader", [name(p) for p in nur_b]))
    if not nur_a and not nur_b and x != y:
        erg.append(("reihenfolge", []))
    return erg


# ------------------------------------------------------------------------------- Abgleich ausführen (core/sync)
def abgleich_vergleichen(bib, reader, basis, vorhanden, umbenannt=None):
    """Für core/sync.vergleichen: ([(name, zustand)], neue Basis oder None). Kaputte collection.lua = nichts tun.
    umbenannt {Reader-Pfad: neuer Pfad} (seit 2.6-beta2): Bücher, die nur auf dem Rechner umbenannt sind, gelten
    in den Sammlungen des Readers schon unter dem neuen Pfad (sonst sähe jede Sammlung mit ihnen geändert aus)."""
    try:
        geraet = lua_lesen(reader)
        if umbenannt:
            for s in geraet:
                for e in s["eintraege"]:
                    if e.get("rel") in umbenannt:
                        e["rel"] = umbenannt[e["rel"]]
            vorhanden = {umbenannt.get(r, r) for r in vorhanden}

            def k(x):                                 # "rel" oder "rel#toc#n" (Geschichte)
                rel, sep, rest = str(x).partition("#")
                return umbenannt.get(rel, rel) + sep + rest if rel in umbenannt else x
            basis = {n: [k(x) for x in liste] if isinstance(liste, list) else liste
                     for n, liste in (basis or {}).items()} if isinstance(basis, dict) else basis
            erg, __ = vergleichen(laden(bib), geraet, basis, vorhanden)
            return erg, None                          # umgehängte Basis nicht speichern (Reader hat die alten Pfade)
        return vergleichen(laden(bib), geraet, basis, vorhanden)
    except Exception:
        return [], None


def _cover_kopieren(s, von, nach):
    import shutil
    c = (s.get("meta") or {}).get("cover")
    if c and (Path(von) / c).is_file() and not (Path(nach) / c).is_file():
        Path(nach).mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(von) / c, Path(nach) / c)


def abgleich_ausfuehren(bib, reader, name, aktion, vorhanden, sicherung=None):
    """Eine Sammlung abgleichen; Rückgabe der neue Basis-Eintrag (Dateiliste) oder None (weg)."""
    rechner, geraet = laden(bib), lua_lesen(reader)
    a, b = finden(rechner, name), finden(geraet, name)
    if aktion == "zum_reader" and a is not None:
        _cover_kopieren(a, cover_ordner("bibliothek", bib), cover_ordner("reader", reader))
        lua_schreiben(reader, [a], [name], (), sicherung)
        return dateien(a, vorhanden)
    if aktion == "zum_rechner" and b is not None:
        _cover_kopieren(b, cover_ordner("reader", reader), cover_ordner("bibliothek", bib))
        neu_s = uebernehmen_vom_reader(a, b, vorhanden)
        rechner = [neu_s if s is a else s for s in rechner] if a is not None else rechner + [neu_s]
        speichern(bib, rechner)
        return dateien(b, vorhanden)
    if aktion == "loeschen_reader":
        lua_schreiben(reader, [], [], [name], sicherung)
        return None
    if aktion == "loeschen_rechner":
        speichern(bib, [s for s in rechner if s["name"] != name])
        return None
    return dateien(a, vorhanden) if a is not None else dateien(b, vorhanden)


# ------------------------------------------------------------------------------- Bücher ersetzen (Duplikate)
def umhaengen(ordner, ersatz, sicherung=None):
    """Einträge der Sammlungen von gelöschten Büchern auf die behaltene Fassung umstellen: ersatz {alt_rel: neu_rel}
    (neu_rel None = Eintrag entfernen). Ein Buch, das danach doppelt in einer Sammlung stünde, bleibt einmal.
    Rückgabe: Zahl der geänderten Einträge."""
    if not ersatz or ort(ordner)[0] is None:
        return 0
    sammlungen = laden(ordner)
    n, geaendert = 0, []
    for s in sammlungen:
        neu_e, gesehen, anders = [], set(), False
        for e in s["eintraege"]:
            if e.get("rel") in ersatz:
                anders = True
                n += 1
                if ersatz[e["rel"]] is None:
                    continue
                e = dict(e, rel=ersatz[e["rel"]])
            k = schluessel(e)
            if k and k in gesehen:
                anders = True
                continue
            if k:
                gesehen.add(k)
            neu_e.append(e)
        if anders:
            s["eintraege"] = neu_e
            geaendert.append(s["name"])
    if geaendert:
        speichern(ordner, sammlungen, geaendert, (), sicherung)
    return n
