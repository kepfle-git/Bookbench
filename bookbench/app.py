# -*- coding: utf-8 -*-
"""
app.py - Hauptfenster von Bookbench (Qt).
Gestaltung nach dem Designleitfaden des Keller-Nietprogramm-Tools, Seitenleiste nach 5a.

  Menüleiste     Datei, (Bereichsmenüs), Ansicht, Hilfe
  Werkzeugleiste links die Aktionen des aktuellen Bereichs, rechts Öffnen, Neu einlesen, Speichern, Hilfe
  Seitenleiste   ui/sidebar.py, Marken je Bereich (core/markers, ui/markers)
  Hinweisleiste  nur sichtbar, wenn der geöffnete Ordner nicht mehr da ist
  Statuszeile    kurze Rückmeldungen (self.status.set(text))

Zustand und Oberfläche sind getrennt: App hält Bücher, Ordner, Einstellungen und die Bereichs-
Objekte (ui/area.py); oberflaeche_bauen() baut Menü, Werkzeugleiste und Seiten neu und kann jederzeit
wieder aufgerufen werden - so wirkt ein Sprachwechsel sofort, ohne Neustart und ohne dass offene
Änderungen verloren gehen.

Langsames läuft im Hilfsthread (hintergrund(); ui/threads.py), die Oberfläche fasst nur der
Hauptthread an.
"""
import argparse
import os
import subprocess
import sys
import traceback
from pathlib import Path

from bookbench.i18n import N_, _, ngettext  # noqa: E402  (zuerst: legt die Sprache fest)
from bookbench import i18n

from PySide6.QtCore import QEvent, QLibraryInfo, QLocale, QObject, QSize, Qt, QTimer, QTranslator
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMenu, QMessageBox, QPushButton, QSizePolicy, QStackedWidget, QToolBar, QToolButton, QVBoxLayout, QWidget)

from bookbench.core import book_collections as kbc
from bookbench.core import blurbs
from bookbench.core import library as kd
from bookbench.core import markers as km
from bookbench.core import scan_cache
from bookbench.core import settings as kei
from bookbench.preview import emulator as kv
from bookbench.ui import area_chapters as kch
from bookbench.ui import area_library as kbi
from bookbench.ui import area_device as kdev
from bookbench.ui import area_preview as kpv
from bookbench.ui import area_dictionary as kwo
from bookbench.ui import area_metadata as kme
from bookbench.ui import area_collections as kco
from bookbench.ui import area_stats as kls
from bookbench.ui import area_extensions as kext
from bookbench.ui import area_series as kse
from bookbench.ui import dialogs
from bookbench.ui.app_books import BuchBefehle
from bookbench.ui import help_topics
from bookbench.ui import markers as kmk
from bookbench.ui import sidebar as ksb
from bookbench.ui import theme
from bookbench.ui import threads
from bookbench.core import whats_new as kneu
from bookbench.version import PROGRAMM, VERSION

DARSTELLUNGEN = (("hell", N_("Light")), ("dunkel", N_("Dark")), ("grimdark", N_("Grimdark")),
                 ("system", N_("Like the system")))
BUCH_BEREICHE = ("bibliothek", "kapitel", "metadaten", "reihen")      # Bereiche mit den Büchern des Ordners (Öffnen/Speichern)


class StatusText:
    """Text der Statuszeile: status.set(text), status.get()."""

    def __init__(self):
        self.text = ""
        self.label = None

    def set(self, text):
        self.text = text or ""
        if self.label is not None:
            self.label.setText(self.text)

    def get(self):
        return self.text


class TooltipFilter(QObject):
    """Einstellung tooltips aus: Tooltip-Ereignisse im ganzen Programm schlucken."""
    an = True

    def eventFilter(self, obj, ev):
        return ev.type() == QEvent.ToolTip and not self.an


def kuerzel_verteilen(leiste):
    """Alt-Kürzel der Menüleiste ohne Doppelte: jedes Menü bekommt den ersten noch freien Buchstaben
    seiner (übersetzten) Beschriftung (englisch kollidieren sonst „Edit“ und „E-reader“)."""
    vergeben = set()
    for a in leiste.actions():
        text = a.text().replace("&", "")
        for pos, zeichen in enumerate(text):
            if zeichen.isalnum() and zeichen.lower() not in vergeben:
                vergeben.add(zeichen.lower())
                a.setText(text[:pos] + "&" + text[pos:])
                break
        else:
            a.setText(text)


class App(BuchBefehle, QMainWindow):
    def __init__(self, ordner=None, bereich=None, buch=None, geometrie=None):
        super().__init__()
        self._start_buch = buch
        self._popen = subprocess.Popen           # Tests ersetzen das, um den Neustart abzufangen
        vorhanden = os.path.exists(kei.pfad())
        self.e = kei.laden()
        kneu.beim_start(self.e, VERSION, vorhanden)                # neue Einstellungen markieren (3.1-beta1)
        blurbs.GOOGLE_KEY = self.e.get("google_key", "") or ""     # auch fürs Cover-Nachschlagen
        zuletzt = self.e.get("bereich_zuletzt")      # wird beim ersten Bereichswechsel überschrieben
        self.status = StatusText()
        self.status.set(_("Open a folder (Ctrl+O)."))
        self.buecher = []                    # [kd.Buch]
        self.nach_schluessel = {}
        self.ordner = None
        self.calibre_wurzel, self.calibre_eintraege = None, []
        self.nach_import = None              # relative Pfade frisch hinzugefügter Bücher (ui/import_window)
        self._import_fenster = None
        self.setAcceptDrops(True)
        self.entscheidungen = kd.json_laden(kd.ENTSCHEIDUNGEN)
        self.cache = kd.json_laden(kd.KLAPPENTEXT_CACHE)
        self._arbeit = None                  # Name der laufenden Hintergrundarbeit
        self._arbeit_schreibt = False        # ändert sie Dateien? (Rückfrage beim Beenden, seit 3.2-beta4)
        self._ordner_weg = False
        self._hilfe = None
        self.tooltips = TooltipFilter(self)
        QApplication.instance().installEventFilter(self.tooltips)
        from bookbench.ui import updates as kup
        self.updates = kup.Updates(self)     # Suche nach neuen Versionen (ui/updates.py)

        # Bereiche: leben so lange wie das Fenster (KOReader nur, wo es den Desktop-KOReader gibt)
        arten = (kbi.BibliothekBereich, kch.KapitelBereich, kme.MetadatenBereich, kse.ReihenBereich,
                 kco.SammlungenBereich, kls.StatistikBereich, kwo.WoerterbuchBereich, kdev.EReaderBereich) + ((kpv.VorschauBereich,) if kv.verfuegbar() else ()) \
            + (kext.ErweiterungenBereich,)     # unter KOReader, wo es den Bereich gibt
        self.bereiche = [art(self) for art in arten]
        self.bibliothek = self.bereich_obj("bibliothek")
        self.kapitel = self.bereich_obj("kapitel")
        self.metadaten = self.bereich_obj("metadaten")
        self.reihen = self.bereich_obj("reihen")
        self.sammlungen = self.bereich_obj("sammlungen")
        self.statistik = self.bereich_obj("statistik")
        self.erweiterungen = self.bereich_obj("erweiterungen")
        self.woerterbuch = self.bereich_obj("woerterbuch")
        self.kobo = self.bereich_obj("kobo")
        self.vorschau = self.bereich_obj("vorschau")     # Bereich KOReader; None unter Windows
        self._aktuell = "bibliothek"

        self.setWindowIcon(self._programmsymbol())
        self.setMinimumSize(860, 520)
        self._geometrie_setzen(geometrie or self.e.get("fenster") or kei.STANDARD["fenster"])
        self.darstellung = self.e.get("darstellung") or "system"
        theme.anwenden(QApplication.instance(), self.darstellung)
        self._tooltips_anwenden()
        self.oberflaeche_bauen()
        QShortcut(QKeySequence("Ctrl+B"), self, activated=lambda: self.leiste.umschalten())
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.suche_fokus)
        for taste in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(taste), self, activated=self.uebernehmen)
        for i in range(9):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self.leiste.nummer(i))

        start = ordner or (self.e.get("ordner") if self.e.get("start_ordner", True) else None)
        if start and Path(start).is_dir():
            QTimer.singleShot(50, lambda: self.laden(start))
        if not bereich and self.e.get("start_bereich") == "zuletzt":
            bereich = zuletzt
        self.bereich_zeigen(bereich or "bibliothek")
        QTimer.singleShot(4000, self.updates.automatisch)     # nach dem Start, damit das Fenster schon steht

    # ================================================================ Rahmen
    @staticmethod
    def _programmsymbol():
        p = Path(__file__).resolve().parent / "ui" / "bookbench.png"
        return QIcon(str(p)) if p.is_file() else QIcon(theme.seitenleiste("bibliothek", True))

    def _geometrie_setzen(self, text):
        """"1200x760" oder "1200x760+10+20" (Format der Einstellung "geometrie" seit 1.0)."""
        try:
            groesse, __, ort = text.partition("+")
            w, h = (int(x) for x in groesse.split("x"))
            self.resize(w, h)
            if ort:
                x, __, y = ort.partition("+")
                self.move(int(x), int(y))
        except (ValueError, AttributeError):
            self.resize(1200, 760)

    def geometrie(self, mit_ort=False):
        g = f"{self.width()}x{self.height()}"
        return g + f"+{self.x()}+{self.y()}" if mit_ort else g

    def bereich_obj(self, kennung):
        return next((b for b in self.bereiche if b.kennung == kennung), None)

    def oberflaeche_bauen(self):
        """Menü, Werkzeugleiste, Seitenleiste und Seiten (neu) aufbauen. Zustand der Bereiche bleibt."""
        zustaende = {b.kennung: b.zustand() for b in self.bereiche if b.seite is not None}
        self._menue()
        self._werkzeugleiste()
        mitte = QWidget()
        aussen = QVBoxLayout(mitte)
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(0)
        self._hinweisleiste_bauen(aussen)
        innen = QHBoxLayout()
        innen.setContentsMargins(0, 0, 0, 0)
        innen.setSpacing(0)
        aussen.addLayout(innen, 1)
        self.leiste = ksb.Seitenleiste(ausgeklappt=bool(self.e.get("navi_ausgeklappt", True)),
                                       offen=self.e.get("navi_offen") or [])
        self.leiste.gewaehlt.connect(lambda k, kind: self.bereich_zeigen(k, kind or None))
        self.leiste.marke_doppelklick.connect(self.marke_filtern)
        self.leiste.kontextmenue.connect(self._leiste_menue)
        self.leiste.zustand_geaendert.connect(lambda k, w: self.e.__setitem__("navi_" + k, w))
        innen.addWidget(self.leiste)
        self.stapel = QStackedWidget()
        rand = QWidget()
        rl = QVBoxLayout(rand)
        rl.setContentsMargins(8, 4, 8, 0)
        rl.addWidget(self.stapel)
        innen.addWidget(rand, 1)
        for b in self.bereiche:
            b.seite = b.bauen()
            self.stapel.addWidget(b.seite)
            if b.kennung in zustaende:
                b.wiederherstellen(zustaende[b.kennung])
        self.setCentralWidget(mitte)
        if self.status.label is None:
            self.status.label = QLabel(self.status.get())
            self.status.label.setContentsMargins(6, 2, 6, 2)
            self.statusBar().addWidget(self.status.label, 1)
            self.statusBar().setSizeGripEnabled(True)
        self._ordner_weg_zeigen()
        self.bereich_zeigen(self._aktuell)
        self._zaehler()

    # -- Menü --------------------------------------------------------------------------
    def _menue(self):
        leiste = self.menuBar()
        leiste.clear()
        m = leiste.addMenu(_("File"))
        m.addAction(_("Open folder …"), QKeySequence("Ctrl+O"), self.ordner_oeffnen)
        self._zuletzt = m.addMenu(_("Recently opened"))
        self._zuletzt.aboutToShow.connect(self._zuletzt_fuellen)
        m.addAction(_("Reload"), QKeySequence("F5"), self.neu_einlesen)
        m.addAction(_("Close library"), self.bibliothek_schliessen)
        m.addSeparator()
        m.addAction(_("Save"), QKeySequence("Ctrl+S"), self.speichern)
        m.addSeparator()
        m.addAction(_("Add books …"), QKeySequence("Ctrl+I"), lambda: self.buecher_hinzufuegen())
        m.addAction(_("New library from e-reader …"), self.bibliothek_vom_reader)
        m.addAction(_("Import from Calibre library …"), self.calibre_importieren)
        m.addSeparator()
        m.addAction(_("Settings …"), lambda: self.einstellungen())
        m.addSeparator()
        m.addAction(_("Quit"), self.close)
        # Bearbeiten: nur die Befehle des gezeigten Bereichs (_bearbeiten_anpassen); ohne passende Befehle weg
        b = self._bearbeiten = leiste.addMenu(_("Edit"))
        self._bearbeiten_aktionen = []
        K, M, B = "kapitel", "metadaten", "bibliothek"

        def eintrag(text, fn, bereiche, calibre=False):
            act = b.addAction(text, fn)
            self._bearbeiten_aktionen.append((act, set(bereiche), calibre))
            return act
        act = eintrag(_("Apply"), self.uebernehmen, (K, M))
        act.setShortcut(QKeySequence("Ctrl+Return"))
        act.setShortcutContext(Qt.WidgetShortcut)           # die Taste fängt der QShortcut im Fenster
        eintrag(_("Apply all chapter suggestions"), lambda: self.kapitel.alle_uebernehmen(), (K,))
        eintrag(_("Apply all books being edited"), lambda: self.entwuerfe_uebernehmen(), (B,))
        eintrag(_("Apply all books being edited"), lambda: self.entwuerfe_uebernehmen(("meta", "klappentext")), (M,))
        b.addSeparator()
        eintrag(_("Chapters: restore suggestions"), lambda: self._kapitel_aktion("vorschlaege"), (K,))
        eintrag(_("Chapters: restore original"), lambda: self._kapitel_aktion("original"), (K,))
        eintrag(_("Chapters: level up") + "\t" + _("Shift+Tab"), lambda: self._kapitel_aktion("ebene", -1), (K,))
        eintrag(_("Chapters: level down") + "\tTab", lambda: self._kapitel_aktion("ebene", 1), (K,))
        b.addSeparator()
        eintrag(_("Look up metadata …"), lambda: self.metadaten_nachschlagen(), (M,))
        eintrag(_("Look up blurb"), self.klappentext_nachschlagen, (M,))
        eintrag(_("Look up all missing blurbs"), self.klappentexte_alle, (M, B))
        b.addSeparator()
        eintrag(_("Cover from file …"), lambda: self.cover_aktion("aus_datei"), (M,))
        eintrag(_("Look up cover"), lambda: self.cover_aktion("nachschlagen"), (M,))
        eintrag(_("Look up all missing covers"), lambda: self.cover_aktion("alle_ohne"), (M, B))
        eintrag(_("Show cover large"), lambda: self.cover_aktion("gross"), (M,))
        b.addSeparator()
        eintrag(_("Remove advert text …"), lambda: self.cleaner(), (B,))
        eintrag(_("Check EPUB files …"), lambda: self.epub_pruefen(), (B,))
        eintrag(_("Find duplicates …"), lambda: self.duplikate(), (B,))
        eintrag(_("Rename by folder scheme …"), lambda: self.umbenennen(), (B,))
        eintrag(_("Undo last renaming …"), self.umbenennen_rueckgaengig, (B,))
        b.addSeparator()
        eintrag(_("Delete selected books …"), lambda: self.buecher_loeschen(self.bibliothek.ausgewaehlt()), (B,))
        eintrag(_("Undo last deletion …"), self.loeschen_rueckgaengig, (B,))
        b.addSeparator()
        eintrag(_("Series and blurbs from Calibre"), self.calibre_uebernehmen, (B,), calibre=True)
        eintrag(_("Metadata from Calibre (this book)"), lambda: self.metadaten_aktion("alle_von_calibre"), (M,),
                calibre=True)
        eintrag(_("Fill metadata gaps from Calibre"), lambda: self.metadaten.luecken_fuellen(), (M, B), calibre=True)
        # Menüs der Bereiche (Wörterbuch, E-Reader, KOReader) nur im eigenen Bereich bzw. dessen Unterpunkten
        # (seit 2.8-beta2, wie Bearbeiten); _bearbeiten_anpassen blendet sie um
        self._bereichs_menues = []
        for b in self.bereiche:
            vorher = len(leiste.actions())
            b.menue(leiste)
            self._bereichs_menues.append((b.kennung, leiste.actions()[vorher:]))
        # Ansicht: nur, was man beim Arbeiten umschaltet; Status, Cover, Tooltips stehen in den Einstellungen
        a = leiste.addMenu(_("View"))
        d = a.addMenu(_("Theme"))
        gruppe = QActionGroup(d)
        self._darstellungs_aktionen = {}
        for wert, text in DARSTELLUNGEN:
            act = d.addAction(_(text), lambda w=wert: self.darstellung_setzen(w))
            act.setCheckable(True)
            act.setChecked(self.darstellung == wert)
            gruppe.addAction(act)
            self._darstellungs_aktionen[wert] = act
        act = a.addAction(_("Sidebar on/off"), lambda: self.leiste.umschalten())
        act.setShortcut(QKeySequence("Ctrl+B"))
        act.setShortcutContext(Qt.WidgetShortcut)           # die Taste fängt der QShortcut im Fenster
        self._panel_aktion = a.addAction(_("Info panel next to the library"), lambda: self.bibliothek.panel_umschalten())
        self._panel_aktion.setCheckable(True)
        self._panel_aktion.setChecked(self.bibliothek.panel_an())
        a.aboutToShow.connect(lambda: self._panel_aktion.setChecked(self.bibliothek.panel_an()))
        sp = a.addMenu(_("Library columns"))
        sp.aboutToShow.connect(lambda: self.bibliothek.menue_fuellen(sp))
        self._spalten_menue = sp.menuAction()
        h = leiste.addMenu(_("Help"))
        h.addAction(_("Help"), QKeySequence("F1"), self.hilfe)
        h.addAction(_("Check for updates …"), lambda: self.updates.pruefen(von_hand=True))
        h.addSeparator()
        h.addAction(_("About"), self.ueber)
        kuerzel_verteilen(leiste)
        self._bearbeiten_anpassen()

    def _bearbeiten_anpassen(self):
        """Menü Bearbeiten auf den gezeigten Bereich zuschneiden; Calibre-Befehle nur mit Calibre-Vergleich.
        Dazu die Menüs der Bereiche und Ansicht > Bibliotheksspalten nur dort, wo sie hingehören."""
        if getattr(self, "_bearbeiten", None) is None:
            return
        b = self.bereich_obj(self._aktuell)
        hier = {self._aktuell, b.eltern() if b is not None and hasattr(b, "eltern") else None}
        for kennung, aktionen in getattr(self, "_bereichs_menues", ()):
            for act in aktionen:
                act.setVisible(kennung in hier)
        if getattr(self, "_spalten_menue", None) is not None:
            self._spalten_menue.setVisible(self._aktuell == "bibliothek")
        calibre = bool(self.e.get("calibre_an", True))
        sichtbar = 0
        for act, bereiche, nur_calibre in self._bearbeiten_aktionen:
            an = self._aktuell in bereiche and (calibre or not nur_calibre)
            act.setVisible(an)
            sichtbar += an
        self._bearbeiten.menuAction().setVisible(bool(sichtbar))

    def _zuletzt_fuellen(self):
        self._zuletzt.clear()
        for o in self.e.get("letzte_ordner", [])[:8]:
            self._zuletzt.addAction(o, lambda o=o: self._zuletzt_oeffnen(o))
        if not self.e.get("letzte_ordner"):
            self._zuletzt.addAction(_("(empty)")).setEnabled(False)

    def _zuletzt_oeffnen(self, ordner):
        if self._aenderungen_verwerfen_ok():
            self.laden(ordner)

    def ueber(self):
        QMessageBox.about(self, _("About"), f"<b>{PROGRAMM} {VERSION}</b><br><br>" + _(
            "Chapter names, blurbs and settings for KOReader on the e-reader.") + "<br><br>"
            + _("Interface: Qt {qt} (PySide6), style {stil}.").format(
                qt=__import__("PySide6").__version__, stil=theme.stilname()))

    # -- Werkzeugleiste --------------------------------------------------------------------
    def _werkzeugleiste(self):
        """Zwei Zeilen (seit 2.8-beta2, Wunsch des Nutzers): oben die festen Knöpfe - links Öffnen, Neu einlesen,
        Speichern, rechts Hilfe -, darunter die Aktionen des Bereichs. So verschiebt sich beim Bereichswechsel
        nichts. Öffnen/Neu einlesen/Speichern gelten den Büchern des Ordners (BUCH_BEREICHE) und sind in
        Wörterbuch, E-Reader und KOReader ausgegraut (die speichern selbst)."""
        for alt in (getattr(self, "wz_oben", None), getattr(self, "wz", None)):
            if alt is not None:
                self.removeToolBarBreak(alt)
                self.removeToolBar(alt)
                alt.deleteLater()

        def leiste(name, kennung):
            wz = QToolBar(name)
            wz.setObjectName(kennung)
            wz.setMovable(False)
            wz.setFloatable(False)
            wz.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            wz.setIconSize(QSize(20, 20))
            wz.setContextMenuPolicy(Qt.PreventContextMenu)
            return wz
        oben = self.wz_oben = leiste(_("Toolbar"), "werkzeugleiste_oben")
        self.addToolBar(oben)
        self.addToolBarBreak()
        wz = self.wz = leiste(_("Area toolbar"), "werkzeugleiste")
        self.addToolBar(wz)
        self._wz_bereich = []
        abstand = QWidget()
        abstand.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._wz_abstand = wz.addWidget(abstand)
        # Zahnrad rechts: Einstellungen des Bereichs (seit 3.1-beta1, Bereich.einstellungen_seite)
        self._wz_einst = wz.addAction(theme.symbol("einstellungen"), "", lambda: self.bereich_einstellungen())
        self._wz_einst.symbol = "einstellungen"
        self._wz_global = []
        for eintrag in (
                ("oeffnen", _("Open"), self.ordner_oeffnen, _("Open books folder (Ctrl+O)")),
                ("neu_laden", _("Reload"), self.neu_einlesen, _("Reload folder (F5)")),
                ("speichern", _("Save"), self.speichern, _("Write applied changes to the files, with backup (Ctrl+S)")),
                None,
                ("hilfe", _("Help"), self.hilfe, _("Help for the current area (F1)"))):
            if eintrag is None:
                mitte = QWidget()
                mitte.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
                oben.addWidget(mitte)
                continue
            symbol, text, fn, tipp = eintrag
            act = oben.addAction(theme.symbol(symbol), text, fn)
            act.setToolTip(tipp)
            act.symbol = symbol
            self._wz_global.append(act)

    def _wz_bereich_bauen(self):
        for a in self._wz_bereich:
            self.wz.removeAction(a)
            a.deleteLater()
        self._wz_bereich = []
        b = self.bereich_obj(self._aktuell)
        for eintrag in (b.werkzeug() if b else []):
            if eintrag is None:
                a = QAction(self.wz)
                a.setSeparator(True)
            else:
                symbol, text, fn, tipp = eintrag[:4]
                a = QAction(theme.symbol(symbol), text, self.wz)
                a.symbol = symbol
                a.setToolTip(tipp)
                if len(eintrag) > 4:                     # Knopf mit Menü (z. B. Ergänzen ▾)
                    menue = QMenu(self.wz)
                    for punkt in eintrag[4]:
                        if punkt is None:
                            menue.addSeparator()
                        else:
                            menue.addAction(punkt[0], punkt[1])
                    a.setMenu(menue)
                    a.menue = menue
                else:
                    a.triggered.connect(lambda __=False, fn=fn: fn())
            self.wz.insertAction(self._wz_abstand, a)
            if a.menu() is not None:
                knopf = self.wz.widgetForAction(a)
                if knopf is not None:
                    knopf.setPopupMode(QToolButton.InstantPopup)
            self._wz_bereich.append(a)
        self._zahnrad_setzen(b)
        buecher = self._aktuell in BUCH_BEREICHE
        for a in self._wz_global:
            if a.symbol != "hilfe":
                a.setEnabled(buecher)

    def _zahnrad_setzen(self, b):
        from bookbench.ui import settings as kst
        seite = getattr(b, "einstellungen_seite", None)
        titel = next((x[2] for x in kst.EinstellungsDialog.SEITEN if x[0] == seite), None)
        self._wz_einst.setVisible(bool(titel))
        if titel:
            self._wz_einst.setToolTip(_("Settings: {seite}").format(seite=_(titel)))

    def bereich_einstellungen(self):
        """Zahnrad: Einstellungsseite des gerade gezeigten Bereichs."""
        b = self.bereich_obj(self._aktuell)
        self.einstellungen(getattr(b, "einstellungen_seite", None))

    def _symbole_auffrischen(self):
        if getattr(self, "_wz_einst", None) is not None:
            self._wz_einst.setIcon(theme.symbol("einstellungen"))
        for a in self._wz_global + self._wz_bereich:
            if getattr(a, "symbol", None):
                a.setIcon(theme.symbol(a.symbol))

    # -- Hinweisleiste -----------------------------------------------------------------------
    def _hinweisleiste_bauen(self, lay):
        """Leiste unter der Werkzeugleiste, nur sichtbar, wenn der geöffnete Ordner nicht mehr da ist
        (ordner_pruefen); Farbe wie Warnzeilen."""
        h = self.hinweisleiste = QFrame()
        h.setObjectName("hinweisleiste")
        hl = QHBoxLayout(h)
        hl.setContentsMargins(8, 4, 8, 4)
        self.hinweis_text = QLabel("")
        self.hinweis_text.setWordWrap(True)
        hl.addWidget(self.hinweis_text, 1)
        k = QPushButton(_("Close library"))
        k.clicked.connect(lambda: self.bibliothek_schliessen())
        hl.addWidget(k)
        rand = QWidget()
        rl = QVBoxLayout(rand)
        rl.setContentsMargins(8, 4, 8, 0)
        rl.addWidget(h)
        self._hinweis_rand = rand
        lay.addWidget(rand)
        self._hinweis_faerben()

    def _hinweis_faerben(self):
        self.hinweisleiste.setStyleSheet(f"QFrame#hinweisleiste {{ background: {theme.WARNZEILE[theme.modus()]}; }}"
                                         f"QFrame#hinweisleiste QLabel {{ color: {theme.farben()['fg']}; }}")

    def ordner_pruefen(self):
        """Ist der geöffnete Ordner noch da? Sonst Hinweisleiste (Bibliothek bleibt sichtbar, Speichern
        verweigert _nicht_erreichbar). Aufgerufen bei jeder Gerätesuche (Bereich E-Reader)."""
        weg = bool(self.ordner) and not self._arbeit and not Path(self.ordner).is_dir()
        if weg == self._ordner_weg:
            return
        self._ordner_weg = weg
        self._ordner_weg_zeigen()
        if not weg and self.ordner:
            self.status.set(_("The folder {ordner} is reachable again.").format(ordner=self.ordner))

    def _ordner_weg_zeigen(self):
        if self._ordner_weg:
            self.hinweis_text.setText("⚠ " + _(
                "The folder {ordner} is no longer reachable (e-reader unplugged?). The library stays visible, "
                "but saving only works again once the folder is back.").format(ordner=self.ordner))
        self._hinweis_rand.setVisible(self._ordner_weg)

    # ================================================================ Bereiche
    def _bereich(self):
        return self._aktuell

    def bereich_zeigen(self, kennung, kind=None):
        alias = {"klappentexte": "metadaten", "cover": "metadaten"}
        kennung = alias.get(kennung, kennung)
        b = self.bereich_obj(kennung) or self.bereiche[0]
        wechsel = b.kennung != self._aktuell
        if wechsel and getattr(self, "kapitel", None) is not None and self.kapitel.seite is not None:
            self.kapitel._bearbeitung_beenden()
        self._aktuell = b.kennung
        self.e["bereich_zuletzt"] = b.kennung
        if b.seite is not None:
            self.stapel.setCurrentWidget(b.seite)
        if kind and hasattr(b, "kind_waehlen"):
            if b.kind_waehlen(kind) == "umgeleitet":          # Unterpunkt ist ein eigener Bereich (Erweiterungen)
                return
        el = b.eltern() if hasattr(b, "eltern") else None
        if el:
            self.leiste.waehlen(el, b.kennung)
        else:
            self.leiste.waehlen(b.kennung, kind or (b.aktuelles_kind() if hasattr(b, "aktuelles_kind") else None))
        self._wz_bereich_bauen()
        self._bearbeiten_anpassen()
        if wechsel or kind:
            b.beim_zeigen()

    def oeffnen_ziele(self):
        """[(Kennung, Text)] der Ziele für den Doppelklick in der Bibliothek; KOReader-Werkbank und -Fenster
        nur, wo es den Bereich KOReader gibt."""
        ziele = (("kapitel", N_("Table of contents")), ("metadaten", N_("Metadata")),
                 ("vorschau", N_("KOReader workbench")),
                 ("koreader", N_("KOReader window (start)")))
        return [(k, t) for k, t in ziele if k in ("kapitel", "metadaten") or kv.verfuegbar()]

    # ================================================================ Bücher laden und speichern
    def ordner_oeffnen(self):
        if not self._aenderungen_verwerfen_ok():
            return
        o = dialogs.ordner(self, _("Open books folder"), self.e.get("ordner") or str(Path.home()))
        if o:
            self.laden(o)

    def neu_einlesen(self):
        if self.ordner and self._aenderungen_verwerfen_ok():
            self.laden(self.ordner)

    def laden(self, ordner):
        if self._arbeit:
            self.status.set(_("Still running: {arbeit}.").format(arbeit=self._arbeit))
            return
        ordner = str(Path(ordner))
        self.ordner = ordner
        self.e["ordner"] = ordner
        letzte = [o for o in self.e.get("letzte_ordner", []) if o != ordner]
        self.e["letzte_ordner"] = [ordner] + letzte[:7]
        self._arbeit, self._arbeit_schreibt = _("Reading"), False
        self.buecher, self.nach_schluessel = [], {}
        self._alles_neu_zeichnen()
        einst = (self.e["max_sub"], self.e["caps"], dict(self.entscheidungen), self.e["sicherungsordner"])
        calibre = bool(self.e.get("calibre_an", True))
        zwischenspeicher = bool(self.e.get("einlese_cache", True))

        def arbeit():
            dateien = kd.buecher_finden(ordner, ausnehmen=[einst[3]])
            ergebnis = []
            zs = scan_cache.Zwischenspeicher(ordner) if zwischenspeicher else None
            for i, f in enumerate(dateien, 1):
                if i % 5 == 1:
                    text = _("Reading books … {i}/{n}").format(i=i, n=len(dateien))
                    threads.im_hauptthread(lambda t=text: self.status.set(t))
                ergebnis.append(kd.buch_laden(f, einst[0], einst[1], einst[2], zs))
            if zs is not None:
                zs.sichern()
            wurzel, eintraege = kd.calibre_finden(ordner) if calibre else (None, [])
            kd.calibre_zuordnen(ergebnis, wurzel, eintraege)
            try:
                from bookbench.core import reading
                lesestand = reading.laden(ordner, ergebnis)
            except Exception:                         # Lesestand ist Zugabe: nie das Einlesen scheitern lassen
                lesestand = ({}, None)
            threads.im_hauptthread(lambda: self._geladen((ergebnis, wurzel, eintraege), lesestand))

        def gescheitert(text):                        # z. B. Reader abgezogen: nicht auf „liest“ stehen bleiben
            self._arbeit = None
            self._alles_neu_zeichnen()
            self.ordner_pruefen()
            self.status.set(_("Reading the books failed: {fehler}").format(fehler=text))
        threads.starten(arbeit, gescheitert)

    def _geladen(self, daten, lesestand=({}, None)):
        buecher, self.calibre_wurzel, self.calibre_eintraege = daten
        self.buecher = buecher
        from bookbench.core import ignored
        ignored.anwenden(buecher)                         # ignorierte Befunde (seit 2.8-beta2)
        eintraege, self.lesestand_herkunft = lesestand
        for b in buecher:
            b.lesen = eintraege.get(str(b.pfad))
        self.nach_schluessel = {b.schluessel: b for b in buecher}
        doppelt = {}
        for b in buecher:                                 # gleiche Titel in den Listen unterscheidbar machen
            doppelt[b.titel] = doppelt.get(b.titel, 0) + 1
        for b in buecher:
            if doppelt[b.titel] > 1:
                b.titel_anzeige = f"{b.titel} ({b.pfad.name})"
        self._arbeit = None
        self._alles_neu_zeichnen()
        self.ordner_pruefen()
        neu_hinzu, self.nach_import = self.nach_import, None
        if neu_hinzu:                        # nach "Bücher hinzufügen": erstes neues Buch wählen
            ziel = str(Path(self.ordner) / neu_hinzu[0])
            b = next((x for x in buecher if str(x.pfad) == ziel), None)
            if b:
                self.bibliothek.auswaehlen(b)
        if self._start_buch:                 # nach einem Neustart (Update): Buch wieder wählen
            b = next((x for x in buecher if str(x.pfad) == str(self._start_buch)), None)
            if b:
                self.bibliothek.auswaehlen(b)
                self.kapitel.auswaehlen(b)
            self._start_buch = None
        fehler = sum(1 for b in buecher if b.fehler)
        sicherung = Path(self.e["sicherungsordner"]).resolve()
        hinweis = " " + _("The backup folder is inside the books folder - better put it elsewhere (Settings).") \
            if Path(self.ordner).resolve() in sicherung.parents else ""
        cal = sum(1 for b in buecher if b.calibre)
        cal_text = " " + ngettext("Calibre data for {n} book ({ordner}).", "Calibre data for {n} books ({ordner}).", cal)\
            .format(n=cal, ordner=self.calibre_wurzel) if cal else \
            (" " + _("metadata.calibre found, but it matches no book.") if self.calibre_eintraege else "")
        danach, self.nach_laden = getattr(self, "nach_laden", None), None
        if danach is not None:                 # z. B. Vergleich nach dem Abgleich (ui/device_sync)
            threads.im_hauptthread(danach)
        else:                                  # Bibliothek/Reader neu eingelesen: Abgleich auffrischen (2.8-beta4)
            kobo = self.bereich_obj("kobo")
            if kobo is not None and hasattr(kobo, "abgleich_nach_speichern") and self.ordner:
                ordner = self.ordner
                threads.im_hauptthread(lambda: kobo.abgleich_nach_speichern(ordner, leise=True))
        vorab, self.nach_vom_reader = getattr(self, "nach_vom_reader", None), None
        self.status.set((vorab + " " if vorab else "")
                        + (ngettext("{n} book added.", "{n} books added.", len(neu_hinzu)).format(n=len(neu_hinzu)) + " "
                           if neu_hinzu else "")
                        + ngettext("{n} book read.", "{n} books read.", len(buecher)).format(n=len(buecher))
                        + (" " + _("{n} not readable.").format(n=fehler) if fehler else "")
                        + cal_text + hinweis)

    def bibliothek_schliessen(self, still=False):
        """Geöffneten Ordner schließen (ungespeicherte Änderungen nach Rückfrage verwerfen)."""
        if self._arbeit or not self.ordner:
            return
        if not still and not self._aenderungen_verwerfen_ok():
            return
        self.ordner = None
        self.buecher, self.nach_schluessel = [], {}
        self.calibre_wurzel, self.calibre_eintraege = None, []
        self._ordner_weg = True                      # damit ordner_pruefen die Leiste wegnimmt
        self.ordner_pruefen()
        self._alles_neu_zeichnen()
        if not still:
            self.status.set(_("Library closed."))

    def _nicht_erreichbar(self, buecher):
        """Text, wenn der Ordner bzw. Bücher daraus nicht mehr da sind (E-Reader ausgeworfen oder
        Kabel gezogen), sonst None. Die Änderungen bleiben im Speicher; nach dem erneuten Anstecken
        (gleicher Pfad) geht Speichern wieder."""
        fehlen = [b for b in buecher if not b.pfad.is_file()]
        if not fehlen and (not self.ordner or Path(self.ordner).is_dir()):
            return None
        text = _("The folder {ordner} is no longer reachable (e-reader ejected or unplugged?). Nothing was saved.") \
            .format(ordner=self.ordner) if self.ordner and not Path(self.ordner).is_dir() else \
            ngettext("{n} book file is missing, e.g. {datei}. Nothing was saved.",
                     "{n} book files are missing, e.g. {datei}. Nothing was saved.", len(fehlen)) \
            .format(n=len(fehlen), datei=fehlen[0].pfad)
        return text + "\n\n" + _("The changes are kept as long as Bookbench is open. Connect the e-reader "
                                  "again and save, or discard them with Reload.")

    def speichern(self):
        self.kapitel._bearbeitung_beenden()
        if self.e.get("speichern_uebernimmt", True) and any(b.stand() == "rot" for b in self.buecher):
            self.entwuerfe_uebernehmen(fragen=False)      # seit 2.8-beta4: rot wird gleich mitgespeichert
        faellig = [b for b in self.buecher if b.neu or b.klappentext_neu is not None or b.reihe_neu is not None
                   or b.tiefen_neu is not None or b.cover_neu is not None or b.meta_neu is not None]
        rot = sum(1 for b in self.buecher if b.stand() == "rot")
        if not faellig:
            self.status.set(_("Nothing to save.") + (" " + ngettext("{n} book with changes not yet applied.",
                                                                   "{n} books with changes not yet applied.", rot)
                                                     .format(n=rot) if rot else ""))
            return
        grund = self._nicht_erreichbar(faellig)
        if grund:
            dialogs.warnung(self, _("Save"), grund)
            self.status.set(_("Not saved: the books are not reachable."))
            return
        ok, fehler, umbenannt = 0, [], []
        for b in faellig:
            umb = kbc.toc_umbenennungen(b) if b.neu else {}   # für Geschichten in Sammlungen (2.8-beta3)
            try:
                kd.speichern(b, self.e["sicherungsordner"], int(self.e["sicherungen_anzahl"]))
            except Exception as e:
                fehler.append(f"{b.name}: {e}")
                continue
            if umb:
                umbenannt.append((b.pfad, umb))
            neu = kd.buch_laden(b.pfad, self.e["max_sub"], self.e["caps"], self.entscheidungen)
            kd.calibre_zuordnen([neu], self.calibre_wurzel, self.calibre_eintraege)
            neu.gespeichert = True
            if b.klappentext_quelle and b.klappentext_neu is not None:
                neu.klappentext_quelle = b.klappentext_quelle
            neu.entwurf, neu.klappentext_entwurf, neu.meta_entwurf = b.entwurf, b.klappentext_entwurf, b.meta_entwurf
            if b.tiefen_entwurf is not None and len(neu.zeilen) == len(b.tiefen_entwurf):
                neu.tiefen_entwurf = b.tiefen_entwurf
            neu.titel_anzeige = getattr(b, "titel_anzeige", None)
            self.buecher[self.buecher.index(b)] = neu
            self.nach_schluessel[neu.schluessel] = neu
            ok += 1
        sammlungen_neu = self.sammlungen.toc_nachziehen(umbenannt) if umbenannt else 0
        self._alles_neu_zeichnen()
        kobo = self.bereich_obj("kobo")
        if ok and hasattr(kobo, "vermerken"):
            kobo.vermerken(self.ordner, gespeichert=True)
        if fehler:
            dialogs.fehler(self, _("Save"), _("Not saved:") + "\n\n" + "\n".join(fehler))
        self.status.set(ngettext("{n} book saved, backups in {ordner}.", "{n} books saved, backups in {ordner}.", ok)
                        .format(n=ok, ordner=self.e["sicherungsordner"]) +
                        (" " + _("{n} with changes not yet applied.").format(n=rot) if rot else "") +
                        (" " + ngettext("Stories in {n} collection follow the new names.",
                                        "Stories in {n} collections follow the new names.", sammlungen_neu)
                         .format(n=sammlungen_neu) if sammlungen_neu else ""))

    def offen(self):
        return sum(1 for b in self.buecher if b.stand() in ("rot", "gelb"))

    def _aenderungen_verwerfen_ok(self):
        offen = self.offen()
        return not offen or dialogs.frage(
            self, _("Changes"), ngettext("{n} book has unsaved changes. Discard them?",
                                         "{n} books have unsaved changes. Discard them?", offen).format(n=offen),
            standard=False)

    # ================================================================ Hilfsthread
    def hintergrund(self, name, arbeit, nachher=None, schreibt=True):
        """arbeit() im Hilfsthread; ihr Rückgabetext (oder die Fehlermeldung) kommt in die
        Statuszeile, danach läuft nachher() im Hauptthread. schreibt=False: ändert keine Dateien (Nachschlagen) -
        dann fragt Beenden nicht nach."""
        if self._arbeit:
            self.status.set(_("Still running: {arbeit}.").format(arbeit=self._arbeit))
            return
        self._arbeit, self._arbeit_schreibt = name, schreibt
        self.status.set(f"{name} …")

        def lauf():
            try:
                text = arbeit()
            except Exception as e:                      # Meldung statt stillem Abbruch
                text = str(e) if isinstance(e, RuntimeError) else f"{name}: " + _("error ({fehler})").format(fehler=e)

            def fertig():
                self._arbeit = None
                if text:
                    self.status.set(text)
                if nachher:
                    try:
                        nachher()
                    except Exception as e:              # sonst schluckt Qt den Fehler und die Statuszeile hängt
                        traceback.print_exc()
                        self.status.set(f"{name}: " + _("error ({fehler})").format(fehler=e))
            threads.im_hauptthread(fertig)
        threads.starten(lauf)

    # ================================================================ Anzeige
    def _alles_neu_zeichnen(self):
        for b in self.bereiche:
            b.neu_zeichnen()
        self._zaehler()

    alles_neu_zeichnen = _alles_neu_zeichnen

    def buch_geaendert(self, b, baum=False):
        """Ein Buch hat sich geändert: Zeile der Bibliothek, Streifen, Baum (baum=True), Zähler, Titel."""
        for x in self.bereiche:
            if hasattr(x, "buch_geaendert"):
                x.buch_geaendert(b, baum) if x is self.kapitel else x.buch_geaendert(b)
        self._zaehler()

    # -- Aktionen über Bereiche hinweg --------------------------------------------------------
    def uebernehmen(self):
        """Strg+Enter: Übernehmen im aktuellen Bereich."""
        b = self.bereich_obj(self._aktuell)
        if hasattr(b, "uebernehmen"):
            b.uebernehmen()
        else:
            self.status.set(_("Apply: choose a book in the Table of contents or Metadata area."))

    def suche_fokus(self):
        """Strg+F: Suchfeld des aktuellen Bereichs, sonst das der Bibliothek."""
        b = self.bereich_obj(self._aktuell)
        if not hasattr(b, "suche_fokus"):
            self.bereich_zeigen("bibliothek")
            b = self.bibliothek
        b.suche_fokus()

    def _kapitel_aktion(self, name, *args):
        """Menü Bearbeiten: in den Bereich Kapitel wechseln (mit dem gewählten Buch) und ausführen."""
        if self._aktuell != "kapitel":
            b = self.gewaehltes_buch()
            self.bereich_zeigen("kapitel")
            if b:
                self.kapitel.auswaehlen(b)
        getattr(self.kapitel, name)(*args)

    def gewaehltes_buch(self):
        b = self.bereich_obj(self._aktuell)
        return getattr(b, "buch", None) or self.bibliothek.buch

    def buch_oeffnen(self, b, ziel=None):
        """Buch aus der Bibliothek öffnen: Kapitel, Metadaten, KOReader-Werkbank oder gleich im KOReader-Fenster
        (Einstellung buch_oeffnen). Noch nicht umgezogene Bereiche: Kapitel mit Hinweis."""
        ziel = ziel or self.e.get("buch_oeffnen") or "kapitel"
        bereich = "vorschau" if ziel == "koreader" else ziel
        if bereich == "vorschau" and self.vorschau is not None:
            v = self.vorschau
            # läuft die Werkbank schon, gleich mit dem Buch neu starten; sonst startet sie beim Zeigen
            v.buch_waehlen(b, starten=ziel == "vorschau" and v.werkbank is not None and v.werkbank.laeuft())
            self.bereich_zeigen("vorschau")
            if ziel == "koreader":
                v.starten()
            return
        obj = self.bereich_obj(bereich) or self.kapitel     # z. B. Ziel KOReader-Werkbank unter Windows
        self.bereich_zeigen(obj.kennung)
        obj.auswaehlen(b)

    def lesestand_anwenden(self, bib, eintraege, herkunft):
        """Beim Anstecken gelesener Lesestand ({rel: Eintrag}) für die geöffnete Bibliothek bib."""
        try:
            if not self.ordner or Path(self.ordner).resolve() != Path(bib).resolve():
                return
        except OSError:
            return
        for b in self.buecher:
            try:
                rel = Path(b.pfad).relative_to(self.ordner).as_posix()
            except ValueError:
                continue
            b.lesen = eintraege.get(rel, {} if not b.fehler else None)
        self.lesestand_herkunft = herkunft
        self.statistik.veraltet()
        self.bibliothek.neu_zeichnen()
        if self.metadaten.seite is not None:
            self.metadaten.anzeigen()

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls() and any(u.isLocalFile() for u in ev.mimeData().urls()):
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        pfade = [u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()]
        if pfade:
            ev.acceptProposedAction()
            self.buecher_hinzufuegen(pfade)

    def bibliothek_marken(self, b):
        """Marken in der Bibliothek: alles, was die Bereiche melden (Kapitel und Metadaten)."""
        return km.bibliothek(b, self.e)

    def _seitenleiste_marken(self, b):
        """[(kennung, anzahl)] eines Bereichs (liefern die Bereiche selbst)."""
        return b.marken()

    def _zaehler(self):
        """Seitenleiste (Marken je Bereich) und Fenstertitel."""
        if not hasattr(self, "leiste"):
            return
        eintraege = []
        kinder_marken = {}                  # Bereiche als Unterpunkt eines anderen (seit 2.7-beta1: Erweiterungen)
        for b in self.bereiche:
            el = b.eltern() if hasattr(b, "eltern") else None
            if el:
                kinder_marken.setdefault(el, []).extend(self._seitenleiste_marken(b))
        aus = set(self.e.get("leiste_aus") or [])           # ausgeblendet (seit 2.8-beta2, Rechtsklick)
        for b in self.bereiche:
            if hasattr(b, "eltern") and b.eltern():
                continue
            if b.kennung in aus:
                continue
            kinder = [k for k in b.kinder() if f"{b.kennung}/{k['id']}" not in aus]
            ext_aus = f"{b.kennung}/erweiterungen" in aus
            marken = [(k, n) for k, n in list(self._seitenleiste_marken(b))
                      + ([] if ext_aus else kinder_marken.get(b.kennung, []))
                      if km.sichtbar(self.e, "seitenleiste", k)]
            eintraege.append({"id": b.kennung, "name": b.name(), "symbol": b.symbol, "marken": marken,
                              "zaehler": b.zaehler(), "kinder": kinder})
        self.leiste.siegel_an = bool(self.e.get("grimdark_siegel", True))
        self.leiste.setzen(eintraege)
        self.setWindowTitle(f"{PROGRAMM} {VERSION}" + (" *" if self.offen() else ""))

    # -- Seitenleiste: Einträge aus-/einblenden (seit 2.8-beta2) ----------------------------
    def _leiste_eintraege(self):
        """[(Schlüssel, Name)] aller Einträge, die sich ausblenden lassen: Bereiche (außer Bibliothek) und
        Unterpunkte (außer dem ersten, der Startseite des Bereichs). Schlüssel "bereich" bzw. "bereich/kind"."""
        erg = []
        for b in self.bereiche:
            if (hasattr(b, "eltern") and b.eltern()) or b.kennung == "bibliothek":
                continue
            erg.append((b.kennung, b.name()))
            for k in b.kinder()[1:]:
                erg.append((f"{b.kennung}/{k['id']}", f"{b.name()} › {k['name']}"))
        return erg

    def _leiste_menue(self, kennung, kind, pos):
        m = QMenu(self)
        schluessel = f"{kennung}/{kind}" if kind else kennung
        b = self.bereich_obj(kennung)
        erlaubt = dict(self._leiste_eintraege())
        if schluessel in erlaubt:
            name = next((k["name"] for k in b.kinder() if k["id"] == kind), kind) if kind else b.name()
            m.addAction(_("Hide \"{name}\"").format(name=name), lambda: self.leiste_ausblenden(schluessel))
        aus = [s for s in (self.e.get("leiste_aus") or []) if s in erlaubt]
        unter = m.addMenu(_("Show again"))
        for s in aus:
            unter.addAction(erlaubt[s], lambda s=s: self.leiste_einblenden(s))
        unter.setEnabled(bool(aus))
        if aus:
            m.addAction(_("Show all"), lambda: self.leiste_einblenden(*aus))
        m.exec(pos)

    def leiste_ausblenden(self, schluessel):
        aus = self.e.setdefault("leiste_aus", [])
        if schluessel not in aus:
            aus.append(schluessel)
        kennung, __, kind = schluessel.partition("/")
        hier, unter = self._leiste_auswahl()
        if not kind and hier == kennung:                     # gezeigter Bereich weg: zur Bibliothek
            self.bereich_zeigen("bibliothek")
        elif kind and hier == kennung and unter == kind:     # gezeigte Unterseite weg: Startseite des Bereichs
            self.bereich_zeigen(kennung, "ansicht")
        self._zaehler()
        self.leiste.waehlen(*self._leiste_auswahl())
        self.status.set(_("Hidden from the sidebar. Right-click on the sidebar > Show again brings it back."))

    def leiste_einblenden(self, *schluessel):
        self.e["leiste_aus"] = [s for s in (self.e.get("leiste_aus") or []) if s not in schluessel]
        self._zaehler()
        self.leiste.waehlen(*self._leiste_auswahl())

    def _leiste_auswahl(self):
        b = self.bereich_obj(self._aktuell)
        el = b.eltern() if b is not None and hasattr(b, "eltern") else None
        if el:
            return el, b.kennung
        return self._aktuell, (b.aktuelles_kind() if b is not None and hasattr(b, "aktuelles_kind") else None)

    def marke_filtern(self, bereich, marke):
        """Doppelklick auf ein Piktogramm der Seitenleiste (seit 2.5-beta4): Bereich zeigen, passenden Filter setzen."""
        for k in self.bereiche:                             # Marke eines Unterpunkt-Bereichs (seit 2.7-beta1)
            if hasattr(k, "eltern") and k.eltern() == bereich and marke in dict(k.marken()):
                bereich = k.kennung
        self.bereich_zeigen(bereich)
        b = self.bereich_obj(bereich)
        if b is not None and b.marke_filtern(marke):
            self.status.set(_("Filtered: {marke}").format(marke=_(km.NAMEN.get(marke, marke))))
        return b

    # -- Darstellung ----------------------------------------------------------------------
    def darstellung_setzen(self, wert):
        self.darstellung = self.e["darstellung"] = wert
        theme.anwenden(QApplication.instance(), wert)
        kmk.leeren()
        self._symbole_auffrischen()
        self._hinweis_faerben()
        if self._hilfe is not None:
            self._hilfe.farben()
        act = self._darstellungs_aktionen.get(wert)
        if act and not act.isChecked():
            act.setChecked(True)
        self._alles_neu_zeichnen()
        self.leiste.update()

    def _tooltips_anwenden(self):
        self.tooltips.an = bool(self.e.get("tooltips", True))
        QApplication.instance().styleHints().setToolTipWakeUpDelay(int(self.e.get("tooltip_verzoegerung", 600)))

    # ================================================================ Sprache
    def sprache_setzen(self, code):
        """Neue Sprache sofort: Übersetzung umstellen, Oberfläche neu aufbauen. Bücher, offene Änderungen,
        Bereich und Auswahl bleiben (Zustand liegt außerhalb der Widgets)."""
        self.kapitel._bearbeitung_beenden()
        i18n.einstellen(code)
        qt_uebersetzung(QApplication.instance())
        hilfe_offen = self._hilfe.aktuelles_thema() if self._hilfe is not None and self._hilfe.isVisible() else None
        if self._hilfe is not None:
            self._hilfe.close()
            self._hilfe = None
        self.oberflaeche_bauen()
        if hilfe_offen:
            self.hilfe_zeigen(hilfe_offen)
        self.status.set(_("Language: {sprache}").format(sprache=i18n.SPRACHEN.get(i18n.aktiv(), i18n.aktiv())))

    # ================================================================ Einstellungen
    def einstellungen(self, seite=None):
        from bookbench.ui import settings as kst
        kst.EinstellungsDialog(self, seite).exec()

    def einstellungen_geaendert(self, sprache_alt=None):
        """Nach OK im Einstellungsdialog (oder Import/Zurücksetzen): alles anwenden und speichern."""
        blurbs.GOOGLE_KEY = self.e.get("google_key", "") or ""
        if self.leiste.ausgeklappt != bool(self.e.get("navi_ausgeklappt", True)):
            self.leiste.umschalten()
        self._tooltips_anwenden()
        neu = self.e.get("sprache") or "auto"
        if sprache_alt is not None and neu != sprache_alt:
            self.darstellung = self.e.get("darstellung") or "system"
            theme.anwenden(QApplication.instance(), self.darstellung)
            kmk.leeren()
            self.sprache_setzen(neu)                 # baut ohnehin alles neu
        else:
            self.oberflaeche_bauen()                 # Menüs (Haken), Werkzeugleiste, Bereiche
            self.darstellung_setzen(self.e.get("darstellung") or "system")
        kei.speichern(self.e)
        self.status.set(_("Settings saved. Chapter settings apply after reloading (F5)."))

    # ================================================================ Hilfe
    def hilfe_zeigen(self, kennung):
        """Hilfe mit einem bestimmten Thema öffnen (z. B. aus den Einstellungen)."""
        from bookbench.ui import help as khi
        if self._hilfe is None:
            f = self._hilfe = khi.HilfeFenster(self)
            # beim Schließen vergessen - aber nur, wenn inzwischen kein neues Fenster da ist (Sprachwechsel)
            f.destroyed.connect(lambda *a, f=f: setattr(self, "_hilfe", None) if self._hilfe is f else None)
        self._hilfe.zeige(kennung)
        self._hilfe.show()
        self._hilfe.raise_()
        self._hilfe.activateWindow()

    def hilfe(self):
        b = self.bereich_obj(self._aktuell)
        self.hilfe_zeigen(help_topics.thema(b.hilfe_thema() if b else "ueberblick"))

    # ================================================================ Beenden
    def neu_starten(self):
        """Bookbench neu starten (nach einem Update unter Linux), mit Ordner, Bereich und Fenster.
        Fragt nichts mehr; offene Änderungen vorher klären (schliessen_ok)."""
        start = Path(__file__).resolve().parent.parent / "start.py"
        befehl = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(start)]
        if self.ordner:
            befehl.append(self.ordner)
        befehl += ["--bereich", self._aktuell, "--geometrie", self.geometrie(mit_ort=True)]
        b = self.gewaehltes_buch()
        if b:
            befehl += ["--buch", str(b.pfad)]
        self._einstellungen_sichern()
        self._popen(befehl)
        self._ohne_rueckfrage = True
        self.close()

    def _einstellungen_sichern(self):
        if not self.isMaximized() and not self.isFullScreen():
            self.e["fenster"] = self.geometrie()
        try:
            kei.speichern(self.e)
        except OSError:
            pass

    def schliessen_ok(self):
        """Darf Bookbench jetzt zugehen? Fragt nach ungespeicherten Büchern und dem, was die Bereiche
        offen haben (Beenden, Update). Seit 3.2-beta4 auch nach laufender Arbeit, die Dateien ändert (Abgleich,
        Zurückspielen, Hinzufügen): Hilfsthreads enden mit dem Programm, mitten in der Datei."""
        arbeit = self.schreibt_gerade()
        if arbeit and not dialogs.frage(self, _("Quit"), _(
                "Still running: {arbeit}. Quitting now stops it in the middle; files may be missing or half done. "
                "Quit anyway?").format(arbeit=arbeit), standard=False):
            return False
        offen = self.offen()
        if offen and not dialogs.frage(
                self, _("Quit"), ngettext("{n} book has unsaved changes. Quit anyway?",
                                          "{n} books have unsaved changes. Quit anyway?", offen).format(n=offen),
                standard=False):
            return False
        return all(b.schliessen_ok() for b in self.bereiche)

    def schreibt_gerade(self):
        """Name der laufenden Arbeit, die Dateien ändert, oder "" (auch in den Fenstern Hinzufügen, Werbezeilen,
        EPUB prüfen: Attribut _schreibt)."""
        if self._arbeit and self._arbeit_schreibt:
            return self._arbeit
        return next((f.windowTitle() for f in self.findChildren(QDialog) if getattr(f, "_schreibt", False)), "")

    def closeEvent(self, ev):
        if not getattr(self, "_ohne_rueckfrage", False) and not self.schliessen_ok():
            ev.ignore()
            return
        if not getattr(self, "_ohne_rueckfrage", False):
            self._einstellungen_sichern()
        for b in self.bereiche:
            b.beenden()
        if self._hilfe is not None:
            self._hilfe.close()
        ev.accept()


_uebersetzer = {}


def qt_uebersetzung(app):
    """Qt-eigene Texte (OK, Abbrechen, Ja/Nein, Dateidialog) in der Sprache von Bookbench."""
    _vorgabe_texte.clear()                            # Vorgabetexte der Standardknöpfe neu ermitteln
    alt = _uebersetzer.pop("qt", None)
    if alt is not None:
        app.removeTranslator(alt)
    code = i18n.aktiv()
    if code == "en":
        return
    t = QTranslator(app)
    if t.load(QLocale(code), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(t)
        _uebersetzer["qt"] = t


# Standardknöpfe (seit 2.8.1): unter KDE liefert das Plasma-Plattform-Theme ihre Texte in der Systemsprache, an jedem
# QTranslator vorbei - Bookbench auf Englisch zeigte „Abbrechen“. Darum hier selbst beschriften, in der Sprache von
# Bookbench. Nur Knöpfe, die noch den Vorgabetext tragen; eigene Beschriftungen (setText) bleiben.
_KNOPF_TEXTE = {
    QDialogButtonBox.Ok: N_("OK"), QDialogButtonBox.Cancel: N_("Cancel"), QDialogButtonBox.Yes: N_("Yes"),
    QDialogButtonBox.No: N_("No"), QDialogButtonBox.Save: N_("Save"), QDialogButtonBox.Discard: N_("Discard"),
    QDialogButtonBox.Close: N_("Close"), QDialogButtonBox.Apply: N_("Apply"), QDialogButtonBox.Help: N_("Help"),
    QDialogButtonBox.Open: N_("Open"), QDialogButtonBox.Reset: N_("Reset"),
    QDialogButtonBox.RestoreDefaults: N_("Restore defaults"), QDialogButtonBox.Retry: N_("Retry"),
    QDialogButtonBox.Ignore: N_("Ignore"), QDialogButtonBox.Abort: N_("Abort"),
    QDialogButtonBox.YesToAll: N_("Yes to all"), QDialogButtonBox.NoToAll: N_("No to all"),
    QDialogButtonBox.SaveAll: N_("Save all"),
}
_vorgabe_texte = {}


def _vorgabe_text(sb):
    """Text, den Qt bzw. das Plattform-Theme einem Standardknopf gibt (einmal ermittelt)."""
    if sb not in _vorgabe_texte:
        box = QDialogButtonBox(sb)
        _vorgabe_texte[sb] = box.button(sb).text()
        box.deleteLater()
    return _vorgabe_texte[sb]


class _KnopfTexte(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and isinstance(obj, QDialogButtonBox) and not isinstance(obj.window(), QFileDialog):
            for k in obj.buttons():
                sb = obj.standardButton(k)
                if sb in _KNOPF_TEXTE and k.text() in (_vorgabe_text(sb), k.property("bookbench_text")):
                    text = _(_KNOPF_TEXTE[sb])
                    k.setText(text)
                    k.setProperty("bookbench_text", text)     # beim Sprachwechsel wieder erkannt
        return False


_knopf_filter = _KnopfTexte()


def anwendung(argv=None):
    """QApplication mit Name, Übersetzung und Hilfsthread-Boten (auch für Tests)."""
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv[:1])
    app.setApplicationName(PROGRAMM)
    app.setApplicationVersion(VERSION)
    app.setDesktopFileName("bookbench")          # Wayland: Fenster gehört zu bookbench.desktop (Symbol)
    theme.merken_beim_start(app)
    threads.einrichten()
    qt_uebersetzung(app)
    app.installEventFilter(_knopf_filter)
    return app


def main():
    ap = argparse.ArgumentParser(description=f"{PROGRAMM} {VERSION}")
    ap.add_argument("ordner", nargs="?", help=_("books folder to open"))
    ap.add_argument("--bereich", help=argparse.SUPPRESS)        # für den Neustart nach einem Update
    ap.add_argument("--buch", help=argparse.SUPPRESS)
    ap.add_argument("--geometrie", help=argparse.SUPPRESS)
    a = ap.parse_args()
    app = anwendung()
    w = App(a.ordner, a.bereich, a.buch, a.geometrie)
    dialogs.unerwartet(w)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    main()
