# -*- coding: utf-8 -*-
"""
area_stats.py - Bereich Lesestatistik (seit 2.6-beta1): Lesezeit, Seiten, fertige Bücher und Tempo je Monat bzw.
Jahr aus KOReaders Lesestatistik, nur lesend. Logik: core/reading_stats.py.

  oben        Zeitraum (letzte 12 Monate, ein Jahr, alle Jahre) und was die Balken zeigen
  Kennzahlen  Lesezeit, Seiten, fertige Bücher, Tempo, Lesetage, Ø je Lesetag, längste Folge, aktuelle Folge
  Diagramm    Balken je Monat (bei „alle Jahre“ je Jahr), selbst gezeichnet (QtCharts gehört nicht zu
              PySide6-Essentials); Klick wählt einen Balken, Kennzahlen und Tabelle zeigen dann nur ihn,
              erneuter Klick (oder Esc) nimmt die Wahl zurück
  Tabelle     je Buch im gewählten Bereich: Lesezeit, Seiten, Tempo, Lesetage, zuletzt, Lesestand, Restzeit;
              Doppelklick öffnet das Buch wie in der Bibliothek (wenn es zur geöffneten Bibliothek gehört)
  Daten       Reader geöffnet: frisch aus statistics.sqlite3; Bibliothek auf dem Rechner: Stand vom letzten
              Anstecken (library.json); Einlesen und Zuordnen zu den Büchern im Hilfsthread
"""
from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QSizePolicy, QToolTip, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from bookbench.core import reading
from bookbench.core import reading_stats as rs
from bookbench.i18n import N_, _, ngettext
from bookbench.ui import theme, threads
from bookbench.ui.area import Bereich

SPALTEN = (("titel", N_("Title"), 230), ("autor", N_("Author"), 140), ("zeit", N_("Reading time"), 95),
           ("seiten", N_("Pages"), 60), ("tempo", N_("Pages/h"), 65), ("tage", N_("Days"), 50),
           ("letzter", N_("Last read"), 110), ("gelesen", N_("Read status"), 95), ("rest", N_("Time left"), 90))


class _Zeile(QTreeWidgetItem):
    """Zeile mit Sortierwerten (Zahlen nicht als Text sortieren)."""
    def __lt__(self, other):
        sp = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(sp, Qt.UserRole), other.data(sp, Qt.UserRole)
        if a is None or b is None:                   # nicht super().__lt__: Rekursion in PySide (2.7-beta3)
            return self.text(sp).casefold() < other.text(sp).casefold()
        return a < b


class Diagramm(QWidget):
    """Balkendiagramm; gewaehlt(int oder -1) beim Klick."""
    gewaehlt = Signal(int)

    def __init__(self):
        super().__init__()
        self.balken, self.art, self.wahl = [], "zeit", -1
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self._rechtecke = []

    def sizeHint(self):
        return QSize(600, 240)

    def setzen(self, balken, art, wahl):
        self.balken, self.art, self.wahl = balken, art, wahl
        self.update()

    @staticmethod
    def _schritt(hoechst, art):
        """Hübsche Teilung der Achse (bei Lesezeit in Stunden bzw. Minuten)."""
        if art == "zeit":
            for s in (600, 1800, 3600, 7200, 3 * 3600, 5 * 3600, 10 * 3600, 20 * 3600, 50 * 3600, 100 * 3600,
                      200 * 3600, 500 * 3600):
                if hoechst / s <= 4:
                    return s
            return 1000 * 3600
        s = 1
        while hoechst / s > 4:
            for f in (2, 2.5, 2):
                s *= f
                if hoechst / s <= 4:
                    break
        return max(1, int(s)) if art != "tempo" else s

    def paintEvent(self, ev):
        f = theme.farben()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        werte = [b.wert(self.art) for b in self.balken]
        schrift = QFont(self.font())
        schrift.setPointSizeF(max(7.0, schrift.pointSizeF() * 0.9))
        p.setFont(schrift)
        fm = p.fontMetrics()
        hoechst = max(werte or [0]) or 1
        schritt = self._schritt(hoechst, self.art)
        oben_wert = schritt * (int(hoechst / schritt) + (0 if hoechst % schritt == 0 else 1))
        achse_breite = max(fm.horizontalAdvance(rs.zahl_text(self.art, oben_wert, achse=True)),
                           fm.horizontalAdvance("0")) + 10
        links, rechts, oben, unten = achse_breite, 8, fm.height() + 4, fm.height() + 8
        flaeche = QRectF(links, oben, max(10, w - links - rechts), max(10, h - oben - unten))
        # Gitter und Achse
        p.setPen(QPen(QColor(f["rahmen"]), 1))
        n_linien = int(round(oben_wert / schritt))
        for i in range(n_linien + 1):
            y = flaeche.bottom() - flaeche.height() * i / max(1, n_linien)
            p.setPen(QPen(QColor(f["rahmen"]), 1, Qt.SolidLine if i == 0 else Qt.DotLine))
            p.drawLine(int(flaeche.left()), int(y), int(flaeche.right()), int(y))
            p.setPen(QColor(f["hinweis"]))
            text = rs.zahl_text(self.art, schritt * i, achse=True) if i else "0"
            p.drawText(QRectF(0, y - fm.height() / 2, links - 6, fm.height()), Qt.AlignRight | Qt.AlignVCenter, text)
        # Balken
        self._rechtecke = []
        n = len(self.balken)
        if not n:
            return
        feld = flaeche.width() / n
        breite = max(4.0, min(feld * 0.68, 64.0))
        akzent, gewaehlt = QColor(f["akzent"]), QColor(f["sel"])
        blass = QColor(akzent)
        blass.setAlphaF(0.35)
        for i, (b, v) in enumerate(zip(self.balken, werte)):
            x = flaeche.left() + feld * i + (feld - breite) / 2
            hoehe = flaeche.height() * (v / oben_wert) if oben_wert else 0
            r = QRectF(x, flaeche.bottom() - hoehe, breite, hoehe)
            self._rechtecke.append(QRectF(flaeche.left() + feld * i, flaeche.top(), feld, flaeche.height() + unten))
            farbe = gewaehlt if i == self.wahl else (blass if self.wahl >= 0 else akzent)
            if hoehe > 0:
                p.setPen(Qt.NoPen)
                p.setBrush(farbe)
                p.drawRoundedRect(r.adjusted(0, 0, 0, 1), 2, 2)
            if v and fm.horizontalAdvance(rs.zahl_text(self.art, v)) <= feld - 2:
                p.setPen(QColor(f["fg"]) if i == self.wahl or self.wahl < 0 else QColor(f["hinweis"]))
                p.drawText(QRectF(flaeche.left() + feld * i, r.top() - fm.height() - 1, feld, fm.height()),
                           Qt.AlignHCenter | Qt.AlignBottom, rs.zahl_text(self.art, v))
            p.setPen(QColor(f["fg"]) if i == self.wahl else QColor(f["hinweis"]))
            if fm.horizontalAdvance(b.text) <= feld + 4 or i % 2 == 0:
                p.drawText(QRectF(flaeche.left() + feld * i - 6, flaeche.bottom() + 3, feld + 12, fm.height()),
                           Qt.AlignHCenter | Qt.AlignTop, b.text)

    def _index(self, pos):
        return next((i for i, r in enumerate(self._rechtecke) if r.contains(pos)), -1)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            i = self._index(ev.position())
            self.gewaehlt.emit(-1 if i == self.wahl else i)

    def mouseMoveEvent(self, ev):
        i = self._index(ev.position())
        if 0 <= i < len(self.balken):
            b = self.balken[i]
            text = (f"<b>{b.text if len(b.kennung) == 4 else b.kennung}</b><br>"
                    + _("Reading time: {wert}").format(wert=reading.zeit_text(b.zeit) or "0") + "<br>"
                    + _("Pages: {wert}").format(wert=b.seiten) + "<br>"
                    + _("Books finished: {wert}").format(wert=b.fertig) + "<br>"
                    + _("Pages per hour: {wert}").format(wert=rs.zahl_text("tempo", b.wert("tempo"))))
            QToolTip.showText(ev.globalPosition().toPoint(), text, self)
        else:
            QToolTip.hideText()


class StatistikBereich(Bereich):
    kennung = "statistik"
    titel = N_("Reading statistics")
    symbol = "statistik"

    def __init__(self, app):
        super().__init__(app)
        self.zeitraum, self.art, self.wahl = "12m", "zeit", -1
        self.stat = None                   # rs.Statistik oder None (nichts bekannt)
        self.zuordnung = {}                # Buchschlüssel der Statistik -> Buch der geöffneten Bibliothek
        self._geladen_fuer = None          # (ordner, Bücherzahl) der geladenen Statistik
        self._laedt = False
        self._veraltet = True
        self.balken = []

    # ================================================================ Aufbau
    def bauen(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 4, 0, 4)
        oben = QHBoxLayout()
        oben.addWidget(QLabel(_("Period:")))
        self.zeitwahl = QComboBox()
        self.zeitwahl.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.zeitwahl.currentIndexChanged.connect(self._zeitraum_gewaehlt)
        oben.addWidget(self.zeitwahl)
        oben.addSpacing(14)
        oben.addWidget(QLabel(_("Bars show:")))
        self.artwahl = QComboBox()
        self.artwahl.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        for k in rs.ARTEN:
            self.artwahl.addItem(_(rs.ART_TEXT[k]), k)
        self.artwahl.setCurrentIndex(max(0, self.artwahl.findData(self.art)))
        self.artwahl.currentIndexChanged.connect(self._art_gewaehlt)
        oben.addWidget(self.artwahl)
        oben.addStretch(1)
        self.herkunft = QLabel("")
        self.herkunft.setProperty("rolle", "hinweis")
        oben.addWidget(self.herkunft)
        lay.addLayout(oben)

        self.leer_text = QLabel("")
        self.leer_text.setWordWrap(True)
        self.leer_text.setProperty("rolle", "hinweis")
        self.leer_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(self.leer_text)

        self.inhalt = QWidget()
        il = QVBoxLayout(self.inhalt)
        il.setContentsMargins(0, 4, 0, 0)
        kz = QFrame()
        kz.setFrameShape(QFrame.StyledPanel)
        gitter = QGridLayout(kz)
        gitter.setContentsMargins(10, 6, 10, 6)
        gitter.setHorizontalSpacing(24)
        self.kz = {}
        for i, (k, text) in enumerate((("zeit", N_("Reading time")), ("seiten", N_("Pages")),
                                       ("fertig", N_("Books finished")), ("tempo", N_("Pages per hour")),
                                       ("tage", N_("Reading days")), ("je_tag", N_("Per reading day")),
                                       ("serie", N_("Longest streak")), ("serie_jetzt", N_("Current streak")))):
            titel = QLabel(_(text))
            titel.setProperty("rolle", "hinweis")
            wert = QLabel("")
            f = wert.font()
            f.setPointSizeF(f.pointSizeF() * 1.35)
            f.setBold(True)
            wert.setFont(f)
            gitter.addWidget(titel, (i // 4) * 2, i % 4)
            gitter.addWidget(wert, (i // 4) * 2 + 1, i % 4)
            self.kz[k] = wert
        il.addWidget(kz)
        self.auswahl_text = QLabel("")
        self.auswahl_text.setProperty("rolle", "hinweis")
        il.addWidget(self.auswahl_text)
        self.diagramm = Diagramm()
        self.diagramm.gewaehlt.connect(self._balken_gewaehlt)
        il.addWidget(self.diagramm, 2)

        t = self.tabelle = QTreeWidget()
        t.setRootIsDecorated(False)
        t.setColumnCount(len(SPALTEN))
        t.setHeaderLabels([_(x) for __, x, __ in SPALTEN])
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setUniformRowHeights(True)
        t.setSortingEnabled(True)
        t.sortByColumn(2, Qt.DescendingOrder)
        breiten = self.app.e.get("statistik_spalten") or {}
        for i, (k, __, std) in enumerate(SPALTEN):
            t.setColumnWidth(i, int(breiten.get(k, std)))
        t.header().sectionResized.connect(self._breite_gezogen)
        t.itemDoubleClicked.connect(lambda it, __: self._oeffnen(it))
        oeffnen = QAction(t)
        oeffnen.setShortcuts([QKeySequence(Qt.Key_Return), QKeySequence(Qt.Key_Enter)])
        oeffnen.setShortcutContext(Qt.WidgetShortcut)
        oeffnen.triggered.connect(lambda: self._oeffnen(t.currentItem()))
        t.addAction(oeffnen)
        il.addWidget(t, 3)
        lay.addWidget(self.inhalt, 1)
        esc = QAction(w)
        esc.setShortcut(QKeySequence(Qt.Key_Escape))
        esc.setShortcutContext(Qt.WidgetWithChildrenShortcut)
        esc.triggered.connect(lambda: self._balken_gewaehlt(-1))
        w.addAction(esc)
        self.seite = w
        self._fuellen()
        return w

    def werkzeug(self):
        return [("neu_laden", _("Reload"), self.neu_laden,
                 _("Read the statistics again (from the e-reader, or as remembered in the library)"))]

    def zaehler(self):
        return ""

    # ================================================================ Laden
    def beim_zeigen(self):
        if self._veraltet or self._geladen_fuer != self._schluessel():
            self.neu_laden()

    def neu_zeichnen(self):
        if self._geladen_fuer != self._schluessel():
            self._veraltet = True
        if self.seite is not None and self.app._bereich() == self.kennung and self._veraltet:
            self.neu_laden()
        elif self.seite is not None:
            self._fuellen()

    def veraltet(self):
        """Lesestand/Statistik hat sich geändert (Anstecken): beim nächsten Zeigen neu laden."""
        self._veraltet = True
        if self.seite is not None and self.app._bereich() == self.kennung:
            self.neu_laden()

    def _schluessel(self):
        return (self.app.ordner or "", len(self.app.buecher))

    def neu_laden(self):
        if self._laedt:
            self._veraltet = True              # nach dem laufenden Laden noch einmal
            return
        ordner = self.app.ordner
        buecher = list(self.app.buecher)
        schluessel = self._schluessel()
        self._laedt, self._veraltet = True, False
        if self.seite is not None:
            self.herkunft.setText(_("Reading statistics …"))

        def arbeit():
            try:
                stat = rs.laden(ordner)
                zuordnung = self._zuordnen(stat, buecher) if stat and not stat.leer() else {}
            except Exception:                         # Zugabe: nie den Bereich scheitern lassen
                stat, zuordnung = None, {}

            def fertig():
                self._laedt = False
                self.stat, self.zuordnung, self._geladen_fuer = stat, zuordnung, schluessel
                if schluessel != self._schluessel() or self._veraltet:     # während des Ladens geändert
                    self._veraltet = True
                    if self.seite is not None and self.app._bereich() == self.kennung:
                        self.neu_laden()
                        return
                if self.seite is not None:
                    self._fuellen()
            threads.im_hauptthread(fertig)
        threads.starten(arbeit)

    @staticmethod
    def _zuordnen(stat, buecher):
        """Statistik-Bücher den Büchern der Bibliothek zuordnen: über KOReaders Prüfsumme, sonst Titel + Autor."""
        nach_md5, nach_titel = {}, {}
        brauche_md5 = any(v.get("md5") for v in stat.buecher.values())
        for b in buecher:
            if getattr(b, "fehler", None):
                continue
            if brauche_md5:
                m = reading.partial_md5(b.pfad)
                if m:
                    nach_md5[m] = b
            nach_titel[reading._norm(b.titel)] = nach_titel.get(reading._norm(b.titel)) or b
        erg = {}
        for k, v in stat.buecher.items():
            b = nach_md5.get(v.get("md5") or "") or nach_titel.get(reading._norm(v.get("titel")))
            if b is not None:
                erg[k] = b
        return erg

    def _fertige(self):
        return [(str(b.lesen.get("fertig") or ""), b.schluessel) for b in self.app.buecher
                if isinstance(getattr(b, "lesen", None), dict) and b.lesen.get("status") == "complete"
                and b.lesen.get("fertig")]

    # ================================================================ Anzeige
    def _fuellen(self):
        stat = self.stat
        fertige = self._fertige()
        leer = stat is None or (stat.leer() and not fertige)
        self.inhalt.setVisible(not leer)
        self.leer_text.setVisible(leer)
        if self._laedt:
            return
        if leer:
            self.herkunft.setText("")
            if not self.app.ordner:
                self.leer_text.setText(_("Open a folder first."))
            elif stat is None:
                self.leer_text.setText(_(
                    "No reading statistics for this folder. Bookbench reads them from KOReader's statistics "
                    "plugin: open the e-reader itself, or a library on this computer that is linked to the "
                    "e-reader (the statistics are remembered each time it is connected)."))
            else:
                self.leer_text.setText(_(
                    "KOReader has not recorded any reading yet. The statistics plugin must be on (KOReader: Tools > "
                    "Reading statistics)."))
            return
        if stat.stand:
            self.herkunft.setText(_("As of {stand} ({reader})").format(stand=stat.stand, reader=stat.reader)
                                  if stat.reader else _("As of {stand}").format(stand=stat.stand))
        else:
            self.herkunft.setText(_("Read from the e-reader"))
        # Zeiträume
        self.zeitwahl.blockSignals(True)
        self.zeitwahl.clear()
        for k, text in rs.zeitraeume(stat, fertige):
            self.zeitwahl.addItem(text, k)
        i = self.zeitwahl.findData(self.zeitraum)
        if i < 0:
            self.zeitraum, i = "12m", 0
        self.zeitwahl.setCurrentIndex(i)
        self.zeitwahl.blockSignals(False)
        self.balken = rs.balken(stat, self.zeitraum, fertige)
        if self.wahl >= len(self.balken):
            self.wahl = -1
        self.diagramm.setzen(self.balken, self.art, self.wahl)
        if self.wahl >= 0:
            b = self.balken[self.wahl]
            von, bis = b.von, b.bis
            self.auswahl_text.setText(_("Selected: {wahl} - click the bar again or press Esc for the whole period.")
                                      .format(wahl=b.kennung))
        else:
            von, bis = rs.grenzen(self.zeitraum)
            self.auswahl_text.setText(_("Click a bar to see only that month or year."))
        tage = rs.auswahl(stat, von, bis)
        kz = rs.kennzahlen(tage, fertige, von, bis, alle_tage=stat.tage)
        tag_text = lambda n: ngettext("{n} day", "{n} days", n).format(n=n)     # noqa: E731
        self.kz["zeit"].setText(reading.zeit_text(kz["zeit"]) or "0")
        self.kz["seiten"].setText(f"{kz['seiten']:,}".replace(",", "."))
        self.kz["fertig"].setText(str(kz["fertig"]))
        self.kz["tempo"].setText(rs.zahl_text("tempo", kz["tempo"]) if kz["tempo"] else "–")
        self.kz["tage"].setText(str(kz["tage"]))
        self.kz["je_tag"].setText(reading.zeit_text(kz["je_tag"]) or "–")
        self.kz["serie"].setText(tag_text(kz["serie"]) if kz["serie"] else "–")
        self.kz["serie_jetzt"].setText(tag_text(kz["serie_jetzt"]) if kz["serie_jetzt"] else "–")
        self._tabelle(tage, kz["tempo"])

    def _tabelle(self, tage, tempo_alle):
        t = self.tabelle
        t.setSortingEnabled(False)
        t.clear()
        for k, e in rs.je_buch(tage).items():
            info = self.stat.buecher.get(k, {})
            buch = self.zuordnung.get(k)
            titel = getattr(buch, "titel_anzeige", None) or getattr(buch, "titel", None) or info.get("titel") or "?"
            autor = getattr(buch, "autor", None) or info.get("autor") or ""
            lesen = getattr(buch, "lesen", None) if buch is not None else None
            tp = rs.tempo(e["zeit"], e["seiten"])
            gesamt = rs.je_buch([x for x in self.stat.tage if x[1] == k]).get(k, e)
            rest = rs.restzeit(lesen, rs.tempo(gesamt["zeit"], gesamt["seiten"]), tempo_alle)
            werte = (titel, autor, reading.zeit_text(e["zeit"]), str(e["seiten"]),
                     rs.zahl_text("tempo", tp) if tp else "–", str(e["tage"]), e["letzter"],
                     reading.status_text(lesen) if buch is not None else "", reading.zeit_text(rest))
            sort = (titel.casefold(), autor.casefold(), e["zeit"], e["seiten"], tp, e["tage"], e["letzter"],
                    reading.sortierwert(lesen) if buch is not None else (-1, 0), rest)
            it = _Zeile(list(werte))
            for i, s in enumerate(sort):
                it.setData(i, Qt.UserRole, s)
            for i in (2, 3, 4, 5, 8):
                it.setTextAlignment(i, Qt.AlignRight | Qt.AlignVCenter)
            it.buch = buch
            if buch is None:
                it.setToolTip(0, _("Not in the opened folder (only known from KOReader's statistics)."))
                for i in range(len(SPALTEN)):
                    it.setForeground(i, QColor(theme.farben()["hinweis"]))
            t.addTopLevelItem(it)
        t.setSortingEnabled(True)

    # ================================================================ Bedienung
    def _zeitraum_gewaehlt(self, *a):
        self.zeitraum = self.zeitwahl.currentData() or "12m"
        self.wahl = -1
        self._fuellen()

    def _art_gewaehlt(self, *a):
        self.art = self.artwahl.currentData() or "zeit"
        self.diagramm.setzen(self.balken, self.art, self.wahl)

    def _balken_gewaehlt(self, i):
        if self.seite is None or (i == self.wahl):
            return
        self.wahl = i
        self._fuellen()

    def _oeffnen(self, it):
        if it is not None and getattr(it, "buch", None) is not None:
            self.app.buch_oeffnen(it.buch)

    def _breite_gezogen(self, i, __, neu):
        if 0 <= i < len(SPALTEN):
            self.app.e.setdefault("statistik_spalten", {})[SPALTEN[i][0]] = neu
