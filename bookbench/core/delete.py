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
  loeschen(wurzel, pfade, sicherungsordner)   (erledigt [rel], fehler [(rel, text)])
  zuletzt(sicherungsordner)                {"stand", "wurzel", "eintraege": [[rel, ablage]]} oder None
  zurueckholen(sicherungsordner)           (erledigt [rel], fehler [(rel, text)]); vergisst das Löschen danach
"""
import json
import os
import shutil
import time
from pathlib import Path

ABLAGE = "Gelöschte Bücher"
LOG = "bookbench_deleted.json"


def _sdr(p):
    p = Path(p)
    return p.with_name(p.name.rpartition(".")[0] + ".sdr")


def _bewegen(q, z):
    z.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(q, z)                              # gleiches Laufwerk
    except OSError:
        shutil.move(str(q), str(z))                   # E-Reader -> Rechner: kopieren und löschen


def _leere_weg(wurzel, ordner):
    wurzel, ordner = Path(wurzel).resolve(), Path(ordner).resolve()
    while ordner != wurzel and wurzel in ordner.parents:
        try:
            ordner.rmdir()
        except OSError:
            return
        ordner = ordner.parent


def loeschen(wurzel, pfade, sicherungsordner):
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
        try:
            _bewegen(p, z)
        except OSError as e:
            fehler.append((rel, str(e)))
            continue
        sdr = _sdr(p)
        if sdr.is_dir():
            try:
                _bewegen(sdr, _sdr(z))
            except OSError as e:
                fehler.append((rel + " (.sdr)", str(e)))
        erledigt.append(rel)
        log.append([rel, str(z)])
        _leere_weg(wurzel, p.parent)
    if log:
        try:
            basis.mkdir(parents=True, exist_ok=True)
            (basis / LOG).write_text(json.dumps({"stand": time.strftime("%d.%m.%Y %H:%M"), "wurzel": str(wurzel),
                                                 "eintraege": log}, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    return erledigt, fehler


def zuletzt(sicherungsordner):
    try:
        d = json.loads((Path(sicherungsordner) / ABLAGE / LOG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if d.get("eintraege") else None


def zurueckholen(sicherungsordner):
    d = zuletzt(sicherungsordner)
    if not d:
        return [], []
    wurzel = Path(d["wurzel"])
    erledigt, fehler, rest = [], [], []
    for rel, ablage in d["eintraege"]:
        q, z = Path(ablage), wurzel / rel
        if not q.is_file():
            fehler.append((rel, "not in the backup folder any more"))
            continue
        if z.exists():
            fehler.append((rel, "the old place is taken"))
            rest.append([rel, ablage])
            continue
        try:
            _bewegen(q, z)
            if _sdr(q).is_dir() and not _sdr(z).exists():
                _bewegen(_sdr(q), _sdr(z))
            erledigt.append(rel)
            _leere_weg(Path(sicherungsordner) / ABLAGE, q.parent)
        except OSError as e:
            fehler.append((rel, str(e)))
            rest.append([rel, ablage])
    pfad = Path(sicherungsordner) / ABLAGE / LOG
    try:
        if rest:
            d["eintraege"] = rest
            pfad.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        else:
            pfad.unlink()
    except OSError:
        pass
    return erledigt, fehler
