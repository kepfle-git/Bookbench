# -*- coding: utf-8 -*-
"""
rename.py - Bücher nach dem Ordnerschema umbenennen (seit 2.6-beta2 in einer Bibliothek auf dem Rechner, seit
2.6-beta3 auch direkt auf einem E-Reader: dort über device/move.py mit KOReaders Verweisen), ohne Oberfläche. Das Schema ist dasselbe wie beim Hinzufügen (core/folder_scheme, library.json "ordnerschema").

  planen(buecher, wurzel, vorlage)       [Plan] - nur Bücher, deren Pfad sich ändert, dazu übersprungene mit Grund
  ausfuehren(wurzel, plaene, sicherungsordner, anzahl)   (erledigt [(alt, neu)], fehler [(alt, text)])
  rueckgaengig_plan(wurzel)              [Plan] für das letzte Umbenennen andersherum (oder [])
  zuletzt(wurzel)                        {"stand", "paare"} des letzten Umbenennens oder None

Was beim Umbenennen mitgeht:
  - KOReaders Buchdaten <Name>.sdr neben dem Buch (falls es in der Bibliothek welche gibt)
  - library.json: Einträge der Sammlungen (Bücher und Geschichten), der gemerkte Lesestand
  - abgleich.json: der Basis-Stand bleibt beim alten Pfad (der Reader hat das Buch noch dort); stattdessen merkt
    sich Bookbench die Verschiebung unter "umbenannt" {Pfad auf dem Reader: neuer Pfad}. core/sync zeigt solche
    Bücher als „auf dem Rechner umbenannt“, statt „gelöscht“ und „neu“ anzubieten (das würde auf dem Reader ein
    zweites Buch ohne KOReader-Daten anlegen). Auf dem Reader nachziehen: 2.6-beta3.
  - leer gewordene Ordner verschwinden (bis zur Wurzel, .bookbench bleibt)

Sicherung: Dateien werden nur verschoben, nicht geändert; library.json und abgleich.json kommen vorher in den
Sicherungsordner, und die Paare stehen in library.json unter "umbenennen_zuletzt" (für Rückgängig).
Verschoben wird in zwei Schritten (erst auf einen Zwischennamen, dann ans Ziel), damit Tauschen (A → B, B → A)
und reine Groß-/Kleinschreibung unter Windows gehen.
"""
import os
import time
from dataclasses import dataclass
from pathlib import Path

from bookbench.core import book_import as bi
from bookbench.core import convert as kconv
from bookbench.core import files
from bookbench.core import folder_scheme as fs
from bookbench.core import sidecar
from bookbench.i18n import _

ZWISCHEN = ".bookbench-umbenennen"


@dataclass
class Plan:
    buch: object
    alt: str                 # Pfad relativ zur Wurzel
    neu: str                 # Ziel relativ zur Wurzel ("" bei übersprungenen)
    grund: str = ""          # "" = umbenennen; sonst "ungespeichert", "unlesbar", "aussen", "leer"
    belegt: bool = False     # Wunschname war schon vergeben, Ziel hat " (2)" o. Ä.
    an: bool = True

    def ok(self):
        return not self.grund


def _rel(wurzel, pfad):
    try:
        return Path(pfad).resolve().relative_to(Path(wurzel).resolve()).as_posix()
    except ValueError:
        return None


def planen(buecher, wurzel, vorlage):
    """Pläne für alle Bücher, deren Pfad nach der Vorlage anders wäre; Ziele, die schon belegt sind (von Dateien,
    die nicht selbst wegziehen, oder von einem anderen Plan), bekommen " (2)", " (3)" …"""
    wurzel = Path(wurzel)
    plaene, wunsch = [], []
    for b in buecher:
        alt = _rel(wurzel, b.pfad)
        if alt is None:
            plaene.append(Plan(b, str(b.pfad), "", "aussen", an=False))
            continue
        if getattr(b, "fehler", None):
            plaene.append(Plan(b, alt, "", "unlesbar", an=False))
            continue
        neu = fs.ziel(vorlage, b)
        if not neu:
            plaene.append(Plan(b, alt, "", "leer", an=False))
            continue
        if neu == alt:
            continue
        stand = b.stand() if hasattr(b, "stand") else ""
        if stand in ("rot", "gelb"):                  # Ziel hinge an noch nicht gespeicherten Metadaten
            plaene.append(Plan(b, alt, neu, "ungespeichert", an=False))
            continue
        wunsch.append(Plan(b, alt, neu))
    wegziehend = {p.alt.casefold() for p in wunsch}
    vergeben = set()
    for p in sorted(wunsch, key=lambda x: x.alt.casefold()):
        kand, i = p.neu, 1
        end = fs.endung(p.neu)
        stamm = p.neu[:-len(end)] if end else p.neu
        while True:
            k = kand.casefold()
            besetzt = k in vergeben or ((wurzel / kand).exists() and k not in wegziehend and k != p.alt.casefold())
            if not besetzt:
                break
            i += 1
            kand = f"{stamm} ({i}){end}"
        p.belegt = kand != p.neu
        p.neu = kand
        vergeben.add(kand.casefold())
    return plaene + wunsch


# ------------------------------------------------------------------------------- Ausführen
def _leere_ordner_weg(wurzel, ordner):
    wurzel = Path(wurzel).resolve()
    o = Path(ordner).resolve()
    while o != wurzel and wurzel in o.parents and o.name != bi.ORDNER:
        try:
            o.rmdir()
        except OSError:
            break
        o = o.parent


def _umhaengen_bibliothek(daten, paare):
    """library.json: Sammlungen (rel), Lesestand (Schlüssel) auf die neuen Pfade."""
    for s in daten.get("sammlungen") or []:
        for e in (s.get("eintraege") or []) if isinstance(s, dict) else []:
            if isinstance(e, dict) and e.get("rel") in paare:
                e["rel"] = paare[e["rel"]]
    ls = (daten.get("lesestand") or {}).get("buecher")
    if isinstance(ls, dict):
        daten["lesestand"]["buecher"] = {paare.get(k, k): v for k, v in ls.items()}


def _verschiebungen_merken(d, paare):
    """abgleich.json: Basis bleibt beim Pfad auf dem Reader; "umbenannt" {Reader-Pfad: aktueller Pfad} nachziehen
    (Ketten zusammenfassen, Rückweg auf den Reader-Pfad löscht den Eintrag)."""
    umb = d.setdefault("umbenannt", {})
    basis = d.get("dateien") or {}
    rueck = {v: k for k, v in umb.items()}
    for alt, neu in paare.items():
        reader = rueck.get(alt, alt if alt in basis else None)
        if reader is None:
            continue                                   # nie abgeglichen: auf dem Reader nichts nachzuziehen
        if reader == neu:
            umb.pop(reader, None)
        else:
            umb[reader] = neu
    if not umb:
        d.pop("umbenannt", None)


class _Teil:
    """Ein Stück eines Buchs auf dem Weg: Buchdatei, .sdr (oder die eigenen Dateien darin) oder Kindle-Original."""

    def __init__(self, art, ursprung, ziel, zwischen, namen=None):
        self.art = art                                    # "buch", "sdr", "original"
        self.pfade = {"ursprung": Path(ursprung), "zwischen": Path(zwischen), "ziel": Path(ziel)}
        self.namen = namen                                # nur "sdr": Dateien darin, die zum Buch gehören
        self.ort = "ursprung"

    def bewegen(self, nach):
        von, z = self.pfade[self.ort], self.pfade[nach]
        z.parent.mkdir(parents=True, exist_ok=True)
        if self.art == "sdr":
            sidecar.verschieben(von, z, self.namen)
        else:
            if z.exists():                                # nie überschreiben, auch nicht beim Zurücklegen
                raise OSError(_("{name} exists").format(name=z.name))
            os.replace(von, z)
        self.ort = nach

    def kollidiert(self, anderer):
        """Liegt dieses Teil am Ziel dort, wo das andere herkam?"""
        if (self.art == "sdr") != (anderer.art == "sdr"):
            return False
        if str(self.pfade["ziel"]).casefold() != str(anderer.pfade["ursprung"]).casefold():
            return False
        return self.art != "sdr" or bool(set(self.namen) & set(anderer.namen))


class _Umzug:
    """Ein Buch mit allen Teilen; sie sind immer gemeinsam am Ursprung, unter Zwischennamen oder am Ziel."""

    def __init__(self, wurzel, alt, neu, marke):
        self.alt, self.neu = alt, neu
        q, z = wurzel / alt, wurzel / neu
        self.teile = [_Teil("buch", q, z, q.with_name(marke))]
        sdr = sidecar.ordner(q)
        if sdr.is_dir():
            geschw = sidecar.geschwister(q)
            namen = sidecar.eigene(sdr, q, geschw)
            if namen or not geschw:
                self.teile.append(_Teil("sdr", sdr, sidecar.ordner(z), sdr.with_name(f"{marke}.sdr"), namen))
        for i, o in enumerate(kconv.original_pfade(wurzel, alt)):       # Original eines Kindle-Buchs (3.2-beta3)
            self.teile.append(_Teil("original", o, kconv.original_ziel(wurzel, neu, o), o.with_name(f"{marke}-o{i}")))

    def bewegen(self, nach):
        """Alle Teile nach „ursprung“, „zwischen“ oder „ziel“; scheitert eins, gehen die übrigen dahin zurück, wo
        sie eben waren, und es gibt einen OSError mit lesbarem Grund."""
        bewegt = []
        for t in self.teile:
            vorher = t.ort
            if vorher == nach:
                continue
            try:
                t.bewegen(nach)
            except OSError as e:
                for x, ort in reversed(bewegt):
                    try:
                        x.bewegen(ort)
                    except OSError:
                        pass                              # x.ort stimmt weiter; haengt() nennt es
                text = {"sdr": _("KOReader data (.sdr) could not be moved: {fehler}"),
                        "original": _("The original of the converted book could not be moved: {fehler}")}.get(t.art)
                raise OSError(text.format(fehler=e) if text else str(e)) from e
            bewegt.append((t, vorher))

    def haengt(self, wurzel):
        """["jetzt → ursprünglich"] der Teile, die nicht am alten Platz sind."""
        def rel(x):
            try:
                return x.relative_to(wurzel).as_posix()
            except ValueError:
                return str(x)
        return [f"{rel(t.pfade[t.ort])} → {rel(t.pfade['ursprung'])}" for t in self.teile if t.ort != "ursprung"]

    def ordner(self, ort):
        return [t.pfade[ort].parent for t in self.teile]


def _zurueck(menge, wurzel):
    """Bücher an den alten Platz: erst alle auf Zwischennamen, dann zurück - sonst läge eins dem anderen im Weg
    (Tausch, Nachrücken) und würde überschrieben. Rückgabe {Umzug: Text zum Zustand}."""
    for u in menge:
        try:
            u.bewegen("zwischen")
        except OSError:
            pass
    erg = {}
    for u in menge:
        try:
            u.bewegen("ursprung")
        except OSError:
            pass
        haengt = u.haengt(wurzel)
        erg[u] = _("{grund} - undoing failed too, please move by hand: {liste}").replace(
            "{liste}", "; ".join(haengt).replace("{", "{{").replace("}", "}}")) if haengt else \
            _("{grund} - nothing was changed")
    return erg


def dateien_verschieben(wurzel, paare):
    """Dateien (mit .sdr daneben) unter der Wurzel verschieben: [(alt, neu)] relativ. Zwei Schritte über
    Zwischennamen (Tauschen, Groß-/Kleinschreibung); leere Ordner verschwinden. Rückgabe (erledigt [(alt, neu)],
    fehler [(alt, text)]). Auch für den E-Reader (device/move.py). Seit 3.2-beta3 wandern Originale umgewandelter
    Kindle-Bücher (core/convert) mit.
    Seit 3.2-beta4 gehören Buch, .sdr und Original zusammen: geht ein Teil nicht, kommen alle an den alten Platz
    zurück und das Buch steht unter fehler. Liegt dort inzwischen ein anderes Buch dieses Laufs (Tausch A ↔ B,
    Nachrücken A → B → C), geht das mit zurück - überschrieben wird nie. Scheitert auch das Zurücklegen, nennt der
    Fehlertext, wo die Teile jetzt liegen."""
    wurzel = Path(wurzel)
    marke = f"{ZWISCHEN}-{os.getpid()}-{int(time.time())}"
    fehler, unterwegs, fertig = [], [], []
    umzuege = [_Umzug(wurzel, alt, neu, f"{marke}-{i}") for i, (alt, neu) in enumerate(paare)]
    for u in umzuege:                                     # Schritt 1: auf Zwischennamen
        try:
            u.bewegen("zwischen")
            unterwegs.append(u)
        except OSError as e:
            fehler.append((u.alt, _zurueck([u], wurzel)[u].format(grund=e)))
    for u in unterwegs:                                   # Schritt 2: ans Ziel, je Buch alles oder nichts
        try:
            u.bewegen("ziel")
            fertig.append(u)
            continue
        except OSError as e:
            grund = str(e)
        menge = [u]
        for x in menge:                                   # wächst mit: wer liegt jetzt auf einem alten Platz?
            menge += [f for f in fertig if f not in menge and any(a.kollidiert(b) for a in f.teile for b in x.teile)]
        texte = _zurueck(menge, wurzel)
        fertig = [f for f in fertig if f not in menge]
        fehler.append((u.alt, texte[u].format(grund=grund)))
        for x in menge[1:]:
            fehler.append((x.alt, texte[x].format(grund=_("{buch} could not be moved").format(buch=u.alt))))
        for x in menge:                                   # eben angelegte Zielordner
            for o in x.ordner("ziel"):
                _leere_ordner_weg(wurzel, o)
    for u in fertig:
        for o in u.ordner("ursprung"):
            _leere_ordner_weg(wurzel, o)
    return [(u.alt, u.neu) for u in fertig], fehler


def ausfuehren(wurzel, plaene, sicherungsordner=None, anzahl=5):
    """Angehakte Pläne ausführen. Rückgabe (erledigt [(alt, neu)], fehler [(alt, text)]).
    In einer Bibliothek auf dem Rechner: library.json und abgleich.json nachziehen; auf einem E-Reader (seit
    2.6-beta3): device/move.verweise_umhaengen (Verlauf, Sammlungen, Bookshelf …)."""
    from bookbench.core import library as kd
    from bookbench.core import sync
    wurzel = Path(wurzel)
    zu_tun = [(p.alt, p.neu) for p in plaene if p.ok() and p.an and p.neu and p.neu != p.alt]
    if not zu_tun:
        return [], []
    reader = _reader(wurzel)
    if reader is not None:
        from bookbench.device import move
        return move.verschieben(reader, [(_unter(wurzel, reader, a), _unter(wurzel, reader, n)) for a, n in zu_tun],
                                sicherungsordner, anzahl, ordner=wurzel)
    for datei in (wurzel / bi.ORDNER / bi.DATEI, wurzel / bi.ORDNER / sync.DATEI):
        if sicherungsordner and datei.is_file():
            try:
                kd.sicherung_anlegen(datei, sicherungsordner, anzahl)
            except OSError:
                pass
    erledigt, fehler = dateien_verschieben(wurzel, zu_tun)
    if erledigt:
        paare = dict(erledigt)

        def nachziehen(daten):
            _umhaengen_bibliothek(daten, paare)
            daten["umbenennen_zuletzt"] = {"stand": time.strftime("%Y-%m-%d %H:%M"),
                                           "paare": [list(x) for x in erledigt]}
        try:                                          # die Bücher sind schon umgezogen: melden, nicht abbrechen
            bi.bibliothek_aendern(wurzel, nachziehen)
        except OSError as e:
            fehler.append((bi.DATEI, str(e)))
        try:
            with files.SPERRE:
                d = sync.basis_lesen(wurzel, streng=True)
                if d.get("dateien") or d.get("umbenannt"):
                    _verschiebungen_merken(d, paare)
                    sync.basis_schreiben(wurzel, d)
        except OSError as e:
            fehler.append((sync.DATEI, str(e)))
    return erledigt, fehler


def _unter(ordner, reader, rel):
    """Pfad relativ zum geöffneten Ordner → relativ zur Reader-Wurzel."""
    return (Path(ordner).resolve() / rel).relative_to(Path(reader).resolve()).as_posix()


# ------------------------------------------------------------------------------- Rückgängig
def _reader(wurzel):
    from bookbench.core import reading
    return None if bi.ist_bibliothek(wurzel) else reading._wurzel(wurzel)


def zuletzt(wurzel):
    """Letztes Umbenennen {"stand", "paare"}: Bibliothek aus library.json, Reader aus <ko>/settings (Pfade dann
    relativ zum geöffneten Ordner umgerechnet; was außerhalb liegt, fällt weg)."""
    reader = _reader(wurzel)
    if reader is None:
        z = bi.bibliothek_lesen(wurzel).get("umbenennen_zuletzt")
        return z if isinstance(z, dict) and z.get("paare") else None
    from bookbench.device import move
    z = move.zuletzt(reader)
    if not z:
        return None
    o, r = Path(wurzel).resolve(), Path(reader).resolve()
    paare = []
    for a, n in z["paare"]:
        try:
            paare.append([(r / a).relative_to(o).as_posix(), (r / n).relative_to(o).as_posix()])
        except ValueError:
            continue
    return {"stand": z.get("stand", ""), "paare": paare} if paare else None


def rueckgaengig_plan(wurzel):
    """Pläne neu → alt für das letzte Umbenennen; nur, wo das Buch noch am neuen Platz liegt und der alte frei ist."""
    wurzel = Path(wurzel)
    z = zuletzt(wurzel)
    if not z:
        return []
    erg = []
    for alt, neu in z["paare"]:
        p = Plan(None, neu, alt)
        if not (wurzel / neu).is_file():
            p.grund, p.an = "weg", False
        elif (wurzel / alt).exists():
            p.grund, p.an = "belegt", False
        erg.append(p)
    return erg


def rueckgaengig(wurzel, sicherungsordner=None, anzahl=5):
    plaene = rueckgaengig_plan(wurzel)
    erledigt, fehler = ausfuehren(wurzel, plaene, sicherungsordner, anzahl)
    reader = _reader(wurzel)                            # Rückgängig nicht noch einmal rückgängig machen
    if reader is not None:
        from bookbench.device import move
        move.zuletzt_vergessen(reader)
    else:
        try:
            bi.bibliothek_aendern(wurzel, lambda daten: False if daten.pop("umbenennen_zuletzt", None) is None else None)
        except OSError as e:
            fehler.append((bi.DATEI, str(e)))
    return erledigt, fehler, [p for p in plaene if not p.ok()]
