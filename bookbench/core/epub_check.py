# -*- coding: utf-8 -*-
"""
epub_check.py - EPUB-Prüfung mit Reparieren auf Knopfdruck (seit 2.5-beta2), ohne Oberfläche.
Das Fenster dazu ist ui/epub_check_window.py, die Marke "epub" kommt aus Buch.epub_probleme (beim Einlesen).

Geprüft wird, was beim Lesen tatsächlich stört oder Werkzeuge (KOReader, Calibre, Kobo-Firmware) stolpern lässt -
keine vollständige epubcheck-Prüfung:

  mimetype          fehlt, nicht als erste Datei, komprimiert oder falscher Inhalt          → neu schreiben
  datei_fehlt       Manifest-Eintrag ohne Datei                                              → Eintrag (und Spine) weg
  nicht_im_manifest Inhaltsdatei (XHTML, CSS, Bild, Schrift) ohne Manifest-Eintrag           → Eintrag ergänzen
  spine             <itemref> auf eine unbekannte ID                                         → itemref weg
  opf_id            doppelte ID im OPF                                                       → spätere umbenennen
  cover             Titelbild nicht erklärt (kein cover-image/meta cover), aber eines da      → <meta name="cover">
                    (+ properties="cover-image" bei EPUB 3); meta cover auf eine unbekannte ID → richtigstellen
  verweis           Bild/CSS/Link auf eine Datei, die es nicht gibt                           → Bild/CSS-Verweis weg,
                                                                                               Link auflösen (Text bleibt)
  anker             Link auf eine Stelle (#id), die es in der Zieldatei nicht gibt            → nur die Datei anspringen
  toc               Inhaltsverzeichnis (NCX/nav) auf fehlende Datei (nicht reparierbar) oder fehlende Stelle (→ Datei)
  doppelte_id       dieselbe id zweimal in einer Datei                                       → spätere umbenennen
  xml               Datei ist kein gültiges XML (KOReader liest meist trotzdem)              → nur gemeldet

Repariert wird wie beim Cleaner im rohen Text (Spannen ersetzen), damit der Rest jeder Datei Byte für Byte bleibt;
vorher eine Sicherung. Verweise werden wie in toc_fix aufgelöst (relativ zur Datei, %-Kodierung, ohne ?Abfrage).

  pruefen(pfad)                  [Problem] eines Buchs (Fehler beim Öffnen: ein Problem "unlesbar", nicht reparierbar)
  kurz(probleme)                 [(kennung, anzahl)] zum Merken im Buch (Marke, Tooltip)
  reparieren(pfad, probleme, sicherungsordner, anzahl)   repariert die angehakten, Rückgabe: Anzahl
  ART_NAMEN                      Anzeigename je kennung (N_)
"""
import os
import posixpath
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote
from xml.parsers import expat

from bookbench.core import library as kd
from bookbench.i18n import N_

XHTML = (".xhtml", ".html", ".htm")
MEDIEN = {".xhtml": "application/xhtml+xml", ".html": "application/xhtml+xml", ".htm": "application/xhtml+xml",
          ".css": "text/css", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
          ".svg": "image/svg+xml", ".webp": "image/webp", ".ttf": "font/ttf", ".otf": "font/otf",
          ".woff": "font/woff", ".woff2": "font/woff2", ".ncx": "application/x-dtbncx+xml",
          ".js": "application/javascript", ".smil": "application/smil+xml", ".mp3": "audio/mpeg"}
NICHT_INHALT = {"mimetype", "meta-inf/container.xml", "meta-inf/encryption.xml", "meta-inf/manifest.xml",
                "meta-inf/metadata.xml", "meta-inf/rights.xml", "meta-inf/signatures.xml",
                "meta-inf/com.apple.ibooks.display-options.xml", "itunesmetadata.plist", "itunesartwork"}
ART_NAMEN = {
    "unlesbar": N_("Cannot be opened"), "mimetype": N_("mimetype file"), "datei_fehlt": N_("Manifest: file missing"),
    "nicht_im_manifest": N_("File not in the manifest"), "spine": N_("Reading order: unknown entry"),
    "opf_id": N_("OPF: duplicate ID"), "cover": N_("Cover"), "verweis": N_("Broken reference"),
    "anker": N_("Link to a missing place"), "toc": N_("Table of contents: broken entry"),
    "doppelte_id": N_("Duplicate ID"), "xml": N_("Not valid XML"),
}
ORDNUNG = tuple(ART_NAMEN)
_ATTR = re.compile(r"""([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_TAG = re.compile(r"<(?:\w+:)?(img|image|link|a|script|source|audio|video)\b[^>]*>", re.I)
_ID = re.compile(r"""\sid\s*=\s*(["'])(.*?)\1""", re.S)


class Problem:
    """Ein Befund. aenderungen: [(datei, start, ende, ersatz)] im rohen Text; mimetype_neu: Datei neu schreiben."""

    def __init__(self, kennung, datei, text, aenderungen=None, reparierbar=None, mimetype_neu=False, ort=""):
        self.kennung, self.datei, self.text, self.ort = kennung, datei, text, ort   # text: str oder [N_-Texte]
        self.aenderungen = aenderungen or []
        self.mimetype_neu = mimetype_neu
        self.reparierbar = bool(self.aenderungen or mimetype_neu) if reparierbar is None else reparierbar
        self.an = self.reparierbar           # in der Liste angehakt

    def __repr__(self):
        return f"Problem({self.kennung}, {self.datei}, {self.text!r})"


def _attr(tag):
    return {m.group(1).lower(): (m.group(2) if m.group(2) is not None else m.group(3)) for m in _ATTR.finditer(tag)}


def _attr_spanne(tag_text, name):
    """(start, ende) des Werts von Attribut name im Tag-Text, sonst None."""
    for m in _ATTR.finditer(tag_text):
        if m.group(1).lower() == name:
            g = 2 if m.group(2) is not None else 3
            return m.start(g), m.end(g)
    return None


def _lesen(z, name):
    roh = z.read(name)
    for kod in ("utf-8-sig", "cp1252"):
        try:
            return roh.decode(kod)
        except UnicodeDecodeError:
            pass
    return roh.decode("utf-8", "replace")


def _ziel(basis_datei, href):
    """(Datei im ZIP, Fragment) eines Verweises oder None für Externes/leere Verweise. Datei "" = dieselbe."""
    import html as _html
    href = _html.unescape((href or "").strip())
    if not href or re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I) or href.startswith("//"):
        return None
    pfad, __, frag = href.partition("#")
    pfad = pfad.split("?")[0]
    if not pfad:
        return "", unquote(frag)
    return posixpath.normpath(posixpath.join(posixpath.dirname(basis_datei), unquote(pfad))), unquote(frag)


def _neue_id(alt, belegt):
    i = 2
    while f"{alt}-{i}" in belegt:
        i += 1
    neu = f"{alt}-{i}"
    belegt.add(neu)
    return neu


def _rel(von_datei, nach):
    return posixpath.relpath(nach, posixpath.dirname(von_datei) or ".")


# ================================================================ Prüfen
def pruefen(pfad):
    try:
        with zipfile.ZipFile(pfad) as z:
            return _pruefen(z)
    except Exception as e:                              # kaputt: melden statt abbrechen
        return [Problem("unlesbar", "", str(e), reparierbar=False)]


def _pruefen(z):
    erg = []
    infos = z.infolist()
    namen = [i.filename for i in infos if not i.filename.endswith("/")]
    vorhanden = set(namen)
    klein = {n.lower(): n for n in namen}

    # ---------------- mimetype
    mt = next((i for i in infos if i.filename == "mimetype"), None)
    if mt is None:
        erg.append(Problem("mimetype", "mimetype", N_("missing"), mimetype_neu=True))
    else:
        inhalt = z.read("mimetype").decode("ascii", "replace").strip()
        maengel = []
        if infos[0].filename != "mimetype":
            maengel.append(N_("not the first file"))
        if mt.compress_type != zipfile.ZIP_STORED:
            maengel.append(N_("compressed"))
        if inhalt != "application/epub+zip":
            maengel.append(N_("wrong content"))
        if maengel:
            erg.append(Problem("mimetype", "mimetype", maengel, mimetype_neu=True))

    # ---------------- OPF
    from bookbench.core import blurbs
    opf_pfad, opf = blurbs.read_opf(z)
    basis = posixpath.dirname(opf_pfad)
    epub3 = re.search(r"""<(?:\w+:)?package\b[^>]*\bversion\s*=\s*["']3""", opf) is not None
    items = []                                          # (start, ende, attribute, voller Pfad)
    for m in re.finditer(r"<(?:\w+:)?item\b[^>]*?/?>", opf):
        a = _attr(m.group(0))
        voll = posixpath.normpath(posixpath.join(basis, unquote(a.get("href", "")))) if a.get("href") else ""
        items.append((m.start(), m.end(), a, voll))
    ids_opf = {}
    for m in _ID.finditer(opf):
        ids_opf.setdefault(m.group(2), []).append(m)
    belegt = set(ids_opf)
    for wert, treffer in ids_opf.items():
        for m in treffer[1:]:
            neu = _neue_id(wert, belegt)
            erg.append(Problem("opf_id", opf_pfad, wert, [(opf_pfad, m.start(2), m.end(2), neu)]))
    manifest_ids = {a.get("id") for __, __, a, __ in items if a.get("id")}
    im_manifest = {voll for __, __, __, voll in items if voll}
    spine = list(re.finditer(r"<(?:\w+:)?itemref\b[^>]*?/?>", opf))
    for s, e, a, voll in items:
        if voll and voll not in vorhanden:
            aend = [(opf_pfad, s, e, "")]
            for m in spine:
                if _attr(m.group(0)).get("idref") == a.get("id"):
                    aend.append((opf_pfad, m.start(), m.end(), ""))
            erg.append(Problem("datei_fehlt", opf_pfad, a.get("href", ""), aend))
    for m in spine:
        idref = _attr(m.group(0)).get("idref", "")
        if idref not in manifest_ids:
            erg.append(Problem("spine", opf_pfad, idref or "–", [(opf_pfad, m.start(), m.end(), "")]))
    ende_manifest = re.search(r"</(?:\w+:)?manifest\s*>", opf)
    m_man = re.search(r"<(\w+:)?manifest\b", opf)
    praefix = (m_man.group(1) or "") if m_man else ""         # opf:item, wenn das OPF opf:manifest schreibt
    for n in namen:
        if n in im_manifest or n == opf_pfad or n.lower() in NICHT_INHALT or n.lower().startswith("meta-inf/"):
            continue
        endung = os.path.splitext(n)[1].lower()
        if endung not in MEDIEN or endung == ".ncx" and any(v.lower().endswith(".ncx") for v in im_manifest):
            continue
        if ende_manifest is None:
            erg.append(Problem("nicht_im_manifest", n, n, reparierbar=False))
            continue
        neu_id = _neue_id("bookbench-item", belegt)
        zeile = f'<{praefix}item id="{neu_id}" href="{_rel(opf_pfad, n)}" media-type="{MEDIEN[endung]}"/>\n'
        erg.append(Problem("nicht_im_manifest", n, n, [(opf_pfad, ende_manifest.start(), ende_manifest.start(), zeile)]))

    # ---------------- Cover
    erg += _cover(opf, opf_pfad, items, epub3, vorhanden, z)

    # ---------------- Inhaltsdateien: XML, ids, Verweise
    texte, ids = {}, {}
    for n in namen:
        if n.lower().endswith(XHTML):
            texte[n] = _lesen(z, n)
    for n, t in texte.items():
        gesehen = {}
        for m in _ID.finditer(t):
            gesehen.setdefault(m.group(2), []).append(m)
        ids[n] = set(gesehen)
        belegt_n = set(gesehen)
        for wert, treffer in gesehen.items():
            for m in treffer[1:]:
                neu = _neue_id(wert, belegt_n)
                erg.append(Problem("doppelte_id", n, wert, [(n, m.start(2), m.end(2), neu)]))
        fehler = _xml_fehler(z.read(n))
        if fehler:
            erg.append(Problem("xml", n, fehler, reparierbar=False))
    for n, t in texte.items():
        erg += _verweise(n, t, vorhanden, klein, ids)

    # ---------------- Inhaltsverzeichnis
    erg += _toc(z, opf, opf_pfad, items, vorhanden, ids)
    return erg


def _xml_fehler(roh):
    p = expat.ParserCreate()
    p.UseForeignDTD(True)
    p.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    p.ExternalEntityRefHandler = lambda *a: 1           # &nbsp; aus der XHTML-DTD nicht nachladen
    try:
        p.Parse(roh, True)
    except expat.ExpatError as e:
        meldung = str(e)
        if "undefined entity" in meldung:               # benannte HTML-Entitäten: KOReader kennt sie
            return ""
        return meldung
    return ""


def _cover(opf, opf_pfad, items, epub3, vorhanden, z):
    bilder = [(s, e, a, voll) for s, e, a, voll in items
              if a.get("media-type", "").startswith("image/") and voll in vorhanden]
    if any("cover-image" in a.get("properties", "").split() for __, __, a, __ in bilder):
        return []
    metas = [(m, _attr(m.group(0))) for m in re.finditer(r"<(?:\w+:)?meta\b[^>]*?/?>", opf)]
    meta = next(((m, a) for m, a in metas if a.get("name") == "cover"), None)
    if meta and any(a.get("id") == meta[1].get("content") for __, __, a, __ in bilder):
        return []
    # Ein Bild, das wie ein Titelbild aussieht (Heuristik wie library.cover_pfad: id/Dateiname, sonst guide)
    ziel = next((b for b in bilder if "cover" in b[2].get("id", "").lower()
                 or "cover" in posixpath.basename(b[3]).lower()), None)
    if ziel is None:
        p = kd.cover_bild_pfad(z, opf, opf_pfad)
        ziel = next((b for b in bilder if b[3] == p), None) if p else None
    if ziel is None or not ziel[2].get("id"):
        return []
    s, e, a, voll = ziel
    aend = []
    if meta:                                            # meta cover zeigt auf eine unbekannte ID
        spanne = _attr_spanne(meta[0].group(0), "content")
        if spanne:
            aend.append((opf_pfad, meta[0].start() + spanne[0], meta[0].start() + spanne[1], a["id"]))
        text = N_("meta cover points to an unknown ID")
    else:
        ende = re.search(r"</(?:\w+:)?metadata\s*>", opf)
        if ende is None:
            return [Problem("cover", opf_pfad, N_("not declared"), reparierbar=False, ort=posixpath.basename(voll))]
        aend.append((opf_pfad, ende.start(), ende.start(), f'<meta name="cover" content="{a["id"]}"/>\n'))
        text = N_("not declared")
    if epub3:
        tag = opf[s:e]
        spanne = _attr_spanne(tag, "properties")
        if spanne:
            aend.append((opf_pfad, s + spanne[1], s + spanne[1], " cover-image"))
        else:
            einfuegen = s + len(tag) - (2 if tag.endswith("/>") else 1)
            aend.append((opf_pfad, einfuegen, einfuegen, ' properties="cover-image"'))
    return [Problem("cover", opf_pfad, text, aend, ort=posixpath.basename(voll))]


def _verweise(n, t, vorhanden, klein, ids):
    erg = []
    for m in _TAG.finditer(t):
        tag, name = m.group(0), m.group(1).lower()
        a = _attr(tag)
        if name == "a":
            attr = "href"
        elif name == "link":
            if "stylesheet" not in a.get("rel", "").lower():
                continue
            attr = "href"
        elif name == "image":
            attr = "xlink:href" if "xlink:href" in a else "href"
        else:
            attr = "src"
        if attr not in a:
            continue
        z = _ziel(n, a[attr])
        if z is None:
            continue
        datei, frag = z
        datei = datei or n
        if datei not in vorhanden:
            if name == "a":                             # Link auflösen: Start- und End-Tag weg, Text bleibt
                ende = re.compile(r"</(?:\w+:)?a\s*>", re.I).search(t, m.end())
                aend = [(n, m.start(), m.end(), "")] + ([(n, ende.start(), ende.end(), "")] if ende else [])
            elif name in ("img", "image", "link", "script"):
                aend = [(n, m.start(), m.end(), "")] if tag.endswith("/>") or name in ("img", "link") else []
                if name in ("image", "script") and not tag.endswith("/>"):
                    zu = re.compile(r"</(?:\w+:)?%s\s*>" % name, re.I).search(t, m.end())
                    aend = [(n, m.start(), zu.end(), "")] if zu else []
            else:
                aend = []
            hinweis = a[attr]
            if datei.lower() in klein and klein[datei.lower()] != datei:
                hinweis += " (≠ " + posixpath.basename(klein[datei.lower()]) + ")"
            erg.append(Problem("verweis", n, f"<{name}> {hinweis}", aend))
        elif frag and datei in ids and frag not in ids[datei] and name == "a":
            spanne = _attr_spanne(tag, "href")
            wert = tag[spanne[0]:spanne[1]]
            neu = wert.split("#")[0] or posixpath.basename(datei)
            erg.append(Problem("anker", n, a[attr], [(n, m.start() + spanne[0], m.start() + spanne[1], neu)]))
    return erg


def _toc(z, opf, opf_pfad, items, vorhanden, ids):
    from bookbench.core import toc_fix as tocfix
    erg = []
    __, tocs = tocfix.toc_files(z)
    for art, p in tocs:
        if p not in vorhanden:
            continue
        t = _lesen(z, p)
        muster = (r"<(?:\w+:)?content\b[^>]*?/?>" if art == "ncx" else r"<(?:\w+:)?a\b[^>]*>")
        for m in re.finditer(muster, t):
            attr = "src" if art == "ncx" else "href"
            a = _attr(m.group(0))
            if attr not in a:
                continue
            zl = _ziel(p, a[attr])
            if zl is None:
                continue
            datei, frag = zl
            datei = datei or p
            if datei not in vorhanden:
                erg.append(Problem("toc", p, a[attr], reparierbar=False))
            elif frag and datei in ids and frag not in ids[datei]:
                spanne = _attr_spanne(m.group(0), attr)
                wert = m.group(0)[spanne[0]:spanne[1]]
                erg.append(Problem("toc", p, a[attr],
                                   [(p, m.start() + spanne[0], m.start() + spanne[1], wert.split("#")[0])]))
    return erg


def kurz(probleme):
    """[(kennung, anzahl)] in fester Reihenfolge - so merkt sich das Buch seine Befunde (klein, im Einlese-Cache)."""
    zaehl = {}
    for p in probleme:
        zaehl[p.kennung] = zaehl.get(p.kennung, 0) + 1
    return [(k, zaehl[k]) for k in ORDNUNG if k in zaehl]


# ================================================================ Reparieren
def reparieren(pfad, probleme, sicherungsordner, anzahl=5):
    """Repariert die angehakten, reparierbaren Probleme (vorher Sicherung). Rückgabe: Anzahl reparierter."""
    pfad = Path(pfad)
    auswahl = [p for p in probleme if p.an and p.reparierbar]
    if not auswahl:
        return 0
    je_datei = {}
    for p in auswahl:
        for datei, s, e, neu in p.aenderungen:
            je_datei.setdefault(datei, []).append((datei, s, e, neu))
    geaendert = {}
    with zipfile.ZipFile(pfad) as z:
        for datei, aend in je_datei.items():
            # Überlappende Spannen (z. B. zwei Probleme am selben Tag): die erste gewinnt
            aend_ok, belegt = [], []
            for a in aend:
                if any(a[1] < e2 and s2 < a[2] for s2, e2 in belegt if a[1] != a[2]):
                    continue
                if a[1] != a[2]:
                    belegt.append((a[1], a[2]))
                aend_ok.append(a)
            text = _lesen(z, datei)
            for __, s, e, neu in sorted(aend_ok, key=lambda a: -a[1]):
                text = text[:s] + neu + text[e:]
            geaendert[datei] = text
    kd.sicherung_anlegen(pfad, sicherungsordner, anzahl)
    tmp = pfad.with_name(pfad.name + ".tmp")
    _schreiben(pfad, tmp, geaendert)
    os.replace(tmp, pfad)
    return len(auswahl)


def _schreiben(quelle, ziel, geaendert):
    """Kopie mit geänderten Dateien; mimetype immer zuerst, unkomprimiert, mit dem richtigen Inhalt."""
    with zipfile.ZipFile(quelle) as zin, zipfile.ZipFile(ziel, "w") as zout:
        zout.writestr(zipfile.ZipInfo("mimetype", date_time=(1980, 1, 1, 0, 0, 0)), b"application/epub+zip",
                      compress_type=zipfile.ZIP_STORED)
        for info in zin.infolist():
            if info.filename == "mimetype" or info.filename.endswith("/"):
                continue
            daten = geaendert[info.filename] if info.filename in geaendert else zin.read(info.filename)
            if isinstance(daten, str):
                daten = daten.encode("utf-8")
            zout.writestr(info, daten, compress_type=zipfile.ZIP_DEFLATED)
