# -*- coding: utf-8 -*-
"""
workbench_bookends.py - Unterseite Bookends der KOReader-Werkbank (bis 2.7 zusammen mit Bookshelf in
workbench_plugins.py). Nur Oberfläche; Dateiformat und Logik in preview/plugins.py und
preview/bookends_conditions.py, KOReader-Steuerung in preview/workbench.py.

Jede Änderung wirkt nach kurzer Pause (PAUSE_BOOKENDS) sofort im Bild (Befehl "bookends <datei>", < 0,2 s).
Nerd-Font-Symbole zeigt Qt über KOReaders symbols.ttf als Ausweichschrift direkt im Textfeld.

Ablauf (wie Bookshelf, ui/workbench_bookshelf.py): Änderungen sind erst ein Entwurf und wirken nur in der Werkbank
(Wegwerf-Kopie des Profils). "Ins Profil speichern" schreibt sie ins KOReader-Profil, "Verwerfen" liest das
Profil neu. Bei jedem Neustart der Werkbank schreibt in_kopie() die Entwürfe in die neue Kopie.
Entwurf und Auswahl hängen an der Seite, nicht an den Widgets (Sprachwechsel ohne Neustart).
"""
import copy
import re

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFont, QTextCursor
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QColorDialog, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QRadioButton, QSizePolicy,
                               QSpinBox, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)

from bookbench.i18n import N_, _
from bookbench.preview import bookends_conditions as bc
from bookbench.preview import emulator as kv
from bookbench.preview import koreader_settings as kks
from bookbench.preview import plugins as kpl
from bookbench.ui import dialogs
from bookbench.ui import workbench_colors as wfa
from bookbench.ui import workbench_conditions as wbd
from bookbench.ui.workbench_base import (BREITE, SymbolSeite, Wahl, baum, gewaehlt_id, hinweis, mit_symbolen,
                                         waehlen, zahl_oder_leer, zahlfeld, zeile)

PAUSE_BOOKENDS = 350                              # ms nach der letzten Eingabe, dann ins Bild


class _Fokus(QObject):
    """Merkt das zuletzt benutzte Textfeld (Token und Sonderzeichen werden dort eingefügt)."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.FocusIn:
            self.fn(obj)
        return False


class _SchemaKnopf(QToolButton):
    """Knopf im Positionsschema: wächst mit der Spalte, kürzt den Text auf seine Breite (der Anhang "+n" bleibt)."""

    def __init__(self):
        super().__init__()
        self._voll, self._anhang = "", ""

    def voll_setzen(self, text, anhang=""):
        self._voll, self._anhang = text, anhang
        self._kuerzen()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._kuerzen()

    def _kuerzen(self):
        fm = self.fontMetrics()
        platz = max(20, self.width() - 16 - fm.horizontalAdvance(self._anhang))
        self.setText(fm.elidedText(self._voll, Qt.ElideRight, platz) + self._anhang)

    def voller_text(self):
        return self._voll + self._anhang



class BookendsSeite(SymbolSeite):
    plugin = kpl.BOOKENDS
    titel = "Bookends"

    def __init__(self, bereich):
        super().__init__(bereich)
        self.datei = None                         # Dateiname der gezeigten Vorlage
        self.daten = None                         # Entwurf (dict)
        self.gespeichert = None                   # Stand im Profil (dict) bzw. None bei neuer Vorlage
        self.stand_profil = {"an": False, "aktiv": None}
        self.an = False                           # Entwurf: Bookends an
        self.aktiv_neu = None                     # im Entwurf zur aktiven Vorlage gemacht
        self._namen = {}                          # Anzeigename -> Datei
        self._zeile = None                        # (pos, nr) für Stil/Größe
        self._fokus_pos = "tc"                    # zuletzt benutztes Textfeld
        self.pos_wahl = None                      # im Schema gewählte Position (seit 2.2)
        self._schriften = []                      # [(wert, name)] für Schrift je Zeile (seit 2.2-beta2)
        self._felder = []                         # Bedingungsfelder aus Bookends' Katalog (seit 2.2-beta3)
        self.balken_nr = 1
        self._laden = False

    # ------------------------------------------------------------------ Aufbau
    def inhalt_bauen(self):
        familie = self.symbolfamilie()
        self._fokus_filter = _Fokus(self._fokus_gesetzt)
        # -- über den Reitern: Vorlage und an/aus (gilt für alle Reiter)
        oben = QWidget()
        ol = QHBoxLayout(oben)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.addWidget(QLabel(_("Preset")))
        self.wahl = QComboBox()
        self.wahl.activated.connect(lambda *a: self._wahl_gewechselt())
        ol.addWidget(self.wahl, 1)
        self.an_knopf = QCheckBox(_("Bookends switched on"))
        self.an_knopf.toggled.connect(self._an_geaendert)
        ol.addWidget(self.an_knopf)
        self.lay.addWidget(oben)

        # == Reiter Zeilen
        self._reiter("zeilen", _("Lines"))
        i = self._flaeche("zeilen")
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        self.token_knopf = QToolButton()
        self.token_knopf.setText(_("Insert token"))
        self.token_knopf.setPopupMode(QToolButton.InstantPopup)
        self.token_menue = QMenu(self.token_knopf)
        self.token_knopf.setMenu(self.token_menue)
        sym = self.sym_knopf = QToolButton()               # seit 2.2-beta3 ein Menü wie die Tokens
        sym.setText(_("Special characters"))
        sym.setPopupMode(QToolButton.InstantPopup)
        self.sym_menue = QMenu(sym)
        sym.setMenu(self.sym_menue)
        lay.addWidget(hinweis(_("Choose a position on the page; one line per row, tokens like %title or %page_num "
                                "are filled in by Bookends. The extra margin moves only this position away from the "
                                "edge (px), not the whole header or footer."), BREITE))
        lay.addWidget(self._schema_bauen())
        self.texte, self.rand, self.pos_rahmen = {}, {}, {}
        for pos, name in kpl.POSITIONEN:
            rahmen = QWidget()
            rl = QVBoxLayout(rahmen)
            rl.setContentsMargins(0, 4, 0, 0)
            rl.setSpacing(lay.spacing())
            kopf = QLabel(_(name))
            kopf.setProperty("rolle", "abschnitt")
            rl.addWidget(kopf)
            g = QGridLayout()
            oben_ = pos.startswith("t")
            felder = [("v_offset", _("Extra top margin") if oben_ else _("Extra bottom margin"))]
            if kpl.mit_seitenrand(pos):
                felder.append(("h_offset", _("Extra left margin") if pos.endswith("l") else _("Extra right margin")))
            for r, (feld, text) in enumerate(felder):
                g.addWidget(QLabel(text), r, 0)
                f = self.rand[(pos, feld)] = QSpinBox()            # Pfeile wie „Zeile verschieben“ (2.2-beta4)
                f.setRange(0, 999)                                  # wie Bookends' Nudge-Dialog, 0 = kein Eintrag
                f.valueChanged.connect(lambda *a, p=pos: self._rand_geaendert(p))
                g.addWidget(f, r, 1)
                g.addWidget(hinweis("px"), r, 2)
            g.setColumnStretch(3, 1)
            rl.addLayout(g)
            t = QPlainTextEdit()
            t.setLineWrapMode(QPlainTextEdit.NoWrap)
            mit_symbolen(t, familie)
            t.textChanged.connect(lambda p=pos: self._text_geaendert(p))
            t.cursorPositionChanged.connect(lambda p=pos: self._zeile_gewaehlt(p))
            t.installEventFilter(self._fokus_filter)
            t.setProperty("position", pos)
            self._hoehe(t, 1)
            rl.addWidget(t)
            self.texte[pos] = t
            self.pos_rahmen[pos] = rahmen
            lay.addWidget(rahmen)
        # Werkzeuge direkt unter dem (sichtbaren) Textfeld (seit 2.2-beta4): Tokens, Sonderzeichen, Format als Knöpfe
        def knopf(text, tipp, fn, schrift=None):
            k = QToolButton()
            k.setText(text)
            k.setToolTip(tipp)
            k.setFocusPolicy(Qt.NoFocus)                  # Auswahl im Textfeld bleibt
            if schrift:
                f = k.font()
                schrift(f)
                k.setFont(f)
            k.clicked.connect(lambda *a: fn())
            return k
        for k in (self.token_knopf, sym):
            k.setFocusPolicy(Qt.NoFocus)
        self.format_knoepfe = {
            "b": knopf("B", _("Bold") + "  [b]…[/b]", lambda: self.format_einfuegen("b"), lambda f: f.setBold(True)),
            "i": knopf("I", _("Italic") + "  [i]…[/i]", lambda: self.format_einfuegen("i"), lambda f: f.setItalic(True)),
            "u": knopf("U", _("Underlined") + "  [u]…[/u]", lambda: self.format_einfuegen("u"),
                       lambda f: f.setUnderline(True)),
            "c": knopf(_("Colour …"), _("Colour for the selected text") + "  [c=#…]…[/c]",
                       lambda: self.format_einfuegen("c")),
            "if": knopf(_("Condition …"), _("New condition") + "  [if:…]…[/if]", self.bedingung_neu),
        }
        bsp = self.beispiel_knopf = QToolButton()
        bsp.setText(_("Examples"))
        bsp.setToolTip(_("Examples with conditions"))
        bsp.setPopupMode(QToolButton.InstantPopup)
        bsp.setFocusPolicy(Qt.NoFocus)
        self.beispiel_menue = QMenu(bsp)
        bsp.setMenu(self.beispiel_menue)
        lay.addWidget(zeile(self.token_knopf, sym))
        lay.addWidget(zeile(*[self.format_knoepfe[k] for k in ("b", "i", "u", "c", "if")], bsp))

        # -- gewählte Zeile
        i = self._abschnitt("zeile", _("Selected line"))
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        self.zeile_kopf = QLabel(_("Click into a line above."))
        lay.addWidget(self.zeile_kopf)
        self.stil = QComboBox()
        self.stil.addItems([_(t) for __, t in kpl.STILE])
        self.stil.activated.connect(lambda *a: self._zeilenwerte_uebernehmen())
        self.groesse = zahlfeld(self._zeilenwerte_uebernehmen)
        lay.addWidget(zeile(_("Style"), self.stil, _("Size"), self.groesse))
        self.schrift = QComboBox()
        self.schrift.setMinimumContentsLength(14)
        self.schrift.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.schrift.activated.connect(lambda *a: self._zeilenwerte_uebernehmen())
        lay.addWidget(zeile(_("Font"), self.schrift))
        self.gross = QCheckBox(_("Capitals"))
        self.gross.toggled.connect(lambda *a: self._zeilenwerte_uebernehmen())
        self.seiten = Wahl(kpl.SEITEN, self._zeilenwerte_uebernehmen)
        lay.addWidget(self.gross)
        lay.addWidget(zeile(_("Show on"), self.seiten))
        # Bedingungen der Zeile (seit 2.2-beta3)
        k = QLabel(_("Conditions in this line"))
        k.setProperty("rolle", "abschnitt")
        lay.addWidget(k)
        self.bed_baum = baum(2, 4)
        self.bed_baum.setHeaderHidden(False)
        self.bed_baum.setHeaderLabels([_("Condition"), _("Then / otherwise")])
        self.bed_baum.setRootIsDecorated(True)
        self.bed_baum.itemDoubleClicked.connect(lambda *a: self.bedingung_bearbeiten())
        lay.addWidget(self.bed_baum)
        self.bed_knoepfe = []
        for text, fn in ((_("New …"), self.bedingung_neu), (_("Edit …"), self.bedingung_bearbeiten),
                         (_("Dissolve"), self.bedingung_aufloesen)):
            b = QPushButton(text)
            b.clicked.connect(lambda *a, fn=fn: fn())
            self.bed_knoepfe.append(b)
        self.bed_knoepfe[2].setToolTip(_("Remove the condition and keep the \"then\" text"))
        lay.addWidget(zeile(*self.bed_knoepfe))
        self.versatz = {}
        teile = [_("Move line")]
        for feld, text in (("line_h_nudge", _("← →")), ("line_v_nudge", _("↑ ↓"))):
            sp = self.versatz[feld] = QSpinBox()
            sp.setRange(-999, 999)
            sp.valueChanged.connect(lambda *a: self._zeilenwerte_uebernehmen())
            teile += [text, sp]
        k = QPushButton(_("Back to 0"))
        k.clicked.connect(self._versatz_zurueck)
        lay.addWidget(zeile(*teile, k))
        # Balken in der Zeile (Token %bar)
        self.zbalken_kopf = QLabel("")
        lay.addWidget(self.zbalken_kopf)
        self.zb = {"art": Wahl(kpl.BALKEN_ARTEN, self._zeilenbalken_uebernehmen),
                   "striche": Wahl(kpl.BALKEN_STRICHE, self._zeilenbalken_uebernehmen),
                   "stil": Wahl(kpl.BALKEN_STILE, self._zeilenbalken_uebernehmen),
                   "richtung": Wahl(kpl.RICHTUNGEN[:2], self._zeilenbalken_uebernehmen)}
        self.zb_rahmen = QWidget()                     # nur sichtbar, wenn die Zeile einen Balken hat
        zl = QVBoxLayout(self.zb_rahmen)
        zl.setContentsMargins(0, 0, 0, 0)
        zl.setSpacing(lay.spacing())
        zl.addWidget(zeile(self.zb["art"], self.zb["striche"]))
        zl.addWidget(zeile(self.zb["stil"], self.zb["richtung"]))
        self.zb_dicke = {}
        teile = []
        for feld, text in (("dicke", _("Thickness")), ("ungelesen", _("unread"))):
            self.zb_dicke[feld] = zahlfeld(self._zeilenbalken_uebernehmen)
            teile += [text, self.zb_dicke[feld]]
        zl.addWidget(zeile(*teile, hinweis("px")))
        self.zb_farben = wfa.BalkenFarben(lambda: self._zeilenfeld("line_bar_colors"),
                                          lambda w: self._zeilenfeld_setzen("line_bar_colors", w), grau=self.nur_grau)
        zl.addWidget(self.zb_farben)
        k = QLabel(_("Markers"))
        k.setProperty("rolle", "abschnitt")
        zl.addWidget(k)
        self.zb_marken = wfa.Markierungen(lambda: self._zeilenfeld("line_bar_markers"),
                                          lambda w: self._zeilenfeld_setzen("line_bar_markers", w), grau=self.nur_grau)
        zl.addWidget(self.zb_marken)
        lay.addWidget(self.zb_rahmen)
        self.zbalken_knopf = QPushButton("")
        self.zbalken_knopf.clicked.connect(self._zeilenbalken_umschalten)
        lay.addWidget(self.zbalken_knopf, 0, Qt.AlignLeft)
        lay.addWidget(hinweis(_("Empty size = the general font size, font \"Default\" = Bookends' general font. Move "
                                "line in pixels: negative = left or up. Empty thickness = as high as the text; empty "
                                "unread = like read."), BREITE))

        # == Reiter Fortschrittsbalken über die ganze Breite
        self._reiter("balken", _("Progress bars"))
        i = self._flaeche("balken")
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        self.balken_wahl = QComboBox()
        self.balken_wahl.activated.connect(self._balken_gewaehlt)
        self.balken_an = QCheckBox(_("Switched on"))
        self.balken_an.toggled.connect(lambda *a: self._balken_uebernehmen())
        lay.addWidget(zeile(self.balken_wahl, self.balken_an))
        self.bb = {"type": Wahl(kpl.BALKEN_ARTEN, self._balken_uebernehmen),
                   "chapter_ticks": Wahl(kpl.BALKEN_STRICHE, self._balken_uebernehmen),
                   "style": Wahl(kpl.BALKEN_STILE, self._balken_uebernehmen),
                   "direction": Wahl(kpl.RICHTUNGEN, self._balken_uebernehmen),
                   "v_anchor": Wahl(kpl.ANKER, self._balken_anker)}
        self.bb_kante = QLabel(_("Edge"))
        self.bb_rahmen = QWidget()                     # nur sichtbar, wenn der gewählte Balken eingeschaltet ist
        bl = QVBoxLayout(self.bb_rahmen)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(lay.spacing())
        bl.addWidget(zeile(self.bb["type"], self.bb["chapter_ticks"]))
        bl.addWidget(zeile(self.bb["style"], self.bb["direction"]))
        bl.addWidget(zeile(self.bb_kante, self.bb["v_anchor"]))
        self.bb_zahl, self.bb_zahl_text = {}, {}
        g = QGridLayout()
        for r, felder in enumerate(((("height", _("Thickness")), ("unread_height", _("unread"))),
                                    (("margin_v", _("Distance from the edge")),),
                                    (("margin_left", _("Margin left")), ("margin_right", _("right"))))):
            for c, (feld, text) in enumerate(felder):
                lb = self.bb_zahl_text[feld] = QLabel(text)
                g.addWidget(lb, r, c * 2)
                self.bb_zahl[feld] = zahlfeld(self._balken_uebernehmen, negativ=feld == "margin_v")
                g.addWidget(self.bb_zahl[feld], r, c * 2 + 1)
        g.setColumnStretch(4, 1)
        bl.addLayout(g)
        self.bb_farben = wfa.BalkenFarben(lambda: self._balkenfeld("colors"),
                                          lambda w: self._balkenfeld_setzen("colors", w), grau=self.nur_grau)
        bl.addWidget(self.bb_farben)
        k = QLabel(_("Markers"))
        k.setProperty("rolle", "abschnitt")
        bl.addWidget(k)
        self.bb_marken = wfa.Markierungen(lambda: self._balkenfeld("markers"),
                                          lambda w: self._balkenfeld_setzen("markers", w), grau=self.nur_grau)
        bl.addWidget(self.bb_marken)
        lay.addWidget(self.bb_rahmen)
        self.balken_text = hinweis("", BREITE)
        lay.addWidget(self.balken_text)

        # == Reiter Vorlage: verwalten, Name, allgemeine Werte
        self._reiter("vorlage", _("Preset"))
        i = self._abschnitt("vorlage", _("Preset"))
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        knoepfe = []
        for text, fn in ((_("New"), self.neu), (_("Duplicate"), self.duplizieren), (_("Delete"), self.loeschen)):
            k = QPushButton(text)
            k.clicked.connect(lambda *a, fn=fn: fn())
            knoepfe.append(k)
        lay.addWidget(zeile(*knoepfe))
        self.aktiv_text = hinweis("", BREITE)
        lay.addWidget(self.aktiv_text)
        self.aktiv_knopf = QPushButton(_("Make active"))
        self.aktiv_knopf.clicked.connect(self.aktiv_machen)
        lay.addWidget(self.aktiv_knopf, 0, Qt.AlignLeft)
        g = QGridLayout()
        self.name_feld, self.beschr_feld = QLineEdit(), QLineEdit()
        for r, (text, f) in enumerate(((_("Name"), self.name_feld), (_("Description"), self.beschr_feld))):
            g.addWidget(QLabel(text), r, 0)
            g.addWidget(f, r, 1)
            f.textEdited.connect(lambda *a: self._kopf_geaendert())
        lay.addLayout(g)

        # -- Farben der Vorlage (seit 2.2-beta2)
        i = self._abschnitt("farben", _("Colours"))
        g = QGridLayout(i)
        g.setContentsMargins(0, 0, 0, 0)
        self.farb_felder = {}
        felder = [(k, t, v) for k, t, v in kpl.TEXTFARBEN] + [("bg_top", N_("Background top"), N_("off")),
                                                              ("bg_bottom", N_("Background bottom"), N_("off"))]
        for r, (k, text, vorgabe) in enumerate(felder):
            g.addWidget(QLabel(_(text)), r, 0)
            self.farb_felder[k] = wfa.FarbFeld(self._farben_geaendert, vorgabe_text=_(vorgabe), grau=self.nur_grau)
            g.addWidget(self.farb_felder[k], r, 1, Qt.AlignLeft)
        g.setColumnStretch(2, 1)
        self.farben_hinweis = hinweis("", BREITE)
        g.addWidget(self.farben_hinweis, len(felder), 0, 1, 3)

        # -- allgemein
        i = self._abschnitt("allgemein", _("General"))
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        g = QGridLayout()
        self.allg = {}
        for r, (schl, text, vorgabe) in enumerate(kpl.ALLGEMEIN):
            g.addWidget(QLabel(_(text)), r, 0)
            self.allg[schl] = zahlfeld(self._allgemein_geaendert)
            g.addWidget(self.allg[schl], r, 1)
            g.addWidget(hinweis(_("empty = {wert}").format(wert=vorgabe if vorgabe is not None else
                                                           _("size of KOReader's status bar"))), r, 2)
        g.setColumnStretch(2, 1)
        lay.addLayout(g)
        self.kuerzen = {}
        self.kuerzen_gruppe = QButtonGroup(i)
        for wert, text in kpl.KUERZEN:
            r = self.kuerzen[wert] = QRadioButton(_(text))
            r.toggled.connect(lambda an: an and self._allgemein_geaendert())
            self.kuerzen_gruppe.addButton(r)
            lay.addWidget(r)
        if self.info:
            self._kopf_zeigen()
            self._tokens_fuellen()
            self._symbole_fuellen()
            self._beispiele_fuellen()
            self._schriften_fuellen()
        self._formular_fuellen()

    # ------------------------------------------------------------------ Positionsschema (seit 2.2)
    def _schema_bauen(self):
        """Kleine Seite mit den sechs Positionen (3 oben, 3 unten); Knopf zeigt die erste Zeile."""
        rahmen = QFrame()
        rahmen.setFrameShape(QFrame.StyledPanel)
        g = QGridLayout(rahmen)
        g.setContentsMargins(8, 8, 8, 8)
        g.setSpacing(6)
        self.schema_gruppe = QButtonGroup(rahmen)
        self.schema_gruppe.setExclusive(True)
        self.schema_knoepfe = {}
        for n, (pos, name) in enumerate(kpl.POSITIONEN):
            k = _SchemaKnopf()
            k.setCheckable(True)
            k.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            k.setMinimumHeight(40)
            k.setToolTip(_(name))
            k.clicked.connect(lambda *a, p=pos: self.position_waehlen(p))
            self.schema_gruppe.addButton(k)
            self.schema_knoepfe[pos] = k
            g.addWidget(k, 0 if n < 3 else 2, n % 3)
        mitte = hinweis(_("page text"))
        mitte.setAlignment(Qt.AlignCenter)
        mitte.setMinimumHeight(56)
        g.addWidget(mitte, 1, 0, 1, 3)
        for c in range(3):
            g.setColumnStretch(c, 1)
        return rahmen

    def _schema_text(self, pos):
        """(erste Zeile, Anhang): Anhang "+n" bleibt beim Kürzen stehen."""
        z = [x for x in kpl.zeilen(self.daten or {}, pos) if x.strip()]
        if not z:
            return "–", ""
        return z[0].strip(), (f" +{len(z) - 1}" if len(z) > 1 else "")

    def _schema_fuellen(self):
        if not self.gebaut():
            return
        if self.pos_wahl not in kpl.POS_KENNUNGEN:
            d = self.daten or {}
            self.pos_wahl = next((p for p in kpl.POS_KENNUNGEN if any(x.strip() for x in kpl.zeilen(d, p))), "tc")
        namen = dict(kpl.POSITIONEN)
        for pos, k in self.schema_knoepfe.items():
            k.setChecked(pos == self.pos_wahl)
            f = k.font()
            f.setBold(pos == self.pos_wahl)
            k.setFont(f)
            k.voll_setzen(*self._schema_text(pos))
            z = kpl.zeilen(self.daten or {}, pos)
            k.setToolTip(_(namen[pos]) + ("\n" + "\n".join(z) if z else ""))
        for pos, r in self.pos_rahmen.items():
            r.setVisible(pos == self.pos_wahl)

    def position_waehlen(self, pos):
        """Position im Schema wählen: nur ihr Text und Rand sind zu sehen; die Zeile unter dem Cursor gilt."""
        self.pos_wahl = pos
        self._fokus_pos = pos
        self._schema_fuellen()
        if self.gebaut():
            self._zeile_gewaehlt(pos)

    def reiter_geaendert(self):
        if self.daten is None:
            return set()
        d, g = self.daten, self.gespeichert or {}
        erg = set()
        if (d.get("positions") or {}) != (g.get("positions") or {}):
            erg.add("zeilen")
        if kpl.balken_liste(d) != kpl.balken_liste(g):
            erg.add("balken")
        rest = {k for k in set(d) | set(g) if k not in ("positions", "progress_bars") and d.get(k) != g.get(k)}
        if rest or self.gespeichert is None or self.an != bool(self.stand_profil["an"]) or self.aktiv_neu:
            erg.add("vorlage")
        return erg

    def _hoehe(self, t, zeilen):
        z = max(2, min(6, zeilen + 1))
        t.setFixedHeight(t.fontMetrics().lineSpacing() * z + 12)

    def _fokus_gesetzt(self, obj):
        pos = obj.property("position")
        if pos:
            self._fokus_pos = pos

    def zuruecksetzen(self):
        self.datei = self.daten = self.gespeichert = None
        self.aktiv_neu = None

    # ------------------------------------------------------------------ Laden
    def _kopf_zeigen(self):
        if self.gebaut() and self.info:
            self.kopf.setText(_("Bookends {version} in the profile. Changes show in the picture at once.").format(
                version=self.info["version"] or "?"))

    def neu_laden(self, datei=None):
        """Vorlagen und Stand aus dem Profil lesen; datei: diese zeigen (sonst die bisherige/aktive)."""
        self.info = kpl.erkennen(self.bereich.profil).get(kpl.BOOKENDS)
        if not self.info:
            return
        self._kopf_zeigen()
        self.stand_profil = kpl.bookends_stand(self.ko)
        self._schriften = kpl.bookends_schriften(self.bereich.profil, self._art())
        self._schriften_fuellen()
        self.aktiv_neu = None
        self.an = bool(self.stand_profil["an"])
        self._tokens_fuellen()
        self._symbole_fuellen()
        self._felder = bc.felder(self.info["ordner"])
        self._beispiele_fuellen()
        vl = kpl.vorlagen(self.ko)
        self._namen = {}
        for v in vl:
            name = v["name"] if v["name"] not in self._namen else f"{v['name']} ({v['datei']})"
            self._namen[name] = v["datei"]
        datei = datei or self.datei or self.stand_profil["aktiv"]
        if datei not in self._namen.values():
            datei = self.stand_profil["aktiv"] if self.stand_profil["aktiv"] in self._namen.values() else (
                vl[0]["datei"] if vl else None)
        self._vorlage_zeigen(datei)

    def _anzeige(self, datei):
        for n, d in self._namen.items():
            if d == datei:
                return n
        return (self.daten or {}).get("name") or datei

    def _vorlage_zeigen(self, datei, daten=None):
        self.datei = datei
        if datei and daten is None:
            try:
                daten = kpl.vorlage_lesen(self.ko, datei)
                self.gespeichert = copy.deepcopy(daten)
            except (OSError, ValueError) as e:
                self.app.status.set(_("Preset {datei} could not be read: {fehler}").format(datei=datei, fehler=e))
                daten, self.gespeichert = None, None
        elif daten is not None:
            self.gespeichert = None                # neu, noch nicht im Profil
        self.daten = daten
        self._zeile = None
        self._formular_fuellen()

    def _formular_fuellen(self):
        if not self.gebaut():
            return
        self._laden = True
        try:
            self.an_knopf.setChecked(self.an)
            werte = list(self._namen)
            if self.datei and self.datei not in self._namen.values():      # neue, noch nicht gespeicherte
                werte.append(self._anzeige(self.datei))
            self.wahl.clear()
            self.wahl.addItems(werte)
            self.wahl.setCurrentIndex(werte.index(self._anzeige(self.datei)) if self.datei else -1)
            d = self.daten or {}
            self.name_feld.setText(d.get("name") or "")
            self.beschr_feld.setText(d.get("description") or "")
            for pos, t in self.texte.items():
                z = kpl.zeilen(d, pos)
                t.setPlainText("\n".join(z))
                t.setReadOnly(self.daten is None)
                self._hoehe(t, len(z))
            for schl, f in self.allg.items():
                w = kpl.allgemein(d, schl)
                f.setText("" if w is None else str(w))
            for (pos, feld), f in self.rand.items():
                w = kpl.positionswert(d, pos, feld)
                f.setValue(int(w or 0))
            self.kuerzen.get(kpl.allgemein(d, "truncation_priority") or "center", self.kuerzen["center"]).setChecked(True)
            for k, f in self.farb_felder.items():
                f.setzen(kpl.hintergrund(d, k[3:]) if k.startswith("bg_") else d.get(k))
            self.farben_hinweis.setText(
                _("For all lines of the preset. Your e-reader shows greys only: colours are chosen as % black, and "
                  "colours set elsewhere show as the grey it will display. Parts of a line get their own grey with "
                  "\"Grey …\" below the text field (tab Lines).") if self.nur_grau() else
                _("For all lines of the preset. Parts of a line get their own colour with \"Colour …\" below the "
                  "text field (tab Lines). On a black-and-white screen Bookends shows colours as grey."))
            grau = self.nur_grau()
            self.format_knoepfe["c"].setText(_("Grey …") if grau else _("Colour …"))
            self._schema_fuellen()
            self._zeile_zeigen()
            self._balken_zeigen()
        finally:
            self._laden = False
        self._aktiv_zeigen()
        self.stand_zeigen()

    def _aktiv_zeigen(self):
        if not self.gebaut():
            return
        aktiv = self.aktiv_neu or self.stand_profil["aktiv"]
        if not self.datei:
            text = _("No preset in the profile. \"New\" makes one.")
        elif self.datei == aktiv:
            text = _("This is the active preset (Bookends uses it on the e-reader).")
        else:
            text = _("Not active: on the e-reader Bookends uses \"{name}\". The picture shows this one.").format(
                name=self._anzeige(aktiv) if aktiv else "?")
        self.aktiv_text.setText(text)
        self.aktiv_knopf.setEnabled(bool(self.datei and self.datei != aktiv))

    def _tokens_fuellen(self):
        if not self.gebaut():
            return
        m = self.token_menue
        m.clear()
        gruppen = {}
        for gruppe, token, beschreibung in kpl.tokens(self.info["ordner"]) if self.info else []:
            if gruppe.lower() == "all":
                continue
            if gruppe not in gruppen:
                gruppen[gruppe] = m.addMenu(gruppe)
            gruppen[gruppe].addAction(f"{token}  -  {beschreibung}", lambda t=token: self._einfuegen(t))
        self.token_knopf.setEnabled(bool(gruppen))

    # ------------------------------------------------------------------ Bearbeiten
    def ungespeichert(self):
        if self.daten is None:
            return False
        if self.gespeichert is None or self.daten != self.gespeichert:
            return True
        return self.an != bool(self.stand_profil["an"]) or bool(self.aktiv_neu)

    def _an_geaendert(self, an):
        if self._laden:
            return
        self.an = bool(an)
        self._geaendert()

    def _einfuegen(self, token):
        if self.daten is None or not self.gebaut():
            return
        t = self.texte.get(self._fokus_pos) or self.texte["tc"]
        t.insertPlainText(token)
        t.setFocus()

    def _symbole_fuellen(self):
        """Menü Sonderzeichen: Gruppen aus Bookends' Katalog (menu/icons_catalogue.lua) als Untermenüs, je
        Eintrag Zeichen und Name; ein Klick fügt an der Schreibmarke des zuletzt benutzten Felds ein."""
        if not self.gebaut():
            return
        m = self.sym_menue
        m.clear()
        gruppen = kpl.symbole(self.info["ordner"]) if self.info else []
        familie = self.symbolfamilie()
        schrift = QFont(m.font())
        schrift.setPointSize(max(schrift.pointSize(), 11))
        if familie:
            schrift.setFamilies(list(schrift.families() or [schrift.family()]) + [familie])
        else:
            a = m.addAction(_("KOReader's symbol font (nerdfonts/symbols.ttf) was not found: symbols show as names. "
                              "Take the profile from the e-reader to get its fonts."))
            a.setEnabled(False)
        for gruppe, liste in gruppen:
            unter = m.addMenu(gruppe)
            unter.setFont(schrift)
            for ch, name, einfuegen in liste:
                zeichen = ch if (familie or not kpl.ist_symbol(ch)) else "·"
                text = f"{zeichen}    {name}" + (f"  ({einfuegen})" if einfuegen != ch else "")
                unter.addAction(text, lambda w=einfuegen: self._einfuegen(w))
        self.sym_knopf.setEnabled(bool(gruppen))
        self.sym_knopf.setToolTip("" if gruppen else _("This Bookends version has no list of special characters."))

    def _text_geaendert(self, pos):
        if self._laden or self.daten is None:
            return
        t = self.texte[pos]
        z = t.toPlainText().split("\n")
        while z and not z[-1].strip():
            z.pop()
        if z != kpl.zeilen(self.daten, pos):
            kpl.zeilen_setzen(self.daten, pos, z)
            self._hoehe(t, len(z))
            self._schema_fuellen()
            self._zeile_gewaehlt(pos, neu_zeigen=True)
            self._geaendert()

    def _zeile_gewaehlt(self, pos, neu_zeigen=False):
        if self._laden:
            return
        t = self.texte[pos]
        self._fokus_pos = pos
        nr = t.textCursor().blockNumber() + 1
        neu = (pos, nr) if self.daten is not None and nr <= len(kpl.zeilen(self.daten, pos)) else None
        if neu != self._zeile or neu_zeigen:
            self._zeile = neu
            self._zeile_zeigen()

    def zeile_waehlen(self, pos, nr):
        """Zeile wählen wie mit einem Klick hinein (Tests)."""
        if pos != self.pos_wahl:
            self.position_waehlen(pos)
        t = self.texte[pos]
        c = t.textCursor()
        c.movePosition(QTextCursor.Start)
        c.movePosition(QTextCursor.NextBlock, QTextCursor.MoveAnchor, nr - 1)
        t.setTextCursor(c)
        self._zeile_gewaehlt(pos)

    def _zeile_zeigen(self):
        alt, self._laden = self._laden, True
        try:
            felder = (self.stil, self.groesse, self.gross, self.schrift, *self.versatz.values())
            if not self._zeile:
                self.zeile_kopf.setText(_("Click into a line above."))
                for w in felder:
                    w.setEnabled(False)
                self.stil.setCurrentIndex(-1)
                self.groesse.clear()
                self._schrift_zeigen(None)
                self.gross.setChecked(False)
                for sp in self.versatz.values():
                    sp.setValue(0)
                self.seiten.setzen(None, aktiv=False)
                self._zeilenbalken_zeigen()
                self._bed_zeigen()
                return
            pos, nr = self._zeile
            name = dict(kpl.POSITIONEN)[pos]
            self.zeile_kopf.setText(_("{position}, line {nr}").format(position=_(name), nr=nr))
            for w in felder:
                w.setEnabled(True)
            for feld, sp in self.versatz.items():
                sp.setValue(int(kpl.zeilenwert(self.daten, pos, feld, nr) or 0))
            stil = kpl.zeilenwert(self.daten, pos, "line_style", nr) or "regular"
            self.stil.setCurrentIndex(max(0, next((n for n, (k, __) in enumerate(kpl.STILE) if k == stil), 0)))
            g = kpl.zeilenwert(self.daten, pos, "line_font_size", nr)
            self.groesse.setText("" if g is None else str(g))
            self._schrift_zeigen(kpl.zeilenwert(self.daten, pos, "line_font_face", nr))
            self.gross.setChecked(bool(kpl.zeilenwert(self.daten, pos, "line_uppercase", nr)))
            self.seiten.setzen(kpl.zeilenwert(self.daten, pos, "line_page_filter", nr), aktiv=True)
            self._zeilenbalken_zeigen()
            self._bed_zeigen()
        finally:
            self._laden = alt

    def _zeilentext(self):
        if not self._zeile or self.daten is None:
            return ""
        pos, nr = self._zeile
        z = kpl.zeilen(self.daten, pos)
        return z[nr - 1] if nr <= len(z) else ""

    def _zeilenbalken_zeigen(self):
        """Balken-Felder der gewählten Zeile; nur bedienbar, wenn die Zeile %bar enthält."""
        alt, self._laden = self._laden, True
        try:
            mit = kpl.hat_balken(self._zeilentext())
            self.zbalken_kopf.setText(_("Bar in this line") if mit else _("No bar in this line (token %bar)."))
            self.zbalken_knopf.setText(_("Remove bar") if mit else _("Insert bar"))
            self.zbalken_knopf.setEnabled(bool(self._zeile))
            self.zb_rahmen.setVisible(mit)
            werte = kpl.zeilenbalken(self.daten, *self._zeile) if mit else {}
            for k, w in self.zb.items():
                w.setzen(werte.get(k), aktiv=mit)
            if mit:
                self.zb["striche"].setEnabled(werte["art"] == "book" and werte["stil"] != "pacman")
                self.zb["richtung"].setEnabled(werte["stil"] not in ("radial", "radial_hollow"))
            for k, f in self.zb_dicke.items():
                w = werte.get(k)
                if k == "ungelesen" and w is None:
                    w = werte.get("dicke")
                f.setText("" if w is None else str(w))
                f.setEnabled(mit)
            if mit:
                self.zb_farben.fuellen()
                self.zb_marken.fuellen()
        finally:
            self._laden = alt

    def _zeilenbalken_umschalten(self):
        """%bar in die gewählte Zeile setzen bzw. herausnehmen (Leerzeichen wie Bookends' Knopf „Bar“)."""
        if not self._zeile or self.daten is None:
            return
        pos, nr = self._zeile
        z = kpl.zeilen(self.daten, pos)
        t = z[nr - 1]
        if kpl.hat_balken(t):
            t = re.sub(r"\s*%bar\s*", " ", t).strip()
        else:
            t = (t + " %bar").strip()
        z[nr - 1] = t
        kpl.zeilen_setzen(self.daten, pos, z)
        self._laden = True
        try:
            self.texte[pos].setPlainText("\n".join(z))
        finally:
            self._laden = False
        self._schema_fuellen()
        self._zeilenbalken_zeigen()
        self._geaendert()

    def _zeilenbalken_uebernehmen(self):
        if self._laden or not self._zeile or self.daten is None or not kpl.hat_balken(self._zeilentext()):
            return
        werte = {k: w.wert() for k, w in self.zb.items()}
        try:
            for k, f in self.zb_dicke.items():
                g = zahl_oder_leer(f.text())
                werte[k] = None if g is None else int(g)
        except ValueError:
            return
        kpl.zeilenbalken_setzen(self.daten, *self._zeile, werte)
        self.zb["striche"].setEnabled(werte["art"] == "book" and werte["stil"] != "pacman")
        self.zb["richtung"].setEnabled(werte["stil"] not in ("radial", "radial_hollow"))
        self._geaendert()

    # ------------------------------------------------------------------ Balken über die ganze Breite
    def _balken_zeigen(self):
        alt, self._laden = self._laden, True
        try:
            d = self.daten or {}
            self.balken_wahl.clear()
            for n in range(1, kpl.BALKEN_ANZAHL + 1):
                b = kpl.balken(d, n)
                self.balken_wahl.addItem(_("Bar {nr}").format(nr=n) + (
                    " ✓ " + _(dict(kpl.ANKER)[b.get("v_anchor", "bottom")]) if b.get("enabled") else ""))
            nr = self.balken_nr
            self.balken_wahl.setCurrentIndex(nr - 1)
            b = kpl.balken(d, nr)
            an = bool(b.get("enabled")) and self.daten is not None
            self.balken_an.setChecked(bool(b.get("enabled")))
            self.balken_an.setEnabled(self.daten is not None)
            self.bb_rahmen.setVisible(an)
            rund = b.get("style") in ("radial", "radial_hollow")
            for feld, w in self.bb.items():
                if feld == "direction":
                    w.optionen([o for o in kpl.RICHTUNGEN if o[0] in kpl.balken_richtungen(b)])
                    w.setzen(kpl.balken_richtung(b), aktiv=an and not rund)
                else:
                    w.setzen(b.get(feld), aktiv=an)
            self.bb["chapter_ticks"].setEnabled(an and b.get("type") == "book" and b.get("style") != "pacman")
            relativ = b.get("band_offset") is not None and not kpl.balken_senkrecht(b)
            senkrecht = kpl.balken_senkrecht(b)
            self.bb_zahl_text["height"].setText(_("Diameter") if rund else _("Thickness"))
            self.bb_zahl_text["margin_v"].setText(_("Distance from the line text") if relativ else
                                                  _("Distance from the edge"))
            self.bb_zahl_text["margin_left"].setText(_("Margin top") if senkrecht else _("Margin left"))
            self.bb_zahl_text["margin_right"].setText(_("bottom") if senkrecht else _("right"))
            for feld, f in self.bb_zahl.items():
                if feld == "margin_v" and relativ:
                    w = b.get("band_offset")
                elif feld == "unread_height":
                    w = b.get("unread_height", b.get("height"))
                else:
                    w = b.get(feld)
                f.setText("" if w is None else str(w))
                f.setEnabled(an)
            for lab in list(self.bb_zahl_text.values()) + [self.bb_kante]:
                lab.setEnabled(an)
            self.balken_text.setText(_("Up to {n} bars across the page. \"Position relative to line text\" stays as "
                                       "it is; switch it on the e-reader.").format(n=kpl.BALKEN_ANZAHL))
            self.bb_farben.fuellen(an)
            self.bb_marken.fuellen(an)
        finally:
            self._laden = alt

    def _balken_gewaehlt(self, i):
        self.balken_nr = i + 1
        self._balken_zeigen()

    def _balken_uebernehmen(self):
        if self._laden or self.daten is None:
            return
        nr = self.balken_nr
        b = kpl.balken(self.daten, nr)
        werte = {"enabled": True if self.balken_an.isChecked() else False}
        for feld in ("type", "chapter_ticks", "style"):
            werte[feld] = self.bb[feld].wert()
        stil = werte["style"]
        richtung = self.bb["direction"].wert()
        probe = {**b, **werte}
        moeglich = kpl.balken_richtungen(probe)
        if richtung not in moeglich:
            richtung = moeglich[0] if moeglich else None
        vorgabe = "ttb" if kpl.balken_senkrecht(probe) else "ltr"
        werte["direction"] = None if richtung in (None, vorgabe) else richtung
        relativ = b.get("band_offset") is not None and not kpl.balken_senkrecht(b)
        try:
            for feld, f in self.bb_zahl.items():
                g = zahl_oder_leer(f.text())
                g = None if g is None else int(g)
                if feld == "margin_v" and relativ:
                    werte["band_offset"] = g or 0
                elif feld == "unread_height":
                    dicke = werte.get("height", b.get("height"))
                    werte[feld] = None if g is None or g == dicke else g
                elif feld == "height":
                    werte[feld] = g if g is not None else (60 if stil in ("radial", "radial_hollow") else 20)
                else:
                    werte[feld] = g or 0
        except ValueError:
            return
        kpl.balken_aendern(self.daten, nr, **werte)
        self._balken_zeigen()
        self._geaendert()

    def _balken_anker(self):
        if self._laden or self.daten is None:
            return
        kpl.balken_anker_setzen(self.daten, self.balken_nr, self.bb["v_anchor"].wert())
        self._balken_zeigen()
        self._geaendert()

    def _zeilenwerte_uebernehmen(self):
        if self._laden or not self._zeile or self.daten is None:
            return
        pos, nr = self._zeile
        i = self.stil.currentIndex()
        stil = kpl.STILE[i][0] if 0 <= i < len(kpl.STILE) else "regular"
        kpl.zeilenwert_setzen(self.daten, pos, "line_style", nr, None if stil == "regular" else stil)
        try:
            g = zahl_oder_leer(self.groesse.text())
        except ValueError:
            return
        kpl.zeilenwert_setzen(self.daten, pos, "line_font_size", nr, g)
        i = self.schrift.currentIndex()
        kpl.zeilenwert_setzen(self.daten, pos, "line_font_face", nr, self.schrift.itemData(i) if i > 0 else None)
        kpl.zeilenwert_setzen(self.daten, pos, "line_uppercase", nr, True if self.gross.isChecked() else None)
        for feld, sp in self.versatz.items():
            kpl.zeilenwert_setzen(self.daten, pos, feld, nr, sp.value() or None)    # 0 = kein Eintrag, wie Bookends
        kpl.zeilenwert_setzen(self.daten, pos, "line_page_filter", nr, self.seiten.wert())
        self._geaendert()

    # -- Schrift je Zeile, Balkenfarben, Markierungen, Farben (seit 2.2-beta2)
    def _art(self):
        return (kv.profil_stand(self.bereich.profil)["geraet"] or {}).get("art") or "kobo"

    def _schriften_fuellen(self):
        """Klappliste Schrift: Standard, Familien (mit der Schrift, die KOReader dafür nimmt), Schriften des
        Profils. Die Werte sind Pfade auf dem Gerät, wie Bookends sie speichert."""
        if not self.gebaut():
            return
        zuordnung = (kks.lesen(self.ko) or {}).get("cre_font_family_fonts") or {} if self.info else {}
        alt = self.schrift.blockSignals(True)
        self.schrift.clear()
        self.schrift.addItem(_("Default"), None)
        fam = dict(kpl.SCHRIFT_FAMILIEN)
        for wert, name in self._schriften:
            if wert.startswith("@family:"):
                k = wert.split(":", 1)[1]
                name = _(fam[k]) + (f" ({zuordnung[k]})" if isinstance(zuordnung, dict) and zuordnung.get(k) else "")
            self.schrift.addItem(name, wert)
        self.schrift.blockSignals(alt)

    def _schrift_zeigen(self, wert):
        if wert is None:
            self.schrift.setCurrentIndex(0)
            return
        i = self.schrift.findData(wert)
        if i < 0:                                         # Schrift nicht im Profil (anderes Gerät): trotzdem zeigen
            self.schrift.addItem(wert.rsplit("/", 1)[-1] + " ⚠", wert)
            i = self.schrift.count() - 1
        self.schrift.setCurrentIndex(i)

    def _zeilenfeld(self, feld):
        if not self._zeile or self.daten is None:
            return None
        return copy.deepcopy(kpl.zeilenwert(self.daten, self._zeile[0], feld, self._zeile[1]))

    def _zeilenfeld_setzen(self, feld, wert):
        if self._laden or not self._zeile or self.daten is None:
            return
        kpl.zeilenwert_setzen(self.daten, self._zeile[0], feld, self._zeile[1], wert)
        self._geaendert()

    def _balkenfeld(self, feld):
        if self.daten is None:
            return None
        return copy.deepcopy(kpl.balken(self.daten, self.balken_nr).get(feld))

    def _balkenfeld_setzen(self, feld, wert):
        if self._laden or self.daten is None:
            return
        kpl.balken_aendern(self.daten, self.balken_nr, **{feld: wert})
        self._geaendert()

    def _farben_geaendert(self):
        if self._laden or self.daten is None:
            return
        for k, __, __ in kpl.TEXTFARBEN:
            w = self.farb_felder[k].wert()
            if w is None:
                self.daten.pop(k, None)
            else:
                self.daten[k] = w
        kpl.hintergrund_setzen(self.daten, self.farb_felder["bg_top"].wert(), self.farb_felder["bg_bottom"].wert())
        self._geaendert()

    def format_einfuegen(self, tag):
        """[b]/[i]/[u] bzw. [c=#…] um die Auswahl im zuletzt benutzten Textfeld (ohne Auswahl: leeres Paar)."""
        if self.daten is None or not self.gebaut():
            return
        t = self.texte.get(self._fokus_pos) or self.texte["tc"]
        farbe = None
        if tag == "c":
            if self.nur_grau():                           # Schwarzweiß-Reader: Grauton in % Schwarz (seit 2.2)
                farbe = wfa.grau_waehlen(self.app)
                if not farbe:
                    return
            else:
                erg = QColorDialog.getColor(QColor("#404040"), self.app, _("Colour"))
                if not erg.isValid():
                    return
                farbe = erg.name().upper()
        c = t.textCursor()
        neu, cur = kpl.format_einfuegen(t.toPlainText(), c.selectionStart(), c.selectionEnd(), tag, farbe)
        t.setPlainText(neu)                               # textChanged übernimmt den Text
        c = t.textCursor()
        c.setPosition(cur)
        t.setTextCursor(c)
        t.setFocus()

    # -- Bedingungen (seit 2.2-beta3; Logik in preview/bookends_conditions.py)
    def _beispiele_fuellen(self):
        if not self.gebaut():
            return
        m = self.beispiel_menue
        m.clear()
        liste = bc.beispiele(self.info["ordner"]) if self.info else []
        for beschreibung, ausdruck in liste:
            a = m.addAction(beschreibung, lambda t=ausdruck: self._einfuegen(t))
            a.setToolTip(ausdruck)
        m.setToolTipsVisible(True)
        self.beispiel_knopf.setEnabled(bool(liste))

    def _bed_bloecke(self):
        return bc.alle(bc.bloecke(self._zeilentext()) or [])

    def _bed_zeigen(self):
        if not self.gebaut():
            return
        b = self.bed_baum
        b.clear()
        text = self._zeilentext()
        liste = bc.bloecke(text)
        namen = {f: beschr for f, __, __, beschr in self._felder}
        eltern = {}
        for n, (blk, tiefe) in enumerate(bc.alle(liste or [])):
            dann, sonst = blk.dann_text(text), blk.sonst_text(text)
            it = QTreeWidgetItem([bc.lesbar(blk.ausdruck, namen), dann + (f"  |  {sonst}" if sonst is not None else "")])
            it.setToolTip(0, f"[if:{blk.ausdruck}]")
            it.setToolTip(1, text[blk.anfang:blk.ende])
            it.setData(0, Qt.UserRole, n)
            vater = next((eltern[id(v)] for v, __ in bc.alle(liste) if blk in v.kinder), None)
            (vater.addChild(it) if vater else b.addTopLevelItem(it))
            eltern[id(blk)] = it
        b.expandAll()
        if liste is None and self._zeile:
            b.addTopLevelItem(QTreeWidgetItem([_("[if:…] and [/if] do not match in this line."), ""]))
        if self._zeile and liste:                 # Block an der Schreibmarke wählen
            t = self.texte[self._zeile[0]]
            blk = bc.block_an(text, t.textCursor().positionInBlock())
            if blk is not None:
                n = next((i for i, (x, __) in enumerate(bc.alle(liste)) if x.anfang == blk.anfang), None)
                waehlen(b, n)
        an = bool(self._zeile) and self.daten is not None
        self.bed_baum.setEnabled(an)
        self.bed_knoepfe[0].setEnabled(an and liste is not None)
        for k in self.bed_knoepfe[1:]:
            k.setEnabled(an and bool(liste))

    def _bedingung_fragen(self, ausdruck="", dann="", sonst=None, neu=True):
        """Fenster öffnen; (ausdruck, dann, sonst) oder None (Tests ersetzen diese Methode)."""
        f = wbd.BedingungFenster(self.app, self._felder, ausdruck, dann, sonst, self.symbolfamilie(), neu)
        return f.ergebnis() if f.exec() else None

    def _zeile_text_setzen(self, neu, cursor=None):
        pos, nr = self._zeile
        z = kpl.zeilen(self.daten, pos)
        z[nr - 1] = neu
        kpl.zeilen_setzen(self.daten, pos, z)
        t = self.texte[pos]
        self._laden = True
        try:
            t.setPlainText("\n".join(z))
            c = t.textCursor()
            c.movePosition(QTextCursor.Start)
            c.movePosition(QTextCursor.NextBlock, QTextCursor.MoveAnchor, nr - 1)
            c.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, min(cursor or 0, len(neu)))
            t.setTextCursor(c)
        finally:
            self._laden = False
        self._hoehe(t, len(z))
        self._schema_fuellen()
        self._zeile_zeigen()
        self._geaendert()

    def bedingung_neu(self):
        """Neue Bedingung an der Schreibmarke; gewählter Text der Zeile wird der Dann-Text."""
        if self.daten is None or not self.gebaut():
            return
        if not self._zeile:
            self.app.status.set(_("Click into a line first."))
            return
        t = self.texte[self._zeile[0]]
        c = t.textCursor()
        text = self._zeilentext()
        start = c.block().position()
        a, e = c.selectionStart() - start, c.selectionEnd() - start
        if not (0 <= a <= e <= len(text)):
            a = e = max(0, min(c.positionInBlock(), len(text)))
        erg = self._bedingung_fragen(dann=text[a:e])
        if not erg:
            return
        block = bc.block_text(*erg)
        self._zeile_text_setzen(text[:a] + block + text[e:], a + len(block))

    def _bed_gewaehlt(self):
        n = gewaehlt_id(self.bed_baum)
        bl = self._bed_bloecke()
        return bl[n][0] if n is not None and 0 <= n < len(bl) else None

    def bedingung_bearbeiten(self):
        blk = self._bed_gewaehlt()
        if blk is None or self.daten is None:
            return
        text = self._zeilentext()
        erg = self._bedingung_fragen(ausdruck=blk.ausdruck, dann=blk.dann_text(text), sonst=blk.sonst_text(text), neu=False)
        if not erg:
            return
        neu = bc.block_text(*erg)
        self._zeile_text_setzen(bc.ersetzen(text, blk, neu), blk.anfang)

    def bedingung_aufloesen(self):
        blk = self._bed_gewaehlt()
        if blk is None or self.daten is None:
            return
        self._zeile_text_setzen(bc.aufloesen(self._zeilentext(), blk), blk.anfang)

    def _versatz_zurueck(self):
        self._laden = True
        for sp in self.versatz.values():
            sp.setValue(0)
        self._laden = False
        self._zeilenwerte_uebernehmen()

    def _rand_geaendert(self, pos):
        if self._laden or self.daten is None:
            return
        for (p, feld), f in self.rand.items():
            if p == pos:
                kpl.positionswert_setzen(self.daten, pos, feld, f.value() or None)
        self._geaendert()

    def _allgemein_geaendert(self):
        if self._laden or self.daten is None:
            return
        for schl, f in self.allg.items():
            try:
                kpl.allgemein_setzen(self.daten, schl, zahl_oder_leer(f.text()))
            except ValueError:
                return
        k = next((w for w, r in self.kuerzen.items() if r.isChecked()), "center")
        kpl.allgemein_setzen(self.daten, "truncation_priority", None if k == "center" and
                             kpl.allgemein(self.gespeichert or {}, "truncation_priority") is None else k)
        self._geaendert()

    def _kopf_geaendert(self):
        if self._laden or self.daten is None:
            return
        for schl, f in (("name", self.name_feld), ("description", self.beschr_feld)):
            w = f.text().strip()
            if w:
                self.daten[schl] = w
            else:
                self.daten.pop(schl, None)
        self._geaendert(bild=False)

    def _geaendert(self, bild=True):
        if self._laden:
            return
        self.stand_zeigen()
        if bild:
            self._planen(PAUSE_BOOKENDS, self.ins_bild)

    # ------------------------------------------------------------------ Werkbank
    def in_kopie(self, ko):
        """Vor dem Start der Werkbank: Entwurf in die Wegwerf-Kopie (Bookends lädt beim Start die aktive Vorlage)."""
        if self.daten is None or not self.datei:
            return
        kpl.vorlage_schreiben(ko, self.datei, kpl.vorlage_fuer_werkbank(self.daten, self.bereich.profil, self._art()))
        kpl.bookends_setzen(ko, an=self.an, aktiv=self.datei)

    def ins_bild(self):
        """Entwurf in die laufende Werkbank: Vorlage schreiben, übernehmen lassen, neues Bild."""
        wb = self.bereich.werkbank
        if self.daten is None or not self.datei:
            return
        if self.bereich.modus() != "lesen":
            if self.bereich.unterseite() == self.plugin:  # nur von der eigenen Seite aus die Ansicht wechseln
                self.bereich.modus_setzen("lesen")        # startet neu, in_kopie() bringt den Entwurf mit
            return
        if not (wb and wb.laeuft() and wb.bereit):
            return                                        # beim nächsten Start über in_kopie()
        kpl.vorlage_schreiben(wb.ko, self.datei, kpl.vorlage_fuer_werkbank(self.daten, self.bereich.profil, self._art()))
        wb.bookends_an(self.an)
        wb.bookends(self.datei)
        wb.bild()
        self.bereich._takt_planen()

    def beim_zeigen(self):
        if self.daten is None:
            self.neu_laden()
        if self.bereich.modus() != "lesen":
            self.bereich.modus_setzen("lesen")

    # ------------------------------------------------------------------ Vorlagen
    def _wahl_gewechselt(self):
        datei = self._namen.get(self.wahl.currentText())
        if datei == self.datei or datei is None:
            return
        if not self._verwerfen_erlaubt():
            self._formular_fuellen()
            return
        self.aktiv_neu = None
        self.an = bool(self.stand_profil["an"])
        self._vorlage_zeigen(datei)
        self.ins_bild()

    def vorlage_waehlen(self, name):
        """Vorlage über ihren Anzeigenamen wählen (Tests)."""
        if self.gebaut():
            self.wahl.setCurrentText(name)
        self._wahl_gewechselt()

    def _verwerfen_erlaubt(self):
        if not self.ungespeichert():
            return True
        a = dialogs.frage3(self.app, "Bookends", _("The preset \"{name}\" has unsaved changes. Save them in the "
                                                   "profile?").format(name=self._anzeige(self.datei)))
        if a is None:
            return False
        if a:
            self.speichern()
        return True

    def neu(self, vorlage=None):
        if not self.info or not self._verwerfen_erlaubt():
            return
        name = dialogs.eingabe(self.app, _("New preset"), _("Name of the new preset:"),
                               _("{name} (copy)").format(name=vorlage["name"]) if (vorlage or {}).get("name") else "")
        if not name or not name.strip():
            return
        daten = copy.deepcopy(vorlage) if vorlage else kpl.leere_vorlage(name.strip())
        daten["name"] = name.strip()
        datei = kpl.dateiname(self.ko, name.strip())
        self._vorlage_zeigen(datei, daten)
        self.stand_zeigen()
        self.ins_bild()

    def duplizieren(self):
        if self.daten is not None:
            self.neu(self.daten)

    def loeschen(self):
        if not self.datei:
            return
        if self.gespeichert is None:                      # nur Entwurf: einfach weg
            self.datei = self.daten = None
            self.neu_laden()
            self.ins_bild()
            return
        if not dialogs.frage(self.app, "Bookends", _("Delete the preset \"{name}\" from the profile?").format(
                name=self._anzeige(self.datei))):
            return
        try:
            (kpl.vorlagen_ordner(self.ko) / self.datei).unlink()
        except OSError as e:
            self.app.status.set(str(e))
            return
        if self.stand_profil["aktiv"] == self.datei:
            rest = kpl.vorlagen(self.ko)
            kpl.einstellungen_schreiben(kpl.bookends_datei(self.ko), {
                "active_preset_filename": rest[0]["datei"] if rest else None,
                "manual_active_preset_filename": rest[0]["datei"] if rest else None})
        kpl._profil_geaendert(self.bereich.profil, "bookends")
        self.app.status.set(_("Preset deleted from the profile."))
        self.datei = self.daten = None
        self.neu_laden()
        self.bereich.werkbank_starten(still=True)

    def aktiv_machen(self):
        if self.datei:
            self.aktiv_neu = self.datei
            self._aktiv_zeigen()
            self.stand_zeigen()

    # ------------------------------------------------------------------ Speichern
    def speichern(self):
        if self.daten is None or not self.datei:
            return False
        kpl.vorlage_schreiben(self.ko, self.datei, self.daten)
        kpl.bookends_setzen(self.ko, an=self.an, aktiv=self.aktiv_neu)
        kpl._profil_geaendert(self.bereich.profil, "bookends")
        self.app.status.set(_("Bookends preset \"{name}\" saved in the profile.").format(name=self._anzeige(self.datei)))
        self.neu_laden(self.datei)
        return True

    def verwerfen(self):
        if self.ungespeichert() and not self.verwerfen_ok():
            return
        datei = self.datei if self.gespeichert is not None else None
        self.datei = self.daten = None
        self.neu_laden(datei)
        self.ins_bild()
