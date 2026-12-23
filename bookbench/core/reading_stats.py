# -*- coding: utf-8 -*-
"""
reading_stats.py - Lesestatistik auswerten (seit 2.6-beta1): Lesezeit, Seiten, Tempo und fertige Bücher je Tag,
Monat und Jahr aus KOReaders Lesestatistik (<KOReader-Ordner>/settings/statistics.sqlite3), nur lesend.
Der Lesestand je Buch steckt in core/reading.py; hier geht es um den Verlauf über die Zeit.

  aus_db(db)                 Statistik aus statistics.sqlite3 (Tabelle page_stat_data: jede gelesene Seite mit
                             Startzeit und Dauer), zusammengefasst je Tag und Buch
  vom_reader(wurzel)         dasselbe für den KOReader-Ordner eines E-Readers
  merken(bib, stat, reader)  in library.json ablegen ("lesestatistik"), damit die Bibliothek auf dem Rechner sie
                             auch ohne Reader zeigt (beim Anstecken, ui/device_sync.lesestand_holen)
  laden(ordner)              Statistik zum geöffneten Ordner oder None (Reader: frisch; Bibliothek: gemerkt)

  Statistik.tage             [(datum "JJJJ-MM-TT", schluessel, sekunden, seiten)]
  Statistik.buecher          {schluessel: {"titel", "autor", "md5", "seiten"}}; schluessel = md5, sonst "id<n>"
  zeitraeume(stat, fertige, dazu)  wählbare Zeiträume [(kennung, text)]: "30t", "12m", "jahr:2026", …, "alle",
                             dazu ein gerade gewählter Monat "monat:2026-11" (seit 2.8-beta4)
  balken(stat, zeitraum, fertige)   [Balken] des Zeitraums (Tage bei "30t"/Monat, Monate, bei "alle" Jahre)
  nachbar(zeitraum, schritt) voriger/nächster Monat bzw. Jahr ("monat:…", "jahr:…") oder None
  drunter(balken)            Zeitraum eine Stufe feiner (Jahr → seine Monate, Monat → seine Tage) oder None
  auswahl(stat, von, bis)    Tage im Bereich [von, bis) (Datumstexte), für Kennzahlen und Tabelle
  kennzahlen(tage, fertige, von, bis)  dict: zeit, seiten, tage, tempo, je_tag, serie, serie_jetzt, fertig, buecher
  je_buch(tage)              {schluessel: {"zeit", "seiten", "tage", "erster", "letzter"}}

Seiten sind KOReaders Seiten (hängen von Schrift und Rändern ab), gezählt wird jede Seite einmal je Tag und Buch.
Fertige Bücher kommen aus dem Lesestand (summary.modified bei Status „fertig“, core/reading), nicht aus der
Statistik: als Liste [(datum, buchschluessel)] von der Oberfläche übergeben.
Tage nach der Ortszeit des Rechners (wie KOReader, der mit 'localtime' rechnet).
"""
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from bookbench.i18n import N_, _

ART_TEXT = {"zeit": N_("Reading time"), "seiten": N_("Pages"), "fertig": N_("Books finished"),
            "tempo": N_("Pages per hour")}
ARTEN = tuple(ART_TEXT)
WOCHENTAGE = (N_("Mon"), N_("Tue"), N_("Wed"), N_("Thu"), N_("Fri"), N_("Sat"), N_("Sun"))
MONATE = (N_("Jan"), N_("Feb"), N_("Mar"), N_("Apr"), N_("May"), N_("Jun"), N_("Jul"), N_("Aug"), N_("Sep"),
          N_("Oct"), N_("Nov"), N_("Dec"))


@dataclass
class Statistik:
    tage: list = field(default_factory=list)
    buecher: dict = field(default_factory=dict)
    stand: str = ""                  # bei gemerkter Statistik: wann und von welchem Reader
    reader: str = ""

    def leer(self):
        return not self.tage


@dataclass
class Balken:
    kennung: str                     # "2026-11-05", "2026-11" oder "2026"
    text: str                        # Beschriftung unter dem Balken
    von: str                         # Datumsbereich [von, bis)
    bis: str
    zeit: int = 0
    seiten: int = 0
    fertig: int = 0

    def wert(self, art):
        if art == "tempo":
            return self.seiten * 3600 / self.zeit if self.zeit >= 60 else 0
        return getattr(self, art)


# ---------------------------------------------------------------- Einlesen
def aus_db(db):
    """Statistik aus statistics.sqlite3 (nur lesend; ohne Datei oder Tabellen leer)."""
    stat = Statistik()
    if not db or not Path(db).is_file():
        return stat
    try:
        con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro&immutable=1", uri=True)
    except sqlite3.Error:
        return stat
    try:
        spalten = {r[1] for r in con.execute("PRAGMA table_info(book)")}
        if not spalten or not {r[1] for r in con.execute("PRAGMA table_info(page_stat_data)")}:
            return stat
        wahl = [s for s in ("id", "title", "authors", "md5", "pages") if s in spalten]
        schluessel = {}
        for r in con.execute(f"SELECT {', '.join(wahl)} FROM book"):
            z = dict(zip(wahl, r))
            k = str(z.get("md5") or "") or f"id{z.get('id')}"
            schluessel[z.get("id")] = k
            stat.buecher[k] = {"titel": str(z.get("title") or ""),
                               "autor": str(z.get("authors") or "").replace("\n", ", "),
                               "md5": str(z.get("md5") or ""), "seiten": int(z.get("pages") or 0)}
        for id_buch, tag, sek, seiten in con.execute(
                "SELECT id_book, date(start_time, 'unixepoch', 'localtime'), SUM(duration), COUNT(DISTINCT page) "
                "FROM page_stat_data WHERE start_time > 0 GROUP BY id_book, 2 ORDER BY 2"):
            if not tag or id_buch not in schluessel or not sek:
                continue
            stat.tage.append((str(tag), schluessel[id_buch], int(sek), int(seiten or 0)))
    except sqlite3.Error:
        pass
    finally:
        con.close()
    benutzt = {t[1] for t in stat.tage}
    stat.buecher = {k: v for k, v in stat.buecher.items() if k in benutzt}
    return stat


def vom_reader(wurzel):
    from bookbench.core import reading
    return aus_db(reading._db(wurzel))


def als_daten(stat):
    return {"stand": stat.stand, "reader": stat.reader, "tage": [list(t) for t in stat.tage],
            "buecher": stat.buecher}


def aus_daten(d):
    if not isinstance(d, dict):
        return None
    tage = [(str(t[0]), str(t[1]), int(t[2]), int(t[3])) for t in d.get("tage") or []
            if isinstance(t, (list, tuple)) and len(t) == 4]
    return Statistik(tage=tage, buecher=dict(d.get("buecher") or {}), stand=str(d.get("stand") or ""),
                     reader=str(d.get("reader") or ""))


def merken(bib, stat, reader=""):
    """In library.json ablegen. Eine leere Statistik ersetzt keine gemerkte (Reader ohne Statistik-Plugin)."""
    from bookbench.core import book_import as bi
    gemerkt = []

    def aendern(daten):
        if stat.leer() and (daten.get("lesestatistik") or {}).get("tage"):
            gemerkt.append(aus_daten(daten["lesestatistik"]))
            return False
        stat.stand, stat.reader = time.strftime("%Y-%m-%d %H:%M"), reader
        daten["lesestatistik"] = als_daten(stat)
    bi.bibliothek_aendern(bib, aendern)
    return gemerkt[0] if gemerkt else stat


def laden(ordner):
    """Statistik zum geöffneten Ordner: auf einem Reader frisch, in einer Bibliothek der beim Anstecken gemerkte
    Stand, sonst None (Bookbench weiß nichts über das Lesen)."""
    from bookbench.core import book_import as bi
    from bookbench.core import reading
    if not ordner:
        return None
    wurzel = reading._wurzel(ordner)
    if wurzel is not None:
        return vom_reader(wurzel)
    if bi.ist_bibliothek(ordner):
        return aus_daten(bi.bibliothek_lesen(ordner).get("lesestatistik"))
    return None


# ---------------------------------------------------------------- Auswertung
def _monat_bis(jahr, monat):
    return f"{jahr + 1}-01-01" if monat == 12 else f"{jahr}-{monat + 1:02d}-01"


def jahre(stat, fertige=()):
    js = {t[0][:4] for t in stat.tage} | {d[:4] for d, __ in fertige if d}
    return sorted(js)


def monat_text(kennung):
    """"2026-11" -> "Nov 2026"."""
    j, m = kennung.split("-")[:2]
    return f"{_(MONATE[int(m) - 1])} {j}"


def zeitraeume(stat, fertige=(), dazu=""):
    """[(kennung, text)]: letzte 30 Tage, letzte 12 Monate, ein gewählter Monat, die Jahre (neueste zuerst), alle."""
    erg = [("30t", _("Last 30 days")), ("12m", _("Last 12 months"))]
    if dazu.startswith("monat:"):
        erg.append((dazu, monat_text(dazu[6:])))
    erg += [(f"jahr:{j}", j) for j in reversed(jahre(stat, fertige))]
    erg.append(("alle", _("All years")))
    return erg


def balken(stat, zeitraum, fertige=(), heute=None):
    """Balken des Zeitraums: 12 Monate bis heute, die 12 Monate eines Jahres oder je Jahr (bei "alle")."""
    heute = heute or date.today()
    if zeitraum == "30t" or zeitraum.startswith("monat:"):
        if zeitraum == "30t":
            tage = [heute - timedelta(days=i) for i in range(29, -1, -1)]
        else:
            j, m = (int(x) for x in zeitraum[6:].split("-"))
            erster = date(j, m, 1)
            tage = [erster + timedelta(days=i) for i in range((date.fromisoformat(_monat_bis(j, m)) - erster).days)]
        liste = [Balken(d.isoformat(), str(d.day), d.isoformat(), (d + timedelta(days=1)).isoformat()) for d in tage]
    elif zeitraum == "alle":
        js = jahre(stat, fertige) or [str(heute.year)]
        liste = [Balken(j, j, f"{j}-01-01", f"{int(j) + 1}-01-01") for j in
                 (str(x) for x in range(int(js[0]), int(js[-1]) + 1))]
    else:
        if zeitraum.startswith("jahr:"):
            j = int(zeitraum[5:])
            monate = [(j, m) for m in range(1, 13)]
        else:
            monate = []
            j, m = heute.year, heute.month
            for __ in range(12):
                monate.insert(0, (j, m))
                j, m = (j - 1, 12) if m == 1 else (j, m - 1)
        liste = []
        for j, m in monate:
            text = _(MONATE[m - 1]) + ("" if zeitraum != "12m" or m != 1 and (j, m) != monate[0] else f" {j % 100:02d}")
            liste.append(Balken(f"{j}-{m:02d}", text, f"{j}-{m:02d}-01", _monat_bis(j, m)))
    for t in stat.tage:
        for b in liste:
            if b.von <= t[0] < b.bis:
                b.zeit += t[2]
                b.seiten += t[3]
                break
    for d, __ in fertige:
        for b in liste:
            if d and b.von <= d < b.bis:
                b.fertig += 1
                break
    return liste


def grenzen(zeitraum, heute=None):
    """(von, bis) des ganzen Zeitraums als Datumstexte; bis ausschließlich."""
    heute = heute or date.today()
    if zeitraum == "alle":
        return "0000-00-00", "9999-99-99"
    if zeitraum == "30t":
        return (heute - timedelta(days=29)).isoformat(), (heute + timedelta(days=1)).isoformat()
    if zeitraum.startswith("monat:"):
        j, m = (int(x) for x in zeitraum[6:].split("-"))
        return f"{j}-{m:02d}-01", _monat_bis(j, m)
    if zeitraum.startswith("jahr:"):
        j = int(zeitraum[5:])
        return f"{j}-01-01", f"{j + 1}-01-01"
    j, m = heute.year - 1, heute.month
    j, m = (j + 1, 1) if m == 12 else (j, m + 1)
    return f"{j}-{m:02d}-01", _monat_bis(heute.year, heute.month)


def nachbar(zeitraum, schritt):
    """Voriger (schritt -1) oder nächster (+1) Monat bzw. Jahr; None bei anderen Zeiträumen."""
    if zeitraum.startswith("jahr:"):
        return f"jahr:{int(zeitraum[5:]) + schritt}"
    if zeitraum.startswith("monat:"):
        j, m = (int(x) for x in zeitraum[6:].split("-"))
        m += schritt
        j, m = (j - 1, 12) if m < 1 else (j + 1, 1) if m > 12 else (j, m)
        return f"monat:{j}-{m:02d}"
    return None


def drunter(b):
    """Zeitraum eine Stufe feiner zum Balken: Jahr -> "jahr:J", Monat -> "monat:J-M", Tag -> None."""
    if len(b.kennung) == 4:
        return f"jahr:{b.kennung}"
    if len(b.kennung) == 7:
        return f"monat:{b.kennung}"
    return None


def auswahl(stat, von, bis):
    return [t for t in stat.tage if von <= t[0] < bis]


def _serien(tage_set):
    """(längste, aktuelle) Folge von Lesetagen am Stück; aktuell = bis heute oder gestern."""
    if not tage_set:
        return 0, 0
    ds = sorted(date.fromisoformat(d) for d in tage_set)
    laengste = lauf = 1
    for a, b in zip(ds, ds[1:]):
        lauf = lauf + 1 if (b - a).days == 1 else 1
        laengste = max(laengste, lauf)
    jetzt = 0
    tag = date.today()
    if ds[-1] < tag - timedelta(days=1):
        return laengste, 0
    s = set(ds)
    tag = ds[-1]
    while tag in s:
        jetzt += 1
        tag -= timedelta(days=1)
    return laengste, jetzt


def kennzahlen(tage, fertige=(), von="", bis="", alle_tage=None):
    """Kennzahlen für die gewählten Tage. serie_jetzt nur aus allen Tagen (alle_tage), unabhängig vom Zeitraum."""
    zeit = sum(t[2] for t in tage)
    seiten = sum(t[3] for t in tage)
    lesetage = {t[0] for t in tage}
    laengste, __ = _serien(lesetage)
    __, jetzt = _serien({t[0] for t in (alle_tage if alle_tage is not None else tage)})
    fertig = sum(1 for d, __ in fertige if d and (not von or von <= d < bis))
    return {"zeit": zeit, "seiten": seiten, "tage": len(lesetage),
            "tempo": seiten * 3600 / zeit if zeit >= 60 else 0,
            "je_tag": zeit / len(lesetage) if lesetage else 0,
            "serie": laengste, "serie_jetzt": jetzt, "fertig": fertig, "buecher": len({t[1] for t in tage})}


def je_buch(tage):
    erg = {}
    for d, k, sek, seiten in tage:
        e = erg.setdefault(k, {"zeit": 0, "seiten": 0, "tage": 0, "erster": d, "letzter": d})
        e["zeit"] += sek
        e["seiten"] += seiten
        e["tage"] += 1
        e["erster"] = min(e["erster"], d)
        e["letzter"] = max(e["letzter"], d)
    return erg


def tempo(zeit, seiten):
    return seiten * 3600 / zeit if zeit >= 60 else 0


def restzeit(lesen, tempo_buch, tempo_alle=0):
    """Geschätzte Restzeit in Sekunden für ein angefangenes Buch (Lesestand mit prozent und seiten) beim Tempo des
    Buchs (sonst dem allgemeinen) - oder 0, wenn es nichts zu schätzen gibt."""
    if not lesen or lesen.get("status") != "reading":
        return 0
    t = tempo_buch or tempo_alle
    seiten, prozent = lesen.get("seiten") or 0, lesen.get("prozent")
    if not t or not seiten or prozent is None:
        return 0
    return int(seiten * (100 - prozent) / 100 / t * 3600)


def zahl_text(art, wert, achse=False, kurz=False):
    """Wert einer Art für Achse und Tooltip; an der Achse volle Stunden kurz („2 h“ statt „2 h 0 min“).
    kurz (Achse, schmale Balken; seit 2.8-beta4): ab einer Stunde „1:57 h“ statt „1 h 57 min“."""
    from bookbench.core import reading
    if art == "zeit" and (achse or kurz) and wert >= 3600:
        h, m = divmod(int(wert) // 60, 60)
        return _("{h} h").format(h=h) if m == 0 else _("{h}:{m} h").format(h=h, m=f"{m:02d}")
    if art == "zeit":
        return reading.zeit_text(wert) or "0"
    if art == "tempo":
        return f"{wert:.0f}"
    return str(int(wert))
