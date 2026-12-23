# -*- coding: utf-8 -*-
"""
plugins.py - Einstellungen der KOReader-Plugins Bookends und Bookshelf im KOReader-Profil (seit
1.4-beta2). Nur Logik, die Oberfläche steckt in ui/workbench_bookends.py
und ui/workbench_bookshelf.py.

Beide Plugins sind Fremd-Plugins (AndyHazz/bookends.koplugin, AndyHazz/bookshelf.koplugin, AGPL);
Bookbench liest und schreibt nur ihre Dateien, nichts aus ihrem Quelltext ist übernommen. Formate
nachgesehen in Bookends 5.31 und Bookshelf 6.6 (24.11.2026), Bookshelf zuletzt 6.8.0 (07.12.2026); beide ändern sich schnell, deshalb wird
alles Unbekannte beim Schreiben unverändert mitgenommen.

Bookends
  settings/bookends.lua               LuaSettings: enabled, active_preset_filename, pos_*, … (die
                                      sichtbaren Werte stammen aus der aktiven Vorlage: Bookends lädt
                                      sie bei jedem Start neu, "live settings == active preset file")
  settings/bookends_presets/*.lua     Vorlagen: return { name, description, author, defaults = {…},
                                      positions = { tl, tc, tr, bl, bc, br = { lines = {…},
                                      line_style = {…}, line_font_size = {…}, … } },
                                      progress_bars = {…}, text_color, … }
  Im laufenden KOReader übernimmt Bookends eine Vorlage mit Bookends:applyPresetFile(dateiname)
  (preset_manager.lua); die Werkbank ruft das über den Befehl "bookends <datei>" auf.
  Token-Liste: menu/tokens_catalogue.lua des installierten Plugins (zur Laufzeit gelesen).

Bookshelf
  settings/bookshelf/settings.lua     LuaSettings (seit Bookshelf 5.3; vorher settings/bookshelf.lua)
  Kein Neuladen im laufenden KOReader: die Werkbank startet nach einer Änderung neu (~1,2 s).

Entwürfe: Änderungen wirken erst nur in der Werkbank (Wegwerf-Kopie), "Speichern" schreibt sie ins
KOReader-Profil. Den Weg zurück auf den E-Reader gibt es ab 1.4-beta4.
"""
import copy
import re
from pathlib import Path

from bookbench.core import files
from bookbench.core import lua_data
from bookbench.i18n import N_, _

BOOKENDS = "bookends"
BOOKSHELF = "bookshelf"
BEKANNT = (BOOKENDS, BOOKSHELF)

POSITIONEN = (("tl", N_("Top left")), ("tc", N_("Top centre")), ("tr", N_("Top right")),
              ("bl", N_("Bottom left")), ("bc", N_("Bottom centre")), ("br", N_("Bottom right")))
POS_KENNUNGEN = tuple(k for k, __ in POSITIONEN)
STILE = (("regular", N_("Regular")), ("bold", N_("Bold")), ("italic", N_("Italic")),
         ("bolditalic", N_("Bold italic")))
# Felder je Zeile (Bookends Config.LINE_FIELDS): Listen bzw. Tabellen mit der Zeilennummer als Schlüssel
ZEILENFELDER = ("line_style", "line_font_size", "line_font_face", "line_v_nudge", "line_h_nudge",
                "line_uppercase", "line_page_filter", "line_bar_type", "line_bar_height", "line_bar_style",
                "line_bar_chapter_ticks", "line_bar_direction", "line_bar_unread_height", "line_bar_colors",
                "line_bar_markers")
# Allgemeine Werte einer Vorlage (defaults), mit Bookends' Vorgaben (main.lua loadSettings, bookends_config.lua)
ALLGEMEIN = (("font_size", N_("Font size"), None), ("font_scale", N_("Font scale (%)"), 100),
             ("margin_top", N_("Margin top"), 10), ("margin_bottom", N_("Margin bottom"), 10),
             ("margin_left", N_("Margin left"), 18), ("margin_right", N_("Margin right"), 18),
             ("overlap_gap", N_("Gap before overlapping (px)"), 50))
KUERZEN = (("center", N_("Shorten the centre first")), ("sides", N_("Shorten the sides first")))


# ================================================================ Erkennung
def ko_ordner(profil):
    return Path(profil) / "koreader"


def erkennen(profil):
    """Unterstützte Plugins im Profil: {name: {"ordner", "version"}} (nur Bookends und Bookshelf)."""
    erg = {}
    plugins = ko_ordner(profil) / "plugins"
    for name in BEKANNT:
        p = plugins / f"{name}.koplugin"
        if (p / "main.lua").is_file():
            erg[name] = {"ordner": p, "version": plugin_version(p)}
    return erg


def plugin_version(ordner):
    try:
        text = (Path(ordner) / "_meta.lua").read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r'\bversion\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else ""


def _profil_geaendert(profil, teil):
    """Merkt im Profil, dass Bookbench dort etwas geändert hat (Warnung vor "Vom E-Reader")."""
    from bookbench.preview import emulator as kv
    alt = kv._marke_lesen(profil).get("bookbench_geaendert") or []
    if teil not in alt:
        kv._marke_schreiben(profil, {"bookbench_geaendert": sorted(set(alt) | {teil})})


def profil_geaendert(profil):
    from bookbench.preview import emulator as kv
    return list(kv._marke_lesen(profil).get("bookbench_geaendert") or [])


# ================================================================ LuaSettings
def einstellungen_lesen(pfad, streng=False):
    """LuaSettings-Datei als dict ({} wenn sie fehlt oder kaputt ist). streng (seit 3.2-beta4): kaputt oder nicht
    lesbar → OSError; {} nur, wenn sie fehlt oder ganz leer ist."""
    try:
        w = lua_data.datei_lesen(pfad)
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, ValueError) as e:
        try:
            leer = not Path(pfad).read_bytes().strip()
        except OSError:
            leer = False
        if streng and not leer:
            raise OSError(_("{datei} could not be read: {fehler}").format(datei=Path(pfad).name, fehler=e)) from e
        return {}
    return w if isinstance(w, dict) else {}


def einstellungen_schreiben(pfad, setzen=None, loeschen=()):
    """Einzelne Schlüssel einer LuaSettings-Datei setzen/löschen, der Rest bleibt wörtlich stehen
    (emulator.einstellungen_anpassen kann nur einfache Werte, hier gehen auch Tabellen)."""
    from bookbench.preview import emulator as kv
    pfad = Path(pfad)
    kopf, eintraege, fuss = kv.lua_datei_zerlegen(pfad)
    setzen = setzen or {}
    neu = {k: t for k, t in eintraege if k not in setzen and k not in loeschen}
    for k, w in setzen.items():
        if w is None:
            neu.pop(k, None)
        else:
            neu[k] = f'    [{lua_data.zeichenkette(k)}] = {lua_data.schreiben(w, 1)},\n'
    files.text_schreiben(pfad, kopf + "".join(neu[k] for k in sorted(neu)) + fuss)


# ================================================================ Bookends
def vorlagen_ordner(ko):
    return Path(ko) / "settings" / "bookends_presets"


def bookends_datei(ko):
    return Path(ko) / "settings" / "bookends.lua"


def vorlagen(ko):
    """[{"datei", "name", "fehler"}] aller Vorlagen, nach Namen sortiert."""
    erg = []
    ordner = vorlagen_ordner(ko)
    for p in sorted(ordner.glob("*.lua")) if ordner.is_dir() else []:
        try:
            d = lua_data.datei_lesen(p)
            erg.append({"datei": p.name, "name": (d.get("name") if isinstance(d, dict) else None) or p.stem,
                        "fehler": "" if isinstance(d, dict) else _("not a table")})
        except (OSError, lua_data.LuaFehler) as e:
            erg.append({"datei": p.name, "name": p.stem, "fehler": str(e)})
    return sorted(erg, key=lambda v: v["name"].lower())


def vorlage_lesen(ko, datei):
    d = lua_data.datei_lesen(vorlagen_ordner(ko) / datei)
    if not isinstance(d, dict):
        raise lua_data.LuaFehler(_("not a table"))
    return d


def vorlage_schreiben(ko, datei, daten):
    """Schreibt eine Vorlage so, wie Bookends selbst es tut (Kopfzeile + return { … })."""
    ordner = vorlagen_ordner(ko)
    ordner.mkdir(parents=True, exist_ok=True)
    name = daten.get("name") or Path(datei).stem
    text = f"-- Bookends preset: {name}\nreturn {lua_data.schreiben(daten)}\n"
    tmp = ordner / (datei + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(ordner / datei)


def dateiname(ko, name, ausser=None):
    """Freier Dateiname für eine neue Vorlage (wie Bookends' sanitizePresetFilename: Kleinbuchstaben,
    Unterstriche, .lua)."""
    stamm = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "preset"
    vorhanden = {p.name for p in vorlagen_ordner(ko).glob("*.lua")} - {ausser}
    datei, n = f"{stamm}.lua", 2
    while datei in vorhanden:
        datei, n = f"{stamm}_{n}.lua", n + 1
    return datei


def bookends_stand(ko):
    """{"an": bool, "aktiv": Dateiname der aktiven Vorlage oder None}."""
    e = einstellungen_lesen(bookends_datei(ko))
    return {"an": bool(e.get("enabled", False)), "aktiv": e.get("active_preset_filename")}


def bookends_setzen(ko, an=None, aktiv=None):
    setzen = {}
    if an is not None:
        setzen["enabled"] = bool(an)
    if aktiv is not None:
        setzen["active_preset_filename"] = aktiv
        setzen["manual_active_preset_filename"] = aktiv
    if setzen:
        einstellungen_schreiben(bookends_datei(ko), setzen)


def leere_vorlage(name):
    return {"name": name, "positions": {k: {"lines": []} for k in POS_KENNUNGEN}}


def zeilen(daten, pos):
    p = (daten.get("positions") or {}).get(pos) or {}
    z = p.get("lines") or []
    if isinstance(z, dict):                       # Lücken (sollte nicht vorkommen): nach Nummer ordnen
        z = [z[k] for k in sorted(k for k in z if isinstance(k, int))]
    return [str(x) for x in z]


def zeilenwert(daten, pos, feld, nr):
    """Wert eines Zeilenfelds (nr ab 1) oder None."""
    w = ((daten.get("positions") or {}).get(pos) or {}).get(feld)
    if isinstance(w, list):
        return w[nr - 1] if 0 < nr <= len(w) else None
    if isinstance(w, dict):
        return w.get(nr)
    return None


def _feld_als_dict(w):
    if isinstance(w, list):
        return {i + 1: x for i, x in enumerate(w)}
    if isinstance(w, dict):
        return {k: v for k, v in w.items() if isinstance(k, int)}
    return {}


def zeilenwert_setzen(daten, pos, feld, nr, wert):
    p = daten.setdefault("positions", {}).setdefault(pos, {"lines": []})
    d = _feld_als_dict(p.get(feld))
    if wert is None:
        d.pop(nr, None)
    else:
        d[nr] = wert
    p[feld] = d if d else None
    if p[feld] is None:
        del p[feld]


def zeilen_setzen(daten, pos, neue):
    """Neue Zeilen einer Position. Die Felder je Zeile (Stil, Größe, …) wandern mit ihrer Zeile:
    erst gleiche Stelle mit gleichem Text, dann gleicher Text an anderer Stelle (eingefügte/gelöschte
    Zeilen), bei gleicher Zeilenzahl zuletzt die gleiche Stelle (Zeile wurde bearbeitet). Neue Zeilen
    bekommen keine Felder."""
    p = daten.setdefault("positions", {}).setdefault(pos, {"lines": []})
    alte = zeilen(daten, pos)
    neue = list(neue)
    zuordnung = {}
    frei = set(range(1, len(alte) + 1))
    for i, z in enumerate(neue, 1):
        if i in frei and alte[i - 1] == z:
            zuordnung[i] = i
            frei.discard(i)
    for i, z in enumerate(neue, 1):
        if i not in zuordnung:
            j = next((j for j in sorted(frei) if alte[j - 1] == z), None)
            if j is not None:
                zuordnung[i] = j
                frei.discard(j)
    if len(alte) == len(neue):
        for i in range(1, len(neue) + 1):
            if i not in zuordnung and i in frei:
                zuordnung[i] = i
                frei.discard(i)
    for feld in ZEILENFELDER:
        if feld not in p:
            continue
        alt = _feld_als_dict(p[feld])
        neu = {i: alt[j] for i, j in zuordnung.items() if j in alt}
        if neu:
            p[feld] = neu
        else:
            del p[feld]
    p["lines"] = neue


# ---- Seitenfilter und Balken in einer Zeile (seit 1.4-beta7; Bookends bookends_line_editor.lua)
SEITEN = ((None, N_("All pages")), ("odd", N_("Odd pages only")), ("even", N_("Even pages only")))
BALKEN_ARTEN = (("chapter", N_("Chapter")), ("book", N_("Book")))
BALKEN_STRICHE = (("off", N_("No chapter ticks")), ("level1", N_("Ticks: top level")),
                  ("level2", N_("Ticks: top 2 levels")), ("all", N_("Ticks: all levels")))
BALKEN_STILE = (("bordered", N_("Bordered")), ("solid", N_("Solid")), ("rounded", N_("Rounded")),
                ("metro", N_("Metro")), ("wavy", N_("Wave")), ("radial", N_("Radial")),
                ("radial_hollow", N_("Radial hollow")), ("pacman", N_("Pacman")))
RICHTUNGEN = (("ltr", N_("Left to right")), ("rtl", N_("Right to left")), ("ttb", N_("Top to bottom")),
              ("btt", N_("Bottom to top")))
ALTE_BALKENARTEN = {"book_ticks": "level1", "book_ticks2": "level2", "book_ticks_all": "all"}


def hat_balken(zeile):
    return "%bar" in (zeile or "")


def zeilenbalken(daten, pos, nr):
    """Balken einer Zeile als {art, striche, stil, richtung, dicke, ungelesen} mit Bookends' Vorgaben
    (Kapitel, ohne Striche, umrandet, links nach rechts, Dicke None = wie die Schrift). Alte Arten
    ("book_ticks" …) werden wie in Bookends gelesen."""
    art = zeilenwert(daten, pos, "line_bar_type", nr) or "chapter"
    striche = zeilenwert(daten, pos, "line_bar_chapter_ticks", nr) or "off"
    if art in ALTE_BALKENARTEN:
        art, striche = "book", ALTE_BALKENARTEN[art]
    if art != "book":
        art, striche = "chapter", "off"
    return {"art": art, "striche": striche,
            "stil": zeilenwert(daten, pos, "line_bar_style", nr) or "bordered",
            "richtung": zeilenwert(daten, pos, "line_bar_direction", nr) or "ltr",
            "dicke": zeilenwert(daten, pos, "line_bar_height", nr),
            "ungelesen": zeilenwert(daten, pos, "line_bar_unread_height", nr)}


def zeilenbalken_setzen(daten, pos, nr, werte):
    """Gegenstück zu zeilenbalken(); Vorgaben werden nicht gespeichert (wie Bookends)."""
    art = werte.get("art") or "chapter"
    striche = werte.get("striche") or "off"
    dicke, ungelesen = werte.get("dicke"), werte.get("ungelesen")
    for feld, wert in (("line_bar_type", None if art == "chapter" else art),
                       ("line_bar_chapter_ticks", None if art == "chapter" or striche == "off" else striche),
                       ("line_bar_style", None if werte.get("stil") in (None, "bordered") else werte["stil"]),
                       ("line_bar_direction", None if werte.get("richtung") in (None, "ltr") else werte["richtung"]),
                       ("line_bar_height", dicke),
                       ("line_bar_unread_height", None if ungelesen is None or ungelesen == dicke else ungelesen)):
        zeilenwert_setzen(daten, pos, feld, nr, wert)


# ---- Farben, Schrift je Zeile, Balkenfarben und Markierungen (seit 2.2-beta2)
# Bookends speichert Farben wie Bookshelf: {hex="#RRGGBB"}, {grey=N} (r=g=b) oder false (durchsichtig);
# farbe_hex/farbe_wert unten lesen und schreiben das. Eine Textfarbe je Zeile gibt es in Bookends nicht:
# Text-, Symbol- und Hintergrundfarbe gelten für die ganze Vorlage (PRESET_OPTIONAL_KEYS), einzelne Teile
# einer Zeile färbt [c=#RRGGBB]…[/c] im Text.
TEXTFARBEN = (("text_color", N_("Text"), N_("book text colour")), ("symbol_color", N_("Symbols"), N_("like the text")))
HINTERGRUND = ("background_color", "background_color_top", "background_color_bottom")
# Felder von colors (je Balken) bzw. line_bar_colors[i] (je Zeile); Bookends menu/colours_menu.lua
BALKEN_FARBEN = (("fill", N_("Read part")), ("bg", N_("Unread part")), ("tick", N_("Chapter ticks")),
                 ("border", N_("Border")), ("invert", N_("Ticks on the read part")))
BALKEN_FARBEN_ZAHLEN = (("tick_height_pct", N_("Tick height (%)"), 100), ("tick_width_multiplier", N_("Tick width (×)"), 2),
                        ("border_thickness", N_("Border thickness (px)"), 1))
MARKEN_ARTEN = (("off", N_("Off")), ("session", N_("Start of session")), ("book_open", N_("Book opened")),
                ("bookmarks", N_("Bookmarks")), ("today", N_("Today")))
MARKEN_STILE = (("chevron", N_("Chevron")), ("solid", N_("Solid")))
MARKEN_PLAETZE = (("top", N_("Top marker")), ("bottom", N_("Bottom marker")))
FORMAT_TAGS = (("b", N_("Bold")), ("i", N_("Italic")), ("u", N_("Underlined")))
SCHRIFT_FAMILIEN = (("ui", N_("UI font")), ("serif", N_("Serif")), ("sans-serif", N_("Sans-serif")),
                    ("monospace", N_("Monospace")), ("cursive", N_("Cursive")), ("fantasy", N_("Fantasy")))
LAUFWERK = {"kobo": "/mnt/onboard", "kindle": "/mnt/us", "pocketbook": "/mnt/ext1"}
SCHRIFTDATEIEN = {".ttf", ".otf", ".ttc", ".cff", ".woff", ".woff2"}


def hintergrund(daten, abschnitt):
    """Füllfarbe hinter oben bzw. unten (eigener Schlüssel, sonst background_color; Colour.backgroundFor)."""
    eigen = daten.get(f"background_color_{abschnitt}")
    return eigen if eigen is not None else daten.get("background_color")


def hintergrund_setzen(daten, oben, unten):
    """Wie Colour.storeBackground: gleich (auch beide aus) -> background_color, sonst je Abschnitt."""
    for k in HINTERGRUND:
        daten.pop(k, None)
    if oben == unten:
        if oben is not None:
            daten["background_color"] = oben
    else:
        if oben is not None:
            daten["background_color_top"] = oben
        if unten is not None:
            daten["background_color_bottom"] = unten


def _schrift_wurzeln(profil, art):
    """[(Ordner im Profil, Präfix auf dem Gerät)]: KOReaders fonts/ heißt auf dem Gerät "./fonts" (FontList
    sucht relativ zum KOReader-Ordner), die Schriftordner des Geräts (EXT_FONT_DIR) "<Laufwerk>/<ordner>"."""
    from bookbench.device import device as kg
    from bookbench.preview import emulator as kv
    basis = kv.schriften_ordner(profil)
    art = art if art in kg.ARTEN else "kobo"
    erg = [(basis / "koreader", "./fonts")]
    for i, rel in enumerate(kg.ARTEN[art]["schriften"]):
        erg.append((basis / ("geraet" if i == 0 else f"geraet{i + 1}"), f"{LAUFWERK.get(art, '/mnt/onboard')}/{rel}"))
    return erg


def bookends_schriften(profil, art):
    """[(wert, anzeigename)] für Bookends' Schrift je Zeile: zuerst die Familien (@family:…), dann je
    Schriftfamilie des Profils die Grunddatei (wie Bookends' Auswahl: Regular vor Fett/Kursiv), als Pfad auf
    dem Gerät. Braucht Pillow für die Namen; ohne Pillow der Dateiname."""
    erg = [(f"@family:{k}", None) for k, __ in SCHRIFT_FAMILIEN]
    try:
        from PIL import ImageFont
    except ImportError:
        ImageFont = None
    familien = {}
    for ordner, praefix in _schrift_wurzeln(profil, art):
        if not ordner.is_dir():
            continue
        for p in sorted(ordner.rglob("*")):
            if p.suffix.lower() not in SCHRIFTDATEIEN or "nerdfonts" in p.parts or p.name.startswith("."):
                continue
            name, schnitt = None, ""
            if ImageFont:
                try:
                    name, schnitt = ImageFont.truetype(str(p), 10).getname()
                except (OSError, ValueError):
                    name = None
            if not name:
                name = re.split(r"[-_](Regular|Bold|Italic|Medium|Light|Book|Roman)", p.stem, flags=re.I)[0]
            klein = (schnitt or p.stem).lower()
            rang = 0 if klein in ("regular", "normal", "book", "roman") else (
                2 if any(w in klein for w in ("bold", "italic", "oblique")) else 1)
            wert = praefix + "/" + p.relative_to(ordner).as_posix()
            if name not in familien or rang < familien[name][0]:
                familien[name] = (rang, wert)
    erg += [(wert, name) for name, (__, wert) in sorted(familien.items(), key=lambda x: x[0].lower())]
    return erg


def schrift_lokal(wert, profil, art):
    """Schrift-Pfad vom Gerät -> Datei im Profil (für die Werkbank); Familien und Unbekanntes bleiben."""
    if not isinstance(wert, str) or wert.startswith("@family:"):
        return wert
    for ordner, praefix in _schrift_wurzeln(profil, art):
        if wert.startswith(praefix + "/"):
            lokal = ordner / wert[len(praefix) + 1:]
            if lokal.is_file():
                return str(lokal)
    return wert


def vorlage_fuer_werkbank(daten, profil, art):
    """Kopie einer Vorlage mit Schriftpfaden, die der Desktop-KOReader findet."""
    kopie = copy.deepcopy(daten)
    for p in (kopie.get("positions") or {}).values():
        if not isinstance(p, dict) or "line_font_face" not in p:
            continue
        faces = p["line_font_face"]
        if isinstance(faces, dict):
            p["line_font_face"] = {k: schrift_lokal(v, profil, art) for k, v in faces.items()}
        elif isinstance(faces, list):
            p["line_font_face"] = [schrift_lokal(v, profil, art) for v in faces]
    return kopie


# Schriften, die Bookshelf selbst mitbringt (bundled; als bloßer Dateiname gespeichert, KOReader findet sie im
# Schriftordner, in den Bookshelf sie beim Start kopiert) - seit 3.0-alpha1 im Hero-Editor wählbar
BOOKSHELF_SCHRIFTEN = (("Inter-ExtraBold.ttf", "Inter ExtraBold"), ("Caveat-Regular.ttf", "Caveat"),
                       ("RobotoCondensed-Regular.ttf", "Roboto Condensed"))


def hero_schriften(profil, art):
    """[(wert, name)] für die Schrift einer Hero-Zeile: Bookshelfs eigene, dann die des Profils (Gerätepfade wie in
    Bookends; KOReaders Familien kennt Bookshelf hier nicht)."""
    eigene = [(w, f"{n} (Bookshelf)") for w, n in BOOKSHELF_SCHRIFTEN]
    return eigene + [(w, n) for w, n in bookends_schriften(profil, art) if not w.startswith("@family:")]


def _schriftdateien(profil, art, plugin_ordner=None):
    dateien = []
    wurzeln = [o for o, __ in _schrift_wurzeln(profil, art)]
    if plugin_ordner:
        wurzeln.append(Path(plugin_ordner) / "fonts")       # Bookshelfs eigene, die es in den Schriftordner kopiert
    for ordner in wurzeln:
        if ordner.is_dir():
            dateien += [p for p in ordner.rglob("*") if p.suffix.lower() in SCHRIFTDATEIEN]
    return dateien


def kursiv_vorhanden(wert, profil, art, plugin_ordner=None):
    """Findet Bookshelf zur Schrift einer Hero-Zeile eine Kursiv-Datei? Wie BFont.variantOf: erst über den Namen
    (Regular -> Italic, …-Italic, … Italic, …Italic), dann über die Schriftdaten (gleiche Familie, kursiv; braucht
    Pillow). Ohne Schrift (Vorgabe = Oberflächenschrift) gilt ja."""
    if not wert:
        return True
    base = Path(str(wert)).stem
    wunsch = set()
    if re.search("regular", base, re.I):
        wunsch.add(re.sub("regular", "Italic", base, flags=re.I).lower())
    wunsch |= {(base + "-Italic").lower(), (base + " Italic").lower(), (base + "Italic").lower()}
    dateien = _schriftdateien(profil, art, plugin_ordner)
    if any(d.stem.lower() in wunsch for d in dateien):
        return True
    try:
        from PIL import ImageFont
    except ImportError:
        return False
    eigene = schrift_lokal(wert, profil, art)
    quelle = Path(eigene) if Path(str(eigene)).is_absolute() and Path(eigene).is_file() else \
        next((d for d in dateien if d.name == Path(str(wert)).name), None)
    if quelle is None:
        return False
    try:
        familie = ImageFont.truetype(str(quelle), 10).getname()[0]
    except (OSError, ValueError):
        return False
    for d in dateien:
        if d == quelle:
            continue
        try:
            fam, schnitt = ImageFont.truetype(str(d), 10).getname()
        except (OSError, ValueError):
            continue
        s = (schnitt or "").lower()
        if fam == familie and ("italic" in s or "oblique" in s) and "bold" not in s:
            return True
    return False


# Stil-Tags, die Bookshelf in Hero-Zeilen verwirft (stripStyleTags in bookshelf_hero_card.lua): [b] [i] [u] immer,
# [size=…] auch - außer Bookbenchs Patch 2-bookbench-subtitle setzt es in Titel/Autor/Metadaten um (seit 2.8-beta4)
HERO_GROESSE_MIT_PATCH = ("title", "author", "metadata")


def hero_token_erlaubt(token, kennung, patch_da):
    t = token.strip().lower()
    if re.match(r"\[/?[biu]\]", t):
        return False
    if t.startswith("[size") or t.startswith("[/size"):
        return bool(patch_da and kennung in HERO_GROESSE_MIT_PATCH)
    return True


def hero_fuer_werkbank(regions, profil, art):
    """hero_regions mit Schriftpfaden, die der Desktop-KOReader findet, oder None, wenn nichts umzustellen ist."""
    if not isinstance(regions, dict):
        return None
    kopie, geaendert = copy.deepcopy(regions), False
    for zeile in kopie.values():
        if isinstance(zeile, dict) and isinstance(zeile.get("font_face"), str):
            lokal = schrift_lokal(zeile["font_face"], profil, art)
            if lokal != zeile["font_face"]:
                zeile["font_face"], geaendert = lokal, True
    return kopie if geaendert else None


def format_einfuegen(text, anfang, ende, tag, farbe=None):
    """[tag]…[/tag] bzw. [c=#RRGGBB]…[/c] um text[anfang:ende]; gibt (neuer Text, Cursor) zurück (Cursor
    hinter der Auswahl bzw. zwischen den Tags, wenn nichts gewählt war)."""
    auf = f"[c={farbe}]" if tag == "c" else f"[{tag}]"
    zu = f"[/{tag}]"
    neu = text[:anfang] + auf + text[anfang:ende] + zu + text[ende:]
    return neu, (ende + len(auf) + len(zu)) if ende > anfang else anfang + len(auf)


# ---- Fortschrittsbalken über die ganze Breite (seit 1.4-beta7; Bookends menu/progress_bar_menu.lua)
BALKEN_ANZAHL = 8                                 # Config.MAX_BARS
BALKEN_VORGABE = {"enabled": False, "type": "book", "style": "solid", "height": 20, "v_anchor": "bottom",
                  "margin_v": 0, "margin_left": 0, "margin_right": 0, "chapter_ticks": "off"}
ANKER = (("top", N_("Top")), ("bottom", N_("Bottom")), ("left", N_("Left")), ("right", N_("Right")))


def balken_liste(daten):
    b = daten.get("progress_bars") or []
    if isinstance(b, dict):
        b = [b[k] for k in sorted(k for k in b if isinstance(k, int))]
    return [x if isinstance(x, dict) else {} for x in b]


def balken(daten, nr):
    """Werte von Balken nr (ab 1), fehlende mit Bookends' Vorgaben aufgefüllt (Kopie)."""
    liste = balken_liste(daten)
    roh = liste[nr - 1] if 0 < nr <= len(liste) else {}
    return {**BALKEN_VORGABE, **roh}


def balken_aendern(daten, nr, **werte):
    """Felder von Balken nr setzen (None = Feld entfernen). Fehlende Balken davor legt Bookends beim
    Laden selbst mit den Vorgaben an; hier werden sie ebenso aufgefüllt, damit die Liste lückenlos bleibt."""
    liste = balken_liste(daten)
    while len(liste) < nr:
        liste.append(dict(BALKEN_VORGABE))
    b = liste[nr - 1]
    for feld, wert in werte.items():
        if wert is None:
            b.pop(feld, None)
        else:
            b[feld] = wert
    daten["progress_bars"] = liste


def balken_senkrecht(b):
    return b.get("v_anchor") in ("left", "right")


def balken_richtungen(b):
    """Füllrichtungen, die Bookends für diesen Balken anbietet (Metro/Welle nur entlang der Achse,
    rund: keine)."""
    stil = b.get("style") or "solid"
    if stil in ("radial", "radial_hollow"):
        return ()
    if stil in ("metro", "wavy"):
        return ("ttb", "btt") if balken_senkrecht(b) else ("ltr", "rtl")
    return ("ltr", "rtl", "ttb", "btt")


def balken_richtung(b):
    return b.get("direction") or ("ttb" if balken_senkrecht(b) else "ltr")


def balken_anker_setzen(daten, nr, anker):
    """Anker wechseln wie in Bookends: Abstand zum Zeilentext gilt nicht mehr, Richtung passend zur Achse."""
    b = balken(daten, nr)
    senkrecht = anker in ("left", "right")
    richtung = b.get("direction") or ("ttb" if balken_senkrecht(b) else "ltr")
    neu_richtung = b.get("direction")
    if senkrecht and richtung not in ("ttb", "btt"):
        neu_richtung = "btt"
    elif not senkrecht and richtung in ("ttb", "btt"):
        neu_richtung = None
    balken_aendern(daten, nr, v_anchor=anker, band_offset=None, direction=neu_richtung)


def allgemein(daten, schluessel):
    return (daten.get("defaults") or {}).get(schluessel)


def allgemein_setzen(daten, schluessel, wert):
    d = daten.setdefault("defaults", {})
    if wert is None:
        d.pop(schluessel, None)
    else:
        d[schluessel] = wert
    if not d:
        del daten["defaults"]


def tokens(plugin_ordner):
    """[(Gruppe, Token, Beschreibung)] aus menu/tokens_catalogue.lua des installierten Bookends
    (englische Texte, wie im Plugin). Fehlt die Datei: []."""
    try:
        text = (Path(plugin_ordner) / "menu" / "tokens_catalogue.lua").read_text(encoding="utf-8")
    except OSError:
        return []
    gruppen = dict(re.findall(r'\{\s*key\s*=\s*"([^"]+)"\s*,\s*label\s*=\s*_\("((?:[^"\\]|\\.)*)"\)', text))
    erg = []
    for m in re.finditer(r'\{\s*description\s*=\s*_\("((?:[^"\\]|\\.)*)"\)\s*,\s*token\s*=\s*"((?:[^"\\]|\\.)*)"'
                         r'\s*,\s*chip\s*=\s*"([^"]+)"', text):
        beschreibung, token, chip = (lua_data.lesen('"' + m.group(1) + '"'), lua_data.lesen('"' + m.group(2) + '"'),
                                     m.group(3))
        erg.append((gruppen.get(chip, chip), token, beschreibung))
    return erg


# ================================================================ Bookshelf
def bookshelf_datei(ko):
    """settings/bookshelf/settings.lua (ab Bookshelf 5.3), sonst die alte settings/bookshelf.lua."""
    neu = Path(ko) / "settings" / "bookshelf" / "settings.lua"
    alt = Path(ko) / "settings" / "bookshelf.lua"
    return alt if alt.is_file() and not neu.is_file() else neu


# Gepflegte Auswahl (Schlüssel, Gruppe, Text, Art, Vorgabe, Auswahl). Art: "an" (an/aus), "zahl"
# (leer = Vorgabe), "wahl". Vorgaben aus Bookshelf 6.6, nachgezogen auf 6.8.0 (07.12.2026: anti_ghosting statt
# shelf_full_refresh, chip_rows, chip_round_corners, manga_detect) und 6.9.0 (24.12.2026: chip_round_corners ab Werk
# an); fehlt ein Schlüssel in der Datei, gilt die Vorgabe (anti_ghosting und chip_round_corners: bookshelf_vorgabe).
# Alles andere steht unter "Alle Schlüssel".
BOOKSHELF_GRUPPEN = (("leisten", N_("Footer and buttons")), ("anordnung", N_("Columns and rows")),
                     ("schrift", N_("Font sizes (%)")), ("cover", N_("Covers and spines")), ("anzeige", N_("Display")))
BOOKSHELF_WERTE = (
    ("bookshelf_columns", "anordnung", N_("Columns (empty = automatic)"), "zahl", None, None),
    ("bookshelf_rows", "anordnung", N_("Rows (empty = automatic)"), "zahl", None, None),
    ("footer_bar", "leisten", N_("Footer bar"), "wahl", "show",
     (("show", N_("Show")), ("hide", N_("Hide")), ("invisible", N_("Invisible buttons")))),
    ("start_menu_position", "leisten", N_("Start menu button"), "wahl", "left",
     (("left", N_("Left")), ("right", N_("Right")), ("off", N_("Off")))),
    ("chip_flex_widths", "leisten", N_("Shelf buttons as wide as their text"), "an", False, None),
    ("chip_uppercase_labels", "leisten", N_("Shelf buttons in capitals"), "an", True, None),
    ("chip_round_corners", "leisten", N_("Rounded corners of the shelf menu"), "an", False, None),
    ("chip_rows", "leisten", N_("Rows of the shelf menu (1-3; empty = 1)"), "zahl", None, None),
    ("font_scale", "schrift", N_("General"), "zahl", 100, None),
    ("start_menu_font_scale", "schrift", N_("Start menu"), "zahl", 100, None),
    ("cover_badge_font_scale", "schrift", N_("Badges on covers"), "zahl", 100, None),
    ("spine_font_scale", "schrift", N_("Spines"), "zahl", 100, None),
    ("stack_label_font_scale", "schrift", N_("Stack labels"), "zahl", 100, None),
    ("hero_module_font_scale", "schrift", N_("Modules in the hero card"), "zahl", 100, None),
    ("expanded_shelf_font_scale", "schrift", N_("Full screen shelves"), "zahl", 100, None),
    ("cover_no_shadow", "cover", N_("Covers without shadow"), "an", False, None),
    ("cover_square_corners", "cover", N_("Square cover corners"), "an", False, None),
    ("true_cover_aspect", "cover", N_("Covers in their real proportions"), "an", False, None),
    ("spine_no_shadows", "cover", N_("Spines without shadows"), "an", False, None),
    ("spine_show_author", "cover", N_("Author on spines"), "an", True, None),
    ("hide_single_book_stacks", "cover", N_("No stack for a single book"), "an", False, None),
    ("open_cover_effect", "cover", N_("Effect when opening a book"), "an", True, None),
    ("color_panel_dithering", "anzeige", N_("Dithering on colour screens"), "an", True, None),
    ("anti_ghosting", "anzeige", N_("Against ghosting (e-ink)"), "wahl", "off",
     (("off", N_("Off")), ("auto", N_("Auto (full refresh when turning shelf pages)")),
      ("ghostbusters", N_("Ghostbusters (also flashes every changed spot)")))),
    ("manga_detect", "anzeige", N_("Recognise manga (right to left, mirrored)"), "an", True, None),
)


def bookshelf_vorgabe(schl, vorgabe, werte, version=""):
    """Vorgabe eines Schlüssels, der in der Datei fehlt: anti_ghosting folgt wie in Bookshelf (bookshelf_anti_ghost.lua)
    dem alten shelf_full_refresh (an = Auto). chip_round_corners ist ab Bookshelf 6.9 (version des Plugins im Profil) an,
    davor aus - mit der falschen Vorgabe ließe es sich in Bookbench nicht ausschalten (seit 3.3.1)."""
    if schl == "anti_ghosting":
        return "auto" if (werte or {}).get("shelf_full_refresh") is True else "off"
    if schl == "chip_round_corners":
        teile = [int(x) for x in re.findall(r"\d+", version or "")[:2]]
        return teile >= [6, 9]
    return vorgabe


# Reiter der Bookshelf-Seite (seit 2.2) und welche Gruppe der festen Auswahl wohin gehört
BOOKSHELF_REITER_GRUPPE = {"leisten": "navigation", "anordnung": "anordnung", "schrift": "anordnung",
                           "cover": "anordnung", "anzeige": "anordnung"}


# Felder eines Regals (tabs), die nicht auf dem Reiter Navigation bearbeitet werden (seit 2.6-beta2)
REGAL_FELD_REITER = {"theme": "aussehen", "ornament_frequency": "aussehen"}


def regale_reiter(alt, neu):
    """Reiter, die eine Änderung der Regal-Liste betrifft, feldgenau: nur ein anderes Theme je Regal ist Aussehen,
    nicht Navigation. Regale dazu, weg oder umsortiert, Name, Ansicht, an/aus usw.: Navigation."""
    alt = [r for r in (alt or []) if isinstance(r, dict)]
    neu = [r for r in (neu or []) if isinstance(r, dict)]
    if [r.get("id") for r in alt] != [r.get("id") for r in neu]:
        return {"navigation"} | ({"aussehen"} if any(r.get(f) for r in alt + neu for f in REGAL_FELD_REITER) else set())
    erg = set()
    for a, n in zip(alt, neu):
        for f in set(a) | set(n):
            if a.get(f) != n.get(f):
                erg.add(REGAL_FELD_REITER.get(f, "navigation"))
    return erg


def bookshelf_reiter(schl, alt=None, neu=None, vergleichen=False):
    """Reiter(n) der Bookshelf-Seite, auf denen ein Schlüssel bearbeitet wird (für den Änderungspunkt).
    Unbekannte Schlüssel gehören zu „Alle Schlüssel“. Mit vergleichen=True und alt/neu wird die Regal-Liste
    feldgenau zugeordnet (regale_reiter)."""
    if schl == "tabs" and vergleichen:
        return regale_reiter(alt, neu)
    gruppe = next((gr for k, gr, *__ in BOOKSHELF_WERTE if k == schl), None)
    if gruppe:
        return {BOOKSHELF_REITER_GRUPPE[gruppe]}
    basis = schl[:-len("_night")] if schl.endswith("_night") else schl
    if basis in {k for k, __ in FARBEN}:
        return {"aussehen"}
    if schl == "tabs":                            # Regale; Theme und Dekoration je Regal stehen auch darin
        return {"navigation", "aussehen"}
    if schl.startswith("hero_"):
        return {"start"}
    if schl.startswith("start_menu_"):
        return {"navigation"}
    if schl in ("library_theme", "shelf_theme", "covers_full_panel", "ornaments_off", "ornament_packs_off") or \
            schl.startswith(("wallpaper_", "theme_")):
        return {"aussehen"}
    return {"alle"}


# Schlüssel, die Bookshelf selbst laufend schreibt (Stand, Zwischenspeicher, Updater): nicht anbieten
BOOKSHELF_INTERN = {"migrated", "active_chip", "active_cursor", "active_page", "drill_path", "orn_resume",
                    "home_expanded", "last_run_version", "dev_branch", "last_install_source", "check_updates",
                    "top_panel_rows_taken", "pubdate_reader_version"}


# ---- Oberer Bereich / Hero-Karte (seit 1.4-beta7; Bookshelf lib/bookshelf_hero_regions.lua)
HERO_MODUS = (("currently_reading", N_("Currently reading (hero card)")), ("micro_modules", N_("Modules")))
HERO_ZEILEN = (("status", N_("Status line")), ("rating", N_("Rating (interactive)")), ("title", N_("Title")),
               ("author", N_("Author")), ("metadata", N_("Metadata")), ("description", N_("Description")),
               ("tags", N_("Tags (interactive)")), ("progress", N_("Progress")))
HERO_OHNE_VORLAGE = ("rating", "tags")         # Knöpfe bzw. Sterne statt Text
HERO_AUSRICHTUNG = (("left", N_("Left")), ("center", N_("Centre")), ("right", N_("Right")))
HERO_TAGS = (("show_author", N_("Authors")), ("show_series", N_("Series")), ("show_collections", N_("Collections")),
             ("show_genres", N_("Genres")), ("show_folder", N_("Folder")))
# Regions.DEFAULTS (status aus lib/status_line.lua); gelten für Zeilen, die nicht in hero_regions stehen
HERO_VORGABEN = {
    "status": {"template": "\uf0a0 %disk[if:batt]  %batt_icon%batt[/if][if:light]  %light_icon%light_pct[/if]"
                           "  %wifi_icon  %time_12h", "font_size": 14, "bold": False, "uppercase": False,
               "alignment": "right"},
    "title": {"template": "%title", "font_size": 26, "bold": True, "uppercase": False, "alignment": "left"},
    "metadata": {"template": "[if:series]%series_name[if:series_num] / #%series_num[/if][/if]", "font_size": 14,
                 "bold": True, "uppercase": False, "alignment": "right"},
    "author": {"template": "%authors_short", "font_size": 16, "bold": False, "uppercase": False, "alignment": "left"},
    "rating": {"template": "", "font_size": 16, "alignment": "left", "disabled": True},
    "description": {"template": "[if:rating]%rating \u00b7 [/if]%description", "font_size": 14, "bold": False,
                    "alignment": "left"},
    "progress": {"template": "%book_pct  %bar  [if:book_time_left]%book_time_left[/if]", "font_size": 14,
                 "bold": True, "uppercase": False, "alignment": "left"},
    "tags": {"template": "", "disabled": True, "show_author": True, "show_series": True, "show_collections": True,
             "show_genres": True, "show_folder": True, "font_size": 14, "alignment": "left", "max_rows": 2},
}
HERO_UNTERTITEL = "[if:subtitle]%subtitle[/if]"
HERO_UNTERTITEL_KLEIN = "[size=-6]" + HERO_UNTERTITEL     # Titelzeile: eigene, kleinere Zeile (Patch, 2.8-beta4)


def _hero_roh(werte):
    roh = werte.get("hero_regions")
    return roh if isinstance(roh, dict) else {}


def hero_zeile(werte, kennung):
    """Eine Zeile der Hero-Karte, wie Bookshelf sie liest: gespeicherte Felder über den Vorgaben."""
    erg = dict(HERO_VORGABEN.get(kennung, {}))
    roh = _hero_roh(werte).get(kennung)
    if isinstance(roh, dict):
        erg.update({k: v for k, v in roh.items() if v is not None})
        if not isinstance(erg.get("template"), str):
            erg["template"] = HERO_VORGABEN.get(kennung, {}).get("template", "")
    return erg


def hero_aendern(werte, kennung, **felder):
    """Neue Tabelle hero_regions mit geänderten Feldern der Zeile (Kopie; werte bleibt). Bookshelf
    speichert eine bearbeitete Zeile vollständig; fehlende Felder nimmt es aus den Vorgaben."""
    neu = {k: (dict(v) if isinstance(v, dict) else v) for k, v in _hero_roh(werte).items()}
    zeile = neu.get(kennung) if isinstance(neu.get(kennung), dict) else hero_zeile(werte, kennung)
    zeile = dict(zeile)
    for k, v in felder.items():
        if v is None:
            zeile.pop(k, None)
        else:
            zeile[k] = v
    neu[kennung] = zeile
    return neu


def hero_zuruecksetzen(werte, kennung):
    """hero_regions ohne die Zeile (= Bookshelfs Vorgabe), als Kopie; None, wenn dann nichts übrig ist."""
    neu = {k: v for k, v in _hero_roh(werte).items() if k != kennung}
    return neu or None


def bookshelf_tokens(plugin_ordner):
    """[(Gruppe, Token, Beschreibung)] aus Tokens.CATALOGUE in lib/bookshelf_tokens.lua (englisch)."""
    try:
        text = (Path(plugin_ordner) / "lib" / "bookshelf_tokens.lua").read_text(encoding="utf-8")
    except OSError:
        return []
    erg = []
    for m in re.finditer(r'\{\s*category\s*=\s*"([^"]+)"\s*,\s*token\s*=\s*"((?:[^"\\]|\\.)*)"\s*,\s*'
                         r'description\s*=\s*_\("((?:[^"\\]|\\.)*)"', text):
        erg.append((m.group(1), lua_data.lesen('"' + m.group(2) + '"'), lua_data.lesen('"' + m.group(3) + '"')))
    return erg


# ---- Module, Startmenü, Regale (seit 1.4-beta7; Bookshelf lib/bookshelf_hero_modules_model.lua,
#      bookshelf_start_menu_model.lua, bookshelf_tab_model.lua, micromodules/*.lua)
MODULE_SCHLUESSEL = ("hero_module_items", "hero_module_next_id", "hm")
STARTMENUE_SCHLUESSEL = ("start_menu_items", "start_menu_next_id", "sm")
MODULE_MIT_EINRICHTUNG = ("action", "shelf", "ornament")   # brauchen eine Auswahl (seit 2.2-beta4 hier)
ANSICHTEN = ((None, N_("Covers")), ("list", N_("List")), ("spines", N_("Spines")), ("auto", N_("Automatic")))
POSITION = ("page", "col", "row", "w", "h")
# Bookshelfs eingebaute Regale (TabModel.BUILTINS, gekürzt auf Quelle und Sortierung), zum Wiederherstellen
REGALE_EINGEBAUT = (
    {"id": "all", "label": N_("Home"), "source": {"kind": "library"}, "filter": {},
     "sort_priority": [{"key": "added_or_opened", "reverse": True}], "view_mode": "spines", "ornament_frequency": 2,
     "spine_face_out": {"favorites": True, "reading": True, "recent": 5}},
    {"id": "recent", "label": N_("Recent"), "source": {"kind": "recent"}, "filter": {},
     "sort_priority": [{"key": "last_opened", "reverse": True}], "view_mode": "list"},
    {"id": "latest", "label": N_("Latest"), "source": {"kind": "latest"}, "filter": {},
     "sort_priority": [{"key": "date_added", "reverse": True}]},
    {"id": "series", "label": N_("Series"), "source": {"kind": "series"}, "filter": {},
     "sort_priority": [{"key": "last_opened", "reverse": True}, {"key": "series_index", "reverse": False}],
     "group_display": "collage"},
    {"id": "authors", "label": N_("Authors"), "source": {"kind": "authors"}, "filter": {},
     "sort_priority": [{"key": "author_surname", "reverse": False}]},
    {"id": "genres", "label": N_("Genres"), "source": {"kind": "genres"}, "filter": {},
     "sort_priority": [{"key": "book_count", "reverse": True}], "group_display": "ribbon"},
    {"id": "tags", "label": N_("Tags"), "source": {"kind": "tags"}, "filter": {},
     "sort_priority": [{"key": "book_count", "reverse": True}]},
    {"id": "languages", "label": N_("Languages"), "source": {"kind": "languages"}, "filter": {},
     "sort_priority": [{"key": "book_count", "reverse": True}]},
    {"id": "favorites", "label": N_("Favorites"), "source": {"kind": "favorites"}, "filter": {},
     "sort_priority": [{"key": "date_added", "reverse": True}]},
)


# ---- Bookshelfs Vorgaben, solange eine Liste nicht in der Datei steht (seit 2.2-beta4)
# lib/bookshelf_start_menu_model.lua / bookshelf_hero_modules_model.lua / bookshelf_tab_model.lua (6.6.1):
# fehlt der Schlüssel, nimmt Bookshelf DEFAULTS() (beim Start-/Obermenü nur, solange *_seeded nicht gesetzt ist).
STARTMENUE_VORGABE = (
    {"id": "sm_streak", "type": "module", "module": "reading_streak"},
    {"id": "sm_cal", "type": "action", "label": N_("Reading calendar"), "icon": "\uf073",
     "action": {"stats_calendar_view": True}},
    {"id": "sm_bookmarks", "type": "action", "label": N_("Bookmark browser"), "icon": "\uf02e",
     "action": {"bookmark_browser": True}},
    {"id": "sm_tools", "type": "folder", "label": N_("Tools"), "children": [
        {"id": "sm_screenshot", "type": "action", "label": N_("Screenshot"), "icon": "\ue7ff",
         "action": {"screenshot": True}},
        {"id": "sm_frontlight", "type": "action", "label": N_("Frontlight"), "icon": "\ueca7",
         "menu_path": [{"id": "setting"}, {"id": "frontlight"}]},
        {"id": "sm_refresh", "type": "action", "label": N_("Full screen refresh"), "icon": "\uf0e7",
         "action": {"full_refresh": True}},
        {"id": "sm_battery", "type": "action", "label": N_("Battery statistics"), "icon": "\ue790",
         "action": {"battery_statistics": True}}]},
    {"id": "sm_wifi", "type": "action", "label": N_("Wi-Fi connection"), "icon": "\uea5e",
     "menu_path": [{"id": "setting"}, {"id": "network"}, {"id": "network_wifi"}], "menu_toggle": True},
    {"id": "sm_night", "type": "action", "label": N_("Night mode"), "icon": "\uea5e",
     "menu_path": [{"id": "setting"}, {"id": "night_mode"}], "menu_toggle": True},
    {"id": "sm_div1", "type": "divider"},
    {"id": "sm_reader_home", "type": "action", "label": N_("Close book"), "icon": "\ue905",
     "menu_path": [{"id": "filemanager"}], "scope": "reader"},
    {"id": "sm_sleep", "type": "action", "label": N_("Sleep"), "icon": "\ueb24", "action": {"suspend": True}},
)
MODULE_VORGABE = (
    {"id": "hm_clock", "type": "module", "module": "analogue_clock", "at": {"page": 1, "col": 1, "row": 1, "w": 2, "h": 2}},
    {"id": "hm_quote", "type": "module", "module": "quote_of_day", "at": {"page": 1, "col": 3, "row": 1, "w": 8, "h": 2}},
)
REGALE_VORGABE = ("all", "recent", "series", "genres")        # TabModel.DEFAULTS: die eingeschalteten BUILTINS
# Was Bookshelf beim Anlegen einer Vorgabe-Liste mitschreibt
VORGABE_MERKER = {"start_menu_items": {"start_menu_seeded": True},
                  "hero_module_items": {"hero_modules_seeded": True, "module_grid_migrated_hero": True}}


def _uebersetzt(eintrag):
    e = copy.deepcopy(eintrag)
    if isinstance(e.get("label"), str):
        e["label"] = _(e["label"])
    if isinstance(e.get("children"), list):
        e["children"] = [_uebersetzt(k) for k in e["children"]]
    return e


def liste_vorgabe(schluessel, werte):
    """Bookshelfs Vorgabe für start_menu_items / hero_module_items / tabs (Beschriftung in Bookbenchs Sprache,
    wie Bookshelf sie beim Anlegen in seiner Sprache speichert)."""
    if schluessel == "tabs":
        return [{**_uebersetzt(r), "enabled": True} for r in REGALE_EINGEBAUT if r["id"] in REGALE_VORGABE]
    merker = next(iter(VORGABE_MERKER.get(schluessel, {})), None)
    if merker and werte.get(merker) is True:
        return []                                 # Bookshelf hat die Liste schon einmal angelegt und sie wurde geleert
    vorgabe = STARTMENUE_VORGABE if schluessel == "start_menu_items" else MODULE_VORGABE
    return [_uebersetzt(e) for e in vorgabe]


def startmenue_aktionen():
    """Die Aktionen aus Bookshelfs Vorgabe-Startmenü (ohne id), flach: zum Hinzufügen und für Aktions-Module."""
    erg = []
    for e in STARTMENUE_VORGABE:
        for x in (e.get("children") or [e]):
            if x.get("type") == "action":
                erg.append({k: copy.deepcopy(v) for k, v in x.items() if k != "id"})
    return erg


# Quellen für neue Regale (chip_editor _pickSource) und ihre Sortierung (SOURCE_SORT_DEFAULTS); art: None, "ordner"
# (id = Pfad auf dem Gerät ohne / am Ende) oder "sammlung" (id = Name einer KOReader-Sammlung)
REGAL_QUELLEN = (("library", N_("Whole library"), None), ("all", N_("Whole library, flattened"), None),
                 ("recent", N_("Recently read"), None), ("latest", N_("Latest added"), None),
                 ("favorites", N_("Favorites"), None), ("collection", N_("Your own collection"), "sammlung"),
                 ("folder", N_("Folder"), "ordner"), ("folder_flat", N_("Folder, flattened"), "ordner"),
                 ("series", N_("A stack for each series"), None), ("authors", N_("A stack for each author"), None),
                 ("genres", N_("A stack for each genre"), None), ("tags", N_("A stack for each collection"), None),
                 ("formats", N_("A stack for each format"), None), ("ratings", N_("A stack for each rating"), None),
                 ("languages", N_("A stack for each language"), None), ("decades", N_("A stack for each decade"), None),
                 ("shelves", N_("Shelf of shelves"), None))
_SORT = lambda *x: [{"key": k, "reverse": r} for k, r in x]  # noqa: E731
REGAL_SORTIERUNG = {
    "all": _SORT(("filename", False)), "library": _SORT(("author_surname", False), ("series_name", False), ("series_index", False)),
    "recent": _SORT(("last_opened", True)), "latest": _SORT(("date_added", True)), "favorites": _SORT(("last_opened", True)),
    "folder": _SORT(("filename", False)),
    "folder_flat": _SORT(("author_surname", False), ("series_name", False), ("series_index", False)),
    "collection": _SORT(("collection_order", False), ("last_opened", True)),
    "series": _SORT(("last_opened", True), ("series_index", False)),
    "authors": _SORT(("author_surname", False), ("series_name", False), ("series_index", False)),
    "genres": _SORT(("book_count", True), ("series_name", False), ("series_index", False)),
    "tags": _SORT(("book_count", True), ("title", False)), "formats": _SORT(("book_count", True), ("title", False)),
    "languages": _SORT(("book_count", True), ("series_name", False), ("series_index", False)),
    "decades": _SORT(("published", True), ("published", True)),
    "ratings": _SORT(("rating", True), ("series_name", False), ("series_index", False), ("title", False)),
}
GRUPPEN_QUELLEN = {"series", "authors", "genres", "tags", "formats", "ratings", "languages", "shelves", "opds"}


def neues_regal(tabs, label, art, kennung=None):
    """Neues Regal wie TabModel.newTab + _applySourceDefaults (id custom_<n>)."""
    vergeben = {t.get("id") for t in tabs or [] if isinstance(t, dict)}
    n = 1
    while f"custom_{n}" in vergeben:
        n += 1
    quelle = {"kind": art}
    if kennung:
        quelle["id"] = kennung
    return {"id": f"custom_{n}", "label": label, "source": quelle, "filter": {},
            "sort_priority": copy.deepcopy(REGAL_SORTIERUNG.get(art, _SORT(("title", False)))), "enabled": True}


def ist_buchregal(tab):
    """Regal mit Büchern (für das Modul „Regal“): keine Stapel, nicht nur für ein Modul angelegt."""
    q = tab.get("source") if isinstance(tab, dict) else None
    return isinstance(q, dict) and q.get("kind") not in GRUPPEN_QUELLEN and not tab.get("card_only")


def sammlungen(ko):
    """Namen der KOReader-Sammlungen im Profil (settings/collection.lua; ohne Favoriten)."""
    werte = einstellungen_lesen(Path(ko) / "settings" / "collection.lua")
    return sorted((k for k in werte if isinstance(k, str) and k != "favorites"), key=str.lower)


def ordner_vom_reader(wurzel, art):
    """[Pfad auf dem Gerät] aller Ordner des angeschlossenen E-Readers, in denen (auch tiefer) Bücher liegen."""
    from bookbench.device import device as kg
    wurzel = Path(wurzel)
    ko = kg.ko_ordner(art) if art in kg.ARTEN else ".adds/koreader"
    erg = set()
    for p in wurzel.rglob("*"):
        if p.suffix.lower() not in (".epub", ".kepub", ".pdf", ".cbz", ".mobi", ".azw3", ".fb2") or not p.is_file():
            continue
        rel = p.parent.relative_to(wurzel)
        if rel.parts and (rel.parts[0].startswith(".") or rel.as_posix().startswith(ko)):
            continue
        while rel.parts:
            erg.add(rel.as_posix())
            rel = rel.parent
    laufwerk = LAUFWERK.get(art, "/mnt/onboard")
    return sorted(f"{laufwerk}/{r}" for r in erg)


def micromodule(plugin_ordner):
    """[{"key", "titel", "text", "nur_oben"}] aus micromodules/*.lua (englisch, wie im Plugin)."""
    erg = []
    for p in sorted((Path(plugin_ordner) / "micromodules").glob("*.lua")):
        try:
            t = p.read_text(encoding="utf-8")
        except OSError:
            continue
        # die Spezifikation: der key, nach dem bis zum title keine Klammer einer anderen Tabelle kommt
        m = re.search(r'\bkey\s*=\s*"([^"]+)"[^{}]*?\btitle\s*=\s*_\("((?:[^"\\]|\\.)*)"\)', t)
        if not m:
            continue
        rest = t[m.start():]
        su = re.search(r'\bsummary\s*=\s*_\("((?:[^"\\]|\\.)*)"', rest)
        erg.append({"key": m.group(1), "titel": lua_data.lesen('"' + m.group(2) + '"'),
                    "text": lua_data.lesen('"' + su.group(1) + '"') if su else "",
                    "nur_oben": re.search(r"\bhero_only\s*=\s*true", rest) is not None})
    return erg


def neue_id(werte, zaehler, praefix):
    """(neue Kennung, neuer Zählerstand) wie Bookshelfs nextId(); vergebene Kennungen werden übersprungen."""
    n = werte.get(zaehler)
    n = n if isinstance(n, int) and n > 0 else 1
    vergeben = set()

    def sammeln(liste):
        for e in liste if isinstance(liste, list) else []:
            if isinstance(e, dict):
                vergeben.add(e.get("id"))
                sammeln(e.get("children"))
    for schl in ("hero_module_items", "start_menu_items", "tabs"):
        sammeln(werte.get(schl))
    while f"{praefix}{n}" in vergeben:
        n += 1
    return f"{praefix}{n}", n + 1


def eintrag_suchen(liste, kennung):
    """(Liste, Index) eines Eintrags mit id, auch in Ordnern (children), sonst (None, None)."""
    for i, e in enumerate(liste or []):
        if isinstance(e, dict):
            if e.get("id") == kennung:
                return liste, i
            if isinstance(e.get("children"), list):
                r = eintrag_suchen(e["children"], kennung)
                if r[0] is not None:
                    return r
    return None, None


def verschieben(liste, kennung, schritt):
    """Eintrag innerhalb seiner Ebene um schritt verschieben (Kopie). Am Rand: unverändert."""
    neu = copy.deepcopy(liste)
    l, i = eintrag_suchen(neu, kennung)
    if l is None or not 0 <= i + schritt < len(l):
        return neu
    l[i], l[i + schritt] = l[i + schritt], l[i]
    return neu


def entfernen(liste, kennung):
    neu = copy.deepcopy(liste)
    l, i = eintrag_suchen(neu, kennung)
    if l is not None:
        del l[i]
    return neu


def aendern(liste, kennung, **felder):
    """Felder eines Eintrags setzen (None = entfernen), als Kopie."""
    neu = copy.deepcopy(liste)
    l, i = eintrag_suchen(neu, kennung)
    if l is not None:
        for k, v in felder.items():
            if v is None:
                l[i].pop(k, None)
            else:
                l[i][k] = v
    return neu


def in_ordner(liste, kennung, ordner):
    """Startmenü: Eintrag in einen Ordner (ordner = id) bzw. aus dem Ordner nach oben (ordner = None,
    hinter den Ordner). Ordner und Trennlinien bleiben oben (eine Ebene, wie Bookshelf)."""
    neu = copy.deepcopy(liste)
    l, i = eintrag_suchen(neu, kennung)
    if l is None:
        return neu
    e = l[i]
    if ordner is not None:
        if e.get("type") in ("folder", "divider"):
            return copy.deepcopy(liste)
        ziel = next((x for x in neu if isinstance(x, dict) and x.get("id") == ordner
                     and x.get("type") == "folder"), None)
        if ziel is None or ziel is e:
            return copy.deepcopy(liste)
        del l[i]
        ziel.setdefault("children", []).append(e)
        return neu
    if l is neu:
        return neu
    vater = next((x for x in neu if isinstance(x, dict) and x.get("children") is l), None)
    del l[i]
    neu.insert(neu.index(vater) + 1 if vater else len(neu), e)
    return neu


def bookshelf_lesen(ko):
    return einstellungen_lesen(bookshelf_datei(ko))


def bookshelf_schreiben(ko, aenderungen):
    """aenderungen: {schlüssel: wert}, None = Schlüssel löschen (Vorgabe gilt)."""
    setzen = {k: v for k, v in aenderungen.items() if v is not None}
    loeschen = [k for k, v in aenderungen.items() if v is None]
    einstellungen_schreiben(bookshelf_datei(ko), setzen, loeschen)


def wert_text(w):
    """Kurzer Text für einen Wert in der Liste aller Schlüssel."""
    if isinstance(w, bool):
        return _("on") if w else _("off")
    if isinstance(w, (int, float, str)):
        return str(w)
    if isinstance(w, list):
        return _("list with {n} entries").format(n=len(w))
    if isinstance(w, dict):
        return _("table with {n} entries").format(n=len(w))
    return ""


def wert_aus_text(text, alt):
    """Eingabe in den Typ des alten Werts wandeln (Zahl bleibt Zahl usw.). ValueError bei Unsinn."""
    text = text.strip()
    if isinstance(alt, bool):
        if text.lower() in ("true", "1", "on", "an", "ja", "yes", _("on").lower()):
            return True
        if text.lower() in ("false", "0", "off", "aus", "nein", "no", _("off").lower()):
            return False
        raise ValueError(text)
    if isinstance(alt, int):
        return int(text)
    if isinstance(alt, float):
        return float(text.replace(",", "."))
    return text


# ================================================================ Bookends: Sonderzeichen (seit 1.4-beta3)
def ist_symbol(ch):
    """Zeichen aus dem privaten Bereich (Nerd-Font-Symbole), das eine normale Schrift nicht zeigt."""
    o = ord(ch)
    return 0xE000 <= o <= 0xF8FF or 0xF0000 <= o <= 0x10FFFD


def symbole(plugin_ordner):
    """[(Gruppe, [(Zeichen, Beschreibung, Einfügetext)])] aus menu/icons_catalogue.lua des installierten
    Bookends (CURATED_BY_CHIP). Einfügetext ist meist das Zeichen selbst, bei "dynamischen" Symbolen
    ein Token (%batt_icon …). Ohne Datei: []."""
    try:
        text = (Path(plugin_ordner) / "menu" / "icons_catalogue.lua").read_text(encoding="utf-8")
    except OSError:
        return []
    gruppen = dict(re.findall(r'\{\s*key\s*=\s*"([^"]+)"\s*,\s*label\s*=\s*_\("((?:[^"\\]|\\.)*)"\)', text))
    erg, aktuell, liste = [], None, None
    drin = False
    for zeile in text.splitlines():
        if re.match(r"\s*M\.CURATED_BY_CHIP\s*=\s*\{", zeile):
            drin = True
            continue
        if not drin:
            continue
        if re.match(r"^\}", zeile):
            break
        m = re.match(r"^\s{4}([A-Za-z_]+)\s*=\s*\{\s*$", zeile)
        if m:
            aktuell, liste = m.group(1), []
            erg.append((gruppen.get(aktuell, aktuell), liste))
            continue
        if liste is None:
            continue
        m = re.match(r'\s*\{\s*code\s*=\s*0x([0-9A-Fa-f]+)\s*(?:,\s*label\s*=\s*_\("((?:[^"\\]|\\.)*)"\))?'
                     r'\s*(?:,\s*insert_value\s*=\s*"((?:[^"\\]|\\.)*)")?\s*\},?\s*(?:--\s*(.*))?$', zeile)
        if m:
            ch = chr(int(m.group(1), 16))
            name = (lua_data.lesen('"' + m.group(2) + '"') if m.group(2) else (m.group(4) or "").strip()) or f"U+{ord(ch):04X}"
            liste.append((ch, name, lua_data.lesen('"' + m.group(3) + '"') if m.group(3) else ch))
            continue
        m = re.match(r'\s*\{\s*glyph\s*=\s*"((?:[^"\\]|\\.)*)"\s*,\s*label\s*=\s*_\("((?:[^"\\]|\\.)*)"\)', zeile)
        if m:
            ch = lua_data.lesen('"' + m.group(1) + '"')
            liste.append((ch, lua_data.lesen('"' + m.group(2) + '"'), ch))
    return [(g, l) for g, l in erg if l]


def symbolschrift(profil, befund=None):
    """Pfad der Nerd-Font-Symbolschrift (nerdfonts/symbols.ttf), mit der KOReader diese Zeichen zeichnet:
    im Profil (Schriften vom E-Reader), sonst neben dem Desktop-KOReader. None, wenn keine da ist."""
    kandidaten = []
    from bookbench.preview import emulator as kv
    fonts = kv.schriften_ordner(profil)
    if fonts.is_dir():
        kandidaten += sorted(fonts.rglob("nerdfonts/symbols.ttf"))
    if befund and befund.get("art") in ("programm", "appimage") and befund.get("pfad"):
        p = Path(befund["pfad"]).resolve()
        kandidaten += [p.parent / "fonts" / "nerdfonts" / "symbols.ttf",
                       p.parent.parent / "lib" / "koreader" / "fonts" / "nerdfonts" / "symbols.ttf"]
    kandidaten += [Path(p) / "fonts" / "nerdfonts" / "symbols.ttf" for p in
                   ("/usr/lib/koreader", "/opt/koreader", "/usr/share/koreader", "/usr/local/lib/koreader")]
    return next((p for p in kandidaten if p.is_file()), None)


# Zusätzlicher Rand je Position (Bookends position_menu: v_offset alle, h_offset nur Ecken, 0…999 px)
def mit_seitenrand(pos):
    return pos in ("tl", "tr", "bl", "br")


def positionswert(daten, pos, feld):
    return ((daten.get("positions") or {}).get(pos) or {}).get(feld)


def positionswert_setzen(daten, pos, feld, wert):
    p = daten.setdefault("positions", {}).setdefault(pos, {"lines": []})
    if wert in (None, 0):
        p.pop(feld, None)
    else:
        p[feld] = wert


# ================================================================ Bookshelf: Theme und Dekoration (seit 1.4-beta3)
# Nachgesehen in Bookshelf 6.6 (lib/bookshelf_theme_pack.lua, _wallpaper.lua, _ornaments.lua, _color.lua).
# Ein Theme ist eine Schicht über dem eigenen Aussehen ("Eigenes Theme"): library_theme bzw. tab.theme
# wählt es, Hintergrund/Brett/Farben unten bearbeiten das eigene Theme.
THEME_EIGEN = None                                  # library_theme fehlt = eigenes Theme
THEME_SCHLICHT = "plain"
HELLDUNKEL = (("auto", N_("Automatic (like KOReader)")), ("light", N_("Light")), ("dark", N_("Dark")))
ABDUNKELN = ((0, N_("Transparent")), (0.35, N_("Low")), (0.6, N_("Moderate")), (0.85, N_("Heavy")), (1, N_("Solid")))
HAEUFIGKEIT = ((0, N_("None")), (0.5, N_("Rarely")), (1, N_("Often")), (2, N_("Always")))
HAEUFIGKEIT_VORGABE = 1
FARBEN = (("ink_color", N_("Text")), ("progress_fill", N_("Progress bar")), ("progress_track", N_("Progress track")),
          ("bookmark_color", N_("Bookmark")), ("complete_bookmark_color", N_("Finished bookmark")),
          ("favorite_star_color", N_("Favourite star")), ("favorite_heart_color", N_("Favourite heart")),
          ("rating_star_color", N_("Rating stars")), ("badge_fg", N_("Badge text")),
          ("badge_bg", N_("Badge background")), ("chrome_bg", N_("Menu bar")), ("module_bg", N_("Module card")),
          ("module_border", N_("Module border")), ("panel_color", N_("Panel")), ("panel_ink", N_("Panel text")),
          ("border_color", N_("Cover border")), ("selection_color", N_("Selection")),
          ("card_shadow_color", N_("Cover shadow")), ("spine_plank_color", N_("Plank")),
          ("folder_overlay_bg", N_("Folder label")), ("folder_overlay_fg", N_("Folder text")),
          ("chip_selected_bg", N_("Selected shelf")), ("chip_selected_fg", N_("Selected shelf text")),
          ("wallpaper_bg", N_("Page")))
BILD_ENDUNGEN = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}
DEKO_ENDUNGEN = {".png", ".svg"}


def deko_ordner(ko):
    """Ordner der Dekoration (Ornamente, Theme-Pakete): settings/bookshelf/ornaments (ab 5.3),
    früher icons/bookshelf.ornaments (wird von Bookshelf weiter gelesen)."""
    return [p for p in (Path(ko) / "settings" / "bookshelf" / "ornaments", Path(ko) / "icons" / "bookshelf.ornaments")
            if p.is_dir()]


def _json(pfad):
    import json
    try:
        w = json.loads(Path(pfad).read_text(encoding="utf-8"))
        return w if isinstance(w, dict) else {}
    except (OSError, ValueError):
        return {}


def themes(ko):
    """[(Wert für library_theme/tab.theme, Name)] der Theme-Pakete (Ordner mit theme/theme.json)."""
    erg = {}
    for ordner in deko_ordner(ko):
        for p in sorted(ordner.iterdir()):
            m = p / "theme" / "theme.json"
            if p.is_dir() and m.is_file() and p.name not in erg:
                erg[p.name] = _json(m).get("name") or p.name
    return sorted(erg.items(), key=lambda x: x[1].lower())


GRIMDARK_PAKET = "bookbench-grimdark"


def grimdark_quelle():
    """Ordner des mitgelieferten Theme-Pakets „Grimdark“ (seit 2.5-beta5, gezeichnet von tools/make_bookshelf_theme.py)."""
    return Path(__file__).resolve().parent / "themes" / GRIMDARK_PAKET


def grimdark_installiert(ko):
    return (Path(ko) / "settings" / "bookshelf" / "ornaments" / GRIMDARK_PAKET / "theme" / "theme.json").is_file()


def grimdark_installieren(ko):
    """Kopiert das Paket nach settings/bookshelf/ornaments/bookbench-grimdark (ein älteres wird ersetzt).
    Rückgabe: der Wert für library_theme bzw. tab.theme."""
    import shutil
    ziel = Path(ko) / "settings" / "bookshelf" / "ornaments" / GRIMDARK_PAKET
    if ziel.exists():
        shutil.rmtree(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(grimdark_quelle(), ziel)
    return GRIMDARK_PAKET


def hintergrundbilder(ko):
    """Dateinamen in settings/bookshelf/wallpapers (Wert für wallpaper_default/wallpaper_full)."""
    d = Path(ko) / "settings" / "bookshelf" / "wallpapers"
    return sorted((p.name for p in d.iterdir() if p.is_file() and p.suffix.lower() in BILD_ENDUNGEN),
                  key=str.lower) if d.is_dir() else []


def bretter(ko):
    """[(Wert für theme_plank_pack, Name)] der Bretter aus Paketen (<paket>/theme/plank[.<name>].middle.png)."""
    erg = []
    for ordner in deko_ordner(ko):
        for p in sorted(ordner.iterdir()):
            t = p / "theme"
            if not t.is_dir():
                continue
            for f in sorted(t.iterdir()):
                m = re.fullmatch(r"plank(?:\.(.+))?\.middle\.png", f.name, re.I)
                if m:
                    wert = f"{p.name}/theme/plank" + (f".{m.group(1)}" if m.group(1) else "")
                    erg.append((wert, f"{p.name}: {m.group(1) or _('plank')}"))
    return erg


def dekoration(ko):
    """{Paket oder "": [relpfad]} aller Ornamente (lose Dateien und eine Ebene Pakete; ohne theme/)."""
    erg = {}
    for ordner in deko_ordner(ko):
        for p in sorted(ordner.iterdir()):
            if p.is_file() and p.suffix.lower() in DEKO_ENDUNGEN:
                erg.setdefault("", []).append(p.name)
            elif p.is_dir():
                teile = [f"{p.name}/{f.name}" for f in sorted(p.iterdir())
                         if f.is_file() and f.suffix.lower() in DEKO_ENDUNGEN]
                if teile:
                    erg.setdefault(p.name, []).extend(teile)
    return erg


def regal_name(tab):
    if not isinstance(tab, dict):
        return "?"
    return str(tab.get("label") or tab.get("name") or tab.get("id") or "?")


def farbe_hex(w):
    """Bookshelf-Farbe ({hex=} / {grey=} / Zahl) als #RRGGBB, sonst None."""
    if isinstance(w, dict):
        if isinstance(w.get("hex"), str) and re.fullmatch(r"#?[0-9A-Fa-f]{6}", w["hex"]):
            return "#" + w["hex"].lstrip("#").upper()
        w = w.get("grey")
    if isinstance(w, (int, float)) and not isinstance(w, bool):
        g = max(0, min(255, int(w)))
        return f"#{g:02X}{g:02X}{g:02X}"
    return None


def farbe_wert(hexwert):
    """#RRGGBB -> Bookshelfs Speicherform: {grey=N} bei Grau (r=g=b), sonst {hex="#RRGGBB"}."""
    h = hexwert.lstrip("#").upper()
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return {"grey": r} if r == g == b else {"hex": "#" + h}
