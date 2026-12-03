# -*- coding: utf-8 -*-
"""
workbench_reader.py - Unterseite "Schrift und Ränder" der KOReader-Werkbank (Qt). Wie die Plugin-Seiten: Entwurf
erst nur in der Werkbank, "Ins Profil speichern" behält ihn. Braucht einen Neustart der Werkbank (KOReader liest
die Werte beim Start, ~1,2 s). Logik in preview/koreader_settings.py. Die frühere Seite "Patches" ist seit
2.7-beta2 im Bereich Erweiterungen (ui/area_extensions.py).

  LesenSeite   allgemeine Schrift und Ränder (settings.reader.lua: cre_font, copt_*); Buchwerte des gezeigten
               Buchs anzeigen und in der Werkbank auf Wunsch übergehen
Entwürfe und geladener Stand hängen an der Seite (nicht an den Widgets): sie überstehen den Sprachwechsel.
"""
from pathlib import Path

from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from bookbench.i18n import N_, _
from bookbench.preview import emulator as kv
from bookbench.preview import koreader_settings as kks
from bookbench.preview import plugins as kpl
from bookbench.ui.workbench_base import BREITE, Seite, gleich, hinweis, zahl_oder_leer

PAUSE = 900                                       # ms nach der letzten Änderung, dann Neustart
ZAHL = QRegularExpression(r"\d{0,3}([.,]\d{0,2})?")


class _NeustartSeite(Seite):
    """Gemeinsam: Änderung -> nach einer Pause Werkbank neu starten (in der passenden Ansicht)."""
    ansicht = "lesen"

    def ins_bild(self):
        b = self.bereich
        if b.unterseite() != self.plugin:
            return
        if b.modus() != self.ansicht:
            b.modus_setzen(self.ansicht)
        else:
            b.werkbank_starten(still=True)

    def beim_zeigen(self):
        if not self.geladen():
            self.neu_laden()
        if self.ansicht and self.bereich.modus() != self.ansicht:
            self.bereich.modus_setzen(self.ansicht)

    def geladen(self):
        return True


# ====================================================================== Schrift und Ränder
class LesenSeite(_NeustartSeite):
    plugin = "lesen"
    titel = N_("Font and margins")

    def __init__(self, bereich):
        super().__init__(bereich)
        self.datei_werte = None                   # settings.reader.lua im Profil
        self.aenderungen = {}
        self.buchwerte = None                     # Schrift-/Randwerte des gezeigten Buchs (None = kein Buch)
        self._laden = False
        self.schriften = []

    def inhalt_bauen(self):
        self.kopf.setText(_("KOReader's general reading settings, as \"Set as default\" in KOReader's menu stores "
                            "them. They show in the picture after a restart of the workbench (about a second)."))
        self.felder = {}
        i = self._abschnitt("schrift", _("Font"))
        g = QGridLayout(i)
        g.setColumnStretch(2, 1)
        g.addWidget(QLabel(_("Font")), 0, 0)
        self.schrift = QComboBox()
        self.schrift.setEditable(True)
        self.schrift.setMinimumContentsLength(18)
        self.schrift.activated.connect(lambda *a: self._schrift_geaendert())
        self.schrift.lineEdit().editingFinished.connect(self._schrift_geaendert)
        g.addWidget(self.schrift, 0, 1, 1, 2, Qt.AlignLeft)
        self._zeilen(g, kks.SCHRIFT, 1)

        i = self._abschnitt("raender", _("Margins"))
        g = QGridLayout(i)
        g.setColumnStretch(2, 1)
        self._zeilen(g, kks.RAENDER, 0)
        g.addWidget(hinweis(_("In KOReader's units (pixels at the device's density). Bookends' own margins are on the "
                              "Bookends page."), BREITE), len(kks.RAENDER), 0, 1, 3)

        i = self._abschnitt("buch", _("Values of the book shown"))
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        self.buch_text = QLabel("")
        self.buch_text.setWordWrap(True)
        lay.addWidget(self.buch_text)
        self.buch_aus = QCheckBox(_("Ignore the book's own values in the workbench"))
        self.buch_aus.setChecked(bool(self.app.e.get("werkbank_buchwerte_aus")))
        self.buch_aus.toggled.connect(self._buch_aus_geaendert)
        lay.addWidget(self.buch_aus)
        lay.addWidget(hinweis(_("KOReader stores font and margins in the book data (.sdr) of every book it has opened "
                                "once; there they win over the general values. The general values therefore only "
                                "apply to books never opened before. Ignoring them here only affects the workbench "
                                "(the copy), never the book."), BREITE))
        if self.datei_werte is not None:
            self._fuellen()

    def _zeilen(self, g, liste, start):
        for r, (schl, text, art, vorgabe, wahl) in enumerate(liste, start):
            if art == "an":
                c = QCheckBox(_(text))
                c.toggled.connect(lambda *a, s=schl: self._geaendert(s))
                g.addWidget(c, r, 0, 1, 3)
                self.felder[schl] = c
                continue
            lab = QLabel(_(text))
            lab.setWordWrap(True)
            lab.setMaximumWidth(150)
            g.addWidget(lab, r, 0)
            if art == "wahl":
                cb = QComboBox()
                cb.addItems([_(t) for __, t in wahl])
                cb.activated.connect(lambda *a, s=schl: self._geaendert(s))
                g.addWidget(cb, r, 1, Qt.AlignLeft)
                self.felder[schl] = cb
                continue
            f = QWidget()
            fl = QHBoxLayout(f)
            fl.setContentsMargins(0, 0, 0, 0)
            felder = []
            for __ in range(2 if art == "paar" else 1):
                e = QLineEdit()
                e.setValidator(QRegularExpressionValidator(ZAHL, e))
                e.setFixedWidth(52)
                e.textEdited.connect(lambda *a, s=schl: self._geaendert(s))
                fl.addWidget(e)
                felder.append(e)
            g.addWidget(f, r, 1, Qt.AlignLeft)
            g.addWidget(hinweis(_("empty = {wert}").format(wert=kks.wert_text(vorgabe))), r, 2)
            self.felder[schl] = felder

    # ------------------------------------------------------------------ Werte
    def geladen(self):
        return self.datei_werte is not None

    def zuruecksetzen(self):
        self.datei_werte, self.aenderungen = None, {}

    def _wert(self, schl, vorgabe=None):
        if schl in self.aenderungen:
            w = self.aenderungen[schl]
            return vorgabe if w is None else w
        return (self.datei_werte or {}).get(schl, vorgabe)

    def neu_laden(self):
        self.datei_werte = kks.lesen(self.ko)
        self.aenderungen = {}
        self.schriften = kks.schriftfamilien(kks.schriftordner(self.bereich.profil, self.bereich.befund))
        self._fuellen()

    def _fuellen(self):
        if not self.gebaut():
            return
        self._laden = True
        try:
            self.schrift.clear()
            self.schrift.addItems(self.schriften)
            self.schrift.setCurrentText(self._wert(kks.SCHRIFTART) or "")
            for schl, __, art, vorgabe, wahl in kks.ALLE:
                w = self._wert(schl)
                f = self.felder[schl]
                if art == "an":
                    f.setChecked(bool(w if w is not None else vorgabe))
                elif art == "wahl":
                    w = vorgabe if w is None else w
                    i = next((n for n, (k, __) in enumerate(wahl) if gleich(k, w)), -1)
                    if i < 0:
                        f.setEditable(True)
                        f.setCurrentText(str(w))
                    else:
                        f.setCurrentIndex(i)
                elif art == "paar":
                    werte = w if isinstance(w, list) and len(w) == 2 else ["", ""]
                    for x, y in zip(f, werte):
                        x.setText(str(y))
                else:
                    f[0].setText("" if w is None else str(w))
        finally:
            self._laden = False
        self._buch_zeigen()
        self.stand_zeigen()

    def _schrift_geaendert(self):
        if self._laden or self.datei_werte is None:
            return
        name = self.schrift.currentText().strip()
        self._setzen(kks.SCHRIFTART, name or None)

    def _geaendert(self, schl):
        if self._laden or self.datei_werte is None:
            return
        __, __, art, vorgabe, wahl = next(x for x in kks.ALLE if x[0] == schl)
        f = self.felder[schl]
        try:
            if art == "an":
                w = 1 if f.isChecked() else 0
            elif art == "wahl":
                i = f.currentIndex()
                w = wahl[i][0] if 0 <= i < len(wahl) else vorgabe
            elif art == "paar":
                teile = [zahl_oder_leer(x.text()) for x in f]
                w = None if all(t is None for t in teile) else [t if t is not None else d
                                                                for t, d in zip(teile, vorgabe)]
            else:
                w = zahl_oder_leer(f[0].text())
        except ValueError:
            return
        self._setzen(schl, w, vorgabe)

    def _setzen(self, schl, w, vorgabe=None):
        im_profil = (self.datei_werte or {}).get(schl)
        if gleich(w, im_profil) or (w is not None and gleich(w, vorgabe) and im_profil is None):
            self.aenderungen.pop(schl, None)
        else:
            self.aenderungen[schl] = w
        self.stand_zeigen()
        self._planen(PAUSE, self.ins_bild)

    def ungespeichert(self):
        return bool(self.aenderungen)

    # ------------------------------------------------------------------ Buchwerte
    def _buch_aus_geaendert(self, an):
        self.app.e["werkbank_buchwerte_aus"] = bool(an)
        self._planen(100, self.ins_bild)

    def _buch_zeigen(self):
        if not self.gebaut():
            return
        if self.bereich.modus() != "lesen":
            text = _("The start screen shows no book.")
        elif self.buchwerte is None:
            text = _("Sample text: it has no book data, so the general values apply.")
        elif not self.buchwerte:
            text = _("The book has no values of its own: the general values apply.")
        else:
            liste = ", ".join(f"{k.removeprefix('copt_')} = {kks.wert_text(w)}" for k, w in sorted(self.buchwerte.items()))
            text = _("The book has its own values ({n}): {liste}.").format(n=len(self.buchwerte), liste=liste)
            text += " " + (_("The workbench ignores them now.") if self.app.e.get("werkbank_buchwerte_aus") else
                           _("They win over the general values - changes above do not show for this book."))
        self.buch_text.setText(text)

    # ------------------------------------------------------------------ Werkbank
    def in_kopie(self, ko):
        if self.aenderungen:
            kks.schreiben(ko, self.aenderungen)
        b = self.bereich
        buch = b._gewaehltes_buch() if b.modus() == "lesen" else None
        if buch:
            from bookbench.preview import workbench as kwb
            sdr = Path(ko).parent / "buecher" / kv._sdr_name(kwb.kopiename(buch))
            self.buchwerte = kks.buchwerte(sdr)
            if self.app.e.get("werkbank_buchwerte_aus"):
                kks.buchwerte_entfernen(sdr)
        else:
            self.buchwerte = None

    def nach_start(self):
        self._buch_zeigen()

    def speichern(self):
        if not self.aenderungen:
            return False
        kks.schreiben(self.ko, self.aenderungen)
        kpl._profil_geaendert(self.bereich.profil, self.plugin)
        self.app.status.set(_("Font and margins saved in the profile ({n} changed).").format(n=len(self.aenderungen)))
        self.neu_laden()
        return True

    def verwerfen(self):
        if not self.aenderungen or not self.verwerfen_ok():
            return
        self.neu_laden()
        self.ins_bild()
