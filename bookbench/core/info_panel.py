# -*- coding: utf-8 -*-
"""
info_panel.py - Infopanel neben der Bibliothek (seit 3.0-alpha1): Aufbau aus Blöcken und Textzeilen mit Platzhaltern
im Stil von Bookends/Bookshelf. Keine Oberfläche (die steht in ui/info_panel.py).

Einstellung "infopanel" (seit 3.1-beta1 mit Vorlagen): {"an": bool, "vorlagen": [Vorlage, …], "wahl": "auto" | id}.
Eine Vorlage: {"id", "name" ("" = Standard), "wenn" (Bedingung wie in den Zeilen, z. B. series="The Horus Heresy"),
"bloecke": [Block, …]}. wahl "auto": die erste Vorlage ab der zweiten, deren "wenn" auf das Buch zutrifft, sonst die
erste (die Standardvorlage; ihr "wenn" zählt nicht); sonst fest die gewählte. Alte Einstellungen {"an", "bloecke"}
werden zur Standardvorlage. konfig() liefert zusätzlich "bloecke" (der festen bzw. der ersten Vorlage) für Stellen,
die nur eine Vorlage kennen. Ein Block ist ein dict mit "art" und "an":
  cover        {"hoehe": px}                                  Titelbild (Klick: groß)
  zeile        {"vorlage", "groesse" (pt relativ, -4…+16), "fett", "kursiv", "ausrichtung" (left/center/right),
                "farbe" (normal/hinweis/akzent)}               Text mit Platzhaltern; leer -> Zeile fällt weg
  klappentext  {"zeilen": n (0 = ganz)}                       Klappentext (Entwurf, übernommen oder aus der Datei)
  marken       {}                                             Status-Piktogramme wie in der Statusspalte
  trenner      {}                                             waagrechte Linie

Vorlagen: %title, %author … (PLATZHALTER) und eigene Felder als %#suchname (z. B. %#subtitle). Bedingungen wie in
Bookends (seit 3.1-beta1 mit derselben Auswertung, bookends_tokens.lua evaluateExpression/evaluateCondition):
[if:series]…[else]…[/if], verschachtelbar; Teile wie series, series_num>1, status="complete", language!=en,
year>=2020, series_num=@series_end, verknüpft mit and/or/not und Klammern. Vergleiche = != < > <= >=; Zahlen (und
Uhrzeiten HH:MM) werden als Zahlen verglichen, sonst als Text; < > <= >= nur mit Zahlen. Ein Teil ohne Vergleich ist
wahr, wenn der Wert nicht leer ist (und nicht 0/off/no). Bedingungen sehen Rohwerte (BED_WERTE: status als
unread/reading/complete/abandoned, book_pct als Zahl, read_time in Minuten, size in KB …), die Zeile zeigt den Text.
Fett/kursiv mitten in der Zeile mit [b]…[/b] und [i]…[/i]. Werte kommen aus dem aktuellen Stand des Buchs (Entwurf
der Metadaten vor dem Übernommenen vor der Datei), damit das Panel zeigt, was gerade bearbeitet wird.

  standard()                        Vorgabe-Konfiguration
  konfig(e)                         Konfiguration aus den Einstellungen (geprüft, mit Vorgaben aufgefüllt)
  vorlage_fuer(k, werte)            Vorlage, die für ein Buch gilt (Werte oder None)
  wirksam(k, b, e)                  {"an", "bloecke", "vorlage"} für Buch b (None: feste bzw. Standardvorlage)
  vorlage_name(v)                   Anzeigename ("" = Standard)
  werte(b, e)                       Werte ({platzhalter: text}, .bed = Rohwerte für Bedingungen) für ein Buch
  ausdruck_wahr(ausdruck, werte)    eine Bedingung auswerten (wie Bookends)
  bedingungs_felder(e)              [(feld, vergleich, beispiel, beschreibung)] für das Bedingungsfenster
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
    k = copy.deepcopy(_STANDARD)
    k["vorlagen"] = [{"id": "standard", "name": "", "wenn": "", "bloecke": k["bloecke"]}]
    k["wahl"] = "auto"
    return k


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


def _bloecke_pruefen(roh):
    if not isinstance(roh, list):
        return copy.deepcopy(_STANDARD["bloecke"])
    return [x for x in (_block_pruefen(b) for b in roh) if x]


def konfig(e):
    roh = (e or {}).get("infopanel")
    if not isinstance(roh, dict):
        return standard()
    vorlagen = []
    if isinstance(roh.get("vorlagen"), list):
        for v in roh["vorlagen"]:
            if not isinstance(v, dict):
                continue
            vid = str(v.get("id") or "") or f"v{len(vorlagen) + 1}"
            while any(x["id"] == vid for x in vorlagen):
                vid += "_"
            vorlagen.append({"id": vid, "name": str(v.get("name") or ""), "wenn": str(v.get("wenn") or ""),
                             "bloecke": _bloecke_pruefen(v.get("bloecke"))})
    if not vorlagen:                                       # bis 3.0: eine Vorlage direkt in "bloecke"
        vorlagen = [{"id": "standard", "name": "", "wenn": "", "bloecke": _bloecke_pruefen(roh.get("bloecke"))}]
    wahl = roh.get("wahl", "auto")
    if wahl != "auto" and not any(v["id"] == wahl for v in vorlagen):
        wahl = "auto"
    fest = next((v for v in vorlagen if v["id"] == wahl), vorlagen[0])
    return {"an": bool(roh.get("an", True)), "vorlagen": vorlagen, "wahl": wahl, "bloecke": fest["bloecke"]}


def vorlage_name(v):
    return v.get("name") or _("Default template")


def vorlage_fuer(k, werte_=None):
    vorlagen = k.get("vorlagen") or [{"id": "standard", "name": "", "wenn": "", "bloecke": k.get("bloecke") or []}]
    if k.get("wahl", "auto") != "auto":
        return next((v for v in vorlagen if v["id"] == k["wahl"]), vorlagen[0])
    if werte_ is not None:
        for v in vorlagen[1:]:
            if v.get("wenn", "").strip() and ausdruck_wahr(v["wenn"], werte_):
                return v
    return vorlagen[0]


def wirksam(k, b=None, e=None):
    v = vorlage_fuer(k, werte(b, e) if b is not None and not getattr(b, "fehler", None) else None)
    return {"an": k.get("an", True), "bloecke": v["bloecke"], "vorlage": v}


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


class Werte(dict):
    """{platzhalter: text} zum Anzeigen; bed = Rohwerte für Bedingungen (fehlt ein Name dort, gilt der Text)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.bed = {}

    def fuer_bedingung(self, name):
        return self.bed[name] if name in self.bed else self.get(name)


# Was Bedingungen statt des angezeigten Texts sehen (Beschreibung für Hilfe und Fenster)
BED_WERTE = {"status": N_("unread, reading, complete or abandoned"), "book_pct": N_("number 0-100"),
             "read_time": N_("minutes"), "rating": N_("number of stars 0-5"), "size": N_("kilobytes"),
             "pages": N_("number"), "highlights": N_("number"), "year": N_("number")}
# Vorschlag im Bedingungsfenster: (Vergleich, Beispielwert)
_BED_VORSCHLAG = {"status": ("=", "complete"), "book_pct": (">=", "50"), "series_num": (">", "1"),
                  "series_end": (None, ""), "language": ("=", "en"), "year": (">=", "2020"), "rating": (">=", "4"),
                  "read_time": (">=", "60"), "pages": (">", "500"), "size": (">", "5000"), "format": ("=", "EPUB"),
                  "highlights": (">", "0")}


def bedingungs_felder(e=None):
    """[(feld, vergleich, beispiel, beschreibung)] - Aufbau wie bookends_conditions.felder() (fürs Fenster)."""
    erg = []
    for k, text in PLATZHALTER:
        v, bsp = _BED_VORSCHLAG.get(k, (None, ""))
        beschreibung = _(text) + (f" ({_(BED_WERTE[k])})" if k in BED_WERTE else "")
        erg.append((k, v, bsp, beschreibung))
    for suchname, name in km.meta_eigene(e or {}):
        erg.append((suchname, None, "", name))
    return erg


def werte(b, e=None):
    """Werte {platzhalter: text} - eigene Felder als "#suchname"; .bed mit den Rohwerten für Bedingungen."""
    from bookbench.core import reading
    if b is None:
        return Werte()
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
    erg = Werte(w)
    st = lz.get("status", "") if lesen is not None else ""
    erg.bed = {
        "status": ("unread" if lesen is not None and not st else st),
        "book_pct": lz["prozent"] if lz.get("prozent") is not None and st else "",
        "read_time": int(lz.get("zeit") or 0) // 60 if lz.get("zeit") else "",
        "rating": int(lz.get("bewertung") or 0) or "",
        "pages": int(lz["seiten"]) if str(lz.get("seiten") or "").isdigit() else "",
        "highlights": int(lz["markierungen"]) if str(lz.get("markierungen") or "").isdigit() else "",
        "year": int(w["year"]) if w["year"] else "",
    }
    try:
        erg.bed["size"] = round(b.pfad.stat().st_size / 1024)
    except OSError:
        erg.bed["size"] = ""
    return erg


# ================================================================ Vorlagen
_TOKEN = re.compile(r"%(#[\w-]+|[a-z_]+)")
_TAG = re.compile(r"\[if:([^\]]*)\]|\[else\]|\[/if\]")


def _zahl(wert):
    """Zahl wie Bookends' parseNumericValue: 12, 1.5 (auch 1,5) oder HH:MM als Minuten; sonst None."""
    if isinstance(wert, bool):
        return None
    if isinstance(wert, (int, float)):
        return wert
    s = str(wert).strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    try:
        return float(s.replace(",", ".")) if re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?", s) else None
    except ValueError:
        return None


def _name(key):
    return key.strip().lstrip("%")


def _wert(werte, name):
    """Rohwert für eine Bedingung; None, wenn es den Namen nicht gibt (wie nil in Bookends)."""
    if hasattr(werte, "fuer_bedingung"):
        v = werte.fuer_bedingung(name)
    else:
        v = werte.get(name)
    if v is None and (name in NAMEN or name.startswith("#")):
        return ""                                  # bekanntes Feld, nur leer
    return v


_TEIL_BED = re.compile(r'^(?P<key>%?#?[\w-]+?)(?P<op>>=|<=|!=|=|<|>)(?P<wert>.+)$')


def _teil_wahr(teil, werte):
    """Ein Teil wie evaluateCondition in Bookends."""
    m = _TEIL_BED.match(teil)
    if m:
        key, op, wert = _name(m.group("key")), m.group("op"), m.group("wert")
        if len(wert) >= 2 and wert[0] == wert[-1] == '"':
            wert = wert[1:-1]
        v = _wert(werte, key)
        if v is None:
            return op == "!="
        if wert.startswith("@"):
            r = _wert(werte, _name(wert[1:]))
            wert = "" if r is None else r
        a, b = _zahl(v), _zahl(wert)
        if op == "=":
            return a == b if a is not None and b is not None else str(v) == str(wert)
        if op == "!=":
            return a != b if a is not None and b is not None else str(v) != str(wert)
        if a is None or b is None:
            return False
        return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
    key = _name(teil)
    if not re.fullmatch(r"#?[\w-]+", key):
        return False
    v = _wert(werte, key)
    return v not in (None, "", False, 0, "off", "no") and str(v).strip() != ""


def _zerlegen(ausdruck):
    """Wörter wie tokeniseExpression: Klammern einzeln, and/or/not als Schlüsselwörter, "…" bleibt zusammen."""
    erg, i, n = [], 0, len(ausdruck)
    while i < n:
        c = ausdruck[i]
        if c in " \t":
            i += 1
        elif c in "()":
            erg.append(("op", c))
            i += 1
        else:
            j, zitat = i, False
            while j < n:
                cj = ausdruck[j]
                if cj == '"':
                    zitat = not zitat
                elif not zitat and cj in " \t()":
                    break
                j += 1
            wort = ausdruck[i:j]
            erg.append(("op", wort) if wort in ("and", "or", "not") else ("teil", wort))
            i = j
    return erg


def ausdruck_wahr(ausdruck, werte):
    """Bedingung auswerten wie evaluateExpression in Bookends (not vor and vor or, Klammern)."""
    w = _zerlegen(ausdruck or "")
    pos = [0]

    def schauen():
        return w[pos[0]] if pos[0] < len(w) else None

    def weiter():
        pos[0] += 1

    def primaer():
        t = schauen()
        if t is None:
            return False
        if t == ("op", "("):
            weiter()
            v = oder()
            if schauen() == ("op", ")"):
                weiter()
            return v
        weiter()
        return _teil_wahr(t[1], werte) if t[0] == "teil" else False

    def nicht():
        if schauen() == ("op", "not"):
            weiter()
            return not nicht()
        return primaer()

    def und():
        links = nicht()
        while schauen() == ("op", "and"):
            weiter()
            rechts = nicht()
            links = links and rechts
        return links

    def oder():
        links = und()
        while schauen() == ("op", "or"):
            weiter()
            rechts = und()
            links = links or rechts
        return links

    return oder()


def _bedingung(ausdruck, werte):
    return ausdruck_wahr(ausdruck, werte)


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
    """Benutzte Platzhalter in der Reihenfolge des ersten Vorkommens (auch in Bedingungen, alle Teile)."""
    erg = []

    def dazu(name):
        name = _name(name)
        if (name in NAMEN or name.startswith("#")) and name not in erg:
            erg.append(name)

    for m in re.finditer(r"%(#[\w-]+|[a-z_]+)|\[if:([^\]]*)\]", vorlage or ""):
        if m.group(1):
            dazu(m.group(1))
            continue
        for art, wort in _zerlegen(m.group(2)):
            if art != "teil":
                continue
            t = _TEIL_BED.match(wort)
            dazu(t.group("key") if t else wort)
            if t and t.group("wert").startswith("@"):
                dazu(t.group("wert")[1:])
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
