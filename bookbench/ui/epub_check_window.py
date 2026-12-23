# -*- coding: utf-8 -*-
"""
epub_check_window.py - Fenster „EPUB-Dateien prüfen“ (seit 2.5-beta2). Logik in core/epub_check.py.

Wie der Cleaner ohne eigenen Bereich: Bearbeiten > EPUB-Dateien prüfen … (alle Bücher, die eine Marke „EPUB-Probleme“
haben, sonst alle) oder Rechtsklick in der Bibliothek (die gewählten). Das Fenster prüft im Hilfsthread und zeigt je
Buch die Befunde mit Art, Datei und was die Reparatur tut; reparierbare sind angehakt. „Reparieren“ schreibt die
Bücher sofort neu (vorher Sicherung), liest sie neu ein und prüft noch einmal. Bücher mit ungespeicherten Änderungen
werden ausgelassen.

  PruefFenster(app, buecher)
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QTreeWidgetItemIterator, QVBoxLayout)

from bookbench.core import epub_check as kec
from bookbench.i18n import _, ngettext
from bookbench.ui import dialogs, threads

def beschreibung(p):
    """Art und Befund für die Liste (Texte aus core/epub_check sind mit N_ markiert, Dateinamen nicht)."""
    text = ", ".join(_(x) for x in p.text) if isinstance(p.text, (list, tuple)) else _(p.text)
    return f"{_(kec.ART_NAMEN.get(p.kennung, p.kennung))}: {text}" + (f" ({p.ort})" if p.ort else "")


def tut(p):
    """Was die Reparatur bei diesem Befund tut (für die Spalte)."""
    if not p.reparierbar:
        return _("only reported")
    if p.kennung == "verweis":
        return _("unlink (the text stays)") if str(p.text).startswith("<a>") else _("remove the reference")
    return {
        "mimetype": _("write the file anew"),
        "datei_fehlt": _("remove the entry"),
        "nicht_im_manifest": _("add to the manifest"),
        "spine": _("remove the entry"),
        "opf_id": _("rename the later one"),
        "cover": _("declare the cover"),
        "anker": _("link to the file only"),
        "toc": _("link to the file only"),
        "doppelte_id": _("rename the later one"),
    }.get(p.kennung, _("repair"))


class PruefFenster(QDialog):
    def __init__(self, app, buecher):
        super().__init__(app)
        self.app = app
        self.buecher = [b for b in buecher if not b.fehler]
        self.probleme = {}                  # id(buch) -> [Problem]
        self.gesperrt = set()
        self._laeuft = False
        self._still = False
        self.setWindowTitle(_("Check EPUB files"))
        self.resize(1000, 620)
        lay = QVBoxLayout(self)
        self.baum = QTreeWidget()
        self.baum.setHeaderLabels([_("Problem"), _("Repair"), _("File")])
        self.baum.setColumnWidth(0, 540)
        self.baum.setColumnWidth(1, 240)
        self.baum.itemChanged.connect(self._haken)
        lay.addWidget(self.baum, 1)
        hinweis = QLabel(_("Checked are the things that disturb reading or trip up readers and tools - not a full "
                           "epubcheck. Repairs change only the affected places, everything else in the files stays "
                           "as it is. A backup is made before each book is written."))
        hinweis.setProperty("rolle", "hinweis")
        hinweis.setWordWrap(True)
        lay.addWidget(hinweis)
        unten = QHBoxLayout()
        self.zusammenfassung = QLabel("")
        self.zusammenfassung.setWordWrap(True)
        unten.addWidget(self.zusammenfassung, 1)
        self.k_pruefen = QPushButton(_("Check again"))
        self.k_pruefen.clicked.connect(self.pruefen)
        unten.addWidget(self.k_pruefen)
        self.ok = QPushButton("")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.reparieren)
        unten.addWidget(self.ok)
        k = QPushButton(_("Close"))
        k.clicked.connect(self.close)
        unten.addWidget(k)
        lay.addLayout(unten)
        self.pruefen()

    # ================================================================ Prüfen
    def pruefen(self):
        if self._laeuft:
            return
        self.baum.clear()
        self.probleme = {}
        self.gesperrt = {id(b) for b in self.buecher if b.stand() in ("rot", "gelb")}
        self._laeuft = True
        self._zaehlen()
        buecher = list(self.buecher)

        def arbeit():
            erg = {}
            for i, b in enumerate(buecher, 1):
                if i % 10 == 1:
                    text = _("Checking … {i}/{n}").format(i=i, n=len(buecher))
                    threads.im_hauptthread(lambda t=text: self.zusammenfassung.setText(t))
                ps = kec.pruefen(b.pfad)
                if ps:
                    erg[id(b)] = ps
            threads.im_hauptthread(lambda: self._geprueft(erg))
        threads.starten(arbeit, self._gescheitert)

    def _gescheitert(self, text):
        self._laeuft = False
        self._zaehlen()
        self.zusammenfassung.setText(text)

    def _geprueft(self, erg):
        self._laeuft = False
        self.probleme = erg
        for b in self.buecher:                      # Marke gleich mitziehen
            b.epub_probleme = kec.kurz(erg.get(id(b), []))
        self._still = True
        for b in self.buecher:
            ps = erg.get(id(b))
            if not ps:
                continue
            gesperrt = id(b) in self.gesperrt
            oben = QTreeWidgetItem(self.baum)
            oben.setText(0, b.titel + "  –  " + ngettext("{n} problem", "{n} problems", len(ps)).format(n=len(ps)))
            oben.setData(0, Qt.UserRole, id(b))
            f0 = oben.font(0)
            f0.setBold(True)
            oben.setFont(0, f0)
            reparierbar = [p for p in ps if p.reparierbar]
            if gesperrt:
                oben.setText(1, _("unsaved changes"))
                oben.setToolTip(0, _("This book has changes that are not saved yet. Save or discard them first, "
                                     "then check again."))
                for p in ps:
                    p.an = False
            elif reparierbar:
                oben.setFlags(oben.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
                oben.setCheckState(0, Qt.Checked)
            for i, p in enumerate(ps):
                it = QTreeWidgetItem(oben)
                it.setText(0, beschreibung(p))
                it.setToolTip(0, beschreibung(p))
                it.setText(1, tut(p))
                it.setText(2, p.datei.rsplit("/", 1)[-1])
                it.setToolTip(2, p.datei)
                it.setData(0, Qt.UserRole, (id(b), i))
                if p.reparierbar and not gesperrt:
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(0, Qt.Checked)
                elif not p.reparierbar:
                    it.setForeground(1, self.palette().placeholderText())
            oben.setExpanded(len(erg) <= 20)
        self._still = False
        self._zaehlen()
        self.app.alles_neu_zeichnen()

    def _haken(self, it, spalte):
        if self._still or spalte != 0:
            return
        d = it.data(0, Qt.UserRole)
        if isinstance(d, tuple):
            self.probleme[d[0]][d[1]].an = it.checkState(0) == Qt.Checked
        self._zaehlen()

    def _zaehlen(self):
        n = sum(1 for k, ps in self.probleme.items() for p in ps if p.an and p.reparierbar and k not in self.gesperrt)
        self.ok.setText(ngettext("Repair {n} problem", "Repair {n} problems", n).format(n=n))
        self.ok.setEnabled(bool(n) and not self._laeuft)
        self.k_pruefen.setEnabled(not self._laeuft)
        if self._laeuft:
            return
        if not self.probleme:
            self.zusammenfassung.setText(ngettext("No problems found in {n} book.", "No problems found in {n} books.",
                                                  len(self.buecher)).format(n=len(self.buecher)))
            return
        gesamt = sum(len(ps) for ps in self.probleme.values())
        rep = sum(1 for ps in self.probleme.values() for p in ps if p.reparierbar)
        text = ngettext("{n} problem", "{n} problems", gesamt).format(n=gesamt) + " " + ngettext(
            "in {n} book", "in {n} books", len(self.probleme)).format(n=len(self.probleme))
        text += ", " + ngettext("{n} can be repaired", "{n} can be repaired", rep).format(n=rep)
        gesperrt = sum(1 for k in self.probleme if k in self.gesperrt)
        if gesperrt:
            text += ", " + ngettext("{n} skipped (unsaved changes)", "{n} skipped (unsaved changes)",
                                    gesperrt).format(n=gesperrt)
        self.zusammenfassung.setText(text + ".")

    # ================================================================ Reparieren
    def reparieren(self):
        a = self.app
        auftrag = [(b, self.probleme[id(b)]) for b in self.buecher
                   if id(b) in self.probleme and id(b) not in self.gesperrt
                   and any(p.an and p.reparierbar for p in self.probleme[id(b)])]
        if not auftrag or self._laeuft:
            return
        grund = a._nicht_erreichbar([b for b, __ in auftrag])
        if grund:
            dialogs.warnung(self, _("Check EPUB files"), grund)
            return
        n = sum(1 for __, ps in auftrag for p in ps if p.an and p.reparierbar)
        if not dialogs.frage(self, _("Check EPUB files"), ngettext(
                "Repair {n} problem in {b} book? The book is written right away (a backup is made first).",
                "Repair {n} problems in {b} books? The books are written right away (a backup is made first).",
                n).format(n=n, b=len(auftrag))):
            return
        self._laeuft = self._schreibt = True
        self._zaehlen()
        ordner, anzahl = a.e["sicherungsordner"], int(a.e["sicherungen_anzahl"])

        def arbeit():
            fertig, fehler, gesamt = [], [], 0
            for i, (b, ps) in enumerate(auftrag, 1):
                text = _("Repairing … {i}/{n}").format(i=i, n=len(auftrag))
                threads.im_hauptthread(lambda t=text: self.zusammenfassung.setText(t))
                try:
                    gesamt += kec.reparieren(b.pfad, ps, ordner, anzahl)
                    fertig.append(b)
                except Exception as e:
                    fehler.append(f"{b.pfad.name}: {e}")
            threads.im_hauptthread(lambda: self._fertig(fertig, fehler, gesamt))
        threads.starten(arbeit)

    def _fertig(self, fertig, fehler, gesamt):
        self._laeuft = self._schreibt = False
        a = self.app
        neu = [a.buch_nachladen(b) for b in fertig]
        self.buecher = [next((x for x in neu if x.pfad == b.pfad), b) for b in self.buecher]
        a.status.set(ngettext("{n} problem repaired", "{n} problems repaired", gesamt).format(n=gesamt) + " " + ngettext(
            "in {b} book, backups in {ordner}.", "in {b} books, backups in {ordner}.", len(fertig)).format(
            b=len(fertig), ordner=a.e["sicherungsordner"]))
        if fehler:
            dialogs.fehler(self, _("Check EPUB files"), _("Not changed:"), "\n".join(fehler))
        self.pruefen()

    def angehakt(self):
        """Für Tests: [((id(buch), Index), angehakt)] aller Befundzeilen mit Haken."""
        erg = []
        it = QTreeWidgetItemIterator(self.baum)
        while it.value():
            d = it.value().data(0, Qt.UserRole)
            if isinstance(d, tuple) and it.value().flags() & Qt.ItemIsUserCheckable:
                erg.append((d, it.value().checkState(0) == Qt.Checked))
            it += 1
        return erg
