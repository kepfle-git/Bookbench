# -*- coding: utf-8 -*-
"""
threads.py - Arbeit im Hilfsthread, Ergebnis im Hauptthread.

Qt-Widgets darf nur der Hauptthread anfassen. Ein Signal, das ein Hilfsthread
auslöst, landet über eine "queued connection" in der Ereignisschleife des Threads, dem das
empfangende Objekt gehört - hier dem Hauptthread. Kein Abfragen, keine Verzögerung.

  einrichten()          einmal im Hauptthread, nach dem Anlegen der QApplication
  im_hauptthread(fn)    fn() läuft bald im Hauptthread (aus jedem Thread aufrufbar)
  starten(fn, bei_fehler=None)   fn() in einem neuen Hilfsthread (daemon: hält das Beenden nicht auf). Scheitert fn
                        unerwartet, läuft bei_fehler(Text) im Hauptthread (seit 3.2-beta4: sonst bleibt z. B. das
                        „läuft gerade“ eines Bereichs bis zum Neustart stehen)
"""
import threading
import traceback

from PySide6.QtCore import QObject, Signal


class _Bote(QObject):
    aufruf = Signal(object)


_bote = None


def einrichten():
    global _bote
    if _bote is None:
        _bote = _Bote()
        _bote.aufruf.connect(lambda fn: fn())


def im_hauptthread(fn):
    _bote.aufruf.emit(fn)


def starten(fn, bei_fehler=None):
    def lauf():
        try:
            fn()
        except Exception as e:
            traceback.print_exc()
            if bei_fehler is not None:
                text = str(e) or e.__class__.__name__
                im_hauptthread(lambda: bei_fehler(text))
    t = threading.Thread(target=lauf, daemon=True)
    t.start()
    return t
