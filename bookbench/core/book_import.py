# -*- coding: utf-8 -*-
"""
book_import.py - Bücher in die Bibliothek holen (seit 2.1), ohne Oberfläche.

Ablauf: dateien_sammeln() → planen() (je Datei ein Eintrag mit Zielpfad nach dem Ordnerschema und einem
gefundenen Duplikat) → der Nutzer prüft in ui/import_window.py Metadaten und Aktion → ausfuehren().

Duplikate werden in dieser Reihenfolge gesucht: Calibre-UUID, ISBN, Titel+Autor (ohne Groß/Klein,
Satzzeichen und führendes "The/Der/Die/Das"). Aktionen je Eintrag:
  neu            in den Ordner nach Schema kopieren
  ueberspringen  nichts tun
  ersetzen       die vorhandene Datei überschreiben, AN IHREM PFAD (KOReaders .sdr hängt am Dateinamen;
                 so bleiben Lesestand und Markierungen erhalten), vorher Sicherung
  beide          als weiteres Buch neben das vorhandene (" (2)" am Namen, falls der Pfad belegt ist)

Die Bibliothek bekommt einen Ordner .bookbench/ mit library.json (Ordnerschema, zugehöriger E-Reader).
Der liegt bewusst IM Bibliotheksordner: zieht der Ordner um oder liegt er in einem Sync-Ordner (Windows
und Linux), kommt beides mit. Reine Daten (JSON), nichts Ausführbares.

  bibliothek_lesen(wurzel) / bibliothek_schreiben(wurzel, daten) / bibliothek_aendern(wurzel, aendern)
  dateien_sammeln(quellen, kindle)    .epub/.kepub/.pdf aus Dateien und Ordnern (kindle=True: auch .azw3/.azw/.mobi,
                                      seit 3.2-beta3 nur beim Hinzufügen - sie werden in planen() umgewandelt,
                                      core/convert; ihr Original landet beim Ausführen im Ordner „Originale“)
  lesen(pfad)                         Buch nur mit Metadaten (schnell, ohne Inhaltsverzeichnis)
  duplikat(buch, vorhandene)          (Buch, Grund) oder (None, "")
  planen(dateien, vorhandene, wurzel, vorlage)   [Eintrag]
  ausfuehren(eintraege, wurzel, sicherungsordner, anzahl, fortschritt)   (fertig [rel], fehler [(name, text)])
  vom_reader(reader, ziel, fortschritt)          Erstbefüllung: alle Bücher mit gleicher Struktur kopieren
"""
import os
import re
import shutil
import time
import zipfile
from pathlib import Path

from bookbench.core import blurbs
from bookbench.core import convert as kconv
from bookbench.core import files
from bookbench.core import folder_scheme as fs
from bookbench.core import library as kd
from bookbench.core import metadata
from bookbench.core import pdf_book
from bookbench.core import toc_fix as tocfix
from bookbench.core import toc_report as tocreport
from bookbench.i18n import _

ORDNER = ".bookbench"
DATEI = "library.json"
ENDUNGEN = (".epub", ".kepub", ".pdf")              # .pdf seit 3.2-beta2 (Import, Abgleich, Erstbefüllung)
AKTIONEN = ("neu", "ueberspringen", "ersetzen", "beide")


# ------------------------------------------------------------------------------- Bibliotheksordner
def bibliothek_lesen(wurzel, streng=False):
    """Inhalt von .bookbench/library.json ({} ohne). Nur zum Anzeigen; wer danach schreibt, nimmt
    bibliothek_aendern. streng: OSError, wenn die Datei da, aber nicht lesbar ist (sonst {})."""
    try:
        return files.json_lesen(Path(wurzel) / ORDNER / DATEI, 4 if streng else 2)
    except OSError as e:
        if streng:
            raise OSError(_("{datei} could not be read: {fehler}").format(datei=DATEI, fehler=e)) from e
        return {}


def bibliothek_schreiben(wurzel, daten):
    files.json_schreiben(Path(wurzel) / ORDNER / DATEI, daten, indent=2, alt=True)


def bibliothek_aendern(wurzel, aendern):
    """library.json lesen, aendern(daten) und zurückschreiben - unter einer Sperre (seit 3.2-beta4: der Lesestand
    kommt aus einem Hilfsthread, während die Oberfläche Sammlungen speichert). Ist die Datei gerade nicht lesbar,
    gibt es einen OSError und nichts wird geschrieben (Befund: sonst galten alle Sammlungen als leer und waren weg).
    aendern gibt False zurück, wenn es nichts zu schreiben gibt. Rückgabe: die Daten."""
    with files.SPERRE:
        daten = bibliothek_lesen(wurzel, streng=True)
        if aendern(daten) is not False:
            bibliothek_schreiben(wurzel, daten)
        return daten


def ist_bibliothek(wurzel):
    return (Path(wurzel) / ORDNER / DATEI).is_file()


def schema(wurzel, standard=fs.STANDARD):
    return bibliothek_lesen(wurzel).get("ordnerschema") or standard


# ------------------------------------------------------------------------------- Einlesen
def _ist_buch(p, kindle=False):
    n = p.name.lower()
    endungen = ENDUNGEN + kconv.ENDUNGEN if kindle else ENDUNGEN
    return n.endswith(endungen) and not n.startswith("._")          # ._x.epub: macOS-Schattendatei


def _walk_fehler(streng):
    """onerror für os.walk: streng (Abgleich, seit 3.2-beta4) → Abbruch mit dem Fehler, sonst übergehen wie bisher.
    Ein unlesbarer Ordner darf beim Abgleich nie „alle Bücher darin gelöscht“ bedeuten."""
    if not streng:
        return None

    def fehler(e):
        raise e
    return fehler


def dateien_sammeln(quellen, kindle=False, streng=False):
    """Alle Bücher aus Dateien und (rekursiv) Ordnern, ohne Doppelte, ohne versteckte Ordner und .sdr.
    kindle=True (nur beim Hinzufügen): auch AZW3/AZW/MOBI - nie beim Abgleich, sonst gingen die Originale mit.
    streng=True (Abgleich): nicht lesbare Ordner werfen OSError, statt still zu fehlen."""
    erg, gesehen = [], set()
    for q in quellen:
        q = Path(q)
        if q.is_dir():
            kand = []
            for ordner, unter, dateien in os.walk(q, onerror=_walk_fehler(streng)):
                unter[:] = sorted(u for u in unter if not u.startswith(".") and not u.endswith(".sdr"))
                kand += [Path(ordner, d) for d in sorted(dateien)]
        elif streng and not pdf_book._da(q):          # Bibliothek/Quelle weg: kein leerer Bestand
            raise FileNotFoundError(str(q))
        else:
            kand = [q]
        for p in kand:
            if (pdf_book._da(p) if streng else p.is_file()) and _ist_buch(p, kindle):
                r = p.resolve()
                if r not in gesehen:
                    gesehen.add(r)
                    erg.append(p)
    return erg


def lesen(pfad):
    """Buch nur mit den Metadaten (für Prüfliste und Duplikate); Fehler in buch.fehler."""
    if pdf_book.ist_pdf(pfad):                      # seit 3.2-beta2: wie in der Bibliothek (virtuelles OPF)
        return kd._pdf_roh(kd.Buch(pfad))
    b = kd.Buch(pfad)
    try:
        with zipfile.ZipFile(pfad) as z:
            b.opf_pfad, opf = blurbs.read_opf(z)
            b.titel, b.autor, __, __ = blurbs.book_info(opf)
            b.verlag, b.isbn, b.sprache = blurbs.book_extra(opf)
            b.titel = b.titel or b.pfad.stem
            b.reihe, b.nummer = tocreport.reihe_aus_opf(opf)
            if b.nummer.endswith(".0"):
                b.nummer = b.nummer[:-2]
            b.reihe_datei = (b.reihe, b.nummer)
            b.meta = metadata.lesen(opf)
            b.meta_defs = metadata.definitionen(opf)
            b.uuid = kd.opf_uuid(opf)
    except Exception as e:
        b.fehler = str(e) or e.__class__.__name__
    return b


def _norm(s):
    s = (s or "").casefold()
    s = re.sub(r"^(the|a|an|der|die|das|ein|eine)\s+", "", s.strip())
    return re.sub(r"[\W_]+", "", s)


def _autor(b):
    a = (b.meta or {}).get("autoren") or b.autor or ""
    return _norm(a.split("&")[0])


def _aehnlich(t1, t2):
    """Normierte Titel gleich, einer im anderen enthalten oder sehr ähnlich (Tippfehler, Untertitel)."""
    import difflib
    if not t1 or not t2:
        return True                                   # ohne Titel entscheidet die Kennung allein
    if t1 == t2 or min(len(t1), len(t2)) >= 4 and (t1 in t2 or t2 in t1):
        return True
    return difflib.SequenceMatcher(None, t1, t2).ratio() >= 0.75


def duplikat(b, vorhandene, werte=None):
    """(vorhandenes Buch, Grund "uuid"/"isbn"/"titel") oder (None, "").
    Calibre-ID und ISBN zählen seit 2.8-beta4 nur bei ähnlichem Titel: manche Verlage geben vielen Büchern dieselbe
    UUID bzw. ISBN mit (Befund: völlig verschiedene Titel als Duplikat). werte: in der Prüfliste geänderte Angaben
    (titel, autoren, isbn) statt der aus der Datei."""
    werte = werte or {}
    titel, isbn = werte.get("titel", b.titel), werte.get("isbn", b.isbn)
    t = _norm(titel)
    if b.uuid:
        for v in vorhandene:
            if v.uuid and v.uuid == b.uuid and _aehnlich(t, _norm(v.titel)):
                return v, "uuid"
    if isbn:
        for v in vorhandene:
            if v.isbn and v.isbn == isbn and _aehnlich(t, _norm(v.titel)):
                return v, "isbn"
    a = _norm(werte["autoren"].split("&")[0]) if werte.get("autoren") else _autor(b)
    if t:
        for v in vorhandene:
            if _norm(v.titel) == t and _autor(v) == a:
                return v, "titel"
    return None, ""


class Eintrag:
    """Ein Buch auf dem Weg in die Bibliothek."""

    def __init__(self, quelle, buch):
        self.quelle = Path(quelle)
        self.buch = buch
        self.aenderung = {}          # {feld: text} in der Prüfliste geändert (Felder wie Buch.meta)
        self.ziel = ""               # relativer Pfad nach Schema (für neu/beide)
        self.duplikat = None         # vorhandenes Buch (oder Eintrag derselben Liste: .quelle)
        self.grund = ""              # uuid / isbn / titel / liste
        self.aktion = "neu"
        self.ergebnis = ""           # relativer Pfad nach dem Ausführen
        self.original = None         # AZW3/MOBI, aus dem quelle (EPUB in einem Arbeitsordner) entstand (3.2-beta3)
        self.arbeit = None           # dieser Arbeitsordner; aufraeumen() löscht ihn (seit 3.2-beta4)

    def aufraeumen(self):
        if self.arbeit is not None:
            shutil.rmtree(self.arbeit, ignore_errors=True)
            self.arbeit = None

    def anderes_format(self):
        """Ist das vorhandene Buch ein PDF und dieses nicht (oder umgekehrt)? Dann geht Ersetzen nicht: das PDF
        läge sonst unter dem Namen des EPUBs."""
        return self.duplikat is not None and pdf_book.ist_pdf(self.quelle) != pdf_book.ist_pdf(self.duplikat.pfad)

    def werte(self):
        """Metadaten mit den Änderungen aus der Prüfliste (für Schema und Anzeige)."""
        m = dict(self.buch.meta or {})
        m.setdefault("titel", self.buch.titel)
        m.setdefault("autoren", self.buch.autor)
        m.setdefault("reihe", self.buch.reihe)
        m.setdefault("nummer", self.buch.nummer)
        m.update(self.aenderung)
        return m

    def schema_buch(self):
        """Stellvertreter fürs Ordnerschema (folder_scheme.werte liest meta und pfad)."""
        b = kd.Buch(self.quelle)
        b.meta = self.werte()
        return b


def ziel_berechnen(e, vorlage):
    e.ziel = fs.ziel(vorlage, e.schema_buch(), fs.endung(e.quelle))
    return e.ziel


def planen(dateien, vorhandene, wurzel, vorlage):
    """Je Datei ein Eintrag; Duplikate gegen die Bibliothek und innerhalb der Liste (zweites Vorkommen
    = überspringen). Unlesbare Dateien: aktion "ueberspringen", buch.fehler gesetzt."""
    eintraege = []
    wurzel = Path(wurzel).resolve()
    for d in dateien:
        original = arbeit = None
        if kconv.ist_kindle(d):                       # seit 3.2-beta3: erst umwandeln, dann wie ein EPUB
            original = Path(d)
            arbeit = kconv.temp_ordner()
            try:
                d = kconv.umwandeln(original, arbeit)
            except Exception as ex:                   # DRM, KFX, kaputt: mit Grund in der Liste
                shutil.rmtree(arbeit, ignore_errors=True)
                b = kd.Buch(original)
                b.titel = original.stem
                b.fehler = str(ex) or ex.__class__.__name__
                e = Eintrag(original, b)
                e.original, e.aktion = original, "ueberspringen"
                eintraege.append(e)
                continue
        b = lesen(d)
        e = Eintrag(d, b)
        e.original, e.arbeit = original, arbeit
        if b.fehler:
            e.aktion = "ueberspringen"
            eintraege.append(e)
            continue
        try:                                          # liegt schon in der Bibliothek: nichts zu tun
            Path(original or d).resolve().relative_to(wurzel)
            e.duplikat = next((v for v in vorhandene if Path(v.pfad).resolve() == Path(d).resolve()), None)
            e.grund, e.aktion = "selbst", "ueberspringen"
        except ValueError:
            v, grund = duplikat(b, vorhandene)
            if v is None:
                w, grund = duplikat(b, [x.buch for x in eintraege if not x.buch.fehler])
                if w is not None:
                    v, grund = w, "liste"
            if v is not None:
                e.duplikat, e.grund, e.aktion = v, grund, "ueberspringen"
        ziel_berechnen(e, vorlage)
        eintraege.append(e)
    return eintraege


# ------------------------------------------------------------------------------- Ausführen
def _schreiben(quelle, ziel, e):
    """Quelle nach ziel kopieren; mit Änderungen aus der Prüfliste wird das OPF dabei neu geschrieben. Ein PDF
    (seit 3.2-beta2) wird kopiert samt seinen Buchdaten aus dem .sdr daneben, Änderungen dann wie beim Speichern."""
    ziel.parent.mkdir(parents=True, exist_ok=True)
    alt = e.buch.meta or {}
    reihe_alt = (alt.get("reihe", e.buch.reihe), alt.get("nummer", e.buch.nummer))
    neu = {k: v for k, v in e.aenderung.items() if k not in ("reihe", "nummer") and v != alt.get(k, "")}
    reihe = (e.aenderung.get("reihe", reihe_alt[0]), e.aenderung.get("nummer", reihe_alt[1]))
    if pdf_book.ist_pdf(quelle):
        files.kopieren(quelle, ziel)
        if pdf_book.buchdaten(quelle):          # sonst bleiben beim Ersetzen Reihe, ISBN, Cover des vorhandenen
            pdf_book.buchdaten_kopieren(quelle, ziel)
        if neu or reihe != reihe_alt:
            opf, __ = pdf_book.opf_lesen(ziel)
            neu_opf = metadata.schreiben(opf, metadata.lesen(opf), neu, {}) if neu else opf
            if neu_opf is not None and reihe != reihe_alt:
                neu_opf = kd.opf_mit_reihe(neu_opf, *reihe)
            if neu_opf is None:
                raise ValueError(_("the metadata file has an unusual format"))
            pdf_book.speichern(ziel, neu_opf)
        return
    if neu or reihe != reihe_alt:
        with zipfile.ZipFile(quelle) as z:
            opf_pfad, opf = blurbs.read_opf(z)
        neu_opf = metadata.schreiben(opf, alt, neu, {}) if neu else opf
        if neu_opf is not None and reihe != reihe_alt:
            neu_opf = kd.opf_mit_reihe(neu_opf, *reihe)
        if neu_opf is None:
            raise ValueError(_("the metadata file has an unusual format"))
        tmp = ziel.with_name(ziel.name + ".tmp")
        tocfix.write_copy(Path(quelle), tmp, {opf_pfad: neu_opf})
        os.replace(tmp, ziel)
    else:
        files.kopieren(quelle, ziel)


def ausfuehren(eintraege, wurzel, sicherungsordner, anzahl=5, fortschritt=None):
    """Führt die Aktionen aus. Rückgabe (fertig: [relativer Pfad], fehler: [(Dateiname, Text)])."""
    wurzel = Path(wurzel)
    fertig, fehler, belegt = [], [], set()
    zu_tun = [e for e in eintraege if e.aktion in ("neu", "beide", "ersetzen") and not e.buch.fehler]
    for i, e in enumerate(zu_tun, 1):
        if fortschritt:
            fortschritt(i, len(zu_tun), e)
        try:
            if e.aktion == "ersetzen":
                if e.duplikat is None or e.grund in ("liste", "selbst"):
                    raise ValueError(_("nothing to replace"))
                if e.anderes_format():
                    raise ValueError(_("the existing book has a different format; keep both instead"))
                ziel = Path(e.duplikat.pfad)
                if ziel.exists():
                    kd.sicherung_buch(ziel, sicherungsordner, anzahl)
            else:
                rel = fs.frei(wurzel, e.ziel or fs.ziel(fs.STANDARD, e.schema_buch()), belegt)
                belegt.add(rel)
                ziel = wurzel / rel
            _schreiben(e.quelle, ziel, e)
            try:
                e.ergebnis = ziel.relative_to(wurzel).as_posix()
            except ValueError:
                e.ergebnis = str(ziel)
            if e.original is not None:                # Original aufheben (Nutzer: „sollten erhalten bleiben“)
                oz = kconv.original_ziel(wurzel, e.ergebnis, e.original)
                files.kopieren(e.original, oz)
            fertig.append(e.ergebnis)
            e.aufraeumen()
        except Exception as ex:
            fehler.append((e.quelle.name, str(ex) or ex.__class__.__name__))
    return fertig, fehler


# ------------------------------------------------------------------------------- Erstbefüllung
_AUSLASSEN = {".kobo", ".adds", ".kobo-images", "koreader", "system", "applications", ".Trashes", ".Spotlight-V100",
              "$RECYCLE.BIN", "System Volume Information", ".bookbench"}


def reader_buecher(reader, streng=False):
    """Bücher auf dem E-Reader (relativ, "/"), ohne Systemordner, KOReader-Ordner und .sdr.
    streng=True (Abgleich, seit 3.2-beta4): nicht lesbare Ordner, abgezogener Reader → OSError statt Lücke."""
    reader = Path(reader)
    erg = []
    if streng and not reader.is_dir():
        raise FileNotFoundError(str(reader))
    for ordner, unter, dateien in os.walk(reader, onerror=_walk_fehler(streng)):
        if Path(ordner) == reader:
            unter[:] = [u for u in unter if u not in _AUSLASSEN]
        unter[:] = sorted(u for u in unter if not u.startswith(".") and not u.endswith(".sdr"))
        for d in sorted(dateien):
            p = Path(ordner, d)
            if _ist_buch(p) and not d.endswith((".orig", ".tmp")):
                erg.append(p.relative_to(reader).as_posix())
    return erg


def _gleicher_inhalt(q, z):
    sq, sz = q.stat(), z.stat()
    if sq.st_size != sz.st_size:
        return False
    return abs(sz.st_mtime - sq.st_mtime) < 2 or files.gleich(q, z)     # FAT: 2 s Raster


def _gleiche_buchdaten(q, z):
    a, b = pdf_book.buchdaten(q), pdf_book.buchdaten(z)
    return [x.name for x in a] == [x.name for x in b] and all(files.gleich(x, y) for x, y in zip(a, b))


def vom_reader(reader, ziel, fortschritt=None, abbrechen=None, anders=None):
    """Kopiert alle Bücher vom Reader mit gleicher Ordnerstruktur nach ziel (die .sdr bleiben auf dem
    Reader; bei PDFs kommen custom_metadata.lua und ein eigenes Cover mit, seit 3.2-beta2). Was im Ziel schon liegt,
    wird übersprungen, so geht ein abgebrochener Lauf einfach weiter - und seit 3.2-beta4 nie überschrieben:
    Bücher, die dort anders sind (bearbeitete Bibliothek von früher), kommen nach anders [rel] und der Abgleich
    zeigt sie danach; vorher ersetzte der Reader sie ohne Rückfrage und ohne Sicherung.
    Rückgabe (kopiert, übersprungen, fehler [(rel, text)])."""
    reader, ziel = Path(reader), Path(ziel)
    liste = reader_buecher(reader)
    kopiert = uebersprungen = 0
    fehler = []
    anders = [] if anders is None else anders
    for i, rel in enumerate(liste, 1):
        if abbrechen and abbrechen():
            break
        if fortschritt:
            fortschritt(i, len(liste), rel)
        q, z = reader / rel, ziel / rel
        try:
            if z.exists():
                uebersprungen += 1
                if not _gleicher_inhalt(q, z):
                    anders.append(rel)
                elif pdf_book.ist_pdf(q) and not _gleiche_buchdaten(q, z):
                    if pdf_book.buchdaten(z):
                        anders.append(rel)
                    else:                           # abgebrochener Lauf: das PDF ist da, seine Buchdaten noch nicht
                        pdf_book.buchdaten_kopieren(q, z)
                continue
            files.kopieren(q, z)
            if pdf_book.ist_pdf(q):                 # Buchinfos eines PDFs liegen im .sdr (seit 3.2-beta2)
                pdf_book.buchdaten_kopieren(q, z)
            kopiert += 1
        except OSError as ex:
            fehler.append((rel, str(ex)))
    # Calibres metadata.calibre mitnehmen (seit 2.8-beta4): lpath ist relativ zum Hauptordner des Readers, die
    # Bibliothek hat dieselbe Struktur - so findet sie Reihen/Klappentexte, die nur bei Calibre stehen, weiter.
    for name in ("metadata.calibre", ".metadata.calibre"):
        q, z = reader / name, ziel / name
        if not q.is_file() or abbrechen and abbrechen():
            continue
        try:
            if not z.is_file() or z.read_bytes() != q.read_bytes():
                files.kopieren(q, z)
        except OSError as ex:
            fehler.append((name, str(ex)))
    return kopiert, uebersprungen, fehler


def koreader_uebernehmen(reader, ziel, sicherungsordner, anzahl=5, rels=None):
    """In KOReader bearbeitete Buchinfos (<Buch>.sdr/custom_metadata.lua: Titel, Autoren, Reihe/Nummer, Sprache,
    Schlagwörter) in die Kopien der Bibliothek schreiben (seit 2.8-beta4). Die .sdr bleiben auf dem Reader - ohne
    das hätte die neue Bibliothek nur die Werte aus der Datei (Befund: Reihen fehlten). Nur Felder, die von der
    Datei abweichen. Rückgabe: (geänderte Bücher, fehler [(rel, text)])."""
    from bookbench.core import metadata
    reader, ziel = Path(reader), Path(ziel)
    n, fehler = 0, []
    for rel in rels if rels is not None else reader_buecher(reader):
        if pdf_book.ist_pdf(rel):                   # PDF: custom_metadata.lua ist schon mitgekommen (vom_reader)
            continue
        w = metadata.koreader_werte(reader / rel)
        if not w or not (ziel / rel).is_file():
            continue
        b = kd.buch_laden(ziel / rel)
        if b.fehler:
            continue
        if w.get("reihe") and (w["reihe"], w.get("nummer", "")) != tuple(b.reihe_datei):
            b.reihe_neu = (w["reihe"], w.get("nummer", ""))
        meta = {f: v for f, v in w.items() if f not in ("reihe", "nummer") and f in b.meta
                and not metadata.gleich(f, b.meta.get(f, ""), v)}
        if meta:
            b.meta_neu = meta
        if b.reihe_neu is None and b.meta_neu is None:
            continue
        try:
            kd.speichern(b, sicherungsordner, anzahl)
            n += 1
        except Exception as ex:                     # ein kaputtes Buch hält die anderen nicht auf
            fehler.append((rel, str(ex)))
    return n, fehler


def reader_eintrag(info):
    """Was library.json über den zugehörigen Reader festhält (aus device.geraet_info)."""
    return {"art": info.get("art", ""), "modell": info.get("modell", ""), "seriennummer": info.get("seriennummer", ""),
            "verknuepft": time.strftime("%Y-%m-%d")}
