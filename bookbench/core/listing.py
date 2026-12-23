# -*- coding: utf-8 -*-
"""
listing.py - Bücher für Listen und Tabellen aufbereiten (ohne Oberfläche).

  nr(text)                 Reihennummer als Zahl zum Sortieren (1.5, "" = ganz hinten)
  anzeigename(b)           Name in den Listen (gleiche Titel mit Dateinamen unterschieden)
  links_sortiert(buecher)  wie die schmalen Listen links: Reihe, Nummer, Titel (wie im Bookshelf)
  such_passt(b, such)      Suchtext (casefold) in Titel, Reihe oder Autor
  nachfolger(sortiert, vorher, passt)   welches Buch nach dem Filtern gewählt sein soll
  SPALTEN, SPALTEN_AUS     Spalten der Bibliothek (Kennung, Text N_, Standardbreite) und standardmäßig aus
  FILTER                   Filter der Bibliothek (Kennung, Text N_, Prüfung)
  zelle(b, spalte)         Text einer Zelle der Bibliothek
  sortiert(buecher, spalte, umgekehrt, e)   Reihenfolge der Bibliothek
  kapitel_filter()         Filter der Kapitel-Liste
"""
from bookbench.core import blurbs
from bookbench.core import markers as km
from bookbench.i18n import N_, _


def nr(s):
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return 1e9


def anzeigename(b):
    return getattr(b, "titel_anzeige", None) or b.name


def links_sortiert(buecher):
    return sorted(buecher, key=lambda b: (b.reihe.casefold() or "￿", nr(b.nummer), b.titel.casefold()))


def such_passt(b, such):
    return not such or such in " ".join((b.titel or "", b.reihe or "", b.autor or "")).casefold()


def nachfolger(sortiert, vorher, passt):
    """Buch, das nach dem Filtern gewählt sein soll: das bisherige, wenn es noch passt, sonst
    das nächste passende darunter, sonst das nächste darüber."""
    if vorher is None:
        return None
    if passt(vorher):
        return vorher
    schl = [b.schluessel for b in sortiert]
    if vorher.schluessel not in schl:
        return None
    i = schl.index(vorher.schluessel)
    for b in sortiert[i + 1:]:
        if passt(b):
            return b
    for b in reversed(sortiert[:i]):
        if passt(b):
            return b
    return None


# ---------------------------------------------------------------- Bibliothek
SPALTEN = (("titel", N_("Title"), 300), ("reihe", N_("Series"), 200), ("nummer", N_("No."), 46),
           ("autor", N_("Author"), 150), ("kapitel", N_("Chapters"), 150), ("klappentext", N_("Blurb"), 100),
           ("cover", N_("Cover"), 90), ("verlag", N_("Publisher"), 140), ("sprache", N_("Language"), 70),
           ("isbn", "ISBN", 120), ("datum", N_("Published"), 90),
           ("gelesen", N_("Read status"), 90), ("zuletzt", N_("Last read"), 90), ("lesezeit", N_("Reading time"), 90))
# seit 1.3: standardmäßig ausgeblendet (datum seit 2.3-beta1, Lesestand seit 2.3-beta3: gelesen sichtbar)
SPALTEN_AUS = ("verlag", "sprache", "isbn", "datum", "zuletzt", "lesezeit")


def spalten(e):
    """Feste Spalten und dahinter die eigenen Felder aus den Einstellungen (Metadaten und Calibre, z. B. #subtitle;
    seit 2.8-beta4). Eigene Felder sind standardmäßig aus und tragen die Bezeichnung des Nutzers (unübersetzt)."""
    return SPALTEN + tuple((s, name, 140) for s, name in km.meta_eigene(e or {}))


def spalte_name(e, kennung):
    for k, t, __ in spalten(e):
        if k == kennung:
            return t if k.startswith("#") else _(t)
    return kennung


FILTER = (("alle", N_("All books"), None),
          ("geaendert", N_("Changed"), lambda b: b.stand() is not None),
          ("unlesbar", N_("Unreadable files"), lambda b: km.hat(km.bibliothek(b, {}), "unlesbar")),
          ("ignoriert", N_("With ignored problems"), lambda b: bool(getattr(b, "ignoriert", None))),   # 2.8-beta2
          ("epub", N_("EPUB problems"), lambda b: bool(km.epub(b))),                 # seit 2.5-beta4
          ("ohne_reihe", N_("No series in the book file"), lambda b: not b.reihe_datei[0] and b.reihe_neu is None),
          # Lesestand aus KOReader (seit 2.3-beta3); ohne bekannten Stand (lesen None) passt keiner
          ("ungelesen", N_("Unread"), lambda b: getattr(b, "lesen", None) is not None and not b.lesen.get("status")),
          ("lese", N_("Currently reading"), lambda b: (getattr(b, "lesen", None) or {}).get("status") == "reading"),
          ("gelesen", N_("Finished"), lambda b: (getattr(b, "lesen", None) or {}).get("status") == "complete"),
          ("pausiert", N_("On hold"), lambda b: (getattr(b, "lesen", None) or {}).get("status") == "abandoned"))


def zelle(b, spalte):
    if spalte.startswith("#"):                   # eigenes Feld (seit 2.8-beta4)
        return km.meta_aktuell(b).get(spalte, "") if not b.fehler else ""
    if spalte == "kapitel":
        return b.fehler or b.kapitel_zustand()
    if spalte == "klappentext":
        if b.klappentext_neu is not None or b.klappentext_entwurf is not None:
            return _("changed")
        if b.klappentext:
            return blurbs.source_name(b.klappentext_quelle_datei) or _("yes")
        return _("in Calibre") if b.calibre and b.calibre.get("comments") else "-"
    if spalte == "cover":
        if b.cover_neu is not None:
            return _("changed")
        return f"{b.cover_info[0]} × {b.cover_info[1]}" if b.cover_info else "-"
    if spalte == "nummer":                       # Sammelband (seit 2.4-beta1): 1–3
        from bookbench.core import series
        ende = series.bis(b)
        return f"{b.nummer}–{ende}" if ende and b.nummer else (b.nummer or "")
    if spalte == "datum":
        return km.meta_aktuell(b).get("datum", "") if not b.fehler else ""
    if spalte in ("gelesen", "zuletzt", "lesezeit"):
        from bookbench.core import reading
        e = getattr(b, "lesen", None)
        if spalte == "gelesen":
            return reading.status_text(e)
        if spalte == "zuletzt":
            return reading.datum_text((e or {}).get("zuletzt")) if (e or {}).get("status") else ""
        return reading.zeit_text((e or {}).get("zeit"))
    return getattr(b, spalte, "") or ""


def sortiert(buecher, spalte, umgekehrt, e):
    if spalte == "reihe":
        schl = lambda b: (b.reihe.casefold() or "￿", nr(b.nummer), b.titel.casefold())    # noqa: E731
    elif spalte == "nummer":
        schl = lambda b: (nr(b.nummer), b.titel.casefold())                                     # noqa: E731
    elif spalte == "cover":
        schl = lambda b: (km.cover_hoehe(b), b.titel.casefold())                               # noqa: E731
    elif spalte in ("gelesen", "zuletzt", "lesezeit"):
        from bookbench.core import reading

        def schl(b):
            e = getattr(b, "lesen", None) or {}
            wert = {"gelesen": reading.sortierwert(getattr(b, "lesen", None)),
                    "zuletzt": e.get("zuletzt", 0) if e.get("status") else 0, "lesezeit": e.get("zeit", 0)}[spalte]
            return (wert, b.titel.casefold())
    elif spalte == "status":
        # unlesbar zuerst, dann nach Zahl der Marken, dann Ungespeichertes
        schl = lambda b: (not b.fehler, -len(km.bibliothek(b, e)), b.stand() is None, b.titel.casefold())  # noqa: E731
    else:
        schl = lambda b: (str(zelle(b, spalte)).casefold(), b.titel.casefold())                # noqa: E731
    return sorted(buecher, key=schl, reverse=umgekehrt)


# ---------------------------------------------------------------- Kapitel
def kapitel_filter():
    return [("alle", N_("All books"), None),
            ("vorschlaege", N_("With suggestions"), lambda b: bool(b.vorschlag) and not (
                getattr(b, "ignoriert", None) or {}).get("vorschlag")),
            ("fragwuerdig", N_("Questionable names"), lambda b: any(m[0] in ("kapitel", "unlesbar") for m in km.kapitel(b))),
            ("ohne_namen", N_("Some without names"), lambda b: b.einzelne_ohne_namen()),
            ("geaendert", N_("Changed chapters"), lambda b: bool(
                b.neu or b.entwurf is not None or b.tiefen_neu is not None or b.tiefen_entwurf is not None))]
