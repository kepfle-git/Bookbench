# -*- coding: utf-8 -*-
"""
dialogs.py - Meldungen, Fragen und Dateiauswahl in je einer Zeile. Die Dateidialoge
sind die des Systems: unter KDE über das xdg-desktop-portal der KDE-Dialog, unter Windows der Explorer-Dialog.

  info / warnung / fehler(eltern, titel, text, details=None)
  frage(eltern, titel, text, standard=True)      -> True/False (Ja/Nein)
  frage3(eltern, titel, text)                    -> True (Ja) / False (Nein) / None (Abbrechen)
  speichern_frage(eltern, titel, text)           -> "speichern" / "verwerfen" / None
  ordner(eltern, titel, start="")                -> Pfad oder ""
  datei_oeffnen(eltern, titel, start="", typen=None)   -> Pfad oder ""
  datei_speichern(eltern, titel, start="", typen=None) -> Pfad oder ""
  eingabe(eltern, titel, text, vorgabe="")       -> Text oder None
  auswahl(eltern, titel, text, punkte, start=0)  -> Index oder None
  unerwartet(fenster)                            -> sys.excepthook: Fehler, die sonst niemand abfängt, als Fenster

typen: [("JSON", "*.json"), (_("Images"), "*.jpg *.png")]; "Alle Dateien" hängt Qt
nicht von selbst an, deshalb hier.
"""
import sys
import time
import traceback
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from bookbench.i18n import _


def _meldung(art, eltern, titel, text, details=None, knoepfe=QMessageBox.Ok, standard=None):
    m = QMessageBox(art, titel, text, knoepfe, eltern)
    if details:
        m.setDetailedText(details)
    if standard is not None:
        m.setDefaultButton(standard)
    return m.exec()


def unerwartet(fenster):
    """Fehler, die in einer Schaltfläche oder einem Menüpunkt durchrutschen, anzeigen (seit 3.2-beta4: vorher stand
    nur auf der Konsole, dass z. B. ein Profil nicht gespeichert wurde - unter Windows gibt es keine). Immer nur ein
    Fenster, und dieselbe Stelle höchstens alle zehn Sekunden (Fehler beim Zeichnen kämen sonst ohne Ende)."""
    stand = {"offen": False, "stelle": None, "zeit": 0.0}

    def zeigen(kurz, lang, stelle):
        if stand["offen"] or stelle == stand["stelle"] and time.time() - stand["zeit"] < 10:
            return
        stand["offen"] = True
        try:
            fehler(fenster, _("Error"), _("That did not work: {fehler}").format(fehler=kurz), lang)
        finally:
            stand.update(offen=False, stelle=stelle, zeit=time.time())

    def haken(art, wert, tb):
        traceback.print_exception(art, wert, tb)
        if not issubclass(art, Exception):                  # Strg+C u. Ä.
            return
        from bookbench.ui import threads
        letzte = traceback.extract_tb(tb)[-1:]
        stelle = [(x.filename, x.lineno) for x in letzte]
        lang = "".join(traceback.format_exception(art, wert, tb))
        threads.im_hauptthread(lambda: zeigen(str(wert) or art.__name__, lang, stelle))
    sys.excepthook = haken


def info(eltern, titel, text, details=None):
    _meldung(QMessageBox.Information, eltern, titel, text, details)


def warnung(eltern, titel, text, details=None):
    _meldung(QMessageBox.Warning, eltern, titel, text, details)


def fehler(eltern, titel, text, details=None):
    _meldung(QMessageBox.Critical, eltern, titel, text, details)


def frage(eltern, titel, text, standard=True):
    r = _meldung(QMessageBox.Question, eltern, titel, text, knoepfe=QMessageBox.Yes | QMessageBox.No,
                 standard=QMessageBox.Yes if standard else QMessageBox.No)
    return r == QMessageBox.Yes


def frage3(eltern, titel, text):
    r = _meldung(QMessageBox.Question, eltern, titel, text,
                 knoepfe=QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, standard=QMessageBox.Yes)
    return {QMessageBox.Yes: True, QMessageBox.No: False}.get(r)


def nochmal(eltern, titel, text):
    """Warnung mit "Wiederholen" und "Abbrechen"; True = nochmal versuchen."""
    return _meldung(QMessageBox.Warning, eltern, titel, text, knoepfe=QMessageBox.Retry | QMessageBox.Cancel,
                    standard=QMessageBox.Retry) == QMessageBox.Retry


def speichern_frage(eltern, titel, text):
    r = _meldung(QMessageBox.Warning, eltern, titel, text,
                 knoepfe=QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, standard=QMessageBox.Save)
    return {QMessageBox.Save: "speichern", QMessageBox.Discard: "verwerfen"}.get(r)


def _filter(typen):
    teile = [f"{name} ({muster})" for name, muster in typen or []]
    return ";;".join(teile + [_("All files") + " (*)"])


def ordner(eltern, titel, start=""):
    return QFileDialog.getExistingDirectory(eltern, titel, start or str(Path.home())) or ""


def datei_oeffnen(eltern, titel, start="", typen=None):
    p, __ = QFileDialog.getOpenFileName(eltern, titel, start or str(Path.home()), _filter(typen))
    return p or ""


def koreader_waehlen(eltern):
    """Datei des Desktop-KOReaders wählen (Einstellungen, Bereich KOReader): unter Windows koreader.exe, sonst
    Programm oder AppImage."""
    from bookbench.preview import emulator as kv
    if kv.WINDOWS:
        return datei_oeffnen(eltern, _("Choose koreader.exe"), str(Path.home()),
                             [(_("Programs"), "*.exe"), (_("All files"), "*")])
    return datei_oeffnen(eltern, _("Choose the KOReader program or AppImage"), str(Path.home()))


def datei_speichern(eltern, titel, start="", typen=None):
    p, __ = QFileDialog.getSaveFileName(eltern, titel, start or str(Path.home()), _filter(typen))
    return p or ""


def eingabe(eltern, titel, text, vorgabe=""):
    t, ok = QInputDialog.getText(eltern, titel, text, text=vorgabe)
    return t if ok else None


def auswahl(eltern, titel, text, punkte, start=0):
    """Eine Wahl aus einer Liste -> Index oder None (Abbrechen)."""
    t, ok = QInputDialog.getItem(eltern, titel, text, list(punkte), start, False)
    return list(punkte).index(t) if ok and t in punkte else None
