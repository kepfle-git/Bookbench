# -*- coding: utf-8 -*-
"""
convert.py - Kindle-Bücher (AZW3, AZW, MOBI) beim Hinzufügen in EPUB umwandeln (seit 3.2-beta3), ohne Oberfläche.

Entscheidung des Nutzers (11.12.2026): die Originale bleiben erhalten - im Ordner „Originale“ der Bibliothek
(einstellbar, library.json "originale") unter demselben Unterpfad wie das EPUB, nur mit der alten Endung. Dort
stehen sie nicht in der Bücherliste, gehen nicht auf den E-Reader (nur .epub/.kepub/.pdf zählen als Bücher) und
wandern beim Löschen und Umbenennen mit (original_pfade).

Umgewandelt wird mit KindleUnpack (Paket „mobi“, GPL-3.0, passt zur Lizenz von Bookbench):
  KF8 (AZW3, neuere AZW/MOBI mit KF8-Teil)   KindleUnpack baut selbst ein EPUB. Das Cover landet dabei nur bei den
                                             gemeinsamen Bildern; Bookbench legt es wieder hinein (EXTH 201 =
                                             Cover-Offset ab dem ersten Bild-Datensatz) und deklariert es.
  MOBI 7 (altes Format)                     KindleUnpack liefert book.html + content.opf + toc.ncx; Bookbench
                                             macht daraus ein EPUB 2: XHTML (html.parser, ohne lxml), an den
                                             Seitenumbrüchen (<mbp:pagebreak/>) in Kapiteldateien geteilt, Sprungziele
                                             und Inhaltsverzeichnis umgeschrieben. Formatierung so gut, wie das alte
                                             Format sie hergibt („mit Abstrichen“).
Nicht umgewandelt: DRM (Verschlüsselungsfeld im PalmDOC-Kopf ≠ 0), Topaz, KFX - mit Meldung.
Reihen kennen die Kindle-Formate nicht; die übrigen Metadaten (Titel, Autor, Beschreibung, Sprache, Verlag …)
kommen aus dem OPF von KindleUnpack.

  ENDUNGEN                      Endungen, die umgewandelt werden
  ist_kindle(pfad)
  pruefen(pfad)                 {"art": "kf8"|"mobi7", "drm": bool, "titel", "cover": index|None} oder ValueError
  umwandeln(quelle, ziel_ordner) -> Pfad des EPUBs (im ziel_ordner), ValueError mit lesbarem Grund
  originale_ordner(wurzel)      Ordner der Originale dieser Bibliothek
  original_ziel(wurzel, rel_epub, quelle)   Pfad fürs Original zum EPUB rel_epub
  original_pfade(wurzel, rel)   vorhandene Originale zum Buch rel (zum Mitnehmen beim Löschen/Umbenennen)
"""
import contextlib
import html
import io
import os
import re
import shutil
import struct
import tempfile
import time
import zipfile
from html.parser import HTMLParser
from pathlib import Path

from bookbench.i18n import _

ENDUNGEN = (".azw3", ".azw", ".mobi")
ORDNER_STANDARD = "Originale"


def ist_kindle(pfad):
    return str(pfad).lower().endswith(ENDUNGEN)


# ---------------------------------------------------------------- Kopf lesen (PalmDB, MOBI, EXTH)
def pruefen(pfad):
    with open(pfad, "rb") as f:
        kopf = f.read(78)
        if len(kopf) < 78:
            raise ValueError(_("not a Kindle book"))
        art = kopf[60:68]
        if art[:3] == b"TPZ" or kopf[:4] in (b"TPZ0", b"TPZ1", b"TPZ3"):
            raise ValueError(_("Topaz books cannot be converted"))
        if art != b"BOOKMOBI":
            if kopf[:8] == b"\xeaDRMION\xee" or b"CONT" in kopf[:8]:
                raise ValueError(_("KFX books cannot be converted (convert them with Calibre and the KFX plugin)"))
            raise ValueError(_("not a Kindle book"))
        n = struct.unpack(">H", kopf[76:78])[0]
        tabelle = f.read(8 * n)
        offs = [struct.unpack(">I", tabelle[8 * i:8 * i + 4])[0] for i in range(n)]
        f.seek(offs[0])
        r0 = f.read((offs[1] if n > 1 else offs[0] + 4096) - offs[0])
    if len(r0) < 132 or r0[16:20] != b"MOBI":
        raise ValueError(_("not a Kindle book"))
    drm = struct.unpack(">H", r0[12:14])[0] != 0
    laenge = struct.unpack(">I", r0[20:24])[0]
    version = struct.unpack(">I", r0[36:40])[0]
    erstes_bild = struct.unpack(">I", r0[108:112])[0]
    exth = {}
    if struct.unpack(">I", r0[128:132])[0] & 0x40 and r0[16 + laenge:20 + laenge] == b"EXTH":
        e = 16 + laenge
        anzahl = struct.unpack(">I", r0[e + 8:e + 12])[0]
        p = e + 12
        for __ in range(anzahl):
            if p + 8 > len(r0):
                break
            t, ln = struct.unpack(">II", r0[p:p + 8])
            exth.setdefault(t, []).append(r0[p + 8:p + ln])
            p += max(ln, 8)
    cover = None
    if exth.get(201) and len(exth[201][0]) >= 4:
        off = struct.unpack(">I", exth[201][0][:4])[0]
        if off != 0xFFFFFFFF:
            cover = erstes_bild + off
    kf8 = version >= 8 or bool(exth.get(121))
    titel = ""
    if exth.get(503):
        titel = exth[503][0].decode("utf-8", "replace")
    return {"art": "kf8" if kf8 else "mobi7", "drm": drm, "titel": titel, "cover": cover}


# ---------------------------------------------------------------- Umwandeln
def umwandeln(quelle, ziel_ordner):
    """Kindle-Buch → EPUB im ziel_ordner (Name wie die Quelle, .epub). ValueError mit Grund."""
    info = pruefen(quelle)
    if info["drm"]:
        raise ValueError(_("protected with DRM - Bookbench cannot convert it"))
    try:
        import mobi
    except ImportError:
        raise ValueError(_("converting is missing (Python package mobi)")) from None
    ziel = Path(ziel_ordner) / (Path(quelle).stem + ".epub")
    Path(ziel_ordner).mkdir(parents=True, exist_ok=True)
    try:
        with contextlib.redirect_stdout(io.StringIO()):    # KindleUnpack schreibt viel nach stdout
            tmp, aus = mobi.extract(str(quelle))
    except Exception as e:                                 # noqa: BLE001
        raise ValueError(_("KindleUnpack could not read the book ({fehler})").format(fehler=e)) from None
    try:
        tmp = Path(tmp)
        bilder = {p.stem: p for p in (tmp / "mobi7" / "Images").glob("*")} if (tmp / "mobi7" / "Images").is_dir() else {}
        cover = None                                       # KindleUnpack nennt es coverNNNNN, sonst imageNNNNN
        if info["cover"] is not None:
            cover = bilder.get(f"cover{info['cover']:05d}") or bilder.get(f"image{info['cover']:05d}")
        if str(aus).lower().endswith(".epub"):
            _kf8_fertig(Path(aus), ziel, cover)
        else:
            _mobi7_epub(Path(aus).parent, ziel, cover)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ziel


def _uid_kennzeichnen(opf):
    """KindleUnpack schreibt die interne MOBI-Kennung (eine Zahl) als dc:identifier - Bookbench hielt sie für eine
    ISBN (Befund beim Handbuch). urn:mobi: davor macht sie eindeutig zu dem, was sie ist."""
    return re.sub(r'(<dc:identifier\b[^>]*>)\s*(\d+)\s*(</dc:identifier>)', r"\1urn:mobi:\2\3", opf)


def _opf_pfad(z):
    m = re.search(rb'full-path="([^"]+)"', z.read("META-INF/container.xml"))
    return m.group(1).decode() if m else "OEBPS/content.opf"


def _cover_eintragen(opf, href, mime):
    """Cover-Bild ins Manifest und <meta name="cover"> (EPUB 2), falls noch keins da ist."""
    if re.search(r'<meta\s+name="cover"', opf):
        return opf
    item = f'<item id="bb-cover" href="{html.escape(href)}" media-type="{mime}" />'
    opf = re.sub(r"(<manifest\b[^>]*>)", r"\1\n" + item.replace("\\", "\\\\"), opf, count=1)
    meta = '<meta name="cover" content="bb-cover" />'
    return re.sub(r"(</metadata>)", meta + r"\n\1", opf, count=1)


_MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif"}


def _kf8_fertig(epub, ziel, cover):
    """EPUB von KindleUnpack übernehmen; Cover nachtragen, wenn es fehlt."""
    with zipfile.ZipFile(epub) as z:
        opf_pfad = _opf_pfad(z)
        opf = z.read(opf_pfad).decode("utf-8", "replace")
        opf_neu = _uid_kennzeichnen(opf)
        extra = []
        if cover is not None and cover.is_file() and not re.search(r'<meta\s+name="cover"', opf):
            basis = opf_pfad.rsplit("/", 1)[0] + "/" if "/" in opf_pfad else ""
            href = "Images/cover" + cover.suffix.lower()
            opf_neu = _cover_eintragen(opf_neu, href, _MIME.get(cover.suffix.lower(), "image/jpeg"))
            extra = [(basis + href, cover.read_bytes())]
        if opf_neu != opf:
            _zip_neu(ziel, [(n, z.read(n)) for n in z.namelist() if n not in ("mimetype", opf_pfad)]
                     + [(opf_pfad, opf_neu.encode("utf-8"))] + extra)
            return
    shutil.copy2(epub, ziel)


def _zip_neu(ziel, dateien):
    tmp = Path(str(ziel) + ".tmp")
    with zipfile.ZipFile(tmp, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, daten in dateien:
            z.writestr(name, daten, compress_type=zipfile.ZIP_DEFLATED)
    os.replace(tmp, ziel)


# ---------------------------------------------------------------- MOBI 7 → EPUB 2
_LEER_TAGS = {"br", "hr", "img", "meta", "link", "input", "col", "area", "base", "wbr", "source"}
_WEG_TAGS = {"html", "head", "body", "title", "meta", "link", "style", "script", "guide", "reference"}


class _Xhtml(HTMLParser):
    """book.html (MOBI-HTML, nicht wohlgeformt) → Teile wohlgeformten XHTML-Körpers, geteilt an mbp:pagebreak."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.teile = [[]]
        self.offen = []
        self.ids = {}                                       # id → Teil

    def _schliessen_bis(self, tag):
        if tag not in self.offen:
            return
        while self.offen:
            t = self.offen.pop()
            self.teile[-1].append(f"</{t}>")
            if t == tag:
                break

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "mbp:pagebreak":
            zu = list(self.offen)
            for t in reversed(zu):
                self.teile[-1].append(f"</{t}>")
            self.teile.append([])
            for t in zu:                                    # offene Formatierung im neuen Teil wieder öffnen
                self.teile[-1].append(f"<{t}>")
            return
        if tag in _WEG_TAGS or ":" in tag:
            return
        if tag == "p" and "p" in self.offen:                # <p> in <p>: das alte schließen (wie im Browser)
            self._schliessen_bis("p")
        a = []
        for k, v in attrs:
            k = k.lower()
            if k in ("height", "width") and tag != "img" or ":" in k or not re.fullmatch(r"[a-z][a-z0-9_-]*", k):
                continue
            if k == "recindex":
                continue
            v = "" if v is None else v
            if k == "id":
                self.ids[v] = len(self.teile) - 1
            a.append(f' {k}="{html.escape(v, quote=True)}"')
        if tag == "img" and not any(x.startswith(" alt=") for x in a):
            a.append(' alt=""')
        if tag in _LEER_TAGS:
            self.teile[-1].append(f"<{tag}{''.join(a)} />")
        else:
            self.teile[-1].append(f"<{tag}{''.join(a)}>")
            self.offen.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        tag = tag.lower()
        if tag not in _LEER_TAGS and tag in self.offen and self.offen[-1] == tag:
            self._schliessen_bis(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _WEG_TAGS or ":" in tag or tag in _LEER_TAGS:
            return
        self._schliessen_bis(tag)

    def handle_data(self, data):
        self.teile[-1].append(html.escape(data, quote=False))

    def ende(self):
        for t in reversed(self.offen):
            self.teile[-1].append(f"</{t}>")
        self.offen = []
        return ["".join(t) for t in self.teile]


_XHTML = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
          '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n<html xmlns="http://www.w3.org/1999/xhtml">\n<head>\n'
          '<title>{titel}</title>\n<link rel="stylesheet" type="text/css" href="style.css" />\n</head>\n<body>\n{koerper}'
          '\n</body>\n</html>\n')
_CSS = ("p { margin: 0; text-indent: 1.2em; }\nh1, h2, h3, h4 { text-align: center; }\n"
        "img { max-width: 100%; }\n")


def _mobi7_epub(ordner, ziel, cover):
    html_text = (ordner / "book.html").read_text(encoding="utf-8", errors="replace")
    opf = (ordner / "content.opf").read_text(encoding="utf-8", errors="replace")
    ncx_pfad = ordner / "toc.ncx"
    ncx = ncx_pfad.read_text(encoding="utf-8", errors="replace") if ncx_pfad.is_file() else ""
    p = _Xhtml()
    p.feed(html_text)
    teile = [t for t in p.ende()]
    nicht_leer = [i for i, t in enumerate(teile) if re.sub(r"<[^>]+>|\s", "", t) or "<img" in t]
    if not nicht_leer:
        nicht_leer = [0]
    neu_index = {alt: n for n, alt in enumerate(nicht_leer)}

    def datei(i):
        # ein leerer Teil (zwei Umbrüche hintereinander) zählt zum nächsten nicht leeren
        while i not in neu_index and i < len(teile):
            i += 1
        return f"Text/part{neu_index.get(i, len(nicht_leer) - 1):04d}.xhtml"

    def ziel_von(anker):
        return f"{datei(p.ids.get(anker, 0))}#{anker}"

    titel = html.unescape(re.search(r"<dc:title>(.*?)</dc:title>", opf, re.S).group(1)) if "<dc:title>" in opf else ""
    dateien = []
    for alt in nicht_leer:
        koerper = re.sub(r'href="#([^"]+)"', lambda m: f'href="../{ziel_von(m.group(1))}"', teile[alt])
        koerper = re.sub(r'src="Images/', 'src="../Images/', koerper)
        dateien.append((f"OEBPS/{datei(alt)}", _XHTML.format(titel=html.escape(titel), koerper=koerper).encode("utf-8")))
    # Bilder
    bilder = []
    if (ordner / "Images").is_dir():
        for b in sorted((ordner / "Images").iterdir()):
            if b.suffix.lower() in _MIME:
                bilder.append(b)
                dateien.append((f"OEBPS/Images/{b.name}", b.read_bytes()))
    # Inhaltsverzeichnis: Sprungziele auf die geteilten Dateien
    if ncx:
        ncx = re.sub(r'src="book\.html#([^"]+)"', lambda m: f'src="{ziel_von(m.group(1))}"', ncx)
        ncx = re.sub(r'src="book\.html"', f'src="{datei(0)}"', ncx)
    else:
        ncx = ('<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" '
               'version="2005-1"><head></head><docTitle><text>' + html.escape(titel) + '</text></docTitle><navMap>'
               '<navPoint id="n1" playOrder="1"><navLabel><text>' + html.escape(titel) + '</text></navLabel>'
               f'<content src="{datei(0)}"/></navPoint></navMap></ncx>')
    dateien.append(("OEBPS/toc.ncx", ncx.encode("utf-8")))
    dateien.append(("OEBPS/Text/style.css", _CSS.encode("utf-8")))
    # OPF: Metadaten von KindleUnpack, Manifest und Spine neu
    meta = re.search(r"<metadata\b.*?</metadata>", opf, re.S)
    meta = re.sub(r"<!--.*?-->", "", meta.group(0), flags=re.S) if meta else \
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>' + html.escape(titel) + "</dc:title></metadata>"
    meta = re.sub(r'\s*<meta name="output encoding"[^>]*/>', "", meta)
    meta = _uid_kennzeichnen(meta)
    if 'xmlns:opf=' not in meta:
        meta = meta.replace("<metadata", '<metadata xmlns:opf="http://www.idpf.org/2007/opf"', 1)
    items = [f'<item id="t{n}" href="{datei(alt)}" media-type="application/xhtml+xml" />'
             for n, alt in enumerate(nicht_leer)]
    items += [f'<item id="img{n}" href="Images/{b.name}" media-type="{_MIME[b.suffix.lower()]}" />'
              for n, b in enumerate(bilder)]
    items += ['<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml" />',
              '<item id="css" href="Text/style.css" media-type="text/css" />']
    cover_id = None
    meta = re.sub(r'\s*<meta\s+name="cover"[^>]*/>', "", meta)   # zeigte auf KindleUnpacks alte IDs
    if cover is not None and cover in bilder:
        cover_id = f"img{bilder.index(cover)}"
        meta = meta.replace("</metadata>", f'<meta name="cover" content="{cover_id}" />\n</metadata>')
    opf_neu = ('<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
               'unique-identifier="uid">\n' + meta + "\n<manifest>\n" + "\n".join(items) + "\n</manifest>\n"
               '<spine toc="ncx">\n' + "\n".join(f'<itemref idref="t{n}" />' for n in range(len(nicht_leer)))
               + "\n</spine>\n</package>\n")
    if 'id="uid"' not in opf_neu:
        opf_neu = opf_neu.replace("</metadata>", f'<dc:identifier id="uid">{html.escape(titel or ziel.stem)}'
                                  "</dc:identifier>\n</metadata>", 1)
    container = ('<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:'
                 'container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-'
                 'package+xml"/></rootfiles></container>\n')
    _zip_neu(ziel, [("META-INF/container.xml", container.encode("utf-8")), ("OEBPS/content.opf", opf_neu.encode("utf-8"))]
             + dateien)


# ---------------------------------------------------------------- Originale
def originale_ordner(wurzel):
    from bookbench.core import book_import as bi
    name = str(bi.bibliothek_lesen(wurzel).get("originale") or ORDNER_STANDARD).strip().strip("/\\")
    if not name or ".." in Path(name).parts or Path(name).is_absolute():
        name = ORDNER_STANDARD
    return Path(wurzel) / name


def _ohne_endung(rel):
    rel = str(rel)
    for e in (".kepub.epub", ".epub", ".kepub", ".pdf"):
        if rel.lower().endswith(e):
            return rel[:-len(e)]
    return rel


def original_ziel(wurzel, rel_epub, quelle):
    return originale_ordner(wurzel) / (_ohne_endung(rel_epub) + Path(quelle).suffix.lower())


def original_pfade(wurzel, rel):
    if str(rel).lower().endswith(".pdf"):               # Originale gehören zum EPUB, nicht zum PDF gleichen Namens
        return []
    basis = originale_ordner(wurzel) / _ohne_endung(rel)
    return [basis.with_name(basis.name + e) for e in ENDUNGEN if basis.with_name(basis.name + e).is_file()]


def temp_ordner():
    """Neuer Arbeitsordner fürs Umwandeln. Reste früherer Läufe (älter als ein Tag) verschwinden dabei; bis 3.2-beta3
    blieben sie immer liegen."""
    for p in Path(tempfile.gettempdir()).glob("bookbench-umwandeln-*"):
        try:
            if time.time() - p.stat().st_mtime > 86400:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass
    return Path(tempfile.mkdtemp(prefix="bookbench-umwandeln-"))
