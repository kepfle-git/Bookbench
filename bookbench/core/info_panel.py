# -*- coding: utf-8 -*-
"""
info_panel.py - Infopanel neben der Bibliothek (seit 3.0-alpha1): Aufbau aus Blöcken und Textzeilen mit Platzhaltern
im Stil von Bookends/Bookshelf. Keine Oberfläche (die steht in ui/info_panel.py).

Einstellung "infopanel": {"an": bool, "bloecke": [Block, …]}. Ein Block ist ein dict mit "art" und "an":
  cover        {"hoehe": px}                                  Titelbild (Klick: groß)
  zeile        {"vorlage", "groesse" (pt relativ, -4…+16), "fett", "kursiv", "ausrichtung" (left/center/right),
                "farbe" (normal/hinweis/akzent)}               Text mit Platzhaltern; leer -> Zeile fällt weg
  klappentext  {"zeilen": n (0 = ganz)}                       Klappentext (Entwurf, übernommen oder aus der Datei)
  marken       {}                                             Status-Piktogramme wie in der Statusspalte
  trenner      {}                                             waagrechte Linie

Vorlagen: %title, %author … (PLATZHALTER) und eigene Felder als %#suchname (z. B. %#subtitle). Bedingungen wie in
Bookends: [if:series]…[else]…[/if], verschachtelbar, "not" davor kehrt um ([if:not subtitle]). Fett/kursiv mitten in
der Zeile mit [b]…[/b] und [i]…[/i]. Werte kommen aus dem aktuellen Stand des Buchs (Entwurf der Metadaten vor dem
Übernommenen vor der Datei), damit das Panel zeigt, was gerade bearbeitet wird.

  standard()                        Vorgabe-Konfiguration
  konfig(e)                         Konfiguration aus den Einstellungen (geprüft, mit Vorgaben aufgefüllt)
  werte(b, e)                       {platzhalter: text} für ein Buch
  fuellen(vorlage, werte)           Vorlage -> Text mit [b]/[i] (Bedingungen aufgelöst, Platzhalter ersetzt)
  als_html(text)                    gefüllter Text -> Qt-Rich-Text (escaped, [b]/[i] als Tags, Zeilenumbruch)
  leer(text)                        nichts Sichtbares (nur Leerraum, Trenner und Formatierung)?
  felder_der_vorlage(vorlage)       Platzhalter, die eine Vorlage benutzt
  bearbeitbare_felder(konfig, e)    Metadatenfelder zu den Platzhaltern der eingeschalteten Textzeilen (in der
                                    Reihenfolge des ersten Vorkommens; Bearbeiten im Panel, seit dev4)
"""
import copy
import html
import re

from bookbench.core import markers as km
from bookbench.i18n import N_, _

ARTEN = ("cover", "zeile", "klappentext", "marken", "trenner")
ART_NAMEN = {"cover": N_("Cover"), "zeile": N_("Text line"), "klappentext": N_("Blurb"),
             "marken": N_("Status symbols"), "trenner": N_("Separator")}
AUSRICHTUNGEN = (("left", N_("Left")), ("center", N_("Centre")), ("right", N_("Right")))
FARBEN = (("normal", N_("Normal")), ("hinweis", N_("Grey")), ("akzent", N_("Accent")))

# (Platzhalter ohne %, Beschreibung) - Namen wie in Bookends/Bookshelf, wo es sie dort gibt
PLATZHALTER = (
    ("title", N_("Title")), ("subtitle", N_("Subtitle (own field with subtitle in its name)")),
    ("author", N_("First author")), ("authors", N_("All authors")), ("authors_short", N_("First author, \"et al.\" for more")),
    ("series", N_("Series")), ("series_name", N_("Series (as in Bookshelf)")), ("series_num", N_("Number in the series")),
    ("series_end", N_("Last number of an omnibus")), ("publisher", N_("Publisher")), ("date", N_("Published")),
    ("year", N_("Year published")), ("language", N_("Language")), ("isbn", "ISBN"), ("tags", N_("Tags")),
    ("description", N_("Blurb (as one line)")),
    ("status", N_("Reading status (unread, 53 %, finished …)")), ("book_pct", N_("Progress in percent")),
    ("last_read", N_("Last read (date)")), ("finished", N_("Finished on (date)")), ("read_time", N_("Reading time")),
    ("pages", N_("Pages")), ("rating", N_("Rating (stars)")), ("highlights", N_("Number of highlights")),
    ("chapters", N_("State of the table of contents")), ("cover_size", N_("Cover size in pixels")),
    ("file", N_("File name")), ("format", N_("Format (EPUB/KEPUB)")), ("size", N_("File size")),
)
NAMEN = {k for k, __ in PLATZHALTER}

_STANDARD = {"an": True, "bloecke": [
    {"art": "cover", "an": True, "hoehe": 260},
    {"art": "zeile", "an": True, "vorlage": "%title", "groesse": 5, "fett": True, "kursiv": False,
     "ausrichtung": "left", "farbe": "normal"},
    {"art": "zeile", "an": True, "vorlage": "[if:subtitle]%subtitle[/if]", "groesse": 1, "fett": False, "kursiv": True,
     "ausrichtung": "left", "farbe": "normal"},
    {"art": "zeile", "an": True, "vorlage": "%authors", "groesse": 1, "fett": False, "kursiv": False,
     "ausrichtung": "left", "farbe": "normal"},
    {"art": "zeile", "an": True, "vorlage": "[if:series]%series[if:series_num] #%series_num[if:series_end]–%series_end"
                                            "[/if][/if][/if]", "groesse": 0, "fett": False, "kursiv": False,
     "ausrichtung": "left", "farbe": "hinweis"},
    {"art": "zeile", "an": True, "vorlage": "[if:status]%status[if:last_read] · %last_read[/if][if:read_time] · "
                                            "%read_time[/if][/if]", "groesse": 0, "fett": False, "kursiv": False,
     "ausrichtung": "left", "farbe": "hinweis"},
    {"art": "marken", "an": True},
    {"art": "trenner", "an": True},
    {"art": "klappentext", "an": True, "zeilen": 0},
]}
_FELDVORGABEN = {"cover": {"hoehe": 260}, "klappentext": {"zeilen": 0}, "marken": {}, "trenner": {},
                 "zeile": {"vorlage": "", "groesse": 0, "fett": False, "kursiv": False, "ausrichtung": "left",
                           "farbe": "normal"}}


def standard():
    return copy.deepcopy(_STANDARD)


def neuer_block(art):
    return dict({"art": art, "an": True}, **copy.deepcopy(_FELDVORGABEN[art]))


def _block_pruefen(b):
    if not isinstance(b, dict) or b.get("art") not in ARTEN:
        return None
    erg = neuer_block(b["art"])
    for k, v in b.items():
        if k in erg and isinstance(v, type(erg[k])):
            erg[k] = v
    if erg["art"] == "zeile":
        erg["groesse"] = max(-4, min(16, int(erg["groesse"])))
        erg["ausrichtung"] = erg["ausrichtung"] if erg["ausrichtung"] in dict(AUSRICHTUNGEN) else "left"
        erg["farbe"] = erg["farbe"] if erg["farbe"] in dict(FARBEN) else "normal"
    if erg["art"] == "cover":
        erg["hoehe"] = max(60, min(900, int(erg["hoehe"])))
    if erg["art"] == "klappentext":
        erg["zeilen"] = max(0, min(200, int(erg["zeilen"])))
    return erg


def konfig(e):
    roh = (e or {}).get("infopanel")
    if not isinstance(roh, dict):
        return standard()
    bloecke = [x for x in (_block_pruefen(b) for b in roh.get("bloecke") or []) if x] \
        if isinstance(roh.get("bloecke"), list) else standard()["bloecke"]
    return {"an": bool(roh.get("an", True)), "bloecke": bloecke}


# ================================================================ Werte
def untertitel_feld(e):
    """Eigenes Feld für den Untertitel (Suchname oder Bezeichnung mit subtitle/untertitel), sonst None."""
    for spalte, name in km.meta_eigene(e or {}):
        if any(w in (spalte + " " + name).casefold() for w in ("subtitle", "untertitel")):
            return spalte
    return None


def klappentext(b):
    """Aktueller Klappentext als Text (Entwurf vor übernommen vor Datei), HTML-Reste entfernt."""
    t = next((x for x in (b.klappentext_entwurf, b.klappentext_neu, b.klappentext) if x is not None), "") or ""
    if "<" in t:
        t = re.sub(r"(?i)<br\s*/?>", "\n", t)
        t = re.sub(r"(?i)</p\s*>|</div\s*>", "\n\n", t)
        t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return re.sub(r"\n\s*\n\s*", "\n\n", t).strip()


def _groesse_text(n):
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{max(1, round(n / 1e3))} KB"


def werte(b, e=None):
    """{platzhalter: text} - eigene Felder als "#suchname"."""
    from bookbench.core import reading
    if b is None:
        return {}
    m = km.meta_aktuell(b) if not b.fehler else {}
    autoren = [a.strip() for a in (m.get("autoren") or b.autor or "").split("&") if a.strip()]
    lesen = getattr(b, "lesen", None)
    lz = lesen or {}
    w = {
        "title": m.get("titel") or b.titel or b.pfad.stem, "author": autoren[0] if autoren else "",
        "authors": ", ".join(autoren),
        "authors_short": (autoren[0] + (" " + _("et al.") if len(autoren) > 1 else "")) if autoren else "",
        "series": m.get("reihe", b.reihe) or "", "series_num": m.get("nummer", b.nummer) or "",
        "series_end": m.get("nummer_bis", "") or "", "publisher": m.get("verlag") or b.verlag or "",
        "date": m.get("datum", "") or "", "language": m.get("sprache") or b.sprache or "",
        "isbn": m.get("isbn") or b.isbn or "",
        "tags": ", ".join(t.strip() for t in (m.get("schlagwoerter") or "").split(",") if t.strip()),
        "description": " ".join(klappentext(b).split()),
        "status": reading.status_text(lesen),
        "book_pct": f"{lz['prozent']} %" if lz.get("prozent") is not None and lz.get("status") else "",
        "last_read": reading.datum_text(lz.get("zuletzt")) if lz.get("status") else "",
        "finished": str(lz.get("fertig") or "") if lz.get("status") == "complete" else "",
        "read_time": reading.zeit_text(lz.get("zeit")), "pages": str(lz.get("seiten") or ""),
        "rating": "★" * int(lz.get("bewertung") or 0), "highlights": str(lz.get("markierungen") or ""),
        "chapters": b.fehler or b.kapitel_zustand(), "file": b.pfad.name,
        "format": "KEPUB" if b.pfad.name.lower().endswith(".kepub.epub") or b.pfad.suffix.lower() == ".kepub" else
        b.pfad.suffix.lstrip(".").upper(),
        "cover_size": f"{b.cover_info[0]} × {b.cover_info[1]}" if b.cover_info else "",
    }
    w["series_name"] = w["series"]
    w["year"] = (re.match(r"\d{4}", w["date"]) or [""])[0]
    try:
        w["size"] = _groesse_text(b.pfad.stat().st_size)
    except OSError:
        w["size"] = ""
    for k, v in m.items():
        if str(k).startswith("#"):
            w[k] = str(v or "")
    ut = untertitel_feld(e)
    w["subtitle"] = w.get(ut, "") if ut else ""
    return w


# ================================================================ Vorlagen
_TOKEN = re.compile(r"%(#[\w-]+|[a-z_]+)")
_TAG = re.compile(r"\[if:([^\]]*)\]|\[else\]|\[/if\]")


def _bedingung(ausdruck, werte):
    a = ausdruck.strip()
    nicht = False
    if a.lower().startswith("not "):
        nicht, a = True, a[4:].strip()
    a = a.lstrip("%")
    return bool(str(werte.get(a, "")).strip()) != nicht


def _bloecke_aufloesen(text, werte):
    """Löst [if:…]…[else]…[/if] auf (verschachtelt; ein fehlendes [/if] gilt am Ende der Zeile)."""
    erg, pos, stapel = [], 0, []          # stapel: [(zeigen_dann, im_else, äußeres_sichtbar)]

    def sichtbar():
        return all((dann if not im_else else not dann) for dann, im_else, __ in stapel)

    for m in _TAG.finditer(text):
        if sichtbar():
            erg.append(text[pos:m.start()])
        tag = m.group(0)
        if tag.startswith("[if:"):
            stapel.append((_bedingung(m.group(1), werte), False, sichtbar()))
        elif tag == "[else]" and stapel:
            dann, __, aussen = stapel[-1]
            stapel[-1] = (dann, True, aussen)
        elif tag == "[/if]" and stapel:
            stapel.pop()
        pos = m.end()
    if sichtbar():
        erg.append(text[pos:])
    return "".join(erg)


def fuellen(vorlage, werte):
    text = _bloecke_aufloesen(vorlage or "", werte)
    return _TOKEN.sub(lambda m: str(werte.get(m.group(1), "")) if (m.group(1) in werte or m.group(1) in NAMEN
                                                                   or m.group(1).startswith("#")) else m.group(0),
                      text)


def leer(text):
    return not re.sub(r"\[/?[bi]\]", "", text or "").strip(" \t\n·-–—|/,:;")


def als_html(text):
    t = html.escape(text or "")
    for tag in ("b", "i"):
        t = t.replace(f"[{tag}]", f"<{tag}>").replace(f"[/{tag}]", f"</{tag}>")
    return t.replace("\n", "<br>")


def felder_der_vorlage(vorlage):
    """Benutzte Platzhalter in der Reihenfolge des ersten Vorkommens (auch in Bedingungen)."""
    erg = []
    for m in re.finditer(r"%(#[\w-]+|[a-z_]+)|\[if:\s*(?:not\s+)?%?(#[\w-]+|[a-z_]+)", vorlage or ""):
        name = m.group(1) or m.group(2)
        if (name in NAMEN or name.startswith("#")) and name not in erg:
            erg.append(name)
    return erg


# Platzhalter -> Metadatenfeld (km.meta_felder); Lesestand, Datei usw. sind nicht bearbeitbar
FELD_ZU = {"title": "titel", "author": "autoren", "authors": "autoren", "authors_short": "autoren",
           "series": "reihe", "series_name": "reihe", "series_num": "nummer", "series_end": "nummer_bis",
           "publisher": "verlag", "date": "datum", "year": "datum", "language": "sprache", "isbn": "isbn",
           "tags": "schlagwoerter"}


def bearbeitbare_felder(konfig_, e):
    erlaubt = list(km.meta_felder(e or {}))
    ut = untertitel_feld(e)
    erg = []
    for block in konfig_["bloecke"]:
        if block["art"] != "zeile" or not block.get("an", True):
            continue
        for name in felder_der_vorlage(block["vorlage"]):
            feld = ut if name == "subtitle" else (name if name.startswith("#") else FELD_ZU.get(name))
            if feld and feld in erlaubt and feld not in erg:
                erg.append(feld)
    if "nummer_bis" in erg and "nummer" not in erg:
        erg.insert(erg.index("nummer_bis"), "nummer")
    if ("nummer" in erg or "nummer_bis" in erg) and "reihe" not in erg and "reihe" in erlaubt:
        erg.insert(erg.index("nummer") if "nummer" in erg else erg.index("nummer_bis"), "reihe")
    return erg
