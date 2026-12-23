# -*- coding: utf-8 -*-
"""
sync.py - Abgleich Bibliothek auf dem Rechner ↔ E-Reader (seit 2.1), ohne Oberfläche.

Ein Vergleich zweier Dateien sagt nur, DASS sie sich unterscheiden, nicht WO geändert wurde. Deshalb merkt
sich Bookbench nach jedem Abgleich je Buch einen Basis-Stand (.bookbench/abgleich.json im Bibliotheksordner):
Größe und Änderungszeit auf beiden Seiten und eine SHA-1 des Inhalts. Beim nächsten Mal wird jede Seite mit
der Basis verglichen:

    Rechner geändert, Reader gleich  → zum Reader      Reader geändert, Rechner gleich → zum Rechner
    beide geändert                   → Konflikt         nur auf einer Seite neu         → hinüber kopieren
    in der Basis, auf einer Seite weg → dort gelöscht: auf der anderen Seite löschen anbieten (nicht angehakt)
    auf dem Rechner umbenannt (core/rename, "umbenannt" in abgleich.json) → ein Eintrag statt gelöscht + neu
    sonst umbenannt (Dateimanager, KOReader): gelöscht + neu mit gleicher Prüfsumme wie die Basis → umbenannt

Geändert heißt: Größe oder Zeit weichen von der Basis ab UND die Prüfsumme auch. Die Zeit allein reicht nicht:
der Reader hat FAT (2-Sekunden-Raster, Ortszeit - nach der Sommerzeit-Umstellung sehen unter Linux alle Dateien
eine Stunde anders aus). Die Prüfsumme wird nur gerechnet, wenn Größe/Zeit abweichen, damit nicht jedes Mal der
ganze Reader über USB gelesen wird.

Kopiert wird immer an denselben relativen Pfad (Ordnerstruktur gleich auf beiden Seiten); KOReaders .sdr-
Ordner werden nie angefasst. Vor dem Überschreiben oder Löschen kommt die alte Datei in den Sicherungsordner.
Ausnahme PDF (seit 3.2-beta2): dessen Buchinfos liegen in <Name>.sdr/custom_metadata.lua (und ein eigenes Cover
als cover.*, core/pdf_book). Die gehören zum Buch: Größe (Summe), Zeit (die neueste) und Prüfsumme werden über
PDF + diese Dateien gebildet (_stat/_sha1), beim Kopieren gehen sie mit. Alles andere im .sdr (Lesestand,
Markierungen) bleibt unberührt. In KOReader geänderte Buchinfos eines PDFs sind damit „auf dem Reader geändert“.

  vergleichen(bib, reader, fortschritt)   [Eintrag] (nur was zu tun ist bzw. Konflikte)
  ausfuehren(bib, reader, eintraege, sicherungsordner, anzahl, fortschritt)   (erledigt [rel], fehler [(rel, text)])
  basis_setzen(bib, reader, rels)          Basis für gleiche Dateien anlegen (nach der Erstbefüllung)
  unterschiede(pfad_a, pfad_b)             [Zeile] für Konflikte: Metadaten, Kapitel, Dateien im EPUB
  verknuepft(e, info)                      Bibliotheksordner zu einem Reader (Einstellung bibliotheken)
"""
import hashlib
import os
import shutil
import time
import zipfile
from pathlib import Path

from bookbench.core import book_import as bi
from bookbench.core import files
from bookbench.core import library as kd
from bookbench.core import pdf_book
from bookbench.i18n import _

DATEI = "abgleich.json"
SAMMLUNG = "collection:"            # rel-Präfix der Sammlungs-Einträge (seit 2.4-beta2; kein gültiger Buchpfad)
TOLERANZ = 2.0                      # Sekunden (FAT)

# Zustände und vorgeschlagene Aktion (angehakt?)
ZUSTAENDE = {
    "neu_rechner": ("zum_reader", True),
    "neu_reader": ("zum_rechner", True),
    "rechner_geaendert": ("zum_reader", True),
    "reader_geaendert": ("zum_rechner", True),
    "konflikt": ("nichts", False),
    "reader_geloescht": ("loeschen_rechner", False),     # auf dem Reader gelöscht → auf dem Rechner löschen?
    "rechner_geloescht": ("loeschen_reader", False),     # auf dem Rechner gelöscht → auf dem Reader löschen?
    "rechner_umbenannt": ("umbenennen_reader", True),    # seit 2.6-beta2 (bis beta2 nur „nichts“)
    "reader_umbenannt": ("umbenennen_rechner", True),    # seit 2.6-beta3 (über die Prüfsumme erkannt)
}
# Beim Anstecken ohne Rückfrage übernehmbar (seit 2.8-beta4, Einstellung abgleich_anstecken = "sicher"): nur
# einseitige Änderungen; Löschen und Konflikte entscheidet immer der Nutzer
SICHER = {"neu_rechner", "neu_reader", "rechner_geaendert", "reader_geaendert", "rechner_umbenannt",
          "reader_umbenannt"}
AKTIONEN = {
    "neu_rechner": ("zum_reader", "nichts"),
    "neu_reader": ("zum_rechner", "nichts"),
    "rechner_geaendert": ("zum_reader", "zum_rechner", "nichts"),
    "reader_geaendert": ("zum_rechner", "zum_reader", "nichts"),
    "konflikt": ("nichts", "zum_reader", "zum_rechner"),
    "reader_geloescht": ("loeschen_rechner", "zum_reader", "nichts"),
    "rechner_geloescht": ("loeschen_reader", "zum_rechner", "nichts"),
    "rechner_umbenannt": ("umbenennen_reader", "nichts"),
    "reader_umbenannt": ("umbenennen_rechner", "nichts"),
}


class Eintrag:
    def __init__(self, rel, zustand, rechner=None, reader=None, sammlung=None):
        self.rel = rel
        self.zustand = zustand
        self.aktion, self.an = ZUSTAENDE[zustand]
        self.rechner = rechner          # (Größe, Zeit) oder None
        self.reader = reader
        self.sammlung = sammlung        # Name einer KOReader-Sammlung statt eines Buchs (seit 2.4-beta2)
        self.alt = None                 # bei *_umbenannt: alter Pfad (auf beiden Seiten gleich), rel = neuer Pfad


def _teile(p):
    """Dateien, die zum Buch gehören: das Buch, bei einem PDF dazu seine Buchdaten im .sdr (seit 3.2-beta2)."""
    return [p] + (pdf_book.buchdaten(p) if pdf_book.ist_pdf(p) else [])


class ScanFehler(OSError):
    """Der Vergleich hat nicht alles gesehen (Ordner/Datei nicht lesbar, Reader abgezogen …). Seit 3.2-beta4: dann
    gibt es kein Ergebnis - keine Löschvorschläge, keine neue Basis (die Oberfläche meldet „Vergleich fehlgeschlagen“)."""


def _stat(p):
    """(Größe, Zeit) oder None, wenn es die Datei nicht gibt. Seit 3.2-beta4 heißt None nur noch „nicht da“:
    andere Fehler (Zugriff verweigert, E/A, Reader weg) werfen ScanFehler, auch bei den Buchdaten eines PDFs."""
    try:
        st = os.stat(p)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as e:
        raise ScanFehler(_("{datei} could not be read: {fehler}").format(datei=Path(p).name, fehler=e)) from e
    groesse, zeit = st.st_size, st.st_mtime
    try:
        teile = _teile(p)[1:]
    except OSError as e:
        raise ScanFehler(_("Book data of {datei} could not be read: {fehler}").format(datei=Path(p).name, fehler=e)) \
            from e
    for q in teile:
        try:
            sq = os.stat(q)
        except (FileNotFoundError, NotADirectoryError):
            continue                                        # eben verschwunden: gehört nicht mehr dazu
        except OSError as e:
            raise ScanFehler(_("Book data of {datei} could not be read: {fehler}").format(
                datei=Path(p).name, fehler=e)) from e
        groesse, zeit = groesse + sq.st_size, max(zeit, sq.st_mtime)
    return groesse, zeit


def _datei_sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for stueck in iter(lambda: f.read(1 << 20), b""):
            h.update(stueck)
    return h.hexdigest()


def _sha1(p):
    h = hashlib.sha1()
    for i, q in enumerate(_teile(p)):
        if i:                                              # Name mit hinein: cover.jpg ≠ cover.png
            h.update(b"\0" + Path(q).name.encode("utf-8") + b"\0")
        with open(q, "rb") as f:
            for stueck in iter(lambda: f.read(1 << 20), b""):
                h.update(stueck)
    return h.hexdigest()


def basis_lesen(bib, streng=False):
    """abgleich.json ({} ohne). streng (wer danach schreibt, seit 3.2-beta4): OSError, wenn sie da, aber nicht
    lesbar ist."""
    try:
        return files.json_lesen(Path(bib) / bi.ORDNER / DATEI, 4 if streng else 2)
    except OSError as e:
        if streng:
            raise OSError(_("{datei} could not be read: {fehler}").format(datei=DATEI, fehler=e)) from e
        return {}


def basis_schreiben(bib, d):
    files.json_schreiben(Path(bib) / bi.ORDNER / DATEI, d, alt=True)


def _basis_stand(bib):
    try:
        return (Path(bib) / bi.ORDNER / DATEI).read_bytes()
    except OSError:
        return None


def _passt(st, b, seite):
    """Größe und Zeit wie in der Basis (Zeit mit FAT-Toleranz)?"""
    return st[0] == b.get("groesse") and abs(st[1] - (b.get(seite) or 0)) < TOLERANZ


def _bibliothek_buecher(bib):
    bib = Path(bib)
    return [p.relative_to(bib).as_posix() for p in bi.dateien_sammeln([bib], streng=True)]


def _einlesen(wurzel, liste):
    """Bestand einer Seite streng einlesen (seit 3.2-beta4): jeder Lesefehler → ScanFehler."""
    try:
        return set(liste())
    except ScanFehler:
        raise
    except OSError as e:
        raise ScanFehler(_("{ordner} could not be read completely: {fehler}").format(ordner=wurzel, fehler=e)) from e


def vergleichen(bib, reader, fortschritt=None):
    """Was ist zu tun? [Eintrag]. Gleiche Dateien ohne Basis (oder mit verschobener Zeit) bekommen dabei still eine
    Basis. Ein Vergleich kann dauern; ändert Bookbench inzwischen abgleich.json (Umbenennen, seit 3.2-beta4
    beachtet), wäre sein Ergebnis veraltet und sein Schreiben würfe die Änderung weg - dann noch einmal."""
    bib, reader = Path(bib), Path(reader)
    for __ in range(3):
        stand = _basis_stand(bib)
        try:
            d = basis_lesen(bib, streng=True)
        except OSError as e:
            raise ScanFehler(str(e)) from e
        erg, geaendert = _vergleichen(bib, reader, d, fortschritt)
        with files.SPERRE:
            if _basis_stand(bib) == stand:
                if geaendert:
                    try:
                        basis_schreiben(bib, d)
                    except OSError:                       # Basis ist nur Zugabe: nächstes Mal wieder
                        pass
                return erg
    raise ScanFehler(_("The library kept changing while comparing; please compare again."))


def _vergleichen(bib, reader, d, fortschritt):
    """([Eintrag], wurde d geändert?)"""
    basis = d.setdefault("dateien", {})
    rechner = _einlesen(bib, lambda: _bibliothek_buecher(bib))
    geraet = _einlesen(reader, lambda: bi.reader_buecher(reader, streng=True))
    erg, geaendert = [], False
    # auf dem Rechner umbenannt (seit 2.6-beta2): Reader-Pfad → neuer Pfad; ein Eintrag, die beiden Pfade sonst nicht
    umb = d.get("umbenannt") or {}
    erledigt = set()
    for alt, neu in list(umb.items()):
        if alt in geraet and neu in rechner and alt not in rechner and neu not in geraet:
            e = Eintrag(neu, "rechner_umbenannt", _stat(bib / neu), _stat(reader / alt))
            e.alt = alt
            erg.append(e)
            erledigt |= {alt, neu}
        elif alt not in geraet or neu not in rechner:    # auf dem Reader weg bzw. auf dem Rechner weg: vergessen
            del umb[alt]
            geaendert = True
    if not umb:
        d.pop("umbenannt", None)
    alle = sorted((rechner | geraet | set(basis)) - erledigt, key=str.casefold)
    summen = {}

    def sha1(q):                                           # je Lauf höchstens einmal je Datei rechnen
        if q not in summen:
            summen[q] = _sha1(q)
        return summen[q]
    for i, rel in enumerate(alle, 1):
        if fortschritt and (i % 20 == 1 or i == len(alle)):
            fortschritt(i, len(alle), rel)
        p = _stat(bib / rel) if rel in rechner else None
        r = _stat(reader / rel) if rel in geraet else None
        if (rel in rechner and p is None) or (rel in geraet and r is None):   # eben noch da: Reader abgezogen?
            raise ScanFehler(_("{datei} disappeared while comparing").format(datei=rel))
        b = basis.get(rel)
        if p is None and r is None:
            if b is not None:                              # auf beiden Seiten weg: Basis vergessen
                del basis[rel]
                geaendert = True
            continue
        if p is not None and r is not None:
            if b is None:
                if p[0] == r[0] and sha1(bib / rel) == sha1(reader / rel):
                    basis[rel] = {"groesse": p[0], "rechner": p[1], "reader": r[1], "sha1": sha1(bib / rel)}
                    geaendert = True
                else:
                    erg.append(Eintrag(rel, "konflikt", p, r))
                continue
            cp = not _passt(p, b, "rechner") and sha1(bib / rel) != b.get("sha1")
            cr = not _passt(r, b, "reader") and sha1(reader / rel) != b.get("sha1")
            if not cp and not cr:
                if not _passt(p, b, "rechner") or not _passt(r, b, "reader"):   # nur Zeit verschoben: Basis nachziehen
                    b.update(rechner=p[1], reader=r[1])
                    geaendert = True
                continue
            if cp and cr:
                if p[0] == r[0] and sha1(bib / rel) == sha1(reader / rel):      # beide gleich geändert
                    basis[rel] = {"groesse": p[0], "rechner": p[1], "reader": r[1], "sha1": sha1(bib / rel)}
                    geaendert = True
                else:
                    erg.append(Eintrag(rel, "konflikt", p, r))
            else:
                erg.append(Eintrag(rel, "rechner_geaendert" if cp else "reader_geaendert", p, r))
            continue
        if p is not None:
            erg.append(Eintrag(rel, "reader_geloescht" if b is not None else "neu_rechner", p, None))
        else:
            erg.append(Eintrag(rel, "rechner_geloescht" if b is not None else "neu_reader", None, r))
    # umbenannt ohne Bookbench (seit 2.6-beta3): gelöscht + neu mit dem Inhalt der Basis = ein Umbenennen
    erg = _umbenennungen_erkennen(erg, basis, bib, reader, sha1)
    # Sammlungen (seit 2.4-beta2): eigene Einträge hinter den Büchern, Basis unter "sammlungen"; Umbenennungen
    # gelten dabei als schon nachgezogen ({Reader-Pfad: Rechner-Pfad})
    from bookbench.core import book_collections as kbc
    zuordnung = dict(d.get("umbenannt") or {})
    for e in erg:
        if e.zustand == "rechner_umbenannt":
            zuordnung[e.alt] = e.rel
        elif e.zustand == "reader_umbenannt":
            zuordnung[e.rel] = e.alt
    s_erg, s_basis = kbc.abgleich_vergleichen(bib, reader, d.get("sammlungen"), geraet, zuordnung)
    for name, zustand in s_erg:
        erg.append(Eintrag(SAMMLUNG + name, zustand, sammlung=name))
    if s_basis is not None:
        d["sammlungen"] = s_basis
        geaendert = True
    if not Path(reader).is_dir() or not Path(bib).is_dir():   # zum Schluss noch da? Sonst nichts übernehmen
        raise ScanFehler(_("The e-reader or the library disappeared while comparing."))
    return erg, geaendert


def _umbenennungen_erkennen(erg, basis, bib, reader, sha1):
    """Paare aus „auf dem Rechner gelöscht“ + „neu auf dem Rechner“ (bzw. dasselbe auf dem Reader), deren neue Datei
    genau den Inhalt der Basis hat (Größe, dann SHA-1), werden zu einem Eintrag „umbenannt“."""
    def paaren(weg_zustand, neu_zustand, ordner, wird, seite):
        weg = [e for e in erg if e.zustand == weg_zustand]
        neu = [e for e in erg if e.zustand == neu_zustand]
        paare = []
        for x in weg:
            b = basis.get(x.rel) or {}
            for y in neu:
                st = getattr(y, seite)
                if st and b.get("sha1") and st[0] == b.get("groesse") and sha1(ordner / y.rel) == b["sha1"]:
                    paare.append((x, y))
                    neu.remove(y)
                    break
        for x, y in paare:
            e = Eintrag(y.rel, wird, y.rechner or x.rechner, y.reader or x.reader)
            e.alt = x.rel
            erg[erg.index(x)] = e
            erg.remove(y)
    paaren("rechner_geloescht", "neu_rechner", bib, "rechner_umbenannt", "rechner")
    paaren("reader_geloescht", "neu_reader", reader, "reader_umbenannt", "reader")
    return erg


def _umbenennen(e, bib, reader, d, sicherungsordner, anzahl):
    """Umbenennen auf der anderen Seite nachziehen: e.alt → e.rel. Die Basis zieht unverändert auf den neuen Pfad um.
    Ist das Buch auf dem Rechner seit dem letzten Abgleich auch geändert (Metadaten gespeichert, dann nach Schema
    umbenannt) und auf dem Reader nicht, kommt es gleich hinüber (seit 3.2-beta4; vorher bekam die Basis die neue
    Größe und die alte Prüfsumme, und die Änderung galt für immer als abgeglichen). Auf beiden Seiten geändert:
    zeigt der nächste Vergleich als Konflikt. Rückgabe: [Text] der Teilfehler."""
    from bookbench.core import rename as kr
    basis = d.setdefault("dateien", {})
    if e.aktion == "umbenennen_reader":
        from bookbench.device import move
        erledigt, fehler = move.verschieben(reader, [(e.alt, e.rel)], sicherungsordner, anzahl, merken=False)
    else:
        lj = bib / bi.ORDNER / bi.DATEI
        if lj.is_file():
            _sichern_und(lj, sicherungsordner, anzahl)
        erledigt, fehler = kr.dateien_verschieben(bib, [(e.alt, e.rel)])
        if erledigt:
            bi.bibliothek_aendern(bib, lambda daten: kr._umhaengen_bibliothek(daten, {e.alt: e.rel}))
    if (e.alt, e.rel) not in erledigt:                # Buch nicht verschoben (samt .sdr zurückgelegt)
        raise OSError(next((t for a, t in fehler if a == e.alt), None) or (fehler[0][1] if fehler else "?"))
    umb = d.get("umbenannt") or {}
    umb.pop(e.alt, None)
    if not umb:
        d.pop("umbenannt", None)
    warnungen = [t for a, t in fehler if a != e.alt]  # Teilfehler (KOReader-Verweise), seit 3.2-beta4
    alt_b = basis.pop(e.alt, None)
    if alt_b is None:                                 # nie abgeglichen: der nächste Vergleich entscheidet
        return warnungen
    b = basis[e.rel] = dict(alt_b)
    p, r = bib / e.rel, reader / e.rel
    try:
        sp, sr = _stat(p), _stat(r)
        if sp and sr:
            cp = not _passt(sp, b, "rechner") and _sha1(p) != b.get("sha1")
            cr = not _passt(sr, b, "reader") and _sha1(r) != b.get("sha1")
            if cp and not cr:
                _sichern_und(r, sicherungsordner, anzahl)
                summe = _kopieren(p, r)
                sp, sr = _stat(p), _stat(r)
                b.update(groesse=sp[0], rechner=sp[1], reader=sr[1], sha1=summe)
            elif not cp and not cr:
                b.update(rechner=sp[1], reader=sr[1])
    except OSError as ex:                             # umbenannt ist es; die Änderung zeigt der nächste Vergleich
        warnungen.append(str(ex))
    return warnungen


def _kopieren(q, z):
    """q → z über eine .tmp-Datei. Seit 3.2-beta4 geprüft: Größe und SHA-1 der Kopie müssen zur Quelle passen,
    sonst OSError (und die Kopie ersetzt das Ziel nicht). Rückgabe: SHA-1 des Ziels (für die Basis)."""
    z.parent.mkdir(parents=True, exist_ok=True)
    tmp = z.with_name(z.name + ".tmp")
    try:
        shutil.copy2(q, tmp)
        qs = _datei_sha1(q)
        if os.path.getsize(tmp) != os.path.getsize(q) or _datei_sha1(tmp) != qs:
            raise OSError(_("The copy of {datei} is not identical to the original").format(datei=q.name))
        os.replace(tmp, z)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    if not pdf_book.ist_pdf(q):
        return qs
    pdf_book.buchdaten_kopieren(q, z)                      # Buchinfos eines PDFs mit (seit 3.2-beta2)
    sz = _sha1(z)
    if sz != _sha1(q):
        raise OSError(_("The copy of {datei} is not identical to the original").format(datei=q.name))
    return sz


def _sichern_und(p, sicherungsordner, anzahl):
    if p.exists():
        kd.sicherung_buch(p, sicherungsordner, anzahl)


def ausfuehren(bib, reader, eintraege, sicherungsordner, anzahl=5, fortschritt=None):
    """Angehakte Aktionen ausführen, Basis je Datei nachziehen. Rückgabe (erledigt [rel], fehler [(rel, text)])."""
    bib, reader = Path(bib), Path(reader)
    d = basis_lesen(bib, streng=True)
    basis = d.setdefault("dateien", {})
    zu_tun = [e for e in eintraege if e.an and e.aktion != "nichts"]
    zu_tun.sort(key=lambda e: e.sammlung is not None)          # erst die Bücher, dann die Sammlungen
    erledigt, fehler, loeschen = [], [], {}
    for i, e in enumerate(zu_tun, 1):
        if e.sammlung is not None:
            if fortschritt:
                fortschritt(i, len(zu_tun), e)
            try:
                from bookbench.core import book_collections as kbc
                neu_b = kbc.abgleich_ausfuehren(bib, reader, e.sammlung, e.aktion, set(bi.reader_buecher(reader)),
                                                lambda p: _sichern_und(p, sicherungsordner, anzahl))
                sb = d.setdefault("sammlungen", {})
                if neu_b is None:
                    sb.pop(e.sammlung, None)
                else:
                    sb[e.sammlung] = neu_b
                erledigt.append(e.rel)
            except Exception as ex:
                fehler.append((e.rel, str(ex) or ex.__class__.__name__))
            continue
        if fortschritt:
            fortschritt(i, len(zu_tun), e)
        p, r = bib / e.rel, reader / e.rel
        if e.aktion in ("umbenennen_reader", "umbenennen_rechner"):      # seit 2.6-beta3
            try:
                warnungen = _umbenennen(e, bib, reader, d, sicherungsordner, anzahl)
                erledigt.append(e.rel)
                fehler += [(e.rel, t) for t in warnungen]
            except Exception as ex:
                fehler.append((e.rel, str(ex) or ex.__class__.__name__))
            continue
        summe = None
        try:
            if e.aktion == "zum_reader":
                _sichern_und(r, sicherungsordner, anzahl)
                summe = _kopieren(p, r)
            elif e.aktion == "zum_rechner":
                _sichern_und(p, sicherungsordner, anzahl)
                summe = _kopieren(r, p)
            elif e.aktion in ("loeschen_reader", "loeschen_rechner"):
                # seit 2.8-beta4 wie „Bücher löschen“: samt .sdr nach „Gelöschte Bücher“ (rückholbar), leere Ordner
                # weg; schon fehlende Datei ist kein Fehler
                weg = (r, reader) if e.aktion == "loeschen_reader" else (p, bib)
                loeschen.setdefault(weg[1], []).append((e.rel, weg[0]))
                continue
            sp, sr = _stat(p), _stat(r)
            if sp and sr and sp[0] == sr[0]:                # Kopie geprüft (_kopieren): beide Seiten = summe
                basis[e.rel] = {"groesse": sp[0], "rechner": sp[1], "reader": sr[1], "sha1": summe or _sha1(p)}
            else:
                basis.pop(e.rel, None)
            erledigt.append(e.rel)
        except Exception as ex:
            fehler.append((e.rel, str(ex) or ex.__class__.__name__))   # Basis bleibt beim alten Stand
    if loeschen:
        from bookbench.core import delete as kdel
        dazu = False                                    # beide Seiten zusammen sind ein Löschen (Rückgängig)
        for wurzel, liste in loeschen.items():
            try:
                da = [pf for __, pf in liste if _stat(pf) is not None]
                fe = kdel.loeschen(wurzel, da, sicherungsordner, dazu)[1] if da else []
                dazu = dazu or bool(da)
                rest = {rel for rel, pf in liste if _stat(pf) is not None}
                weg = not wurzel.is_dir()               # abgezogen: „nicht da“ heißt dann nicht „gelöscht“
            except OSError as ex:
                fehler += [(rel, str(ex)) for rel, __ in liste]
                continue
            fe_rel = {f[0]: f[1] for f in fe}
            for rel, pf in liste:
                if weg:
                    fehler.append((rel, _("{ordner} is no longer reachable").format(ordner=wurzel)))
                elif rel in fe_rel or rel in rest:
                    fehler.append((rel, fe_rel.get(rel) or _("could not be deleted")))
                else:
                    basis.pop(rel, None)
                    erledigt.append(rel)
            fehler += [f for f in fe if f[0] not in {rel for rel, __ in liste}]   # .sdr, Original, Protokoll
    d["zuletzt"] = time.strftime("%Y-%m-%d %H:%M")
    basis_schreiben(bib, d)
    return erledigt, fehler


def basis_setzen(bib, reader, rels):
    """Basis für Dateien, die auf beiden Seiten gleich sind (z. B. direkt nach der Erstbefüllung)."""
    bib, reader = Path(bib), Path(reader)
    d = basis_lesen(bib, streng=True)
    basis = d.setdefault("dateien", {})
    for rel in rels:
        try:
            sp, sr = _stat(bib / rel), _stat(reader / rel)
            if not (sp and sr and sp[0] == sr[0]):
                continue
            summe = _sha1(bib / rel)
            if summe != _sha1(reader / rel):            # seit 3.2-beta4: Inhalt vergleichen, nicht nur die Größe
                continue
        except OSError:                                  # nicht lesbar: keine Basis - der Abgleich fragt dann nach
            continue
        basis[rel] = {"groesse": sp[0], "rechner": sp[1], "reader": sr[1], "sha1": summe}
    basis_schreiben(bib, d)


# ------------------------------------------------------------------------------- Unterschiede (Konflikt)
def unterschiede(a, b):
    """Was unterscheidet zwei Fassungen eines Buchs? [(Art, Text)]; Art: "meta", "kapitel", "datei", "info".
    a = Rechner, b = Reader. Texte englisch-neutral (Feldnamen wie in Buch.meta), die Oberfläche beschriftet."""
    erg = []
    ba, bb = kd.buch_laden(a), kd.buch_laden(b)
    if ba.fehler or bb.fehler:
        return [("info", ba.fehler or bb.fehler)]
    ma, mb = dict(ba.meta or {}), dict(bb.meta or {})
    for k in sorted(set(ma) | set(mb)):
        if (ma.get(k) or "") != (mb.get(k) or ""):
            erg.append(("meta", (k, ma.get(k) or "", mb.get(k) or "")))
    ka = [t for __, t, __, __ in ba.zeilen]
    kb = [t for __, t, __, __ in bb.zeilen]
    if ka != kb:
        if len(ka) != len(kb):
            erg.append(("kapitel", ("anzahl", str(len(ka)), str(len(kb)))))
        for i, (x, y) in enumerate(zip(ka, kb)):
            if x != y:
                erg.append(("kapitel", (str(i + 1), x, y)))
    if (ba.klappentext or "").strip() != (bb.klappentext or "").strip():
        erg.append(("meta", ("klappentext", (ba.klappentext or "")[:80], (bb.klappentext or "")[:80])))
    if pdf_book.ist_pdf(a) or pdf_book.ist_pdf(b):         # kein ZIP; seit 3.2-beta4 (vorher nur „not a zip file“)
        ca, cb = pdf_book.eigenes_cover(a), pdf_book.eigenes_cover(b)
        if bool(ca) != bool(cb) or ca and not files.gleich(ca, cb):
            erg.append(("info", _("The cover differs.")))
        return erg
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        ia = {i.filename: i.CRC for i in za.infolist()}
        ib = {i.filename: i.CRC for i in zb.infolist()}
    for n in sorted(set(ia) | set(ib)):
        if n not in ib:
            erg.append(("datei", (n, "nur_rechner")))
        elif n not in ia:
            erg.append(("datei", (n, "nur_reader")))
        elif ia[n] != ib[n]:
            erg.append(("datei", (n, "anders")))
    return erg


# ------------------------------------------------------------------------------- Verknüpfung
def schluessel(info, wurzel=None):
    """Kennung eines Readers: Seriennummer, sonst Art+Modell+Ordnername (Kindle/PocketBook ohne Seriennummer)."""
    i = info or {}
    if i.get("seriennummer"):
        return i["seriennummer"]
    return "|".join([i.get("art", ""), i.get("modell", ""), Path(wurzel).name if wurzel else ""])


def verknuepft(e, info, wurzel=None):
    """Bibliotheksordner, der zum Reader gehört (Einstellung bibliotheken: {Kennung: Ordner}), oder None."""
    pfad = ((e or {}).get("bibliotheken") or {}).get(schluessel(info, wurzel))
    if pfad and bi.ist_bibliothek(pfad):
        return Path(pfad)
    return None


def verknuepfen(e, bib, info, wurzel=None):
    """Bibliothek und Reader verbinden: library.json (reader) und Einstellung bibliotheken. Ein Reader gehört zu
    genau einer Bibliothek; eine andere Verknüpfung desselben Readers wird ersetzt."""
    bi.bibliothek_aendern(bib, lambda d: d.update(reader=bi.reader_eintrag(info or {})))
    e.setdefault("bibliotheken", {})[schluessel(info, wurzel)] = str(Path(bib))


def trennen(e, info, wurzel=None):
    (e.get("bibliotheken") or {}).pop(schluessel(info, wurzel), None)
