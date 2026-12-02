# -*- coding: utf-8 -*-
"""
models.py - E-Reader-Modelle: Name und Bildschirm. Kobo nach der Modellnummer, Kindle und PocketBook (seit
2.5-beta2) nach KOReaders eigenem Modellnamen.

Die Modellnummer steht im letzten Feld von .kobo/version, z. B.
  N428xxxxxxxxx,4.9.77,4.46.23852,4.9.77,4.9.77,00000000-0000-0000-0000-000000000390
Benutzt werden nur die letzten drei Ziffern ("390"); ältere Firmware schreibt die Zahl auch
ohne die Nullen davor. Die vier Zeichen vorn an der Seriennummer (N428) sind die Modellnummer
auf dem Typenschild, die ist aber nicht für jedes Gerät eindeutig dokumentiert.

Quellen (nachgesehen 18.11.2026, nicht aus dem Gedächtnis):
  Modellnummern   Calibre, src/calibre/devices/kobo/driver.py (390, 391, 393, 690, 691, 693) und
                  Cadmus/Plato, crates/core/src/device/metadata.rs (alle anderen)
  Auflösung, ppi  Plato, crates/core/src/device.rs; ppi gegengeprüft mit KOReader,
                  frontend/device/kobo/device.lua (display_dpi)
  Farbe           KOReader (hasColorScreen bei monza/spaColour, also Libra/Clara Colour und
                  die baugleichen tolino vision color und shine color)
Tolino-Geräte ab 2024 sind Kobo-Hardware und haben auch einen .kobo-Ordner.

Kindle und PocketBook legen nichts Lesbares mit dem Modell aufs Laufwerk (der Kindle nennt seine Seriennummer
nur im USB-Deskriptor). Aber KOReader schreibt beim Start in crash.log in seinem Ordner
    INFO  initializing for device KindlePaperWhite5
    INFO  framebuffer resolution: { h = 1648, w = 1236, … }      (Geom als serpent-Block; ältere: 1236x1648+0+0)
(frontend/device/generic/device.lua, Device:init). aus_koreader_log() liest das: der Name ist der Schlüssel in
MODELLE, die Auflösung gilt vor der Tabelle (sie stammt vom Gerät selbst, im Hochformat).

Quellen (nachgesehen 02.12.2026):
  Kindle/PocketBook-Namen, ppi, Farbe   KOReader, frontend/device/kindle/device.lua und pocketbook/device.lua
                  (model, display_dpi, hasColorScreen; Stand fea6c1f vom 01.12.2026). Kindle ohne display_dpi
                  (die alten 6-Zöller): 167 ppi, DX Graphite 150 ppi laut Wikipedia.
  Kindle-Auflösung  Wikipedia, Amazon Kindle (Tabelle der E-Ink-Geräte). Scribe (2025) und Scribe Colorsoft:
                  keine Pixelzahl veröffentlicht → None, dann zählt crash.log.
  PocketBook-Auflösung  nur InkPad 3 Pro (1404 × 1872) und InkPad (1200 × 1600) stehen in einer Quelle
                  (Wikipedia); die 6-Zoll-Geräte sind abgeleitet aus ppi und den üblichen 6-Zoll-E-Ink-Panels
                  (167 ppi = 600 × 800, 212 ppi = 758 × 1024, 300 ppi = 1072 × 1448). Alle anderen None: am Gerät
                  liest Bookbench die Auflösung aus crash.log, in der Auswahlliste fehlen sie.
"""
import re

# Nummer: (Name, Breite, Höhe, ppi, Farbe) - Breite/Höhe im Hochformat
MODELLE = {
    "310": ("Kobo Touch (A/B)", 600, 800, 167, False),
    "320": ("Kobo Touch (C)", 600, 800, 167, False),
    "330": ("Kobo Glo", 758, 1024, 212, False),
    "340": ("Kobo Mini", 600, 800, 200, False),
    "350": ("Kobo Aura HD", 1080, 1440, 265, False),
    "360": ("Kobo Aura", 758, 1024, 212, False),
    "370": ("Kobo Aura H2O", 1080, 1440, 265, False),
    "371": ("Kobo Glo HD", 1072, 1448, 300, False),
    "372": ("Kobo Touch 2.0", 600, 800, 167, False),
    "373": ("Kobo Aura ONE", 1404, 1872, 300, False),
    "374": ("Kobo Aura H2O Edition 2", 1080, 1440, 265, False),
    "375": ("Kobo Aura Edition 2", 758, 1024, 212, False),
    "376": ("Kobo Clara HD", 1072, 1448, 300, False),
    "377": ("Kobo Forma", 1440, 1920, 300, False),
    "378": ("Kobo Aura H2O Edition 2 (v2)", 1080, 1440, 265, False),
    "379": ("Kobo Aura Edition 2 (v2)", 758, 1024, 212, False),
    "380": ("Kobo Forma 32 GB", 1440, 1920, 300, False),
    "381": ("Kobo Aura ONE Limited Edition", 1404, 1872, 300, False),
    "382": ("Kobo Nia", 758, 1024, 212, False),
    "383": ("Kobo Sage", 1440, 1920, 300, False),
    "384": ("Kobo Libra H2O", 1264, 1680, 300, False),
    "386": ("Kobo Clara 2E", 1072, 1448, 300, False),
    "387": ("Kobo Elipsa", 1404, 1872, 227, False),
    "388": ("Kobo Libra 2", 1264, 1680, 300, False),
    "389": ("Kobo Elipsa 2E", 1404, 1872, 227, False),
    "390": ("Kobo Libra Colour", 1264, 1680, 300, True),
    "391": ("Kobo Clara BW", 1072, 1448, 300, False),
    "393": ("Kobo Clara Colour", 1072, 1448, 300, True),
    "395": ("Kobo Clara BW", 1072, 1448, 300, False),     # zweite Fassung, gleiche Hardware
    "690": ("tolino vision color", 1264, 1680, 300, True),
    "691": ("tolino shine (5th gen.)", 1072, 1448, 300, False),
    "693": ("tolino shine color", 1072, 1448, 300, True),
}
# KOReader-Modellname: (Name, Breite, Höhe, ppi, Farbe); Breite/Höhe None = unbekannt (siehe oben)
KINDLE = {
    "Kindle2": ("Kindle 2 / DX", 600, 800, 167, False),
    "KindleDXG": ("Kindle DX Graphite", 824, 1200, 150, False),
    "Kindle3": ("Kindle Keyboard", 600, 800, 167, False),
    "Kindle4": ("Kindle 4", 600, 800, 167, False),
    "KindleTouch": ("Kindle Touch", 600, 800, 167, False),
    "KindlePaperWhite": ("Kindle Paperwhite", 768, 1024, 212, False),
    "KindlePaperWhite2": ("Kindle Paperwhite 2", 768, 1024, 212, False),
    "KindleBasic": ("Kindle (7th gen.)", 600, 800, 167, False),
    "KindleVoyage": ("Kindle Voyage", 1072, 1448, 300, False),
    "KindlePaperWhite3": ("Kindle Paperwhite 3", 1072, 1448, 300, False),
    "KindleOasis": ("Kindle Oasis", 1072, 1448, 300, False),
    "KindleOasis2": ("Kindle Oasis 2", 1264, 1680, 300, False),
    "KindleBasic2": ("Kindle (8th gen.)", 600, 800, 167, False),
    "KindlePaperWhite4": ("Kindle Paperwhite 4", 1072, 1448, 300, False),
    "KindleBasic3": ("Kindle (10th gen.)", 600, 800, 167, False),
    "KindleOasis3": ("Kindle Oasis 3", 1264, 1680, 300, False),
    "KindlePaperWhite5": ("Kindle Paperwhite 5", 1236, 1648, 300, False),
    "KindlePaperWhite5SE": ("Kindle Paperwhite 5 Signature Edition", 1236, 1648, 300, False),
    "KindleBasic4": ("Kindle (11th gen., 2022)", 1072, 1448, 300, False),
    "KindleBasic5": ("Kindle (2024)", 1072, 1448, 300, False),
    "KindlePaperWhite6": ("Kindle Paperwhite 6", 1272, 1696, 300, False),
    "KindleScribe": ("Kindle Scribe (2022/2024)", 1860, 2480, 300, False),
    "KindleScribe3": ("Kindle Scribe (2025)", None, None, 300, False),
    "KindleColorSoft": ("Kindle Colorsoft", 1264, 1680, 300, True),
    "KindleScribeColorSoft": ("Kindle Scribe Colorsoft", None, None, 300, True),
}
POCKETBOOK = {
    "PB515": ("PocketBook Mini (515)", None, None, 200, False),
    "PB606": ("PocketBook Basic 4 (606)", 758, 1024, 212, False),
    "PB611": ("PocketBook Basic (611)", 600, 800, 167, False),
    "PB613B": ("PocketBook Basic (613)", 600, 800, 167, False),
    "PB614W": ("PocketBook Basic 2/3 (614)", 600, 800, 167, False),
    "PBBLux": ("PocketBook Basic Lux (615)", 758, 1024, 212, False),
    "PBBLux2": ("PocketBook Basic Lux 2 (616)", 758, 1024, 212, False),
    "PBBLux3": ("PocketBook Basic Lux 3 (617)", 758, 1024, 212, False),
    "PBBLux4": ("PocketBook Basic Lux 4 (618)", 758, 1024, 212, False),
    "PBVerseLite": ("PocketBook Verse Lite (619)", 758, 1024, 212, False),
    "PBTouch": ("PocketBook Touch (622)", 600, 800, 167, False),
    "PBTouchLux": ("PocketBook Touch Lux (623)", 758, 1024, 212, False),
    "PBBasicTouch": ("PocketBook Basic Touch (624)", 600, 800, 167, False),
    "PBBasicTouch2": ("PocketBook Basic Touch 2 (625)", 600, 800, 167, False),
    "PBLux3": ("PocketBook Touch Lux 2/3 (626)", 758, 1024, 212, False),
    "PBLux4": ("PocketBook Touch Lux 4 (627)", 758, 1024, 212, False),
    "PBTouchLux5": ("PocketBook Touch Lux 5 (628)", 758, 1024, 212, False),
    "PB629": ("PocketBook Verse (629)", 758, 1024, 212, False),
    "PBSense": ("PocketBook Sense (630)", 758, 1024, 212, False),
    "PBTouchHD": ("PocketBook Touch HD 1/2 (631)", 1072, 1448, 300, False),
    "PBTouchHDPlus": ("PocketBook Touch HD Plus/3 (632)", 1072, 1448, 300, False),
    "PBColor": ("PocketBook Color (633)", 1072, 1448, 300, True),
    "PB634": ("PocketBook Verse Pro (634)", 1072, 1448, 300, False),
    "PBVerseProColor": ("PocketBook Verse Pro Color (634K3)", 1072, 1448, 300, True),
    "PB635": ("PocketBook Verta (635)", None, None, 300, False),
    "PBAqua": ("PocketBook Aqua (640)", 600, 800, 167, False),
    "PBAqua2": ("PocketBook Aqua 2 (641)", 758, 1024, 212, False),
    "PBUltra": ("PocketBook Ultra (650)", 758, 1024, 212, False),
    "PB700": ("PocketBook Era (700)", None, None, 300, False),
    "PBEraColor": ("PocketBook Era Color (700K3)", None, None, 300, True),
    "PB710": ("PocketBook Era Lite (710)", None, None, 300, False),
    "PBInkPad3": ("PocketBook InkPad 3 (740)", None, None, 300, False),
    "PBInkPad3Pro": ("PocketBook InkPad 3 Pro (740-2)", 1404, 1872, 300, False),
    "PBInkPadColor": ("PocketBook InkPad Color (741)", None, None, 300, True),
    "PBInkPadColor2": ("PocketBook InkPad Color 2 (743C)", None, None, 300, True),
    "PBInkPadColor3": ("PocketBook InkPad Color 3 (743K3)", None, None, 300, True),
    "PBInkPad4": ("PocketBook InkPad 4 (743G)", None, None, 300, False),
    "PBColorLux": ("PocketBook Color Lux (801)", None, None, 125, True),
    "PBInkPad": ("PocketBook InkPad 1/2 (840)", 1200, 1600, 250, False),
    "PB970": ("PocketBook InkPad Lite (970)", None, None, 150, False),
    "PB1030": ("PocketBook InkPad One (1030)", None, None, 226, False),
    "PB1040": ("PocketBook InkPad X (1040)", None, None, 227, False),
}
ALLE = dict(MODELLE, **KINDLE, **POCKETBOOK)
STANDARD = "390"            # wenn nichts bekannt ist (Gerät des Entwicklers)


def modellnummer(version_text):
    """Letzte drei Ziffern des letzten Felds von .kobo/version, sonst ""."""
    felder = (version_text or "").strip().split(",")
    if len(felder) < 2:
        return ""
    m = re.search(r"(\d{1,3})\s*$", felder[-1])
    return m.group(1).zfill(3) if m else ""


def modell(nummer, aufloesung=None):
    """dict mit name, w, h, dpi, farbe, nummer - oder None, wenn unbekannt bzw. ohne Auflösung.
    nummer: Kobo-Modellnummer ("390") oder KOReader-Modellname ("KindlePaperWhite5", "PBLux4").
    aufloesung (w, h) bzw. "WxH" vom Gerät (crash.log) gilt vor der Tabelle."""
    d = ALLE.get(nummer or "")
    if not d:
        return None
    name, w, h, dpi, farbe = d
    a = aufloesung_lesen(aufloesung)
    if a:
        w, h = a
    if not w or not h:
        return None
    return {"nummer": nummer, "name": name, "w": w, "h": h, "dpi": dpi, "farbe": farbe}


def name(nummer):
    """Anzeigename auch für Modelle ohne bekannte Auflösung, sonst ""."""
    d = ALLE.get(nummer or "")
    return d[0] if d else ""


def aufloesung_lesen(wert):
    """(w, h) im Hochformat aus (w, h), "WxH" oder None."""
    if not wert:
        return None
    if isinstance(wert, str):
        m = re.match(r"\s*(\d+)\s*[x×]\s*(\d+)", wert)
        if not m:
            return None
        wert = (int(m.group(1)), int(m.group(2)))
    w, h = int(wert[0]), int(wert[1])
    if w <= 0 or h <= 0:
        return None
    return (min(w, h), max(w, h))


_LOG_GERAET = re.compile(r"initializing for device\s+(\S+)")
_LOG_AUFL = re.compile(r"framebuffer resolution:\s*(?:(\d+)x(\d+)\+|\{(.*?)\})", re.S)


def aus_koreader_log(text):
    """(KOReader-Modellname, (w, h) oder None) des letzten Starts in crash.log, sonst ("", None)."""
    text = text or ""
    starts = list(_LOG_GERAET.finditer(text))
    if not starts:
        return "", None
    letzter = starts[-1]
    name = letzter.group(1)
    rest = text[letzter.end():letzter.end() + 2000]
    m = _LOG_AUFL.search(rest)
    aufl = None
    if m:
        if m.group(1):
            aufl = (int(m.group(1)), int(m.group(2)))
        else:
            w = re.search(r"\bw\s*=\s*(\d+)", m.group(3))
            h = re.search(r"\bh\s*=\s*(\d+)", m.group(3))
            if w and h:
                aufl = (int(w.group(1)), int(h.group(1)))
    return name, aufloesung_lesen(aufl)


def auswahl():
    """[(Nummer, Anzeigetext)] für Auswahllisten: Kobo/tolino, Kindle, PocketBook, je nach Name sortiert, ohne doppelte
    Namen und ohne Modelle mit unbekannter Auflösung."""
    erg = []
    for tabelle in (MODELLE, KINDLE, POCKETBOOK):
        gesehen = set()
        for nr, (name, w, h, dpi, __) in sorted(tabelle.items(), key=lambda x: x[1][0].casefold()):
            if name not in gesehen and w and h:
                gesehen.add(name)
                erg.append((nr, f"{name} ({w} × {h}, {dpi} ppi)"))
    return erg
