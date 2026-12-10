# -*- coding: utf-8 -*-
"""
info_panel.py - Infopanel neben der Bibliothek (Qt, seit 3.0-alpha1). Was es zeigt und wie Vorlagen gefüllt werden:
core/info_panel.py.

  InfoPanel(app, konfig=None)   QScrollArea; zeigen([buch, …]): kein Buch = Hinweis, eins = die Blöcke, mehrere =
                                Anzahl und „Gemeinsam bearbeiten …“ (Massenbearbeitung). konfig: Funktion, die die
                                Konfiguration liefert (Vorschau im Einstellungsdialog), sonst die Einstellung.
                                Ist das Cover der erste Block, steht es über einem Teiler ("infopanel_cover", Vorgabe
                                = Höhe des Blocks) und wächst mit ihm (und mit der Breite); der Rest scrollt darunter.
                                Genauso der Klappentext als letzter Block: unter einem Teiler ("infopanel_klappentext"),
                                scrollt für sich. In der Vorschau (konfig gesetzt) ohne Teiler.
                                Bearbeiten (seit dev4, nicht in der Vorschau): Knopf oben rechts oder Doppelklick
                                klappt das Panel an Ort und Stelle auf ein Formular um - je ein Feld für die
                                Platzhalter der Vorlage (ip.bearbeitbare_felder). Tippen schreibt den Entwurf
                                (b.meta_entwurf) wie im Bereich Metadaten; Übernehmen (Enter) geht über
                                MetadatenBereich.uebernehmen, Abbrechen (Esc) stellt den Entwurf von vorher wieder her.
  InfoPanelEditor(app)          Einstellungsseite: Blöcke an/aus, ziehen, hinzufügen, entfernen; Vorlage mit
                                Platzhalter-Menü, Schrift, Ausrichtung, Farbe; Vorschau mit dem gewählten Buch.
"""
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea,
                               QSpinBox, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from bookbench.core import info_panel as ip
from bookbench.core import markers as km
from bookbench.core import metadata as kme
from bookbench.i18n import _, ngettext
from bookbench.ui import cover_view
from bookbench.ui import markers as mk
from bookbench.ui import theme


class _Cover(QLabel):
    def __init__(self, panel, b, hoehe):
        super().__init__()
        self.panel, self.b = panel, b
        pm = cover_view.bild(b, hoehe)
        if pm is not None:
            self.setPixmap(pm)
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip(_("Click: show large"))
        else:
            self.setText(_("No cover"))
            self.setProperty("rolle", "hinweis")
        self.setAlignment(Qt.AlignHCenter)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.pixmap() is not None and not self.pixmap().isNull():
            cover_view.gross(self.panel.window(), self.b)


class _CoverFlaeche(QWidget):
    """Cover oben im Panel: füllt die Fläche über dem Teiler (Seitenverhältnis bleibt), Klick = groß."""
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.b = None
        self._pm = None
        self.setMinimumHeight(60)
        self.setCursor(Qt.PointingHandCursor)

    def setzen(self, b):
        self.b = b
        self._pm = cover_view.bild(b) if b is not None else None
        self.setToolTip(_("Click: show large. Drag the divider below to make the cover bigger or smaller.")
                        if self._pm is not None else "")
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        r = self.rect().adjusted(10, 8, -10, -4)
        if self._pm is None or self._pm.isNull():
            p.setPen(self.palette().color(self.foregroundRole()))
            p.drawText(r, Qt.AlignCenter, _("No cover"))
            return
        pm = self._pm.scaled(r.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap(QRect(r.x() + (r.width() - pm.width()) // 2, r.y(), pm.width(), pm.height()), pm)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self._pm is not None:
            cover_view.gross(self.panel.window(), self.b)


class _Rollbereich(QScrollArea):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel

    def mouseDoubleClickEvent(self, ev):
        self.panel.mouseDoubleClickEvent(ev)


class InfoPanel(QWidget):
    def __init__(self, app, konfig=None):
        super().__init__()
        self.app = app
        self._konfig = konfig
        self.buecher = []
        self.bearbeiten = False                            # Formular statt Anzeige (nur ein Buch)
        self.felder = {}                                   # Metadatenfeld -> Eingabe (im Bearbeiten-Modus)
        self._eigen = False                                # gerade selbst buch_geaendert ausgelöst
        self._vorher = None                                # Entwurf beim Umschalten (für Abbrechen)
        self.knopf_bearbeiten = None
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        self.rollen = _Rollbereich(self)
        self.rollen.setWidgetResizable(True)
        self.rollen.setFrameShape(QFrame.NoFrame)
        self.rollen.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(160)
        self.cover_oben = None
        self.teiler = self.teiler_kt = self.kt_unten = None
        if konfig is None:
            from bookbench.ui.panes import Teiler
            self.teiler = Teiler(app, "infopanel_cover", self._cover_hoehe, ausrichtung=Qt.Vertical, minimum=80)
            self.cover_oben = _CoverFlaeche(self)
            self.teiler.addWidget(self.cover_oben)
            self.teiler_kt = Teiler(app, "infopanel_klappentext", self._kt_hoehe, fest="rechts",
                                    ausrichtung=Qt.Vertical, minimum=60, rest=80)
            self.teiler_kt.addWidget(self.rollen)
            self.kt_unten = QScrollArea()
            self.kt_unten.setWidgetResizable(True)
            self.kt_unten.setFrameShape(QFrame.NoFrame)
            self.kt_unten.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.kt_text = QLabel()
            self.kt_text.setWordWrap(True)
            self.kt_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.kt_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            self.kt_text.setContentsMargins(10, 6, 10, 8)
            self.kt_text.setToolTip(_("Drag the divider above to give the blurb more or less room."))
            self.kt_unten.setWidget(self.kt_text)
            self.teiler_kt.addWidget(self.kt_unten)
            self.teiler_kt.setStretchFactor(0, 1)
            self.teiler.addWidget(self.teiler_kt)
            self.teiler.setStretchFactor(1, 1)
            aussen.addWidget(self.teiler)
        else:
            aussen.addWidget(self.rollen)
        self._innen = None
        self._neu_aufbauen()

    def setFrameShape(self, form):                         # Vorschau im Einstellungsdialog: mit Rahmen
        self.rollen.setFrameShape(form)

    def viewport(self):
        return self.rollen.viewport()

    def widget(self):
        return self.rollen.widget()

    def _cover_hoehe(self):
        block = self._cover_block()
        return (block or {}).get("hoehe", 260)

    def _kt_hoehe(self):
        block = self._kt_block()
        if block and block.get("zeilen"):
            return block["zeilen"] * self.fontMetrics().lineSpacing() + 16
        return 220

    def _kt_block(self):
        """Klappentext-Block, wenn er der letzte eingeschaltete Block ist (dann sitzt er unter dem Teiler)."""
        letzter = next((x for x in reversed(self.konfig()["bloecke"]) if x.get("an", True)), None)
        return letzter if letzter and letzter["art"] == "klappentext" else None

    def _cover_block(self):
        """Cover-Block, wenn er der erste eingeschaltete Block ist (dann sitzt er über dem Teiler)."""
        erster = next((x for x in self.konfig()["bloecke"] if x.get("an", True)), None)
        return erster if erster and erster["art"] == "cover" else None

    def konfig(self):
        return self._konfig() if self._konfig else ip.konfig(self.app.e)

    def zeigen(self, buecher):
        neu = [b for b in (buecher or []) if b is not None]
        if self.bearbeiten and (len(neu) != 1 or neu[0] is not self.buecher[0]):
            self.bearbeiten = False                        # anderes Buch: der Entwurf bleibt (roter Punkt)
        self.buecher = neu
        self._neu_aufbauen()

    def aktualisieren(self, b=None):
        """Neu zeichnen (b: nur, wenn dieses Buch gezeigt wird). Im Bearbeiten-Modus nur die Werte nachziehen."""
        if b is not None and not any(x is b for x in self.buecher):
            return
        if self.bearbeiten:
            if not self._eigen:
                self._felder_fuellen(nur_ohne_fokus=True)
            return
        self._neu_aufbauen()

    # ---------------------------------------------------------------- Bearbeiten
    def bearbeitbar(self):
        """Felder, die das Panel für das gezeigte Buch bearbeiten kann (leer: kein Bearbeiten-Knopf)."""
        if self._konfig is not None or len(self.buecher) != 1 or self.buecher[0].fehler:
            return []
        return ip.bearbeitbare_felder(self.konfig(), self.app.e)

    def bearbeiten_an(self):
        if not self.bearbeitbar():
            return
        b = self.buecher[0]
        self._vorher = dict(b.meta_entwurf) if b.meta_entwurf else None
        self.bearbeiten = True
        self._neu_aufbauen()
        erstes = next(iter(self.felder.values()), None)
        if erstes is not None:
            erstes.setFocus()
            if isinstance(erstes, QLineEdit):
                erstes.selectAll()

    def _werte(self):
        b = self.buecher[0]
        w = km.meta_aktuell(b)
        for f, ein in self.felder.items():
            w[f] = kme._norm(ein.text())
        return w

    def _getippt(self):
        if not self.bearbeiten or getattr(self, "_laden", False):
            return
        b = self.buecher[0]
        werte = self._werte()
        basis = km.meta_basis(b)
        gleich = all(kme._norm(werte.get(f, "")) == kme._norm(basis.get(f, "")) for f in set(werte) | set(basis))
        b.meta_entwurf = None if gleich else werte
        self._eigen = True
        try:
            self.app.buch_geaendert(b)
        finally:
            self._eigen = False

    def uebernehmen(self):
        if not self.bearbeiten:
            return
        b = self.buecher[0]
        werte = self._werte()
        self.bearbeiten = False
        self.app.metadaten.uebernehmen(b, werte=werte, mit_klappentext=False)
        self._neu_aufbauen()

    def abbrechen(self):
        if not self.bearbeiten:
            return
        b = self.buecher[0]
        self.bearbeiten = False
        b.meta_entwurf = self._vorher
        self.app.buch_geaendert(b)
        self._neu_aufbauen()

    def alle_metadaten(self):
        b = self.buecher[0] if self.buecher else None
        if self.bearbeiten:                                # Entwurf bleibt, der Bereich Metadaten zeigt ihn
            self.bearbeiten = False
            self._neu_aufbauen()
        self.app.bereich_zeigen("metadaten")
        if b is not None:
            self.app.metadaten.auswaehlen(b)

    def keyPressEvent(self, ev):
        if self.bearbeiten and ev.key() == Qt.Key_Escape:
            self.abbrechen()
            return
        super().keyPressEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        if not self.bearbeiten and ev.button() == Qt.LeftButton:
            self.bearbeiten_an()
            return
        super().mouseDoubleClickEvent(ev)

    def _felder_fuellen(self, nur_ohne_fokus=False):
        if not self.felder:
            return
        werte = km.meta_aktuell(self.buecher[0])
        self._laden = True
        try:
            for f, ein in self.felder.items():
                if nur_ohne_fokus and (ein.hasFocus() or (hasattr(ein, "lineEdit") and ein.lineEdit().hasFocus())):
                    continue
                if ein.text() != (werte.get(f) or ""):
                    ein.setText(werte.get(f) or "")
        finally:
            self._laden = False

    def _formular(self, lay, b):
        from bookbench.ui.area_metadata import _Nummer
        self.felder = {}
        felder = self.bearbeitbar()
        kopf = QLabel(_("Edit"))
        f = kopf.font()
        f.setBold(True)
        kopf.setFont(f)
        lay.addWidget(kopf)
        nummer_zeile = None
        for feld in felder:
            if feld in ("nummer", "nummer_bis"):
                ein = _Nummer()
                ein.setMaximumWidth(90)
                if nummer_zeile is None:
                    nummer_zeile = QHBoxLayout()
                    nummer_zeile.setSpacing(6)
                    lay.addLayout(nummer_zeile)
                lab = QLabel(km.meta_name(feld, self.app.e) + ":" if feld == "nummer" else _("to"))
                nummer_zeile.addWidget(lab)
                nummer_zeile.addWidget(ein)
                if feld == "nummer_bis" or "nummer_bis" not in felder:
                    nummer_zeile.addStretch(1)
            else:
                lab = QLabel(km.meta_name(feld, self.app.e) + ":")
                lab.setProperty("rolle", "hinweis")
                lay.addWidget(lab)
                ein = QLineEdit()
                lay.addWidget(ein)
            ein.textEdited.connect(lambda *a: self._getippt())
            ein.returnPressed.connect(self.uebernehmen)
            self.felder[feld] = ein
        self._felder_fuellen()
        knoepfe = QHBoxLayout()
        ok = QPushButton(_("Apply"))
        ok.setToolTip(_("Apply the changes (Enter); saved with Ctrl+S"))
        ok.setDefault(True)
        ok.clicked.connect(self.uebernehmen)
        weg = QPushButton(_("Cancel"))
        weg.setToolTip(_("Back to the state before editing (Esc)"))
        weg.clicked.connect(self.abbrechen)
        knoepfe.addWidget(ok)
        knoepfe.addWidget(weg)
        knoepfe.addStretch(1)
        lay.addSpacing(6)
        lay.addLayout(knoepfe)
        link = QLabel(f'<a href="#">{_("All metadata …")}</a>')
        link.setToolTip(_("Open the book in the Metadata area: all fields, cover, blurb, look up"))
        link.linkActivated.connect(lambda *a: self.alle_metadaten())
        lay.addWidget(link)

    # ---------------------------------------------------------------- Aufbau
    def _neu_aufbauen(self):
        innen = QWidget()
        lay = QVBoxLayout(innen)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        self.zeilen = []                                   # sichtbare Textzeilen (für Tests)
        if not self.buecher:
            lay.addWidget(self._hinweis(_("No book selected.")))
        elif len(self.buecher) > 1:
            n = len(self.buecher)
            t = QLabel(ngettext("{n} book selected", "{n} books selected", n).format(n=n))
            f = t.font()
            f.setPointSizeF(f.pointSizeF() + 3)
            f.setBold(True)
            t.setFont(f)
            lay.addWidget(t)
            k = QPushButton(_("Edit together …"))
            k.setToolTip(_("Edit the metadata of all selected books at once"))
            k.clicked.connect(lambda: self.app.metadaten_mehrere(list(self.buecher)))
            lay.addWidget(k, 0, Qt.AlignLeft)
        elif self.bearbeiten:
            self._formular(lay, self.buecher[0])
        else:
            self._buch(lay, self.buecher[0])
        lay.addStretch(1)
        self._innen = innen
        self.rollen.setWidget(innen)
        if self.cover_oben is not None:
            oben = len(self.buecher) == 1 and self._cover_block() is not None
            self.cover_oben.setzen(self.buecher[0] if oben else None)
            self.cover_oben.setVisible(oben)
            text = ip.klappentext(self.buecher[0]) if len(self.buecher) == 1 and self._kt_block() else ""
            self.kt_text.setText(text)
            self.kt_unten.setVisible(bool(text))

    def _hinweis(self, text):
        lab = QLabel(text)
        lab.setProperty("rolle", "hinweis")
        lab.setWordWrap(True)
        return lab

    def _buch(self, lay, b):
        k = self.konfig()
        w = ip.werte(b, self.app.e)
        self.knopf_bearbeiten = None
        if self.bearbeitbar():
            kopf = QHBoxLayout()
            kopf.addStretch(1)
            knopf = QToolButton()
            knopf.setText(_("Edit"))
            knopf.setAutoRaise(True)
            knopf.setToolTip(_("Edit the fields shown here (also: double-click on the panel)"))
            knopf.clicked.connect(self.bearbeiten_an)
            kopf.addWidget(knopf)
            lay.addLayout(kopf)
            self.knopf_bearbeiten = knopf
        for block in k["bloecke"]:
            if not block.get("an", True):
                continue
            art = block["art"]
            if art == "cover":
                if self.cover_oben is not None and block is self._cover_block_in(k):
                    continue                               # steht oben über dem Teiler
                lay.addWidget(_Cover(self, b, block["hoehe"]))
            elif art == "zeile":
                text = ip.fuellen(block["vorlage"], w)
                if ip.leer(text):
                    continue
                lay.addWidget(self._zeile(text, block))
            elif art == "klappentext":
                if self.kt_unten is not None and block is self._kt_block_in(k):
                    continue                               # steht unten unter dem Teiler
                text = ip.klappentext(b)
                if not text:
                    continue
                lab = QLabel(text)
                lab.setWordWrap(True)
                lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
                if block["zeilen"]:
                    lab.setMaximumHeight(lab.fontMetrics().lineSpacing() * block["zeilen"] + 4)
                    lab.setToolTip(text if len(text) < 2000 else text[:2000] + " …")
                lay.addWidget(lab)
            elif art == "marken":
                marken = km.bibliothek(b, self.app.e)
                if not marken:
                    continue
                zeile = QHBoxLayout()
                zeile.setSpacing(2)
                for kennung, meldung in marken:
                    lab = QLabel()
                    lab.setPixmap(mk.bild(kennung))
                    lab.setToolTip(str(meldung))
                    zeile.addWidget(lab)
                zeile.addStretch(1)
                lay.addLayout(zeile)
            elif art == "trenner":
                linie = QFrame()
                linie.setFrameShape(QFrame.HLine)
                linie.setFrameShadow(QFrame.Sunken)
                lay.addWidget(linie)

    @staticmethod
    def _kt_block_in(k):
        letzter = next((x for x in reversed(k["bloecke"]) if x.get("an", True)), None)
        return letzter if letzter and letzter["art"] == "klappentext" else None

    @staticmethod
    def _cover_block_in(k):
        erster = next((x for x in k["bloecke"] if x.get("an", True)), None)
        return erster if erster and erster["art"] == "cover" else None

    def _zeile(self, text, block):
        lab = QLabel(ip.als_html(text))
        lab.setTextFormat(Qt.RichText)
        lab.setWordWrap(True)                              # nicht markierbar: Doppelklick schaltet aufs Bearbeiten
        f = QFont(lab.font())
        f.setPointSizeF(max(5.0, f.pointSizeF() + block["groesse"]))
        f.setBold(block["fett"])
        f.setItalic(block["kursiv"])
        lab.setFont(f)
        lab.setAlignment({"center": Qt.AlignHCenter, "right": Qt.AlignRight}.get(block["ausrichtung"], Qt.AlignLeft))
        if block["farbe"] != "normal":
            lab.setStyleSheet(f"color: {theme.farben()[block['farbe']]};")
        self.zeilen.append(text)
        return lab


# ================================================================ Einstellungsseite
SEITE = {"zeile": 1, "cover": 2, "klappentext": 3, "marken": 4, "trenner": 5}     # Seiten im Stapel des Editors


def _beschreibung(block):
    name = _(ip.ART_NAMEN[block["art"]])
    if block["art"] == "zeile":
        return block["vorlage"] or _("(empty line)")
    return name


class InfoPanelEditor(QWidget):
    geaendert = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        k = ip.konfig(app.e)
        self.bloecke = {}                                  # Nummer -> Block
        self._naechste = 0
        self._still = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        links = QVBoxLayout()
        self.an = QCheckBox(_("Show the info panel next to the library"))
        self.an.setChecked(k["an"])
        self.an.toggled.connect(self._vorschau)
        links.addWidget(self.an)
        kopf = QLabel(_("Blocks (top to bottom; drag to sort, tick to show):"))
        kopf.setWordWrap(True)
        links.addWidget(kopf)
        self.liste = QListWidget()
        self.liste.setDragDropMode(QAbstractItemView.InternalMove)
        self.liste.setMinimumHeight(180)
        self.liste.currentRowChanged.connect(self._gewaehlt)
        self.liste.itemChanged.connect(self._haken)
        self.liste.model().rowsMoved.connect(lambda *a: self._vorschau())
        links.addWidget(self.liste)
        knoepfe = QHBoxLayout()
        neu = QToolButton()
        neu.setText(_("Add"))
        neu.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(neu)
        for art in ip.ARTEN:
            m.addAction(_(ip.ART_NAMEN[art]), lambda a=art: self.hinzufuegen(a))
        neu.setMenu(m)
        knoepfe.addWidget(neu)
        self.weg = QPushButton(_("Remove"))
        self.weg.clicked.connect(self.entfernen)
        knoepfe.addWidget(self.weg)
        std = QPushButton(_("Default"))
        std.setToolTip(_("Back to the blocks Bookbench comes with"))
        std.clicked.connect(self.zuruecksetzen)
        knoepfe.addWidget(std)
        knoepfe.addStretch(1)
        links.addLayout(knoepfe)

        self.stapel = QStackedWidget()
        self.stapel.addWidget(self._hinweis_seite(_("Choose a block to change it.")))
        self.stapel.addWidget(self._zeile_seite())
        self.stapel.addWidget(self._cover_seite())
        self.stapel.addWidget(self._klappentext_seite())
        self.stapel.addWidget(self._hinweis_seite(_("Shows the status symbols of the book as in the status column; "
                                                    "hover over one for the message.")))
        self.stapel.addWidget(self._hinweis_seite(_("A horizontal line.")))
        links.addWidget(self.stapel)
        lay.addLayout(links, 3)

        rechts = QVBoxLayout()
        rechts.addWidget(QLabel(_("Preview:")))
        self.vorschau = InfoPanel(app, konfig=self.konfig)
        self.vorschau.setFrameShape(QFrame.StyledPanel)
        self.vorschau.setMinimumWidth(210)
        rechts.addWidget(self.vorschau, 1)
        lay.addLayout(rechts, 2)
        self._fuellen(k["bloecke"])

    # ---------------------------------------------------------------- Seiten
    def _hinweis_seite(self, text):
        w = QLabel(text)
        w.setWordWrap(True)
        w.setProperty("rolle", "hinweis")
        w.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        return w

    def _zeile_seite(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 6, 0, 0)
        zeile = QHBoxLayout()
        self.vorlage = QLineEdit()
        self.vorlage.setPlaceholderText("%title")
        self.vorlage.textChanged.connect(lambda t: self._setzen("vorlage", t))
        zeile.addWidget(self.vorlage, 1)
        einf = QToolButton()
        einf.setText(_("Insert"))
        einf.setPopupMode(QToolButton.InstantPopup)
        self.einfuegen_menue = QMenu(einf)
        self.einfuegen_menue.aboutToShow.connect(self._einfuegen_fuellen)
        einf.setMenu(self.einfuegen_menue)
        zeile.addWidget(einf)
        f.addRow(_("Template:"), zeile)
        hilfe = QLabel(_("Placeholders as in Bookends (%title, %author …), own fields as %#name. [if:series]…[/if] "
                         "only shows its part when the field is not empty, [else] for the other case, \"not\" turns it "
                         "round ([if:not subtitle]). [b]…[/b] bold, [i]…[/i] italic. An empty line is left out."))
        hilfe.setWordWrap(True)
        hilfe.setProperty("rolle", "hinweis")
        f.addRow("", hilfe)
        self.groesse = QSpinBox()
        self.groesse.setRange(-4, 16)
        self.groesse.setPrefix("+ ")
        self.groesse.setSuffix(" pt")
        self.groesse.valueChanged.connect(lambda v: (self.groesse.setPrefix("+ " if v >= 0 else ""),
                                                     self._setzen("groesse", v)))
        f.addRow(_("Size:"), self.groesse)
        stil = QHBoxLayout()
        self.fett = QCheckBox(_("Bold"))
        self.fett.toggled.connect(lambda an: self._setzen("fett", an))
        self.kursiv = QCheckBox(_("Italic"))
        self.kursiv.toggled.connect(lambda an: self._setzen("kursiv", an))
        stil.addWidget(self.fett)
        stil.addWidget(self.kursiv)
        stil.addStretch(1)
        f.addRow(_("Style:"), stil)
        self.ausrichtung = QComboBox()
        for k, t in ip.AUSRICHTUNGEN:
            self.ausrichtung.addItem(_(t), k)
        self.ausrichtung.currentIndexChanged.connect(lambda i: self._setzen("ausrichtung", self.ausrichtung.itemData(i)))
        f.addRow(_("Alignment:"), self.ausrichtung)
        self.farbe = QComboBox()
        for k, t in ip.FARBEN:
            self.farbe.addItem(_(t), k)
        self.farbe.currentIndexChanged.connect(lambda i: self._setzen("farbe", self.farbe.itemData(i)))
        f.addRow(_("Colour:"), self.farbe)
        return w

    def _cover_seite(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 6, 0, 0)
        self.cover_hoehe = QSpinBox()
        self.cover_hoehe.setRange(60, 900)
        self.cover_hoehe.setSingleStep(20)
        self.cover_hoehe.setSuffix(" px")
        self.cover_hoehe.valueChanged.connect(lambda v: self._setzen("hoehe", v))
        f.addRow(_("Default height:"), self.cover_hoehe)
        hilfe = QLabel(_("As the first block the cover sits above a divider in the panel: drag it to make the cover "
                         "bigger or smaller (double-click on it: back to this height)."))
        hilfe.setWordWrap(True)
        hilfe.setProperty("rolle", "hinweis")
        f.addRow("", hilfe)
        return w

    def _klappentext_seite(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 6, 0, 0)
        self.kt_zeilen = QSpinBox()
        self.kt_zeilen.setRange(0, 200)
        self.kt_zeilen.setSpecialValueText(_("whole text"))
        self.kt_zeilen.valueChanged.connect(lambda v: self._setzen("zeilen", v))
        f.addRow(_("At most lines:"), self.kt_zeilen)
        hilfe = QLabel(_("As the last block the blurb sits below a divider in the panel and scrolls on its own: drag "
                         "the divider to give it more or less room (double-click on it: back to the number of lines "
                         "set here, \"whole text\" = 220 px)."))
        hilfe.setWordWrap(True)
        hilfe.setProperty("rolle", "hinweis")
        f.addRow("", hilfe)
        return w

    def _einfuegen_fuellen(self):
        m = self.einfuegen_menue
        m.clear()
        for k, text in ip.PLATZHALTER:
            m.addAction(f"%{k}  –  {_(text)}", lambda k=k: self._einfuegen(f"%{k}"))
        eigene = km.meta_eigene(self.app.e)
        if eigene:
            m.addSeparator()
            for suchname, name in eigene:
                m.addAction(f"%{suchname}  –  {name}", lambda s=suchname: self._einfuegen(f"%{s}"))
        m.addSeparator()
        m.addAction(_("Condition [if:…]…[/if]"), self._bedingung)
        m.addAction(_("Bold [b]…[/b]"), lambda: self._umschliessen("[b]", "[/b]"))
        m.addAction(_("Italic [i]…[/i]"), lambda: self._umschliessen("[i]", "[/i]"))

    def _einfuegen(self, text):
        self.vorlage.insert(text)
        self.vorlage.setFocus()

    def _umschliessen(self, vorn, hinten):
        sel = self.vorlage.selectedText()
        self.vorlage.insert(vorn + sel + hinten)
        if not sel:
            self.vorlage.setCursorPosition(self.vorlage.cursorPosition() - len(hinten))
        self.vorlage.setFocus()

    def _bedingung(self):
        """Markierten Text (sonst den Platzhalter vor dem Cursor) in [if:feld]…[/if] einpacken."""
        sel = self.vorlage.selectedText()
        felder = ip.felder_der_vorlage(sel) if sel else []
        feld = felder[0] if felder else "series"
        self._umschliessen(f"[if:{feld}]", "[/if]")

    # ---------------------------------------------------------------- Liste
    def _fuellen(self, bloecke):
        self._still = True
        self.liste.clear()
        self.bloecke = {}
        for b in bloecke:
            self._eintrag(b)
        self._still = False
        self.liste.setCurrentRow(0 if self.liste.count() else -1)
        self._vorschau()

    def _eintrag(self, block, zeile=None):
        nr = self._naechste
        self._naechste += 1
        self.bloecke[nr] = dict(block)
        it = QListWidgetItem(_beschreibung(block))
        it.setData(Qt.UserRole, nr)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
        it.setCheckState(Qt.Checked if block.get("an", True) else Qt.Unchecked)
        it.setToolTip(_(ip.ART_NAMEN[block["art"]]))
        if zeile is None:
            self.liste.addItem(it)
        else:
            self.liste.insertItem(zeile, it)
        return it

    def _aktuell(self):
        it = self.liste.currentItem()
        return (it, self.bloecke[it.data(Qt.UserRole)]) if it is not None else (None, None)

    def _gewaehlt(self, *a):
        it, block = self._aktuell()
        self.weg.setEnabled(block is not None)
        self._still = True
        if block is None:
            self.stapel.setCurrentIndex(0)
        else:
            art = block["art"]
            self.stapel.setCurrentIndex(SEITE[art])
            if art == "zeile":
                self.vorlage.setText(block["vorlage"])
                self.groesse.setValue(block["groesse"])
                self.groesse.setPrefix("+ " if block["groesse"] >= 0 else "")
                self.fett.setChecked(block["fett"])
                self.kursiv.setChecked(block["kursiv"])
                self.ausrichtung.setCurrentIndex(max(0, self.ausrichtung.findData(block["ausrichtung"])))
                self.farbe.setCurrentIndex(max(0, self.farbe.findData(block["farbe"])))
            elif art == "cover":
                self.cover_hoehe.setValue(block["hoehe"])
            elif art == "klappentext":
                self.kt_zeilen.setValue(block["zeilen"])
        self._still = False

    def _setzen(self, feld, wert):
        if self._still:
            return
        it, block = self._aktuell()
        if block is None:
            return
        block[feld] = wert
        if feld == "vorlage":
            self._still = True
            it.setText(_beschreibung(block))
            self._still = False
        self._vorschau()

    def _haken(self, it):
        if self._still:
            return
        self.bloecke[it.data(Qt.UserRole)]["an"] = it.checkState() == Qt.Checked
        self._vorschau()

    def hinzufuegen(self, art):
        zeile = self.liste.currentRow() + 1 if self.liste.currentRow() >= 0 else self.liste.count()
        self._still = True
        it = self._eintrag(ip.neuer_block(art), zeile)
        self._still = False
        self.liste.setCurrentItem(it)
        if art == "zeile":
            self.vorlage.setFocus()
        self._vorschau()

    def entfernen(self):
        z = self.liste.currentRow()
        if z < 0:
            return
        it = self.liste.takeItem(z)
        self.bloecke.pop(it.data(Qt.UserRole), None)
        self._vorschau()

    def zuruecksetzen(self):
        self._fuellen(ip.standard()["bloecke"])

    # ---------------------------------------------------------------- Ergebnis
    def konfig(self):
        bloecke = []
        for i in range(self.liste.count()):
            nr = self.liste.item(i).data(Qt.UserRole)
            if nr in self.bloecke:
                bloecke.append(dict(self.bloecke[nr]))
        return {"an": self.an.isChecked(), "bloecke": bloecke}

    def _vorschau(self):
        if self._still:
            return
        bib = getattr(self.app, "bibliothek", None)
        b = getattr(bib, "buch", None) or (self.app.buecher[0] if getattr(self.app, "buecher", None) else None)
        self.vorschau.zeigen([b] if b is not None else [])
        self.geaendert.emit()
