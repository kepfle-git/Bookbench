# -*- coding: utf-8 -*-
"""
rename_window.py - Fenster „Nach Ordnerschema umbenennen“ (seit 2.6-beta2). Logik in core/rename.py.

Nur in einer Bibliothek auf dem Rechner (library.json). Bearbeiten > Nach Ordnerschema umbenennen … (alle Bücher)
oder Rechtsklick in der Bibliothek (die gewählten). Oben das Schema (aus der Bibliothek, hier änderbar, auf Wunsch
als Schema der Bibliothek gemerkt), darunter die Vorschau: je Buch jetziger und neuer Pfad, angehakt; was nicht
geht (ungespeichert, unlesbar), grau mit Grund. „Umbenennen“ verschiebt die Dateien, sichert vorher library.json
und abgleich.json und liest die Bibliothek neu ein. Rückgängig: Bearbeiten > Letztes Umbenennen rückgängig.

Solange Bücher ungespeicherte Änderungen haben, geht es nicht: nach dem Verschieben wird die Bibliothek neu
eingelesen, offene Änderungen gingen dabei verloren.

  UmbenennenFenster(app, buecher=None)    buecher = Auswahl (sonst alle)
"""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from bookbench.core import book_import as bi
from bookbench.core import folder_scheme as fs
from bookbench.core import rename as kr
from bookbench.i18n import N_, _, ngettext
from bookbench.ui import theme

GRUND_TEXT = {"ungespeichert": N_("unsaved changes - save first"), "unlesbar": N_("file not readable"),
              "aussen": N_("not inside the library folder"), "leer": N_("the scheme gives no name")}


class UmbenennenFenster(QDialog):
    def __init__(self, app, buecher=None):
        super().__init__(app)
        self.app = app
        self.wurzel = app.ordner
        self.auswahl = [b for b in (buecher or []) if b in app.buecher]
        self.plaene = []
        self._still = False
        self.setWindowTitle(_("Rename by folder scheme"))
        self.resize(1080, 620)
        lay = QVBoxLayout(self)

        z = QHBoxLayout()
        z.addWidget(QLabel(_("Folder scheme:")))
        self.schema = QLineEdit(bi.schema(self.wurzel))
        self.schema.setClearButtonEnabled(True)
        self.schema.textChanged.connect(lambda __: self._timer.start(300))
        z.addWidget(self.schema, 1)
        k = QPushButton(_("Library's scheme"))
        k.setToolTip(_("Back to the folder scheme saved for this library (Settings > Library)"))
        k.clicked.connect(lambda: self.schema.setText(bi.schema(self.wurzel)))
        z.addWidget(k)
        lay.addLayout(z)
        self.schema_hinweis = QLabel(_("Placeholders: {liste}. A part in [ ] is left out when a placeholder in it is "
                                       "empty; {beispiel} pads the number to 2 digits.")
                                     .format(liste=", ".join("{" + f + "}" for f in fs.FELDER),
                                             beispiel="{series_index:2}"))
        self.schema_hinweis.setProperty("rolle", "hinweis")
        self.schema_hinweis.setWordWrap(True)
        lay.addWidget(self.schema_hinweis)
        z = QHBoxLayout()
        self.r_alle = QRadioButton(ngettext("All books ({n})", "All books ({n})", len(app.buecher)).format(
            n=len(app.buecher)))
        self.r_auswahl = QRadioButton(ngettext("Selected book ({n})", "Selected books ({n})", len(self.auswahl))
                                      .format(n=len(self.auswahl)))
        self.r_auswahl.setEnabled(bool(self.auswahl))
        (self.r_auswahl if self.auswahl else self.r_alle).setChecked(True)
        for r in (self.r_alle, self.r_auswahl):
            r.toggled.connect(lambda an: an and self.planen())
            z.addWidget(r)
        z.addStretch(1)
        self.merken = QCheckBox(_("Save as the library's folder scheme"))
        self.merken.setToolTip(_("New books are filed by this scheme too (Add books)"))
        z.addWidget(self.merken)
        lay.addLayout(z)

        b = self.baum = QTreeWidget()
        b.setRootIsDecorated(False)
        b.setHeaderLabels([_("Title"), _("Now"), _("New"), _("Note")])
        for i, w in enumerate((250, 330, 330)):
            b.setColumnWidth(i, w)
        b.itemChanged.connect(self._haken)
        lay.addWidget(b, 1)
        hinweis = QLabel(_("Only the files move; their content stays as it is. KOReader's data folders (.sdr) next "
                           "to the books move with them, collections and the remembered reading state follow. "
                           "library.json and the sync state are backed up first; Edit > Undo last renaming moves "
                           "everything back. The e-reader keeps the old names for now: the sync shows these books as "
                           "\"renamed on the computer\" and leaves them alone."))
        hinweis.setProperty("rolle", "hinweis")
        hinweis.setWordWrap(True)
        lay.addWidget(hinweis)
        unten = QHBoxLayout()
        self.zusammenfassung = QLabel("")
        self.zusammenfassung.setWordWrap(True)
        unten.addWidget(self.zusammenfassung, 1)
        self.ok = QPushButton("")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.umbenennen)
        unten.addWidget(self.ok)
        k = QPushButton(_("Close"))
        k.clicked.connect(self.close)
        unten.addWidget(k)
        lay.addLayout(unten)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.planen)
        self.planen()

    # ================================================================ Vorschau
    def _buecher(self):
        return self.auswahl if self.r_auswahl.isChecked() and self.auswahl else list(self.app.buecher)

    def planen(self):
        vorlage = self.schema.text().strip()
        fehler = fs.pruefen(vorlage) if vorlage else _("The folder scheme is empty.")
        self._still = True
        self.baum.clear()
        self.plaene = []
        if fehler:
            self.zusammenfassung.setText("⚠ " + fehler)
            self._still = False
            self._zaehlen()
            return
        self.plaene = sorted(kr.planen(self._buecher(), self.wurzel, vorlage),
                             key=lambda p: (not p.ok(), p.alt.casefold()))
        grau = QColor(theme.farben()["hinweis"])
        for i, p in enumerate(self.plaene):
            it = QTreeWidgetItem(self.baum)
            it.setData(0, Qt.UserRole, i)
            it.setText(0, getattr(p.buch, "titel_anzeige", None) or p.buch.titel or p.buch.pfad.name)
            it.setText(1, p.alt)
            it.setText(2, p.neu)
            it.setToolTip(1, p.alt)
            it.setToolTip(2, p.neu)
            if p.ok():
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Checked if p.an else Qt.Unchecked)
                if p.belegt:
                    it.setText(3, _("name taken - gets a number"))
            else:
                it.setText(3, _(GRUND_TEXT.get(p.grund, p.grund)))
                for sp in range(4):
                    it.setForeground(sp, grau)
        self._still = False
        self._zaehlen()

    def _haken(self, it, spalte):
        if self._still or spalte != 0:
            return
        i = it.data(0, Qt.UserRole)
        if i is not None and 0 <= i < len(self.plaene):
            self.plaene[i].an = it.checkState(0) == Qt.Checked
            self._zaehlen()

    def _zaehlen(self):
        n = sum(1 for p in self.plaene if p.ok() and p.an)
        aus = sum(1 for p in self.plaene if not p.ok())
        offen = self.app.offen()
        self.ok.setText(ngettext("Rename {n} book", "Rename {n} books", n).format(n=n))
        self.ok.setEnabled(n > 0 and not offen)
        if self.zusammenfassung.text().startswith("⚠ ") and not self.plaene:
            return
        if offen:
            text = ngettext("{n} book has unsaved changes: save or discard them first (the library is read in "
                            "again after renaming).", "{n} books have unsaved changes: save or discard them first "
                            "(the library is read in again after renaming).", offen).format(n=offen)
        elif not self.plaene:
            text = _("All books already lie where the scheme puts them.")
        else:
            text = ngettext("{n} book gets a new place.", "{n} books get a new place.", n).format(n=n)
            if aus:
                text += " " + ngettext("{n} skipped.", "{n} skipped.", aus).format(n=aus)
        self.zusammenfassung.setText(text)

    # ================================================================ Ausführen
    def umbenennen(self):
        if self.app.offen():
            self._zaehlen()
            return
        vorlage = self.schema.text().strip()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            erledigt, fehler = kr.ausfuehren(self.wurzel, self.plaene, self.app.e.get("sicherungsordner"),
                                             int(self.app.e.get("sicherungen_anzahl", 5) or 5))
            if self.merken.isChecked() and vorlage != bi.schema(self.wurzel):
                daten = bi.bibliothek_lesen(self.wurzel)
                daten["ordnerschema"] = vorlage
                bi.bibliothek_schreiben(self.wurzel, daten)
        finally:
            QApplication.restoreOverrideCursor()
        text = ngettext("{n} book renamed.", "{n} books renamed.", len(erledigt)).format(n=len(erledigt))
        if fehler:
            text += " " + ngettext("{n} failed: {liste}", "{n} failed: {liste}", len(fehler)).format(
                n=len(fehler), liste="; ".join(f"{a} ({t})" for a, t in fehler[:3]))
        if erledigt:
            text += " " + _("Undo: Edit > Undo last renaming.")
            self.app.nach_vom_reader = text            # Meldung nach dem Einlesen (wie nach „Vom E-Reader“)
            self.app.laden(self.wurzel)
        self.app.status.set(text)
        self.close()
