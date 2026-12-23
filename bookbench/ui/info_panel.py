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
                                Oben rechts ein Zahnrad zur Einstellungsseite (seit 3.1-beta1, nicht in der Vorschau).
                                Bearbeiten (seit dev4, nicht in der Vorschau): Knopf oben rechts oder Doppelklick
                                klappt das Panel an Ort und Stelle auf ein Formular um - je ein Feld für die
                                Platzhalter der Vorlage (ip.bearbeitbare_felder). Tippen schreibt den Entwurf
                                (b.meta_entwurf) wie im Bereich Metadaten; Übernehmen (Enter) geht über
                                MetadatenBereich.uebernehmen, Abbrechen (Esc) stellt den Entwurf von vorher wieder her.
  InfoPanelEditor(app)          Einstellungsseite: Blöcke an/aus, ziehen, hinzufügen, entfernen; Vorlage mit
                                Werkzeugen darunter (Platzhalter, B, I, Bedingung …) und der Liste der Bedingungen der
                                Zeile (Neu/Bearbeiten/Auflösen, Fenster der Werkbank: workbench_conditions) wie im
                                Bookends-Editor (seit 3.1-beta1), Schrift, Ausrichtung, Farbe; Vorschau mit dem
                                gewählten Buch. Seit 3.1-beta1 (dev2) mehrere Vorlagen: Auswahl, Neu/Kopieren/
                                Umbenennen/Löschen, ▲▼ (Reihenfolge = Prüfreihenfolge, die erste ist die Standard-
                                vorlage), „Automatisch verwenden, wenn“ mit Bedingungsfenster (ohne Dann/Sonst).
                                Im Panel oben die Auswahl Automatisch/fest (nur bei mehr als einer Vorlage).
"""
import copy

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea,
                               QSpinBox, QStackedWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from bookbench.core import info_panel as ip
from bookbench.core import markers as km
from bookbench.core import metadata as kme
from bookbench.i18n import _, ngettext
from bookbench.preview import bookends_conditions as bc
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
        self.zahnrad = self.vorlage_wahl = None
        if konfig is None:
            # Kopfzeile: Zahnrad zur Einstellungsseite (seit 3.1-beta1; beta2: Vorlagen-Auswahl daneben)
            kopf = QHBoxLayout()
            kopf.setContentsMargins(8, 2, 4, 0)
            w = self.vorlage_wahl = QComboBox()            # Vorlage: Automatisch oder fest (seit 3.1-beta1)
            w.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            w.setToolTip(_("Template of the panel. Automatic: the first template whose condition applies to the "
                           "book, otherwise the default one."))
            w.activated.connect(self._vorlage_gewaehlt)
            kopf.addWidget(w)
            kopf.addStretch(1)
            z = self.zahnrad = QToolButton()
            z.setIcon(theme.symbol("einstellungen"))
            z.setAutoRaise(True)
            z.setToolTip(_("Info panel settings …"))
            z.clicked.connect(lambda: self.app.einstellungen("infopanel"))
            kopf.addWidget(z)
            aussen.addLayout(kopf)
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
        """Was das Panel gerade zeigt: {"an", "bloecke", "vorlage"} - je Buch die wirksame Vorlage (3.1-beta1)."""
        if self._konfig:
            return self._konfig()
        b = self.buecher[0] if len(self.buecher) == 1 else None
        return ip.wirksam(ip.konfig(self.app.e), b, self.app.e)

    def _vorlagen_wahl_fuellen(self):
        w = self.vorlage_wahl
        if w is None:
            return
        k = ip.konfig(self.app.e)
        w.blockSignals(True)
        w.clear()
        aktuell = self.konfig().get("vorlage") or k["vorlagen"][0]
        w.addItem(_("Automatic ({name})").format(name=ip.vorlage_name(aktuell)) if k["wahl"] == "auto"
                  else _("Automatic"), "auto")
        for v in k["vorlagen"]:
            w.addItem(ip.vorlage_name(v), v["id"])
        w.setCurrentIndex(max(0, w.findData(k["wahl"])))
        w.blockSignals(False)
        w.setVisible(len(k["vorlagen"]) > 1)

    def _vorlage_gewaehlt(self, i):
        k = ip.konfig(self.app.e)
        k["wahl"] = self.vorlage_wahl.itemData(i) or "auto"
        k.pop("bloecke", None)
        self.app.e["infopanel"] = k
        self.bearbeiten = False
        self._neu_aufbauen()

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
        self._vorlagen_wahl_fuellen()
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
        # Vorlagen (seit 3.1-beta1): mehrere Aufbauten, die erste ist die Standardvorlage
        self.vorlagen = copy.deepcopy(k["vorlagen"])
        self.wahl = k["wahl"]
        self.v_nr = 0
        vz = QHBoxLayout()
        vz.addWidget(QLabel(_("Template:")))
        self.v_box = QComboBox()
        self.v_box.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.v_box.activated.connect(self.vorlage_waehlen)
        vz.addWidget(self.v_box)
        self.v_knoepfe = {}
        kn = self.v_knoepfe["neu"] = QPushButton(_("New …"))
        kn.setToolTip(_("New template with the default blocks"))
        kn.clicked.connect(lambda *a: self.vorlage_neu())
        vz.addWidget(kn)
        mehr = QToolButton()
        mehr.setText(_("More"))
        mehr.setPopupMode(QToolButton.InstantPopup)
        mm = QMenu(mehr)
        self.v_aktionen = {"kopie": mm.addAction(_("Copy …"), self.vorlage_kopieren),
                           "name": mm.addAction(_("Rename …"), self.vorlage_umbenennen),
                           "weg": mm.addAction(_("Delete"), self.vorlage_loeschen)}
        mehr.setMenu(mm)
        vz.addWidget(mehr)
        for kenn, text, tipp, r in (("hoch", "▲", _("Move up: conditions are checked from top to bottom; the first "
                                                    "template is the default"), -1),
                                    ("runter", "▼", _("Move down"), 1)):
            kn = QToolButton()
            kn.setText(text)
            kn.setToolTip(tipp)
            kn.clicked.connect(lambda *a, r=r: self.vorlage_schieben(r))
            vz.addWidget(kn)
            self.v_knoepfe[kenn] = kn
        vz.addStretch(1)
        links.addLayout(vz)
        wz = QHBoxLayout()
        self.wenn_lab = QLabel(_("Use automatically if:"))
        wz.addWidget(self.wenn_lab)
        self.wenn = QLineEdit()
        self.wenn.setPlaceholderText('series="The Horus Heresy"')
        self.wenn.textChanged.connect(self._wenn_geaendert)
        wz.addWidget(self.wenn, 1)
        self.wenn_knopf = QPushButton(_("Condition …"))
        self.wenn_knopf.clicked.connect(self.wenn_bearbeiten)
        wz.addWidget(self.wenn_knopf)
        links.addLayout(wz)
        self.wenn_info = QLabel()
        self.wenn_info.setWordWrap(True)
        self.wenn_info.setProperty("rolle", "hinweis")
        links.addWidget(self.wenn_info)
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
        self.vorschau = InfoPanel(app, konfig=self.vorschau_konfig)
        self.vorschau.setFrameShape(QFrame.StyledPanel)
        self.vorschau.setMinimumWidth(210)
        rechts.addWidget(self.vorschau, 1)
        lay.addLayout(rechts, 2)
        self._v_box_fuellen()
        self._vorlage_zeigen()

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
        spalte = QVBoxLayout()
        spalte.setSpacing(4)
        self.vorlage = QLineEdit()
        self.vorlage.setPlaceholderText("%title")
        self.vorlage.textChanged.connect(lambda t: self._setzen("vorlage", t))
        self.vorlage.cursorPositionChanged.connect(lambda *a: self._bed_zeigen())
        spalte.addWidget(self.vorlage)
        # Werkzeuge am Textfeld wie im Bookends-Editor der Werkbank (seit 3.1-beta1)
        werkzeuge = QHBoxLayout()
        werkzeuge.setContentsMargins(0, 0, 0, 0)
        einf = self.platzhalter_knopf = QToolButton()
        einf.setText(_("Placeholder"))
        einf.setToolTip(_("Insert a placeholder at the cursor"))
        einf.setPopupMode(QToolButton.InstantPopup)
        einf.setFocusPolicy(Qt.NoFocus)
        self.einfuegen_menue = QMenu(einf)
        self.einfuegen_menue.aboutToShow.connect(self._einfuegen_fuellen)
        einf.setMenu(self.einfuegen_menue)
        werkzeuge.addWidget(einf)

        def knopf(text, tipp, fn, schrift=None):
            k = QToolButton()
            k.setText(text)
            k.setToolTip(tipp)
            k.setFocusPolicy(Qt.NoFocus)                   # Auswahl im Textfeld bleibt
            if schrift:
                fo = k.font()
                schrift(fo)
                k.setFont(fo)
            k.clicked.connect(lambda *a: fn())
            werkzeuge.addWidget(k)
            return k
        knopf("B", _("Bold") + "  [b]…[/b]", lambda: self._umschliessen("[b]", "[/b]"), lambda fo: fo.setBold(True))
        knopf("I", _("Italic") + "  [i]…[/i]", lambda: self._umschliessen("[i]", "[/i]"), lambda fo: fo.setItalic(True))
        knopf(_("Condition …"), _("New condition") + "  [if:…]…[/if]", self.bedingung_neu)
        werkzeuge.addStretch(1)
        spalte.addLayout(werkzeuge)
        f.addRow(_("Template:"), spalte)
        hilfe = QLabel(_("Placeholders as in Bookends (%title, %author …), own fields as %#name; [b]…[/b] bold, "
                         "[i]…[/i] italic. Conditions work as in Bookends: [if:series_num>1]…[else]…[/if], with = ≠ "
                         "< > ≤ ≥, and/or/not and brackets. An empty line is left out."))
        hilfe.setWordWrap(True)
        hilfe.setProperty("rolle", "hinweis")
        f.addRow("", hilfe)
        # Bedingungen der Zeile (wie im Bookends-Editor)
        bed = QVBoxLayout()
        bed.setContentsMargins(0, 0, 0, 0)
        self.bed_baum = QTreeWidget()
        self.bed_baum.setColumnCount(2)
        self.bed_baum.setHeaderLabels([_("Condition"), _("Then / otherwise")])
        self.bed_baum.setRootIsDecorated(True)
        self.bed_baum.setMinimumHeight(70)
        self.bed_baum.setMaximumHeight(120)
        self.bed_baum.itemDoubleClicked.connect(lambda *a: self.bedingung_bearbeiten())
        self.bed_baum.itemSelectionChanged.connect(self._bed_knoepfe_setzen)
        bed.addWidget(self.bed_baum)
        bk = QHBoxLayout()
        self.bed_knoepfe = []
        for text, fn in ((_("New …"), self.bedingung_neu), (_("Edit …"), self.bedingung_bearbeiten),
                         (_("Dissolve"), self.bedingung_aufloesen)):
            k = QPushButton(text)
            k.clicked.connect(lambda *a, fn=fn: fn())
            self.bed_knoepfe.append(k)
            bk.addWidget(k)
        self.bed_knoepfe[2].setToolTip(_("Remove the condition and keep the \"then\" text"))
        bk.addStretch(1)
        bed.addLayout(bk)
        f.addRow(_("Conditions:"), bed)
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

    def _einfuegen(self, text):
        self.vorlage.insert(text)
        self.vorlage.setFocus()

    def _umschliessen(self, vorn, hinten):
        sel = self.vorlage.selectedText()
        self.vorlage.insert(vorn + sel + hinten)
        if not sel:
            self.vorlage.setCursorPosition(self.vorlage.cursorPosition() - len(hinten))
        self.vorlage.setFocus()

    # ---------------------------------------------------------------- Bedingungen (seit 3.1-beta1)
    def _bed_liste(self):
        return bc.alle(bc.bloecke(self.vorlage.text()) or [])

    def _bed_zeigen(self):
        b = self.bed_baum
        b.clear()
        text = self.vorlage.text()
        liste = bc.bloecke(text)
        namen = {f: beschr for f, __, __, beschr in ip.bedingungs_felder(self.app.e)}
        eltern = {}
        for n, (blk, __) in enumerate(bc.alle(liste or [])):
            dann, sonst = blk.dann_text(text), blk.sonst_text(text)
            it = QTreeWidgetItem([bc.lesbar(blk.ausdruck, namen), dann + (f"  |  {sonst}" if sonst is not None else "")])
            it.setToolTip(0, f"[if:{blk.ausdruck}]")
            it.setToolTip(1, text[blk.anfang:blk.ende])
            it.setData(0, Qt.UserRole, n)
            vater = next((eltern[id(v)] for v, __ in bc.alle(liste) if blk in v.kinder), None)
            (vater.addChild(it) if vater else b.addTopLevelItem(it))
            eltern[id(blk)] = it
        b.expandAll()
        if liste is None:
            b.addTopLevelItem(QTreeWidgetItem([_("[if:…] and [/if] do not match in this line."), ""]))
        elif liste:
            blk = bc.block_an(text, self.vorlage.cursorPosition())
            if blk is not None:
                n = next((i for i, (x, __) in enumerate(bc.alle(liste)) if x.anfang == blk.anfang), None)
                for it in self._bed_items():
                    if it.data(0, Qt.UserRole) == n:
                        b.setCurrentItem(it)
        self._bed_knoepfe_setzen()

    def _bed_items(self):
        erg, stapel = [], [self.bed_baum.topLevelItem(i) for i in range(self.bed_baum.topLevelItemCount())]
        while stapel:
            it = stapel.pop(0)
            erg.append(it)
            stapel[:0] = [it.child(i) for i in range(it.childCount())]
        return erg

    def _bed_knoepfe_setzen(self):
        if not hasattr(self, "bed_knoepfe"):
            return
        ok = bc.bloecke(self.vorlage.text()) is not None
        self.bed_knoepfe[0].setEnabled(ok)
        for k in self.bed_knoepfe[1:]:
            k.setEnabled(ok and self._bed_gewaehlt() is not None)

    def _bed_gewaehlt(self):
        it = self.bed_baum.currentItem()
        n = it.data(0, Qt.UserRole) if it is not None else None
        bl = self._bed_liste()
        return bl[n][0] if n is not None and 0 <= n < len(bl) else None

    def _bedingung_fragen(self, ausdruck="", dann="", sonst=None, neu=True):
        """Fenster der Werkbank mit den Feldern des Panels; (ausdruck, dann, sonst) oder None (Tests ersetzen das)."""
        from bookbench.ui import workbench_conditions as wbd
        f = wbd.BedingungFenster(self, ip.bedingungs_felder(self.app.e), ausdruck, dann, sonst, None, neu,
                                 erklaerung=_("Operators: = equal, ≠ not equal, < > ≤ ≥ for numbers. \"has a value\" "
                                              "is true if the field is not empty. The reading status compares as "
                                              "unread, reading, complete or abandoned, the progress as a number. Text "
                                              "with spaces gets quotes; @field compares with another field (for "
                                              "example series_num=@series_end)."),
                                 feld_frage=_("Field name (an own field as #name):"))
        return f.ergebnis() if f.exec() else None

    def _vorlage_setzen(self, neu, cursor):
        self.vorlage.setText(neu)
        self.vorlage.setCursorPosition(min(cursor, len(neu)))
        self.vorlage.setFocus()
        self._bed_zeigen()

    def bedingung_neu(self):
        """Neue Bedingung an der Schreibmarke; markierter Text wird der Dann-Text."""
        if self._aktuell()[1] is None:
            return
        text = self.vorlage.text()
        if self.vorlage.hasSelectedText():
            a = self.vorlage.selectionStart()
            e = a + len(self.vorlage.selectedText())
        else:
            a = e = self.vorlage.cursorPosition()
        erg = self._bedingung_fragen(dann=text[a:e])
        if not erg:
            return
        block = bc.block_text(*erg)
        self._vorlage_setzen(text[:a] + block + text[e:], a + len(block))

    def bedingung_bearbeiten(self):
        blk = self._bed_gewaehlt()
        if blk is None:
            return
        text = self.vorlage.text()
        erg = self._bedingung_fragen(ausdruck=blk.ausdruck, dann=blk.dann_text(text), sonst=blk.sonst_text(text),
                                     neu=False)
        if erg:
            self._vorlage_setzen(bc.ersetzen(text, blk, bc.block_text(*erg)), blk.anfang)

    def bedingung_aufloesen(self):
        blk = self._bed_gewaehlt()
        if blk is not None:
            self._vorlage_setzen(bc.aufloesen(self.vorlage.text(), blk), blk.anfang)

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
                self._bed_zeigen()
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
            self._bed_zeigen()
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
        """Blöcke der gezeigten Vorlage auf die Vorgabe."""
        self._fuellen(ip.standard()["bloecke"])

    # ---------------------------------------------------------------- Vorlagen (seit 3.1-beta1)
    def _bloecke_sichern(self):
        if 0 <= self.v_nr < len(self.vorlagen):
            self.vorlagen[self.v_nr]["bloecke"] = self._aktuelle_bloecke()

    def _v_box_fuellen(self):
        self.v_box.blockSignals(True)
        self.v_box.clear()
        for i, v in enumerate(self.vorlagen):
            self.v_box.addItem(ip.vorlage_name(v) + ("  " + _("(default)") if i == 0 and v.get("name") else ""), v["id"])
        self.v_box.setCurrentIndex(self.v_nr)
        self.v_box.blockSignals(False)
        n = len(self.vorlagen)
        self.v_aktionen["weg"].setEnabled(n > 1)
        self.v_knoepfe["hoch"].setEnabled(self.v_nr > 0)
        self.v_knoepfe["runter"].setEnabled(self.v_nr < n - 1)

    def _vorlage_zeigen(self):
        v = self.vorlagen[self.v_nr]
        self._still = True
        self.wenn.setText(v.get("wenn", ""))
        self._still = False
        erste = self.v_nr == 0
        for w in (self.wenn_lab, self.wenn, self.wenn_knopf):
            w.setEnabled(not erste)
        self.wenn.setPlaceholderText("" if erste else 'series="The Horus Heresy"')
        self._fuellen(v["bloecke"])
        self._wenn_info()

    def vorlage_waehlen(self, i):
        if i == self.v_nr or not (0 <= i < len(self.vorlagen)):
            return
        self._bloecke_sichern()
        self.v_nr = i
        self._v_box_fuellen()
        self._vorlage_zeigen()

    def _name_fragen(self, titel, vorgabe=""):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, titel, _("Name:"), text=vorgabe)
        return name.strip() if ok and name.strip() else None

    def _neue_id(self):
        n = 1
        while any(v["id"] == f"v{n}" for v in self.vorlagen):
            n += 1
        return f"v{n}"

    def _anhaengen(self, v):
        self._bloecke_sichern()
        self.vorlagen.append(v)
        self.v_nr = len(self.vorlagen) - 1
        self._v_box_fuellen()
        self._vorlage_zeigen()
        self.wenn.setFocus()

    def vorlage_neu(self):
        name = self._name_fragen(_("New template"))
        if name:
            self._anhaengen({"id": self._neue_id(), "name": name, "wenn": "", "bloecke": ip.standard()["bloecke"]})

    def vorlage_kopieren(self):
        alt = self.vorlagen[self.v_nr]
        name = self._name_fragen(_("Copy template"), _("{name} (copy)").format(name=ip.vorlage_name(alt)))
        if name:
            self._anhaengen({"id": self._neue_id(), "name": name, "wenn": alt.get("wenn", "") if self.v_nr else "",
                             "bloecke": copy.deepcopy(self._aktuelle_bloecke())})

    def vorlage_umbenennen(self):
        v = self.vorlagen[self.v_nr]
        name = self._name_fragen(_("Rename template"), ip.vorlage_name(v))
        if name:
            v["name"] = name
            self._v_box_fuellen()
            self._vorschau()

    def vorlage_loeschen(self):
        if len(self.vorlagen) <= 1:
            return
        weg = self.vorlagen.pop(self.v_nr)
        if self.wahl == weg["id"]:
            self.wahl = "auto"
        self.v_nr = max(0, self.v_nr - 1)
        self._v_box_fuellen()
        self._vorlage_zeigen()

    def vorlage_schieben(self, richtung):
        neu = self.v_nr + richtung
        if not (0 <= neu < len(self.vorlagen)):
            return
        self._bloecke_sichern()
        self.vorlagen[self.v_nr], self.vorlagen[neu] = self.vorlagen[neu], self.vorlagen[self.v_nr]
        self.v_nr = neu
        self._v_box_fuellen()
        self._vorlage_zeigen()

    def _wenn_geaendert(self, text):
        if self._still:
            return
        self.vorlagen[self.v_nr]["wenn"] = text.strip()
        self._wenn_info()
        self.geaendert.emit()

    def _buch(self):
        bib = getattr(self.app, "bibliothek", None)
        return getattr(bib, "buch", None) or (self.app.buecher[0] if getattr(self.app, "buecher", None) else None)

    def _wenn_info(self):
        if self.v_nr == 0:
            text = _("The first template is the default: the panel uses it when no condition of the other templates "
                     "applies (in Automatic mode). Move another one up with ▲ to make it the default.")
        elif not self.wenn.text().strip():
            text = _("Without a condition this template is only used when you choose it at the top of the panel.")
        else:
            b = self._buch()
            if b is None or getattr(b, "fehler", None):
                text = _("Conditions as in the text lines; checked from top to bottom, the first that applies wins.")
            else:
                trifft = ip.ausdruck_wahr(self.wenn.text(), ip.werte(b, self.app.e))
                titel = ip.werte(b, self.app.e).get("title", "")
                text = (_("Applies to the selected book ({titel}).") if trifft
                        else _("Does not apply to the selected book ({titel}).")).format(titel=titel)
        self.wenn_info.setText(text)

    def wenn_bearbeiten(self):
        from bookbench.ui import workbench_conditions as wbd
        f = wbd.BedingungFenster(self, ip.bedingungs_felder(self.app.e), self.wenn.text().strip(), "", None, None,
                                 not self.wenn.text().strip(), erklaerung=_(
                                     "The template is used for a book when this applies (in Automatic mode). "
                                     "Operators as in the text lines: = ≠ < > ≤ ≥, \"has a value\"; text with "
                                     "spaces gets quotes."), feld_frage=_("Field name (an own field as #name):"),
                                 mit_text=False)
        if self._fenster_ok(f):
            self.wenn.setText(f.ergebnis()[0])

    def _fenster_ok(self, f):
        return bool(f.exec())                              # Tests ersetzen das

    # ---------------------------------------------------------------- Ergebnis
    def _aktuelle_bloecke(self):
        bloecke = []
        for i in range(self.liste.count()):
            nr = self.liste.item(i).data(Qt.UserRole)
            if nr in self.bloecke:
                bloecke.append(dict(self.bloecke[nr]))
        return bloecke

    def vorschau_konfig(self):
        return {"an": self.an.isChecked(), "bloecke": self._aktuelle_bloecke()}

    def konfig(self):
        self._bloecke_sichern()
        vorlagen = copy.deepcopy(self.vorlagen)
        wahl = self.wahl if any(v["id"] == self.wahl for v in vorlagen) else "auto"
        return {"an": self.an.isChecked(), "vorlagen": vorlagen, "wahl": wahl,
                "bloecke": vorlagen[self.v_nr]["bloecke"]}

    def _vorschau(self):
        if self._still:
            return
        b = self._buch()
        self.vorschau.zeigen([b] if b is not None else [])
        self.geaendert.emit()
