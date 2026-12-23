# -*- coding: utf-8 -*-
"""
delete.py - Bücher löschen (seit 2.8-beta2), ohne Oberfläche (App.buecher_loeschen in ui/app_books.py).

Gelöscht wird nicht endgültig: Buch und KOReaders Buchdaten daneben (<Name>.sdr: Leseposition, Markierungen,
Notizen) wandern in den Sicherungsordner, Unterordner „Gelöschte Bücher/<JJJJ-MM-TT_HHMMSS>/“ mit dem Pfad
relativ zum geöffneten Ordner. So geht es auch auf dem E-Reader (dort wird der Platz frei - der Papierkorb des
Systems hätte auf einem USB-Laufwerk entweder nichts frei gemacht oder unter Windows gar nicht funktioniert).
Leer gewordene Ordner verschwinden. Das letzte Löschen steht in „Gelöschte Bücher/bookbench_deleted.json“ und
lässt sich zurückholen, solange am alten Platz nichts liegt.

KOReaders Verlauf und Sammlungen behalten ihre Einträge: KOReader zeigt fehlende Bücher dort als gelöscht bzw.
lässt sie weg, und nach dem Zurückholen stimmen sie wieder. In einer Bibliothek auf dem Rechner bietet der
Abgleich danach an, das Buch auch auf dem E-Reader zu löschen (nicht vorausgewählt).

  ABLAGE                                   Name des Unterordners im Sicherungsordner
  loeschen(wurzel, pfade, sicherungsordner, dazu=False)   (erledigt [rel], fehler [(rel, text)]); dazu: gehört noch
                                           zum letzten Löschen (Abgleich löscht auf beiden Seiten, seit 3.2-beta4)
  zuletzt(sicherungsordner)                {"stand", "wurzel", "eintraege": [[rel, ablage, "original" oder "", wurzel]]}
                                           oder None (bis 3.2-beta3 ohne die letzten beiden, dann gilt "wurzel" oben)
  wurzeln(d)                               [Ordner], in die zurueckholen() schreibt
Teilen sich zwei Formate desselben Buchs ein .sdr, gehen nur die Buchdaten des gelöschten mit (core/sidecar).
Originale umgewandelter Kindle-Bücher (core/convert, seit 3.2-beta3) gehen mit; im Protokoll mit "original"
markiert, beim Zurückholen kommen sie mit, zählen aber nicht als eigene Bücher.
  zurueckholen(sicherungsordner)           (erledigt [rel], fehler [(rel, text)]); vergisst das Löschen danach
"""
import json
import os
import shutil
import time
from pathlib import Path

from bookbench.core import convert as kconv
from bookbench.core import files, sidecar
from bookbench.i18n import _

ABLAGE = "Gelöschte Bücher"
LOG = "bookbench_deleted.json"


def _bewegen(q, z):
    z.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(q, z)                              # gleiches Laufwerk
        return
    except OSError:
        pass
    if q.is_dir():
        shutil.move(str(q), str(z))                   # E-Reader -> Rechner: kopieren und löschen
        return
    files.kopieren(q, z)                              # halbe Kopien verschwinden wieder (seit 3.2-beta4)
    if z.stat().st_size != q.stat().st_size:
        files.weg(z)
        raise OSError(_("{datei} was not copied completely").format(datei=q.name))
    q.unlink()


def _leere_weg(wurzel, ordner):
    wurzel, ordner = Path(wurzel).resolve(), Path(ordner).resolve()
    while ordner != wurzel and wurzel in ordner.parents:
        try:
            ordner.rmdir()
        except OSError:
            return
        ordner = ordner.parent


def loeschen(wurzel, pfade, sicherungsordner, dazu=False):
    wurzel = Path(wurzel)
    stempel = time.strftime("%Y-%m-%d_%H%M%S")
    basis = Path(sicherungsordner) / ABLAGE
    ziel_ordner = basis / stempel
    erledigt, fehler, log = [], [], []
    for p in pfade:
        p = Path(p)
        try:
            rel = p.resolve().relative_to(wurzel.resolve()).as_posix()
        except ValueError:
            rel = p.name
        z = ziel_ordner / rel
        i = 1
        while z.exists():                             # dasselbe Buch von Rechner und Reader in derselben Sekunde
            i += 1
            z = basis / f"{stempel} ({i})" / rel
        geschw = sidecar.geschwister(p)
        try:
            _bewegen(p, z)
        except OSError as e:
            fehler.append((rel, str(e)))
            continue
        sdr = sidecar.ordner(p)
        if sdr.is_dir():
            try:
                sidecar.verschieben(sdr, sidecar.ordner(z), sidecar.eigene(sdr, p, geschw), _bewegen)
            except OSError as e:
                fehler.append((rel + " (.sdr)", str(e)))
        erledigt.append(rel)
        log.append([rel, str(z), "", str(wurzel)])
        _leere_weg(wurzel, p.parent)
        for o in kconv.original_pfade(wurzel, rel):    # Original eines umgewandelten Buchs mit (3.2-beta3)
            try:
                orel = o.relative_to(wurzel).as_posix()
                _bewegen(o, ziel_ordner / orel)
                log.append([orel, str(ziel_ordner / orel), "original", str(wurzel)])
                _leere_weg(wurzel, o.parent)
            except (OSError, ValueError) as e:
                fehler.append((rel + " (original)", str(e)))
    if log:
        alt = zuletzt(sicherungsordner) if dazu else None
        if alt:                                       # ältere Einträge ohne eigene Wurzel: die von oben
            log = [(list(x) + ["", alt["wurzel"]])[:4] if len(x) < 4 else x for x in alt["eintraege"]] + log
        try:
            files.json_schreiben(basis / LOG, {"stand": time.strftime("%d.%m.%Y %H:%M"),
                                               "wurzel": alt["wurzel"] if alt else str(wurzel), "eintraege": log})
        except OSError as e:
            fehler.append((LOG, _("Undo information could not be saved: {fehler}").format(fehler=e)))
    return erledigt, fehler


def zuletzt(sicherungsordner):
    try:
        d = json.loads((Path(sicherungsordner) / ABLAGE / LOG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if d.get("eintraege") else None


def wurzeln(d):
    return sorted({str(x[3]) if len(x) > 3 else str(d.get("wurzel", "")) for x in d["eintraege"]})


def zurueckholen(sicherungsordner):
    d = zuletzt(sicherungsordner)
    if not d:
        return [], []
    erledigt, fehler, rest = [], [], []
    for eintrag in d["eintraege"]:
        rel, ablage = eintrag[0], eintrag[1]
        nebendatei = len(eintrag) > 2 and bool(eintrag[2])
        wurzel = Path(eintrag[3] if len(eintrag) > 3 else d["wurzel"])
        q, z = Path(ablage), wurzel / rel
        if not q.is_file():
            fehler.append((rel, _("not in the backup folder any more")))
            continue
        if z.exists():
            fehler.append((rel, _("the old place is taken")))
            rest.append(eintrag)
            continue
        try:
            _bewegen(q, z)
            if not nebendatei:
                erledigt.append(rel)
            if sidecar.ordner(q).is_dir():
                try:
                    sidecar.verschieben(sidecar.ordner(q), sidecar.ordner(z), None, _bewegen)
                except OSError as e:                  # das Buch ist zurück, seine Buchdaten bleiben in der Ablage
                    fehler.append((rel + " (.sdr)", str(e)))
            _leere_weg(Path(sicherungsordner) / ABLAGE, q.parent)
        except OSError as e:
            fehler.append((rel, str(e)))
            rest.append(eintrag)
    pfad = Path(sicherungsordner) / ABLAGE / LOG
    try:
        if rest:
            d["eintraege"] = rest
            files.json_schreiben(pfad, d)
        else:
            pfad.unlink()
    except OSError:
        pass
    return erledigt, fehler
