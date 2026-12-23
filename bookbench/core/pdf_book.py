# -*- coding: utf-8 -*-
"""
pdf_book.py - PDFs in der Bibliothek (seit 3.2-beta1), ohne Oberfläche.

Bookbench bearbeitet Metadaten als content.opf (core/metadata, library.speichern). Für ein PDF gibt es ein
„virtuelles OPF“: opf_lesen() baut es aus den Werten im PDF und den Buchdaten daneben, Formular, Reihen,
Klappentext, eigene Felder und Speichern arbeiten unverändert darauf, und speichern() teilt das Ergebnis wieder
auf (Entscheidung des Nutzers 11.12.2026: was ins PDF passt, ins PDF, der Rest daneben):

  ins PDF       Titel, Autoren, Klappentext (Subject, als Text), Schlagwörter (Keywords) im Info-Verzeichnis;
                dieselben plus Sprache, Erscheinungsdatum, Verlag im XMP (dc:*); Sprache auch als /Lang.
                KOReader liest aus dem PDF nur Title, Author, Subject (= Beschreibung) und Keywords
                (frontend/document/document.lua, Document:getProps).
  daneben       <Buch>.sdr/custom_metadata.lua, dieselbe Datei, in die KOReader eigene Buchinfos schreibt:
                  custom_props  series / series_index (KOReader zeigt sie wie bei EPUBs); was der Nutzer in
                                KOReader selbst geändert hat, bleibt stehen
                  doc_props     Kopie der Werte aus dem PDF - KOReader nimmt sie für Bücher, die noch nie geöffnet
                                wurden, statt die Datei zu öffnen (filemanagerbookinfo.lua, getDocProps)
                  bookbench     {"opf": <metadata>…</metadata>} - alles Übrige (Nummer bis, ISBN, Autor-Sortierung,
                                Herkunft des Klappentexts, eigene Felder wie #subtitle) im OPF-Format.
                                KOReader liest und schreibt die Datei als ganze Tabelle (LuaSettings), unbekannte
                                Schlüssel bleiben dabei erhalten.
                custom_props steht immer drin (notfalls leer): KOReader liest an einer Stelle
                readSetting("custom_props")[key] ohne Prüfung.
  Cover         Seite 1 gerendert (pypdfium2); ein eigenes Cover als <Buch>.sdr/cover.<endung>, wie KOReaders
                „Eigenes Cover“ (DocSettings:flushCustomCover).

Beim Lesen gelten die Werte im PDF vor denen aus der Datei daneben (wer das PDF anderswo ändert, sieht das), die
Reihe aus custom_props (auch wenn KOReader sie gesetzt hat) vor dem gemerkten OPF.
Das PDF wird nur neu geschrieben, wenn sich dort etwas ändert, und dann als inkrementelles Update (der alte
Inhalt bleibt Byte für Byte, neue Objekte kommen hinten dran) - so bleiben große PDFs schnell und unbeschädigt.
Verschlüsselte PDFs werden nur gelesen.

Pakete: pypdf (BSD) zum Lesen/Schreiben, pypdfium2 (Apache-2.0/BSD, PDFium) fürs Cover. Fehlen sie, zeigt die
Bibliothek PDFs als nicht lesbar mit Hinweis (VERFUEGBAR / COVER_VERFUEGBAR).

  VERFUEGBAR, COVER_VERFUEGBAR, ist_pdf(pfad)
  sidecar(pfad)                        <Buch>.sdr
  opf_lesen(pfad)                      (virtuelles OPF, info) - info: seiten, verschluesselt, cover_groesse
  cover_lesen(pfad, breite=800)        eigenes Cover oder Seite 1 als JPEG/PNG-Bytes (None ohne pypdfium2/Pillow)
  eigenes_cover(pfad)                  Pfad des eigenen Covers im .sdr oder None
  speichern(pfad, neu_opf, cover=None) PDF und Datei daneben schreiben; gibt zurück, ob das PDF geändert wurde
  buchdaten(pfad)                      [Pfad] der Dateien, die beim Abgleich zum PDF gehören (seit 3.2-beta2):
                                       custom_metadata.lua und ein eigenes Cover im .sdr, wenn vorhanden
  buchdaten_kopieren(quelle, ziel)     diese Dateien neben das Ziel-PDF (fehlende dort entfernen); Lesestand,
                                       Markierungen usw. im .sdr bleiben unberührt
"""
import html
import io
import logging
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from bookbench.core import blurbs
from bookbench.core import files
from bookbench.core import lua_data
from bookbench.core import metadata
from bookbench.i18n import _

logging.getLogger("pypdf").setLevel(logging.ERROR)       # inkrementelle Updates: „Overwriting cache“ ist normal
try:
    import pypdf
    from pypdf.generic import DecodedStreamObject, NameObject, TextStringObject
    VERFUEGBAR = True
except Exception:                                          # noqa: BLE001 - fehlt oder kaputt: PDFs nur anzeigen
    pypdf = None
    VERFUEGBAR = False
try:
    import pypdfium2
    COVER_VERFUEGBAR = True
except Exception:                                          # noqa: BLE001
    pypdfium2 = None
    COVER_VERFUEGBAR = False

COVER_NAMEN = ("cover.jpg", "cover.jpeg", "cover.png", "cover.gif", "cover.webp", "cover.svg")
NS = {"x": "adobe:ns:meta/", "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
      "dc": "http://purl.org/dc/elements/1.1/", "xml": "http://www.w3.org/XML/1998/namespace",
      "calibre": "http://calibre-ebook.com/xmp-namespace", "calibreSI": "http://calibre-ebook.com/xmp-namespace-series-index",
      "xmp": "http://ns.adobe.com/xap/1.0/", "pdf": "http://ns.adobe.com/pdf/1.3/"}
for __k, __v in NS.items():
    if __k != "xml":
        ET.register_namespace(__k, __v)
_RDF, _DC = "{%s}" % NS["rdf"], "{%s}" % NS["dc"]
# dc-Felder im XMP: (Element, Art) - Seq = geordnet, Bag = Menge, Alt = Sprachvarianten, "" = einfacher Text
_DC_FELDER = (("title", "Alt"), ("creator", "Seq"), ("description", "Alt"), ("subject", "Bag"),
              ("language", "Bag"), ("date", "Seq"), ("publisher", "Bag"))


def ist_pdf(pfad):
    return str(pfad).lower().endswith(".pdf")


def sidecar(pfad):
    p = Path(pfad)
    return p.with_name(p.name[:p.name.rfind(".")] + ".sdr")


def _lua_datei(pfad):
    return sidecar(pfad) / "custom_metadata.lua"


def _lua_lesen(pfad, streng=False):
    """custom_metadata.lua als dict, {} ohne. streng (vor dem Schreiben, seit 3.2-beta4): da, aber nicht lesbar →
    OSError - sonst schriebe Bookbench alles Übrige darin (Reihe, eigene Felder) leer zurück."""
    try:
        d = lua_data.datei_lesen(_lua_datei(pfad))
        return d if isinstance(d, dict) else {}
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, ValueError) as e:
        if streng:
            raise OSError(_("{datei} could not be read: {fehler}").format(datei=_lua_datei(pfad).name, fehler=e)) from e
        return {}


def eigenes_cover(pfad):
    d = sidecar(pfad)
    for n in COVER_NAMEN:
        if (d / n).is_file():
            return d / n
    return None


# ---------------------------------------------------------------- Lesen
def _text(v):
    if v is None:
        return ""
    s = str(v).replace("\x00", "").strip()
    return s


def _xmp_lesen(reader):
    """{feld: [werte]} aus dem XMP (dc:*, calibre:series) - leer, wenn es keins gibt oder es kaputt ist."""
    try:
        root = reader.trailer["/Root"]
        meta = root.get("/Metadata")
        if meta is None:
            return {}
        daten = meta.get_object().get_data()
        baum = ET.fromstring(daten)
    except Exception:                                     # noqa: BLE001
        return {}
    erg = {}
    for name, __ in _DC_FELDER:
        for el in baum.iter(_DC + name):
            werte = [_text(li.text) for li in el.iter(_RDF + "li") if _text(li.text)]
            if not werte and _text(el.text):
                werte = [_text(el.text)]
            if werte:
                erg[name] = werte
                break
        else:                                             # als Attribut einer rdf:Description
            for d in baum.iter(_RDF + "Description"):
                if d.get(_DC + name):
                    erg[name] = [d.get(_DC + name)]
    for s in baum.iter("{%s}series" % NS["calibre"]):        # Calibre schreibt die Reihe ins XMP
        wert = s.find(_RDF + "value")
        nr = s.find("{%s}series_index" % NS["calibreSI"])
        if wert is not None and _text(wert.text):
            erg["calibre_series"] = [_text(wert.text), _text(nr.text) if nr is not None else ""]
        break
    return erg


def pdf_werte(pfad):
    """(werte, info): Werte im PDF als {feld: text} wie metadata.lesen (titel, autoren, schlagwoerter, sprache,
    datum, verlag) plus "klappentext"; info: seiten, verschluesselt, breite/hoehe der ersten Seite (Punkte)."""
    r = pypdf.PdfReader(str(pfad))
    info = {"verschluesselt": bool(r.is_encrypted), "seiten": 0, "groesse": (0, 0)}
    if r.is_encrypted:
        try:
            r.decrypt("")                                 # nur mit Besitzerpasswort geschützt: lesbar
        except Exception:                                 # noqa: BLE001
            return {}, info
    try:
        info["seiten"] = len(r.pages)
        box = r.pages[0].mediabox
        info["groesse"] = (float(box.width), float(box.height))
    except Exception:                                     # noqa: BLE001
        pass
    meta = r.metadata or {}
    xmp = _xmp_lesen(r)
    w = {}
    w["titel"] = _text(meta.get("/Title")) or (xmp.get("title") or [""])[0]
    if xmp.get("creator"):
        w["autoren"] = " & ".join(xmp["creator"])
    else:
        w["autoren"] = " & ".join(metadata.liste(_text(meta.get("/Author")).replace(";", "&"), "&"))
    w["klappentext"] = _text(meta.get("/Subject")) or (xmp.get("description") or [""])[0]
    kw = _text(meta.get("/Keywords"))
    w["schlagwoerter"] = ", ".join(xmp["subject"]) if xmp.get("subject") else \
        ", ".join(metadata.liste(kw.replace(";", ","), ","))
    try:
        lang = _text(r.trailer["/Root"].get("/Lang"))
    except Exception:                                     # noqa: BLE001
        lang = ""
    w["sprache"] = (xmp.get("language") or [lang])[0]
    w["datum"] = metadata.datum_norm((xmp.get("date") or [""])[0])
    w["verlag"] = (xmp.get("publisher") or [""])[0]
    if xmp.get("calibre_series"):
        w["calibre_reihe"] = xmp["calibre_series"]
    return w, info


_LEER = ('<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
         'unique-identifier="uid">\n  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" '
         'xmlns:opf="http://www.idpf.org/2007/opf">\n    <dc:title>{titel}</dc:title>\n    '
         '<dc:language>{sprache}</dc:language>\n  </metadata>\n</package>\n')


def _rahmen(metadaten):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
            'unique-identifier="uid">\n  ' + metadaten.strip() + '\n</package>\n')


def metadaten_block(opf):
    m = re.search(r"<metadata\b.*?</metadata>", opf, re.S)
    return m.group(0) if m else ""


def opf_lesen(pfad):
    """(virtuelles OPF, info). Grundlage ist das gespeicherte OPF aus der Datei daneben, darüber die Werte im
    PDF. Ausnahme: VERFUEGBAR falsch -> ValueError (die Bibliothek zeigt das als nicht lesbar)."""
    if not VERFUEGBAR:
        raise ValueError(_("PDF support is missing (Python package pypdf)"))
    w, info = pdf_werte(pfad)
    lua = _lua_lesen(pfad)
    gemerkt = ((lua.get("bookbench") or {}).get("opf") or "") if isinstance(lua.get("bookbench"), dict) else ""
    opf = _rahmen(gemerkt) if gemerkt.strip().startswith("<metadata") else _LEER.format(
        titel=html.escape(w.get("titel") or Path(pfad).stem, quote=False), sprache=html.escape(w.get("sprache", "")))
    alt = metadata.lesen(opf)
    neu = {}
    for feld in ("titel", "autoren", "schlagwoerter", "sprache", "datum", "verlag"):
        if w.get(feld) and not metadata.gleich(feld, w[feld], alt.get(feld, "")):
            neu[feld] = w[feld]
    if not alt.get("titel") and not neu.get("titel"):
        neu["titel"] = Path(pfad).stem
    props = lua.get("custom_props") if isinstance(lua.get("custom_props"), dict) else {}
    if props.get("series"):                               # die Reihe eines PDFs steht in KOReaders custom_props -
        nr = props.get("series_index")                    # dort schreibt Bookbench sie auch hin (gilt also)
        nr = "" if nr is None else (str(int(nr)) if isinstance(nr, float) and nr.is_integer() else str(nr))
        if (props["series"], nr) != (alt.get("reihe", ""), alt.get("nummer", "")):
            neu["reihe"], neu["nummer"] = str(props["series"]), nr
    elif not gemerkt and not alt.get("reihe") and w.get("calibre_reihe"):   # erstes Einlesen: Calibres Reihe
        neu["reihe"], neu["nummer"] = w["calibre_reihe"][0], w["calibre_reihe"][1]
    if neu:
        opf2 = metadata.schreiben(opf, alt, neu)
        if "reihe" in neu:
            from bookbench.core.library import opf_mit_reihe
            opf2 = opf_mit_reihe(opf2 or opf, neu["reihe"], neu.get("nummer", ""))
        opf = opf2 or opf
    from bookbench.core.library import opf_beschreibung
    if w.get("klappentext") and _norm(w["klappentext"]) != _norm(opf_beschreibung(opf)):
        opf = blurbs.with_description(opf, w["klappentext"], None)
    return opf, info


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


# ---------------------------------------------------------------- Cover
def cover_lesen(pfad, breite=800):
    """Eigenes Cover (Bytes der Datei) oder Seite 1 gerendert als JPEG; None, wenn das nicht geht."""
    c = eigenes_cover(pfad)
    if c is not None:
        try:
            return c.read_bytes()
        except OSError:
            pass
    if not COVER_VERFUEGBAR:
        return None
    try:
        doc = pypdfium2.PdfDocument(str(pfad))
        try:
            seite = doc[0]
            w = seite.get_width() or 1
            bild = seite.render(scale=max(0.2, min(4.0, breite / w))).to_pil()
            puffer = io.BytesIO()
            bild.convert("RGB").save(puffer, "JPEG", quality=88)
            return puffer.getvalue()
        finally:
            doc.close()
    except Exception:                                     # noqa: BLE001 - kein Pillow, kaputtes PDF …
        return None


# ---------------------------------------------------------------- Schreiben
def _ziel_werte(neu_opf):
    from bookbench.core.library import opf_beschreibung
    w = metadata.lesen(neu_opf)
    w["klappentext"] = opf_beschreibung(neu_opf)
    return w


def _xmp_neu(alt_daten, w):
    """XMP mit den dc-Feldern aus w; alles andere im alten XMP bleibt stehen."""
    baum = None
    if alt_daten:
        try:
            baum = ET.fromstring(alt_daten)
        except ET.ParseError:
            baum = None
    if baum is None:
        baum = ET.Element("{adobe:ns:meta/}xmpmeta")
        ET.SubElement(baum, _RDF + "RDF")
    rdf = baum if baum.tag == _RDF + "RDF" else baum.find(_RDF + "RDF")
    if rdf is None:
        rdf = ET.SubElement(baum, _RDF + "RDF")
    for d in rdf.findall(_RDF + "Description"):               # alte dc-Werte raus
        for name, __ in _DC_FELDER:
            for el in d.findall(_DC + name):
                d.remove(el)
            d.attrib.pop(_DC + name, None)
    desc = rdf.find(_RDF + "Description")
    if desc is None:
        desc = ET.SubElement(rdf, _RDF + "Description", {_RDF + "about": ""})
    werte = {"title": [w.get("titel", "")], "creator": metadata.liste(w.get("autoren", ""), "&"),
             "description": [w.get("klappentext", "")], "subject": metadata.liste(w.get("schlagwoerter", ""), ","),
             "language": [w.get("sprache", "")], "date": [w.get("datum", "")], "publisher": [w.get("verlag", "")]}
    for name, art in _DC_FELDER:
        liste = [x for x in werte[name] if x]
        if not liste:
            continue
        el = ET.SubElement(desc, _DC + name)
        behaelter = ET.SubElement(el, _RDF + art)
        for x in liste:
            li = ET.SubElement(behaelter, _RDF + "li")
            if art == "Alt":
                li.set("{%s}lang" % NS["xml"], "x-default")
            li.text = x
    text = ET.tostring(baum, encoding="unicode")
    return ('<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>\n' + text +
            '\n<?xpacket end="w"?>').encode("utf-8")


def _pdf_schreiben(pfad, w):
    """Info-Verzeichnis, XMP und /Lang setzen (inkrementell). Gibt False zurück, wenn nichts zu tun war."""
    alt, info = pdf_werte(pfad)
    felder = ("titel", "autoren", "klappentext", "schlagwoerter", "sprache", "datum", "verlag")
    if all(metadata.gleich(f, alt.get(f, ""), w.get(f, "")) if f != "klappentext" else
           _norm(alt.get(f)) == _norm(w.get(f)) for f in felder):
        return False
    if info.get("verschluesselt"):
        raise ValueError(_("the PDF is encrypted; Bookbench only reads it"))
    tmp = Path(pfad).with_name(Path(pfad).name + ".tmp")
    try:
        writer = pypdf.PdfWriter(str(pfad), incremental=True)
    except Exception:                                     # noqa: BLE001 - ältere pypdf: alles neu schreiben
        writer = pypdf.PdfWriter(clone_from=str(pfad))
    writer.add_metadata({"/Title": w.get("titel", ""), "/Author": w.get("autoren", ""),
                         "/Subject": w.get("klappentext", ""), "/Keywords": w.get("schlagwoerter", "")})
    root = writer._root_object
    vorhanden = None
    try:
        vorhanden = root["/Metadata"].get_object() if "/Metadata" in root else None
        alt_xmp = vorhanden.get_data() if vorhanden is not None else b""
    except Exception:                                     # noqa: BLE001
        vorhanden, alt_xmp = None, b""
    neu_xmp = _xmp_neu(alt_xmp, w)
    try:                                                  # vorhandenes XMP-Objekt an Ort und Stelle ändern: ein neues
        if vorhanden is None:                             # Objekt bekäme im inkrementellen Modus u. U. die Nummer des
            raise LookupError                             # Querverweis-Datenstroms vom letzten Speichern
        vorhanden.set_data(neu_xmp)
    except Exception:                                     # noqa: BLE001
        strom = DecodedStreamObject()
        strom.set_data(neu_xmp)
        strom[NameObject("/Type")] = NameObject("/Metadata")
        strom[NameObject("/Subtype")] = NameObject("/XML")
        root[NameObject("/Metadata")] = writer._add_object(strom)
    if w.get("sprache"):
        root[NameObject("/Lang")] = TextStringObject(w["sprache"])
    elif "/Lang" in root:                                 # Sprache geleert: sonst käme die alte beim Einlesen wieder
        del root["/Lang"]
    try:
        with open(tmp, "wb") as f:
            writer.write(f)
        tmp.replace(pfad)
    except BaseException:
        files.weg(tmp)
        raise
    return True


def _lua_schreiben(pfad, w, neu_opf):
    d = _lua_lesen(pfad, streng=True)
    props = d.get("custom_props") if isinstance(d.get("custom_props"), dict) else {}
    if w.get("reihe"):
        props["series"] = w["reihe"]
        try:
            props["series_index"] = float(w["nummer"].replace(",", ".")) if w.get("nummer") else None
        except ValueError:
            props["series_index"] = None
        if props.get("series_index") is None:
            props.pop("series_index", None)
        elif float(props["series_index"]).is_integer():
            props["series_index"] = int(props["series_index"])
    else:
        props.pop("series", None)
        props.pop("series_index", None)
    d["custom_props"] = props
    dp = {"title": w.get("titel", ""), "authors": "\n".join(metadata.liste(w.get("autoren", ""), "&")),
          "description": w.get("klappentext", ""), "keywords": "\n".join(metadata.liste(w.get("schlagwoerter", ""), ",")),
          "language": w.get("sprache", "")}
    d["doc_props"] = {k: v for k, v in dp.items() if v}
    d["bookbench"] = {"opf": metadaten_block(neu_opf)}
    datei = _lua_datei(pfad)
    datei.parent.mkdir(parents=True, exist_ok=True)
    text = "-- " + str(datei.name) + "\nreturn " + lua_data.schreiben(d) + "\n"
    files.text_schreiben(datei, text)


def cover_schreiben(pfad, daten):
    """Eigenes Cover als <Buch>.sdr/cover.<endung> (wie KOReader); andere cover.* dort weg."""
    from bookbench.core import covers as kc
    info = kc.bild_info(daten)
    if not info:
        raise ValueError(_("the new cover is not a readable image"))
    endung = {"jpeg": "jpg", "png": "png", "gif": "gif", "webp": "webp"}.get(str(info[2]).lower(), "jpg")
    d = sidecar(pfad)
    d.mkdir(parents=True, exist_ok=True)
    neu = d / f"cover.{endung}"
    tmp = neu.with_name(neu.name + ".tmp")
    try:                                                  # erst das neue ganz schreiben, dann andere cover.* weg
        tmp.write_bytes(daten)
        tmp.replace(neu)
    except BaseException:
        files.weg(tmp)
        raise
    for n in COVER_NAMEN:
        if n != neu.name and (d / n).is_file():
            (d / n).unlink()


def speichern(pfad, neu_opf, cover=None):
    """Aufteilen und schreiben; True, wenn das PDF selbst geändert wurde (dann vorher sichern - das macht
    library.speichern, über pdf_aendert_sich())."""
    if not VERFUEGBAR:
        raise ValueError(_("PDF support is missing (Python package pypdf)"))
    w = _ziel_werte(neu_opf)
    geaendert = _pdf_schreiben(pfad, w)
    _lua_schreiben(pfad, w, neu_opf)
    if cover is not None:
        cover_schreiben(pfad, cover)
    return geaendert


def pdf_aendert_sich(pfad, neu_opf):
    """Muss das PDF selbst neu geschrieben werden? (für die Sicherung vorher)"""
    alt, __ = pdf_werte(pfad)
    w = _ziel_werte(neu_opf)
    return not all(metadata.gleich(f, alt.get(f, ""), w.get(f, "")) if f != "klappentext" else
                   _norm(alt.get(f)) == _norm(w.get(f))
                   for f in ("titel", "autoren", "klappentext", "schlagwoerter", "sprache", "datum", "verlag"))


# ---------------------------------------------------------------- Abgleich/Import (seit 3.2-beta2)
BUCHDATEN = ("custom_metadata.lua",) + COVER_NAMEN


def _da(p):
    """Gibt es die Datei? Seit 3.2-beta4 streng: fehlt sie, False; kann man nicht nachsehen (Zugriff verweigert,
    Reader weg …), wirft das den OSError weiter - statt sie wie is_file() stillschweigend als fehlend zu zählen."""
    import os
    import stat
    try:
        return stat.S_ISREG(os.stat(p).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def buchdaten(pfad):
    d = sidecar(pfad)
    return [d / n for n in BUCHDATEN if _da(d / n)]


def buchdaten_kopieren(quelle, ziel):
    """Buchdaten des PDFs mitkopieren; was in der Quelle fehlt, fällt am Ziel weg. Nicht lesbare Quelle → OSError
    (seit 3.2-beta4; vorher galt sie als fehlend, und die Daten am Ziel wurden gelöscht)."""
    qd, zd = sidecar(quelle), sidecar(ziel)
    for n in BUCHDATEN:
        q, z = qd / n, zd / n
        if _da(q):
            files.kopieren(q, z)
        elif _da(z):
            z.unlink()
