# -*- coding: utf-8 -*-
"""
workbench_bookshelf.py - Unterseite Bookshelf der KOReader-Werkbank (bis 2.7 zusammen mit Bookends in
workbench_plugins.py). Nur Oberfläche; Dateiformat und Logik in preview/plugins.py, Regale in
ui/workbench_shelves.py, KOReader-Steuerung in preview/workbench.py.

Eine Änderung startet die Werkbank nach PAUSE_BOOKSHELF auf dem Startbildschirm neu (~1,2 s).

Ablauf (wie Bookends, ui/workbench_bookends.py): Änderungen sind erst ein Entwurf und wirken nur in der Werkbank
(Wegwerf-Kopie des Profils). "Ins Profil speichern" schreibt sie ins KOReader-Profil, "Verwerfen" liest das
Profil neu. Bei jedem Neustart der Werkbank schreibt in_kopie() die Entwürfe in die neue Kopie.
Entwurf und Auswahl hängen an der Seite, nicht an den Widgets (Sprachwechsel ohne Neustart).
"""
import copy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QGridLayout, QLabel, QPlainTextEdit, QPushButton,
                               QRadioButton, QSpinBox, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)

from bookbench.i18n import _
from bookbench.preview import plugins as kpl
from bookbench.ui import dialogs
from bookbench.ui import workbench_colors as wfa
from bookbench.ui import workbench_shelves as wsh
from bookbench.ui.workbench_base import (BREITE, SymbolSeite, Wahl, alle_items, baum, gewaehlt_id, gleich, hinweis,
                                         leeren, menueknopf, mit_symbolen, waehlen, zahl_oder_leer, zahlfeld,
                                         zeile)

PAUSE_BOOKSHELF = 900                             # ms, dann Neustart (länger: kostet ~1,2 s)


class BookshelfSeite(SymbolSeite):
    plugin = kpl.BOOKSHELF
    titel = "Bookshelf"

    def __init__(self, bereich):
        super().__init__(bereich)
        self.datei_werte = None                   # settings.lua im Profil (dict), None = nicht geladen
        self.aenderungen = {}                     # Entwurf: Schlüssel -> Wert (None = löschen)
        self._laden = False
        self.hero_kennung = "metadata"
        self.auswahl = {}                         # Liste -> gewählte Kennung (übersteht den Neuaufbau)
        self._deko = {}

    # ------------------------------------------------------------------ Aufbau
    def inhalt_bauen(self):
        self.felder = {}                          # Schlüssel -> Widget (feste Auswahl, Schalter)
        self.wahlen = {}                          # Name -> (QComboBox, [(wert, text)], holen(), setzen(wert))
        self.farb_felder = {}
        self.familie = self.symbolfamilie()
        self.lay.addWidget(hinweis(_("Bookshelf has no way to reload its settings while running: after a change the "
                                     "workbench restarts on the start screen (about a second)."), BREITE))
        self.lay.addWidget(QLabel(_("Start screen shows:")))
        self.start_gruppe = QButtonGroup(self.rahmen)
        self.start_knopf = {}
        for wert, text in (("beispiel", _("sample books")), ("bibliothek", _("the opened library"))):
            r = self.start_knopf[wert] = QRadioButton(text)
            r.setStyleSheet("QRadioButton { margin-left: 12px; }")
            r.toggled.connect(lambda an, w=wert: an and self.bereich.startbuecher_setzen(w))
            self.start_gruppe.addButton(r)
            self.lay.addWidget(r)
        self.startbuecher_zeigen(beim_bauen=True)

        def gitter(i):
            g = QGridLayout(i)
            g.setContentsMargins(0, 0, 0, 0)
            g.setColumnStretch(1, 1)
            return g
        def feste(gruppe, offen=False):
            gtext = dict(kpl.BOOKSHELF_GRUPPEN)[gruppe]
            g = gitter(self._abschnitt(gruppe, _(gtext), offen=offen))
            r = 0
            for schl, gr, text, art, vorgabe, wahl in kpl.BOOKSHELF_WERTE:
                if gr != gruppe:
                    continue
                if art == "an":
                    w = QCheckBox(_(text))
                    w.toggled.connect(lambda *a, s=schl: self._wert_geaendert(s))
                    g.addWidget(w, r, 0, 1, 2)
                elif art == "zahl":
                    g.addWidget(QLabel(_(text)), r, 0)
                    w = zahlfeld(lambda s=schl: self._wert_geaendert(s))
                    g.addWidget(w, r, 1, Qt.AlignLeft)
                else:
                    g.addWidget(QLabel(_(text)), r, 0)
                    w = QComboBox()
                    w.addItems([_(t) for __, t in wahl])
                    w.activated.connect(lambda *a, s=schl: self._wert_geaendert(s))
                    g.addWidget(w, r, 1, Qt.AlignLeft)
                self.felder[schl] = w
                r += 1

        # == Reiter (seit 2.2)
        self._reiter("aussehen", _("Appearance"))
        self.g_theme = gitter(self._abschnitt("theme", _("Themes")))
        self.g_hintergrund = gitter(self._abschnitt("hintergrund", _("Wallpaper"), offen=False))
        self.g_brett = gitter(self._abschnitt("brett", _("Plank"), offen=False))
        self.g_deko = gitter(self._abschnitt("deko", _("Decoration (ornaments)"), offen=False))
        self._farben_bauen(gitter(self._abschnitt("farben", _("Colours"), offen=False)))
        self._reiter("start", _("Home"))
        self._hero_bauen(self._abschnitt("hero", _("Top panel")))
        self._module_bauen(self._abschnitt("module", _("Modules in the top panel"), offen=False))
        self._reiter("navigation", _("Navigation"))
        self._menue_bauen(self._abschnitt("startmenue", _("Start menu")))
        self._regale_bauen(self._abschnitt("regale", _("Shelves"), offen=False))
        feste("leisten")
        self._reiter("anordnung", _("Layout"))
        feste("anordnung", offen=True)
        for gruppe in ("schrift", "cover", "anzeige"):
            feste(gruppe)

        # -- alle Schlüssel
        self._reiter("alle", _("All"))
        i = self._flaeche("alle")
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(hinweis(_("For everything not on the other tabs. Double-click a simple value to change it; tables "
                                "(shelves, modules) only on the other tabs or in Bookshelf itself. \"Default\" "
                                "removes the key, then Bookshelf's default applies."), BREITE))
        self.baum = baum(2, 10)
        self.baum.setHeaderHidden(False)
        self.baum.setHeaderLabels([_("Key"), _("Value")])
        self.baum.itemDoubleClicked.connect(lambda *a: self.schluessel_bearbeiten())
        self.baum.currentItemChanged.connect(lambda *a: self._merken("alle", self.baum))
        lay.addWidget(self.baum)
        k1, k2 = QPushButton(_("Change …")), QPushButton(_("Default"))
        k1.clicked.connect(self.schluessel_bearbeiten)
        k2.clicked.connect(self.schluessel_loeschen)
        lay.addWidget(zeile(k1, k2))
        if self.info:
            self._kopf_zeigen()
        if self.datei_werte is not None:
            self._dynamisch_bauen()
            self._formular_fuellen()

    def startbuecher_zeigen(self, beim_bauen=False):
        if not (beim_bauen or self.gebaut()):              # beim Bauen ist rahmen noch nicht gesetzt
            return
        wert = self.app.e.get("werkbank_startbuecher") or "beispiel"
        for w, r in self.start_knopf.items():
            r.blockSignals(True)
            r.setChecked(w == wert)
            r.blockSignals(False)

    def _merken(self, name, baum):
        if not self._laden:
            self.auswahl[name] = gewaehlt_id(baum)

    # ------------------------------------------------------------------ Oberer Bereich (Hero-Karte)
    def _hero_bauen(self, i):
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        self.hero_modus = Wahl(kpl.HERO_MODUS, self._hero_modus_geaendert)
        lay.addWidget(zeile(_("Shows"), self.hero_modus))
        lay.addWidget(hinweis(_("Lines of the hero card (the current book):")))
        self.hero_wahl = QComboBox()
        self.hero_wahl.activated.connect(self._hero_gewaehlt)
        self.hero_an = QCheckBox(_("Shown"))
        self.hero_an.toggled.connect(lambda *a: self._hero_uebernehmen())
        lay.addWidget(zeile(self.hero_wahl, self.hero_an))
        self.hero_text = QPlainTextEdit()
        self.hero_text.setFixedHeight(self.hero_text.fontMetrics().lineSpacing() * 2 + 14)
        mit_symbolen(self.hero_text, self.familie)
        self.hero_text.textChanged.connect(self._hero_uebernehmen)
        lay.addWidget(self.hero_text)
        self.hero_token = menueknopf(_("Insert token"))
        self.hero_untertitel = QPushButton(_("Subtitle"))
        self.hero_untertitel.clicked.connect(self._hero_untertitel)
        k = QPushButton(_("Default"))
        k.clicked.connect(self._hero_zuruecksetzen)
        lay.addWidget(zeile(self.hero_token, self.hero_untertitel, k))
        self.hero_groesse = zahlfeld(self._hero_uebernehmen, breite=44)
        self.hero_ausrichtung = Wahl(kpl.HERO_AUSRICHTUNG, self._hero_uebernehmen)
        lay.addWidget(zeile(_("Size"), self.hero_groesse, self.hero_ausrichtung))
        self.hero_schrift = QComboBox()
        self.hero_schrift.setMinimumContentsLength(16)
        self.hero_schrift.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.hero_schrift.setToolTip(_("Default: Bookshelf's UI font (or KOReader's). Bookshelf's own fonts and the "
                                       "fonts of the profile can be chosen."))
        self.hero_schrift.activated.connect(lambda *a: (self._kursiv_freigeben(), self._hero_uebernehmen()))
        lay.addWidget(zeile(_("Font"), self.hero_schrift))
        self._hero_schriften = None                        # [(wert, name)], beim ersten Füllen gelesen
        self.hero_fett, self.hero_kursiv = QCheckBox(_("Bold")), QCheckBox(_("Italic"))
        self.hero_kursiv.setToolTip(_("Bookshelf takes the italic file of the font (e.g. …-Italic.ttf) if there is one"))
        self.hero_gross = QCheckBox(_("Capitals"))
        for c in (self.hero_fett, self.hero_kursiv, self.hero_gross):
            c.toggled.connect(lambda *a: self._hero_uebernehmen())
        lay.addWidget(zeile(self.hero_fett, self.hero_kursiv, self.hero_gross))
        self.hero_tags_rahmen = QWidget()
        g = QGridLayout(self.hero_tags_rahmen)
        g.setContentsMargins(0, 0, 0, 0)
        self.hero_tags = {}
        for n, (feld, text) in enumerate(kpl.HERO_TAGS):
            c = self.hero_tags[feld] = QCheckBox(_(text))
            c.toggled.connect(lambda *a: self._hero_uebernehmen())
            g.addWidget(c, n // 3, n % 3)
        self.hero_zeilen = zahlfeld(self._hero_uebernehmen, breite=36)
        g.addWidget(zeile(_("Rows at most"), self.hero_zeilen), 2, 0, 1, 3)
        lay.addWidget(self.hero_tags_rahmen)
        self.hero_hinweis = hinweis("", BREITE)
        lay.addWidget(self.hero_hinweis)

    def _hero_werte(self):
        """Einstellungen mit Entwurf, für hero_zeile()."""
        return {"hero_regions": self._wert("hero_regions")}

    def _hero_wahl_fuellen(self):
        w = self._hero_werte()
        self.hero_wahl.blockSignals(True)
        self.hero_wahl.clear()
        self.hero_wahl.addItems([_(t) + ("" if kpl.hero_zeile(w, k).get("disabled") else "  ✓")
                                 for k, t in kpl.HERO_ZEILEN])
        self.hero_wahl.setCurrentIndex([k for k, __ in kpl.HERO_ZEILEN].index(self.hero_kennung))
        self.hero_wahl.blockSignals(False)

    def _hero_fuellen(self):
        alt, self._laden = self._laden, True
        try:
            w = self._hero_werte()
            self.hero_modus.setzen(self._wert("hero_area_mode", "currently_reading"))
            self._hero_wahl_fuellen()
            kennung = self.hero_kennung
            z = kpl.hero_zeile(w, kennung)
            self.hero_an.setChecked(not z.get("disabled"))
            mit_text = kennung not in kpl.HERO_OHNE_VORLAGE
            self.hero_text.setPlainText((z.get("template") or "") if mit_text else "")
            self.hero_text.setReadOnly(not mit_text)
            self.hero_text.setEnabled(mit_text)
            for knopf in (self.hero_token, self.hero_untertitel, self.hero_fett, self.hero_kursiv, self.hero_schrift):
                knopf.setEnabled(mit_text)
            self._hero_schrift_zeigen(z.get("font_face") if mit_text else None)
            self.hero_kursiv.setChecked(bool(z.get("italic")))
            self._kursiv_freigeben(mit_text)
            fs = z.get("font_size", "")
            self.hero_groesse.setText("" if fs in ("", None) else str(fs))
            self.hero_ausrichtung.setzen(z.get("alignment", "left"))
            self.hero_fett.setChecked(bool(z.get("bold")))
            self.hero_gross.setChecked(bool(z.get("uppercase")))
            self.hero_gross.setEnabled(mit_text and kennung != "description")
            self.hero_tags_rahmen.setVisible(kennung == "tags")
            if kennung == "tags":
                for feld, c in self.hero_tags.items():
                    c.setChecked(z.get(feld, True) is not False)
                self.hero_zeilen.setText(str(z.get("max_rows", 2)))
            text = {
                "rating": _("Stars to tap; only on/off, size and alignment."),
                "tags": _("Buttons for author, series, collections, genres and folder, each can be hidden."),
                "metadata": _("An extra line between author and description; Bookshelf puts the series here by "
                              "default. \"Subtitle\" puts the book's subtitle here (needs the Bookbench patch "
                              "2-bookbench-subtitle, page Patches)."),
            }.get(kennung, _("Tokens like in Bookshelf's line editor, [if:token]…[/if] shows a part only if the token "
                             "has a value. Empty = the line is left out."))
            if kennung in ("title", "author", "metadata"):
                text += "\n" + _("[size=-6] (or +2, or 12) starts a smaller (larger) line below, not bold - "
                                  "Bookshelf alone ignores size tags here, the Bookbench patch 2-bookbench-subtitle "
                                  "does it. \"Subtitle\" in the Title line adds it that way.")
            if mit_text and "%subtitle" in self._hero_text_lesen() and not self._untertitel_patch():
                text += "\n" + _("⚠ %subtitle needs the patch 2-bookbench-subtitle in the profile (page Patches).")
            self.hero_hinweis.setText(text)
            self._hero_token_menue_fuellen()
        finally:
            self._laden = alt

    def _untertitel_patch(self):
        return (self.ko / "patches" / "2-bookbench-subtitle.lua").is_file()

    def _hero_token_menue_fuellen(self):
        m = self.hero_token.menu()
        m.clear()
        gruppen = {}
        tokens = list(kpl.bookshelf_tokens(self.info["ordner"])) if self.info else []
        tokens.append(("Bookbench", "%subtitle", _("Subtitle from the EPUB (needs the Bookbench patch)")))
        patch = self._untertitel_patch()
        tokens = [x for x in tokens if kpl.hero_token_erlaubt(x[1], self.hero_kennung, patch)]   # was Bookshelf hier verwirft
        for gruppe, token, text in tokens:
            if gruppe not in gruppen:
                gruppen[gruppe] = m.addMenu(gruppe)
            gruppen[gruppe].addAction(f"{token}  –  {text}", lambda t=token: self._hero_einfuegen(t))

    def _hero_einfuegen(self, token):
        if self.hero_text.isReadOnly():
            return
        self.hero_text.insertPlainText(token)
        self.hero_text.setFocus()

    def _hero_untertitel(self):
        """Untertitel in die Zeile setzen (Metadata: ersetzt die Reihe; Titel: als kleinere Zeile darunter über
        [size=-6], seit 2.8-beta4 vom Bookbench-Patch umgesetzt; sonst ans Ende)."""
        if self.hero_kennung == "metadata":
            text = kpl.HERO_UNTERTITEL
        elif self.hero_kennung == "title":
            alt = self._hero_text_lesen()
            text = alt if kpl.HERO_UNTERTITEL in alt else (alt + kpl.HERO_UNTERTITEL_KLEIN).strip()
        else:
            text = (self._hero_text_lesen() + " " + kpl.HERO_UNTERTITEL).strip()
        self.hero_text.setPlainText(text)

    def _hero_text_lesen(self):
        return self.hero_text.toPlainText().strip("\n")

    def _hero_gewaehlt(self, i):
        self.hero_kennung = kpl.HERO_ZEILEN[i][0]
        self._hero_fuellen()

    def _kursiv_freigeben(self, mit_text=True):
        """Kursiv nur, wenn Bookshelf zur gewählten Schrift eine Kursiv-Datei findet (sonst ausgegraut und aus)."""
        wert = self.hero_schrift.currentData()
        if not hasattr(self, "_kursiv_cache"):
            self._kursiv_cache = {}
        if wert not in self._kursiv_cache:
            from bookbench.preview import emulator as kv
            art = (kv.profil_stand(self.bereich.profil)["geraet"] or {}).get("art") or "kobo"
            self._kursiv_cache[wert] = kpl.kursiv_vorhanden(wert, self.bereich.profil, art,
                                                            (self.info or {}).get("ordner"))
        geht = self._kursiv_cache[wert]
        self.hero_kursiv.setEnabled(bool(mit_text and geht))
        self.hero_kursiv.setToolTip(_("Bookshelf takes the italic file of the font (e.g. …-Italic.ttf) if there is one")
                                    if geht else _("This font has no italic file in the profile; put one next to it "
                                                   "(e.g. …-Italic.ttf) to use italic."))
        if not geht and self.hero_kursiv.isChecked():
            alt = self.hero_kursiv.blockSignals(True)
            self.hero_kursiv.setChecked(False)
            self.hero_kursiv.blockSignals(alt)

    def _hero_schrift_zeigen(self, wert):
        """Klappliste Schrift füllen (einmal je Laden) und den Wert der Zeile wählen."""
        if self._hero_schriften is None:
            from bookbench.preview import emulator as kv
            art = (kv.profil_stand(self.bereich.profil)["geraet"] or {}).get("art") or "kobo"
            self._hero_schriften = kpl.hero_schriften(self.bereich.profil, art)
        alt = self.hero_schrift.blockSignals(True)
        self.hero_schrift.clear()
        self.hero_schrift.addItem(_("Default"), None)
        for w, name in self._hero_schriften:
            self.hero_schrift.addItem(name, w)
        if wert:
            i = self.hero_schrift.findData(wert)
            if i < 0:                                      # nicht im Profil (anderes Gerät): trotzdem zeigen
                self.hero_schrift.addItem(str(wert).rsplit("/", 1)[-1] + " ⚠", wert)
                i = self.hero_schrift.count() - 1
            self.hero_schrift.setCurrentIndex(i)
        self.hero_schrift.blockSignals(alt)

    def hero_waehlen(self, kennung):
        self.hero_kennung = kennung
        self._hero_fuellen()

    def _hero_uebernehmen(self):
        if self._laden or self.datei_werte is None:
            return
        k = self.hero_kennung
        felder = {"disabled": None if self.hero_an.isChecked() else True}
        try:
            g = zahl_oder_leer(self.hero_groesse.text())
        except ValueError:
            return
        felder["font_size"] = None if g is None else int(g)
        felder["alignment"] = self.hero_ausrichtung.wert()
        if k not in kpl.HERO_OHNE_VORLAGE:
            felder["template"] = self._hero_text_lesen()
            felder["bold"] = bool(self.hero_fett.isChecked())
            i = self.hero_schrift.currentIndex()
            felder["font_face"] = self.hero_schrift.itemData(i) if i > 0 else None
            felder["italic"] = True if self.hero_kursiv.isChecked() else None
            if k != "description":
                felder["uppercase"] = bool(self.hero_gross.isChecked())
        if k == "tags":
            for feld, c in self.hero_tags.items():
                felder[feld] = bool(c.isChecked())
            try:
                n = zahl_oder_leer(self.hero_zeilen.text())
            except ValueError:
                return
            felder["max_rows"] = None if n is None else max(1, min(5, int(n)))
        neu = kpl.hero_aendern(self._hero_werte(), k, **felder)
        self._hero_setzen(neu)

    def _hero_setzen(self, neu):
        """hero_regions als Ganzes in den Entwurf (ohne das Formular neu zu füllen, damit das Textfeld beim
        Tippen den Cursor behält)."""
        im_profil = (self.datei_werte or {}).get("hero_regions")
        if gleich(neu, im_profil):
            self.aenderungen.pop("hero_regions", None)
        else:
            self.aenderungen["hero_regions"] = neu
        self._hero_wahl_fuellen()
        self.stand_zeigen()
        self._planen(PAUSE_BOOKSHELF, self.ins_bild)

    def _hero_zuruecksetzen(self):
        if self.datei_werte is None:
            return
        neu = kpl.hero_zuruecksetzen(self._hero_werte(), self.hero_kennung)
        im_profil = (self.datei_werte or {}).get("hero_regions")
        if gleich(neu, im_profil):
            self.aenderungen.pop("hero_regions", None)
        else:
            self.aenderungen["hero_regions"] = neu
        self._formular_fuellen()
        self._planen(PAUSE_BOOKSHELF, self.ins_bild)

    def _hero_modus_geaendert(self):
        if self._laden or self.datei_werte is None:
            return
        self._setzen("hero_area_mode", self.hero_modus.wert(), "currently_reading")

    # ------------------------------------------------------------------ Listen: Module, Startmenü, Regale
    def _knoepfe(self, lay, knoepfe, spalten=3):
        g = QGridLayout()
        erg = {}
        for n, (text, fn) in enumerate(knoepfe):
            if fn is None:
                w = menueknopf(text)
                w.setSizePolicy(QPushButton().sizePolicy())
            else:
                w = QPushButton(text)
                w.clicked.connect(lambda *a, fn=fn: fn())
            g.addWidget(w, n // spalten, n % spalten)
            erg[text] = w
        lay.addLayout(g)
        return erg

    def _liste_setzen(self, schl, neu, zaehler=None, waehlen=None):
        if zaehler is not None:
            self.aenderungen[zaehler[0]] = zaehler[1]
        if self._vorgabe(schl):                   # Vorgabe wird zur Liste: Merker wie Bookshelf beim Anlegen
            for k, v in kpl.VORGABE_MERKER.get(schl, {}).items():
                if (self.datei_werte or {}).get(k) is None:
                    self.aenderungen[k] = v
        for name in ("module", "menue", "regale"):
            if waehlen:
                self.auswahl[name] = waehlen
        self._setzen(schl, neu, neu_bauen=schl == "tabs")

    # -- Module im oberen Bereich
    def _module_bauen(self, i):
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        self.mod_hinweis = hinweis("", BREITE)
        lay.addWidget(self.mod_hinweis)
        self.mod_baum = baum(2, 6)
        self.mod_baum.setHeaderHidden(False)
        self.mod_baum.setHeaderLabels([_("Module"), _("Position")])
        self.mod_baum.currentItemChanged.connect(lambda *a: (self._merken("module", self.mod_baum),
                                                             self._mod_position_zeigen()))
        lay.addWidget(self.mod_baum)
        k = self._knoepfe(lay, ((_("Add"), None), (_("Up"), lambda: self._mod_schieben(-1)),
                                (_("Down"), lambda: self._mod_schieben(1)), (_("Remove"), self._mod_entfernen),
                                (_("Choice"), None)))
        self.mod_neu, self.mod_wahl = k[_("Add")], k[_("Choice")]
        self.mod_auto = QCheckBox(_("Place automatically"))
        self.mod_auto.toggled.connect(lambda *a: self._mod_position_uebernehmen())
        lay.addWidget(self.mod_auto)
        g = QGridLayout()
        self.mod_pos = {}
        for n, (feld, text) in enumerate(zip(kpl.POSITION, (_("Page"), _("Column"), _("Row"), _("Width"),
                                                             _("Height")))):
            g.addWidget(QLabel(text), n // 3, (n % 3) * 2)
            sp = self.mod_pos[feld] = QSpinBox()
            sp.setRange(1, 12)
            sp.valueChanged.connect(lambda *a: self._mod_position_uebernehmen())
            g.addWidget(sp, n // 3, (n % 3) * 2 + 1)
        g.setColumnStretch(6, 1)
        lay.addLayout(g)
        lay.addWidget(hinweis(_("Positions in grid cells. The top panel has 1 or 2 rows and 2 to 8 columns, depending "
                                "on the screen; Bookshelf moves a module that does not fit or overlaps another. Action, "
                                "shelf and ornament ask for their choice when added; \"Choice\" changes it."), BREITE))

    def _modulnamen(self):
        if not hasattr(self, "_mod_namen") and self.info:
            self._mod_namen = kpl.micromodule(self.info["ordner"])
        return getattr(self, "_mod_namen", [])

    def _vorgabe(self, schl):
        """True, solange die Liste nicht in der Datei (oder im Entwurf) steht: dann gilt Bookshelfs Vorgabe."""
        return not isinstance(self._wert(schl), list)

    def _liste(self, schl):
        """Liste aus Datei/Entwurf, sonst Bookshelfs Vorgabe (seit 2.2-beta4)."""
        w = self._wert(schl)
        if isinstance(w, list):
            return w
        werte = dict(self.datei_werte or {})
        werte.update({k: v for k, v in self.aenderungen.items() if v is not None})
        return kpl.liste_vorgabe(schl, werte)

    def _vorgabe_hinweis(self, schl):
        return _("Bookshelf's defaults - not in the file yet; the first change here writes them (with the names in "
                 "Bookbench's language).") if self._vorgabe(schl) else ""

    def _mod_liste(self):
        return self._liste(kpl.MODULE_SCHLUESSEL[0])

    def _mod_fuellen(self):
        liste = self._mod_liste()
        b = self.mod_baum
        b.clear()
        titel = {m["key"]: _(m["titel"]) for m in self._modulnamen()}
        for e in liste or []:
            if not isinstance(e, dict) or not e.get("id"):
                continue
            at = e.get("at")
            pos = (_("page {seite}: {spalte}/{reihe}, {w}×{h}").format(
                seite=at.get("page"), spalte=at.get("col"), reihe=at.get("row"), w=at.get("w"), h=at.get("h"))
                   if isinstance(at, dict) else _("automatic"))
            name = titel.get(e.get("module"), e.get("module", "?"))
            detail = self._einrichtung_text(e)
            it = QTreeWidgetItem([name + (f": {detail}" if detail else ""), pos])
            it.setData(0, Qt.UserRole, e["id"])
            b.addTopLevelItem(it)
        waehlen(b, self.auswahl.get("module"))
        self.mod_hinweis.setText(self._vorgabe_hinweis(kpl.MODULE_SCHLUESSEL[0]))
        self.mod_hinweis.setVisible(bool(self.mod_hinweis.text()))
        m = self.mod_neu.menu()
        m.clear()
        for mod in self._modulnamen():
            text = f"{_(mod['titel'])}  –  {_(mod['text'])}" if mod["text"] else _(mod["titel"])
            if mod["key"] in kpl.MODULE_MIT_EINRICHTUNG:          # mit Auswahl als Untermenü (seit 2.2-beta4)
                self._einrichtung_menue(m.addMenu(text), mod["key"],
                                        lambda felder, k=mod["key"]: self._mod_hinzufuegen(k, felder))
            else:
                m.addAction(text, lambda k=mod["key"]: self._mod_hinzufuegen(k))
        self._mod_position_zeigen()

    def _mod_position_zeigen(self):
        alt, self._laden = self._laden, True
        try:
            l, n = kpl.eintrag_suchen(self._mod_liste() or [], gewaehlt_id(self.mod_baum))
            e = l[n] if l is not None else None
            at = e.get("at") if e else None
            self.mod_auto.setChecked(e is not None and not isinstance(at, dict))
            self.mod_auto.setEnabled(e is not None)
            art = e.get("module") if e else None
            self.mod_wahl.setEnabled(art in kpl.MODULE_MIT_EINRICHTUNG)
            self.mod_wahl.menu().clear()
            if art in kpl.MODULE_MIT_EINRICHTUNG:
                self._einrichtung_menue(self.mod_wahl.menu(), art,
                                        lambda felder, k=e["id"]: self._mod_einrichten(k, felder))
            for feld, sp in self.mod_pos.items():
                sp.setValue(int(at.get(feld, 1)) if isinstance(at, dict) else 1)
                sp.setEnabled(isinstance(at, dict))
        finally:
            self._laden = alt

    def _mod_position_uebernehmen(self):
        if self._laden:
            return
        kennung = gewaehlt_id(self.mod_baum)
        liste = self._mod_liste()
        if not kennung or liste is None:
            return
        if self.mod_auto.isChecked():
            neu = kpl.aendern(liste, kennung, at=None)
        else:
            neu = kpl.aendern(liste, kennung, at={feld: max(1, min(12, sp.value())) for feld, sp in self.mod_pos.items()})
        self._liste_setzen(kpl.MODULE_SCHLUESSEL[0], neu, waehlen=kennung)

    def _mod_hinzufuegen(self, modul, felder=None):
        liste = self._mod_liste()
        werte = dict(self.datei_werte or {})
        werte.update({k: v for k, v in self.aenderungen.items() if v is not None})
        kennung, zaehler = kpl.neue_id(werte, kpl.MODULE_SCHLUESSEL[1], kpl.MODULE_SCHLUESSEL[2])
        neu = copy.deepcopy(liste) + [{"id": kennung, "type": "module", "module": modul, **(felder or {})}]
        self._liste_setzen(kpl.MODULE_SCHLUESSEL[0], neu, (kpl.MODULE_SCHLUESSEL[1], zaehler), waehlen=kennung)

    # Module mit Auswahl (seit 2.2-beta4; Bookshelf micromodules/action|shelf|ornament.lua on_add)
    def _einrichtung_menue(self, m, art, fn):
        """Untermenü mit den Möglichkeiten für Aktion (Bookshelfs Standard-Aktionen), Regal (Regale mit Büchern) oder
        Ornament (Stücke des Profils); fn(felder) mit den Feldern, die Bookshelf am Eintrag speichert."""
        if art == "action":
            for v in kpl.startmenue_aktionen():
                felder = {k: copy.deepcopy(w) for k, w in v.items() if k not in ("type", "scope")}
                felder["label"] = _(v["label"])
                m.addAction(_(v["label"]), lambda f=felder: fn(f))
        elif art == "shelf":
            regale = [t for t in self._regale() if kpl.ist_buchregal(t)]
            for t in regale:
                m.addAction(kpl.regal_name(t) + ("" if t.get("enabled") is not False else " " + _("(hidden)")),
                            lambda k=t["id"]: fn({"tab_id": k}))
            if not regale:
                m.addAction(_("No shelf with books (stacks don't count).")).setEnabled(False)
        elif art == "ornament":
            deko = kpl.dekoration(self.ko)
            for paket, teile in deko.items():
                ziel = m.addMenu(paket) if paket else m
                for teil in teile:
                    ziel.addAction(teil.rsplit("/", 1)[-1].rsplit(".", 1)[0], lambda t=teil: fn({"ornament": t}))
            if not deko:
                m.addAction(_("No ornaments in the profile.")).setEnabled(False)

    def _einrichtung_text(self, e):
        art = e.get("module")
        if art == "action":
            return str(e.get("label") or "")
        if art == "shelf":
            t = next((t for t in self._regale() if isinstance(t, dict) and t.get("id") == e.get("tab_id")), None)
            return kpl.regal_name(t) if t else (str(e.get("tab_id")) + " ⚠" if e.get("tab_id") else "")
        if art == "ornament":
            return str(e.get("ornament") or "").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return ""

    def _mod_einrichten(self, kennung, felder):
        liste = self._mod_liste()
        l, n = kpl.eintrag_suchen(liste, kennung)
        if l is None:
            return
        neu = copy.deepcopy(liste)
        l2, n2 = kpl.eintrag_suchen(neu, kennung)
        e = l2[n2]
        for k in ("label", "icon", "action", "menu_path", "menu_toggle", "plugin", "internal"):
            if "label" in felder or "action" in felder or "menu_path" in felder:
                e.pop(k, None)
        e.update(copy.deepcopy(felder))
        self._liste_setzen(kpl.MODULE_SCHLUESSEL[0], neu, waehlen=kennung)

    def _mod_schieben(self, schritt):
        kennung, liste = gewaehlt_id(self.mod_baum), self._mod_liste()
        if kennung and liste is not None:
            self._liste_setzen(kpl.MODULE_SCHLUESSEL[0], kpl.verschieben(liste, kennung, schritt), waehlen=kennung)

    def _mod_entfernen(self):
        kennung, liste = gewaehlt_id(self.mod_baum), self._mod_liste()
        if kennung and liste is not None:
            self._liste_setzen(kpl.MODULE_SCHLUESSEL[0], kpl.entfernen(liste, kennung))

    # -- Startmenü
    def _menue_bauen(self, i):
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        self.menue_hinweis = hinweis("", BREITE)
        lay.addWidget(self.menue_hinweis)
        self.menue_baum = baum(1, 9)
        self.menue_baum.setRootIsDecorated(True)
        self.menue_baum.itemDoubleClicked.connect(lambda *a: self._menue_umbenennen())
        self.menue_baum.currentItemChanged.connect(lambda *a: self._merken("menue", self.menue_baum))
        lay.addWidget(self.menue_baum)
        k = self._knoepfe(lay, ((_("Add"), None), (_("Up"), lambda: self._menue_schieben(-1)),
                                (_("Down"), lambda: self._menue_schieben(1)), (_("Folder"), None),
                                (_("Rename …"), self._menue_umbenennen), (_("Remove"), self._menue_entfernen)))
        self.menue_neu, self.menue_ordner = k[_("Add")], k[_("Folder")]
        lay.addWidget(hinweis(_("A folder holds entries, one level deep as in Bookshelf. New entries are Bookshelf's "
                                "standard ones; other actions and icons are set in Bookshelf's start menu editor."),
                              BREITE))

    def _menue_liste(self):
        return self._liste(kpl.STARTMENUE_SCHLUESSEL[0])

    def _menue_text(self, e, titel):
        art = e.get("type")
        if art == "divider":
            return "──────────"
        if art == "module":
            return "▣ " + titel.get(e.get("module"), e.get("module", "?"))
        return str(e.get("label") or "?")

    def _menue_fuellen(self):
        liste = self._menue_liste()
        b = self.menue_baum
        b.clear()
        titel = {m["key"]: _(m["titel"]) for m in self._modulnamen()}
        ordner = []
        for e in liste or []:
            if not isinstance(e, dict) or not e.get("id"):
                continue
            it = QTreeWidgetItem([self._menue_text(e, titel)])
            it.setData(0, Qt.UserRole, e["id"])
            b.addTopLevelItem(it)
            if e.get("type") == "folder":
                ordner.append(e)
                for c in e.get("children") or []:
                    if isinstance(c, dict) and c.get("id"):
                        ci = QTreeWidgetItem([self._menue_text(c, titel)])
                        ci.setData(0, Qt.UserRole, c["id"])
                        it.addChild(ci)
                it.setExpanded(True)
        waehlen(b, self.auswahl.get("menue"))
        self.menue_hinweis.setText(self._vorgabe_hinweis(kpl.STARTMENUE_SCHLUESSEL[0]))
        self.menue_hinweis.setVisible(bool(self.menue_hinweis.text()))
        m = self.menue_neu.menu()
        m.clear()
        m.addAction(_("Folder …"), self._menue_neuer_ordner)
        m.addAction(_("Divider"), lambda: self._menue_neu({"type": "divider"}))
        mm = m.addMenu(_("Module"))
        for mod in self._modulnamen():
            if mod["nur_oben"]:
                continue
            mm.addAction(_(mod["titel"]), lambda k=mod["key"]: self._menue_neu({"type": "module", "module": k}))
        sm = m.addMenu(_("Standard entry"))
        for vorlage in kpl.startmenue_aktionen():
            sm.addAction(_(vorlage["label"]), lambda v=vorlage: self._menue_neu({**copy.deepcopy(v),
                                                                                "label": _(v["label"])}))
        om = self.menue_ordner.menu()
        om.clear()
        for o in ordner:
            om.addAction(_("Into \"{name}\"").format(name=o.get("label", "?")),
                         lambda k=o["id"]: self._menue_in_ordner(k))
        om.addAction(_("Out of the folder"), lambda: self._menue_in_ordner(None))

    def _menue_neu(self, eintrag):
        liste = self._menue_liste()
        if liste is None:
            return
        werte = dict(self.datei_werte or {})
        werte.update({k: v for k, v in self.aenderungen.items() if v is not None})
        kennung, zaehler = kpl.neue_id(werte, kpl.STARTMENUE_SCHLUESSEL[1], kpl.STARTMENUE_SCHLUESSEL[2])
        neu = copy.deepcopy(liste)
        e = {"id": kennung, **eintrag}
        sel = gewaehlt_id(self.menue_baum)
        l, n = kpl.eintrag_suchen(neu, sel) if sel else (None, None)
        if l is not None and (l is neu or e["type"] not in ("folder", "divider")):
            l.insert(n + 1, e)                    # hinter dem gewählten Eintrag, in seiner Ebene
        else:
            neu.append(e)
        self._liste_setzen(kpl.STARTMENUE_SCHLUESSEL[0], neu, (kpl.STARTMENUE_SCHLUESSEL[1], zaehler), waehlen=kennung)

    def _menue_neuer_ordner(self):
        name = dialogs.eingabe(self.app, _("Start menu"), _("Name of the folder:"))
        if name and name.strip():
            self._menue_neu({"type": "folder", "label": name.strip(), "children": []})

    def _menue_umbenennen(self):
        kennung, liste = gewaehlt_id(self.menue_baum), self._menue_liste()
        if not kennung or liste is None:
            return
        l, n = kpl.eintrag_suchen(liste, kennung)
        if l is None or l[n].get("type") not in ("action", "folder"):
            self.app.status.set(_("Only entries and folders have a name."))
            return
        name = dialogs.eingabe(self.app, _("Start menu"), _("New name:"), l[n].get("label", ""))
        if name and name.strip():
            self._liste_setzen(kpl.STARTMENUE_SCHLUESSEL[0], kpl.aendern(liste, kennung, label=name.strip()),
                               waehlen=kennung)

    def _menue_schieben(self, schritt):
        kennung, liste = gewaehlt_id(self.menue_baum), self._menue_liste()
        if kennung and liste is not None:
            self._liste_setzen(kpl.STARTMENUE_SCHLUESSEL[0], kpl.verschieben(liste, kennung, schritt), waehlen=kennung)

    def _menue_in_ordner(self, ordner):
        kennung, liste = gewaehlt_id(self.menue_baum), self._menue_liste()
        if kennung and liste is not None:
            neu = kpl.in_ordner(liste, kennung, ordner)
            if neu == liste:
                self.app.status.set(_("Folders and dividers stay at the top level."))
                return
            self._liste_setzen(kpl.STARTMENUE_SCHLUESSEL[0], neu, waehlen=kennung)

    def _menue_entfernen(self):
        kennung, liste = gewaehlt_id(self.menue_baum), self._menue_liste()
        if not kennung or liste is None:
            return
        l, n = kpl.eintrag_suchen(liste, kennung)
        if l is not None and l[n].get("type") == "folder" and l[n].get("children") and not dialogs.frage(
                self.app, _("Start menu"), _("Remove the folder with its {n} entries?").format(n=len(l[n]["children"]))):
            return
        self._liste_setzen(kpl.STARTMENUE_SCHLUESSEL[0], kpl.entfernen(liste, kennung))

    # -- Regale
    def _regale_bauen(self, i):
        lay = QVBoxLayout(i)
        lay.setContentsMargins(0, 0, 0, 0)
        self.regal_hinweis = hinweis("", BREITE)
        lay.addWidget(self.regal_hinweis)
        self.regal_baum = baum(2, 8)
        self.regal_baum.setHeaderHidden(False)
        self.regal_baum.setHeaderLabels([_("Shelf"), _("Shown as")])
        self.regal_baum.itemDoubleClicked.connect(lambda *a: self._regal_umschalten())
        self.regal_baum.currentItemChanged.connect(lambda *a: (self._merken("regale", self.regal_baum),
                                                               self._regal_ansicht_zeigen()))
        lay.addWidget(self.regal_baum)
        k = self._knoepfe(lay, ((_("On/off"), self._regal_umschalten), (_("Up"), lambda: self._regal_schieben(-1)),
                                (_("Down"), lambda: self._regal_schieben(1)), (_("Rename …"), self._regal_umbenennen),
                                (_("Add"), None), (_("Remove"), self._regal_entfernen)))
        self.regal_neu = k[_("Add")]
        self.regal_knoepfe = list(k.values())
        self.regal_ansicht = Wahl(kpl.ANSICHTEN, self._regal_ansicht_uebernehmen)
        lay.addWidget(zeile(_("Shown as"), self.regal_ansicht))
        lay.addWidget(hinweis(_("☑ shown as a button above the shelf, ☐ hidden. Add > New shelf … makes one from a "
                                "folder, a collection, a stack per series and more; removed standard shelves can be "
                                "added again. Sorting and filters are set in Bookshelf."), BREITE))

    def _regal_liste(self):
        return self._liste("tabs")

    def _regale_fuellen(self):
        liste = self._regal_liste()
        b = self.regal_baum
        b.clear()
        ansichten = dict(kpl.ANSICHTEN)
        for e in liste or []:
            if not isinstance(e, dict) or not e.get("id"):
                continue
            text = ("☐ " if e.get("enabled") is False else "☑ ") + str(e.get("label") or e["id"])
            it = QTreeWidgetItem([text, _(ansichten.get(e.get("view_mode"), ansichten[None]))])
            it.setData(0, Qt.UserRole, e["id"])
            b.addTopLevelItem(it)
        waehlen(b, self.auswahl.get("regale"))
        self.regal_hinweis.setText(self._vorgabe_hinweis("tabs"))
        self.regal_hinweis.setVisible(bool(self.regal_hinweis.text()))
        m = self.regal_neu.menu()
        m.clear()
        m.addAction(_("New shelf …"), self.regal_neu_anlegen)
        m.addSeparator()
        vorhanden = {e.get("id") for e in liste or [] if isinstance(e, dict)}
        fehlend = [r for r in kpl.REGALE_EINGEBAUT if r["id"] not in vorhanden]
        for r in fehlend:
            m.addAction(_(r["label"]), lambda r=r: self._regal_hinzufuegen(r))
        if not fehlend:
            m.addAction(_("All standard shelves are there.")).setEnabled(False)
        quellen = {k: _(t) for k, t, __ in kpl.REGAL_QUELLEN}
        for i in range(b.topLevelItemCount()):                # Quelle als Tooltip
            it = b.topLevelItem(i)
            l, n = kpl.eintrag_suchen(liste, it.data(0, Qt.UserRole))
            q = (l[n].get("source") or {}) if l is not None else {}
            it.setToolTip(0, quellen.get(q.get("kind"), str(q.get("kind") or "?")) +
                          (f": {q['id']}" if q.get("id") else ""))
        self._regal_ansicht_zeigen()

    def _regal_ansicht_zeigen(self):
        alt, self._laden = self._laden, True
        try:
            l, n = kpl.eintrag_suchen(self._regal_liste() or [], gewaehlt_id(self.regal_baum))
            self.regal_ansicht.setzen(l[n].get("view_mode") if l is not None else None, aktiv=l is not None)
        finally:
            self._laden = alt

    def _regal_ansicht_uebernehmen(self):
        kennung, liste = gewaehlt_id(self.regal_baum), self._regal_liste()
        if self._laden or not kennung or liste is None:
            return
        self._liste_setzen("tabs", kpl.aendern(liste, kennung, view_mode=self.regal_ansicht.wert()), waehlen=kennung)

    def _regal_umschalten(self):
        kennung, liste = gewaehlt_id(self.regal_baum), self._regal_liste()
        if not kennung or liste is None:
            return
        l, n = kpl.eintrag_suchen(liste, kennung)
        an = l[n].get("enabled") is not False
        if an and sum(1 for e in liste if isinstance(e, dict) and e.get("enabled") is not False) <= 1:
            self.app.status.set(_("At least one shelf stays shown."))
            return
        self._liste_setzen("tabs", kpl.aendern(liste, kennung, enabled=not an), waehlen=kennung)

    def _regal_schieben(self, schritt):
        kennung, liste = gewaehlt_id(self.regal_baum), self._regal_liste()
        if kennung and liste is not None:
            self._liste_setzen("tabs", kpl.verschieben(liste, kennung, schritt), waehlen=kennung)

    def _regal_umbenennen(self):
        kennung, liste = gewaehlt_id(self.regal_baum), self._regal_liste()
        if not kennung or liste is None:
            return
        l, n = kpl.eintrag_suchen(liste, kennung)
        name = dialogs.eingabe(self.app, _("Shelves"), _("New name:"), l[n].get("label", ""))
        if name and name.strip():
            self._liste_setzen("tabs", kpl.aendern(liste, kennung, label=name.strip()), waehlen=kennung)

    def regal_neu_anlegen(self, ergebnis=None):
        """Fenster „Neues Regal“ (ergebnis: fertiges Regal statt des Fensters, für Tests)."""
        liste = self._regal_liste()
        if ergebnis is None:
            k = getattr(self.app, "kobo", None)
            wurzel = getattr(k, "wurzel", None)
            ordner = []
            if wurzel and Path(wurzel).is_dir():
                from bookbench.device import device as kg
                ordner = kpl.ordner_vom_reader(wurzel, kg.art_von(wurzel))
            f = wsh.RegalFenster(self.app, ordner, kpl.sammlungen(self.ko))
            if not f.exec():
                return
            ergebnis = f.ergebnis(liste)
        self._liste_setzen("tabs", copy.deepcopy(liste) + [ergebnis], waehlen=ergebnis["id"])

    def _regal_hinzufuegen(self, vorlage):
        liste = self._regal_liste()
        neu = copy.deepcopy(liste) + [{**copy.deepcopy(vorlage), "label": _(vorlage["label"]), "enabled": True}]
        self._liste_setzen("tabs", neu, waehlen=vorlage["id"])

    def _regal_entfernen(self):
        kennung, liste = gewaehlt_id(self.regal_baum), self._regal_liste()
        if not kennung or liste is None:
            return
        if len([e for e in liste if isinstance(e, dict)]) <= 1:
            self.app.status.set(_("At least one shelf stays shown."))
            return
        if not dialogs.frage(self.app, _("Shelves"), _("Remove the shelf? Its settings (sorting, filters) are gone; "
                                                       "the books stay.")):
            return
        self._liste_setzen("tabs", kpl.entfernen(liste, kennung))

    # ------------------------------------------------------------------ Theme und Dekoration
    def _wahl(self, g, r, name, text, optionen, holen, setzen):
        """Auswahlliste mit Werten: optionen [(wert, text)] (Text schon übersetzt), holen() = aktueller Wert."""
        g.addWidget(QLabel(text), r, 0)
        cb = QComboBox()
        cb.addItems([t for __, t in optionen])
        cb.activated.connect(lambda i, n=name: self._wahl_gewaehlt(n, i))
        g.addWidget(cb, r, 1)
        self.wahlen[name] = (cb, optionen, holen, setzen)

    def _wahl_gewaehlt(self, name, i):
        if self._laden:
            return
        cb, optionen, __, setzen = self.wahlen[name]
        if 0 <= i < len(optionen):
            setzen(optionen[i][0])

    def _wahlen_fuellen(self):
        for cb, optionen, holen, __ in self.wahlen.values():
            w = holen()
            i = next((n for n, (x, __) in enumerate(optionen) if gleich(x, w)), None)
            if i is None:
                if cb.count() == len(optionen):
                    cb.addItem(f"{w}" if w is not None else optionen[0][1])
                cb.setCurrentIndex(cb.count() - 1 if w is not None else 0)
            else:
                while cb.count() > len(optionen):
                    cb.removeItem(cb.count() - 1)
                cb.setCurrentIndex(i)

    def _regale(self):
        return self._liste("tabs")

    def _regal_nr(self, n):
        r = self._regale()
        return r[n] if 0 <= n < len(r) and isinstance(r[n], dict) else {}

    def _regal_setzen(self, nr, feld, wert):
        if self._vorgabe("tabs"):
            self._liste_setzen("tabs", self._regale())
        tabs = copy.deepcopy(self._regale())
        if not (0 <= nr < len(tabs)) or not isinstance(tabs[nr], dict):
            return
        if wert is None:
            tabs[nr].pop(feld, None)
        else:
            tabs[nr][feld] = wert
        self._setzen("tabs", tabs)

    def _dynamisch_bauen(self):
        """Abschnitte, deren Inhalt vom Profil abhängt (Theme-Pakete, Bilder, Regale, Ornamente)."""
        if not self.gebaut():
            return
        for name in [n for n in self.wahlen if n.startswith(("theme", "regal", "bild", "brett", "deko"))]:
            del self.wahlen[name]
        ko = self.ko
        themes = kpl.themes(ko)
        regale = self._regale()

        g = self.g_theme
        leeren(g)
        standard = [(kpl.THEME_EIGEN, _("Custom theme")), (kpl.THEME_SCHLICHT, _("Plain"))] + themes
        self._wahl(g, 0, "theme", _("Default theme"), standard, lambda: self._wert("library_theme"),
                   lambda w: self._setzen("library_theme", w))
        self._wahl(g, 1, "theme_hell", _("Light or dark"), [(k, _(t)) for k, t in kpl.HELLDUNKEL],
                   lambda: self._wert("shelf_theme", "auto"), lambda w: self._setzen("shelf_theme", w, "auto"))
        r = 2
        if regale:
            lab = QLabel(_("Theme per shelf"))
            lab.setProperty("rolle", "abschnitt")
            g.addWidget(lab, r, 0, 1, 2)
            r += 1
            je = [(None, _("Like the default")), ("mine", _("Custom theme")), (kpl.THEME_SCHLICHT, _("Plain"))] + themes
            for n, tab in enumerate(regale):
                self._wahl(g, r, f"regal_theme_{n}", kpl.regal_name(tab), je,
                           lambda n=n: self._regal_nr(n).get("theme"),
                           lambda w, n=n: self._regal_setzen(n, "theme", w))
                r += 1
        k = QPushButton(_("Update the Grimdark theme") if kpl.grimdark_installiert(ko) else _("Add the Grimdark theme"))
        k.setToolTip(_("Bookbench's own theme pack: soot-black stone, an iron-bound plank with chains, candles, a "
                       "skull on tomes, an hourglass and a hanging wax seal. Copied into the profile and chosen as "
                       "the default theme."))
        k.clicked.connect(self.grimdark_installieren)
        g.addWidget(k, r, 0, Qt.AlignLeft)
        self.k_grimdark = k
        r += 1
        g.addWidget(hinweis(_("Theme packs are folders in settings/bookshelf/ornaments with a theme/theme.json; new ones "
                              "come from Bookshelf's theme library. Wallpaper, plank and colours below belong to the "
                              "custom theme; a theme pack lays its own parts over it.") +
                            ("" if themes else " " + _("No theme pack in the profile.")), BREITE), r, 0, 1, 2)

        g = self.g_hintergrund
        leeren(g)
        bilder = [(b, b) for b in kpl.hintergrundbilder(ko)]
        self._wahl(g, 0, "bild", _("Picture"), [(None, _("None"))] + bilder,
                   lambda: self._wert("wallpaper_default"), lambda w: self._setzen("wallpaper_default", w))
        self._wahl(g, 1, "bild_voll", _("Full screen shelves"), [(None, _("Same as above"))] + bilder,
                   lambda: self._wert("wallpaper_full"), lambda w: self._setzen("wallpaper_full", w))
        self._wahl(g, 2, "bild_abdunkeln", _("Panel shading"), [(k, _(t)) for k, t in kpl.ABDUNKELN],
                   lambda: self._wert("wallpaper_chrome_scrim", 0.85),
                   lambda w: self._setzen("wallpaper_chrome_scrim", w, 0.85))
        for r, (schl, text) in enumerate((("wallpaper_transparent_buttons", _("Transparent buttons")),
                                          ("wallpaper_panel_blur", _("Blur the picture under panels")),
                                          ("wallpaper_invert_night", _("Invert the picture in night mode")),
                                          ("covers_full_panel", _("One panel over the whole covers shelf"))), 3):
            c = QCheckBox(text)
            c.toggled.connect(lambda an, s=schl: None if self._laden else self._setzen(s, bool(an), False))
            g.addWidget(c, r, 0, 1, 2)
            self.felder[schl] = c
        k = QPushButton(_("Add picture …"))
        k.clicked.connect(self.bild_hinzufuegen)
        g.addWidget(k, 7, 0, Qt.AlignLeft)
        g.addWidget(hinweis(_("Pictures are in settings/bookshelf/wallpapers of the profile. \"Add picture\" copies one "
                              "there at once (it still has to get to the e-reader)."), BREITE), 8, 0, 1, 2)

        g = self.g_brett
        leeren(g)
        self._wahl(g, 0, "brett", _("Plank"), [(None, _("Default (oak, unless you chose a plank colour)")),
                                               ("oak", _("Oak")), (False, _("Colour only"))] + kpl.bretter(ko),
                   lambda: self._wert("theme_plank_pack"), lambda w: self._setzen("theme_plank_pack", w))
        g.addWidget(hinweis(_("The plank colour is under Colours (Plank)."), BREITE), 1, 0, 1, 2)

        g = self.g_deko
        leeren(g)
        r = 0
        if regale:
            lab = QLabel(_("How often per shelf"))
            lab.setProperty("rolle", "abschnitt")
            g.addWidget(lab, r, 0, 1, 2)
            r += 1
            stufen = [(k, _(t)) for k, t in kpl.HAEUFIGKEIT]
            for n, tab in enumerate(regale):
                self._wahl(g, r, f"deko_{n}", kpl.regal_name(tab), stufen,
                           lambda n=n: self._regal_nr(n).get("ornament_frequency", kpl.HAEUFIGKEIT_VORGABE),
                           lambda w, n=n: self._regal_setzen(n, "ornament_frequency", w))
                r += 1
        lab = QLabel(_("Ornaments (double-click switches on/off)"))
        lab.setProperty("rolle", "abschnitt")
        g.addWidget(lab, r, 0, 1, 2)
        self.deko_baum = baum(1, 8)
        self.deko_baum.setRootIsDecorated(True)
        self.deko_baum.itemDoubleClicked.connect(lambda *a: self.deko_umschalten())
        self.deko_baum.currentItemChanged.connect(lambda *a: self._merken("deko", self.deko_baum))
        g.addWidget(self.deko_baum, r + 1, 0, 1, 2)
        self._deko = kpl.dekoration(ko)
        g.addWidget(hinweis(_("Ornaments stand in the gaps of spine shelves only. Their files are in "
                              "settings/bookshelf/ornaments (one level of packs).") +
                            ("" if self._deko else " " + _("No ornaments in the profile.")), BREITE), r + 2, 0, 1, 2)

    def _farben_bauen(self, g):
        g.setColumnStretch(1, 0)
        g.setColumnStretch(4, 1)
        g.addWidget(QLabel(_("Day")), 0, 1)
        g.addWidget(QLabel(_("Night")), 0, 2)
        for r, (schl, text) in enumerate(kpl.FARBEN, 1):
            g.addWidget(QLabel(_(text)), r, 0)
            for sp, k in ((1, schl), (2, schl + "_night")):
                feld = QPushButton("")
                feld.setFixedSize(54, 22)
                feld.clicked.connect(lambda *a, k=k: self.farbe_waehlen(k))
                g.addWidget(feld, r, sp)
                self.farb_felder[k] = feld
            x = QToolButton()
            x.setText("✕")
            x.clicked.connect(lambda *a, s=schl: self._farbe_zuruecksetzen(s))
            g.addWidget(x, r, 3)
        g.addWidget(hinweis(_("Click a field to choose a colour; \"-\" = the default. ✕ resets day and night. Colours "
                              "belong to the custom theme."), BREITE), len(kpl.FARBEN) + 1, 0, 1, 5)

    def _farbe_zuruecksetzen(self, schl):
        self.aenderungen_setzen({schl: None, schl + "_night": None})

    def aenderungen_setzen(self, werte):
        for schl, w in werte.items():
            im_profil = (self.datei_werte or {}).get(schl)
            if gleich(w, im_profil) or (w is None and im_profil is None):
                self.aenderungen.pop(schl, None)
            else:
                self.aenderungen[schl] = w
        self._formular_fuellen()
        self._planen(PAUSE_BOOKSHELF, self.ins_bild)

    def _deko_fuellen(self):
        b = self.deko_baum
        offen = {it.data(0, Qt.UserRole) for it in alle_items(b) if it.isExpanded()}
        b.clear()
        aus = self._wert("ornaments_off") or {}
        pakete_aus = self._wert("ornament_packs_off") or {}

        def zeichen(an):
            return "☑ " if an else "☐ "
        for paket, teile in sorted(self._deko.items()):
            eltern = None
            if paket:
                an = not pakete_aus.get(paket) if isinstance(pakete_aus, dict) else True
                eltern = QTreeWidgetItem([zeichen(an) + paket])
                eltern.setData(0, Qt.UserRole, "paket:" + paket)
                b.addTopLevelItem(eltern)
                eltern.setExpanded(("paket:" + paket) in offen)
            for rel in teile:
                an = not aus.get(rel) if isinstance(aus, dict) else True
                it = QTreeWidgetItem([zeichen(an) + rel.split("/")[-1]])
                it.setData(0, Qt.UserRole, "teil:" + rel)
                if eltern is not None:
                    eltern.addChild(it)
                else:
                    b.addTopLevelItem(it)
        waehlen(b, self.auswahl.get("deko"))

    def deko_umschalten(self):
        sel = gewaehlt_id(self.deko_baum)
        if not sel:
            return
        art, name = sel.split(":", 1)
        schl = "ornament_packs_off" if art == "paket" else "ornaments_off"
        menge = dict(self._wert(schl) or {})
        if menge.get(name):
            menge.pop(name)
        else:
            menge[name] = True
        self.auswahl["deko"] = sel
        self._setzen(schl, menge or None)

    def _farben_fuellen(self):
        grau = self.nur_grau()
        for k, feld in self.farb_felder.items():
            h = kpl.farbe_hex(self._wert(k))
            if h:
                feld.setText("")
                feld.setStyleSheet(f"QPushButton {{ background: {wfa.grau_hex(h) if grau else h}; "
                                   "border: 1px solid #888; }")
            else:
                feld.setText("-")
                feld.setStyleSheet("")

    def farbe_waehlen(self, schl):
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QColorDialog
        alt = kpl.farbe_hex(self._wert(schl))
        if self.nur_grau():                               # Schwarzweiß-Reader: Grauton in % Schwarz (seit 2.2)
            h = wfa.grau_waehlen(self.app, alt)
            if h:
                self._setzen(schl, kpl.farbe_wert(h))
            return
        erg = QColorDialog.getColor(QColor(alt or "#808080"), self.app, _("Colour"))
        if erg.isValid():
            self._setzen(schl, kpl.farbe_wert(erg.name()))

    def grimdark_installieren(self):
        """Theme-Paket „Grimdark“ (seit 2.5-beta5) ins Profil kopieren und als Standard-Theme wählen; zum E-Reader
        kommt es wie Bilder und Ornamente über „Zum E-Reader …“."""
        try:
            wert = kpl.grimdark_installieren(self.ko)
        except OSError as e:
            self.app.status.set(str(e))
            return
        kpl._profil_geaendert(self.bereich.profil, "bookshelf")
        self._dynamisch_bauen()
        self._setzen("library_theme", wert)
        self.app.status.set(_("Grimdark theme added to the profile and chosen; it still has to get to the e-reader."))

    def bild_hinzufuegen(self):
        import shutil
        from pathlib import Path
        p = dialogs.datei_oeffnen(self.app, _("Wallpaper for Bookshelf"), "",
                                  [(_("Pictures"), " ".join("*" + e for e in sorted(kpl.BILD_ENDUNGEN))),
                                   (_("All files"), "*")])
        if not p:
            return
        ziel = self.ko / "settings" / "bookshelf" / "wallpapers"
        ziel.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(p, ziel / Path(p).name)
        except OSError as e:
            self.app.status.set(str(e))
            return
        kpl._profil_geaendert(self.bereich.profil, "bookshelf")
        self._dynamisch_bauen()
        self._setzen("wallpaper_default", Path(p).name)

    def zuruecksetzen(self):
        self.datei_werte, self.aenderungen = None, {}

    # ------------------------------------------------------------------ Werte
    def _wert(self, schl, vorgabe=None):
        if schl in self.aenderungen:
            w = self.aenderungen[schl]
            return vorgabe if w is None else w
        return (self.datei_werte or {}).get(schl, vorgabe)

    def _kopf_zeigen(self):
        if self.gebaut() and self.info:
            self.kopf.setText(_("Bookshelf {version} in the profile ({datei}).").format(
                version=self.info["version"] or "?", datei=kpl.bookshelf_datei(self.ko).relative_to(self.ko)))

    def neu_laden(self):
        self._hero_schriften = None
        self._kursiv_cache = {}
        self.info = kpl.erkennen(self.bereich.profil).get(kpl.BOOKSHELF)
        if not self.info:
            return
        self._kopf_zeigen()
        self.datei_werte = kpl.bookshelf_lesen(self.ko)
        self.aenderungen = {}
        self._dynamisch_bauen()
        self._formular_fuellen()

    def _formular_fuellen(self):
        if not self.gebaut():
            return
        self._laden = True
        try:
            alle_werte = dict(self.datei_werte or {}, **{k: v for k, v in self.aenderungen.items() if v is not None})
            for schl, __, __, art, vorgabe, wahl in kpl.BOOKSHELF_WERTE:
                vorgabe = kpl.bookshelf_vorgabe(schl, vorgabe, alle_werte, (self.info or {}).get("version"))
                w = self._wert(schl, vorgabe)
                f = self.felder[schl]
                if art == "an":
                    f.setChecked(bool(w))
                elif art == "zahl":
                    f.setText("" if w is None else str(w))
                else:
                    werte = [k for k, __ in wahl]
                    f.setCurrentIndex(werte.index(w) if w in werte else werte.index(vorgabe))
            for schl in ("wallpaper_transparent_buttons", "wallpaper_panel_blur", "wallpaper_invert_night",
                         "covers_full_panel"):
                if schl in self.felder:
                    self.felder[schl].setChecked(bool(self._wert(schl, False)))
            self._wahlen_fuellen()
            self._hero_fuellen()
            self._mod_fuellen()
            self._menue_fuellen()
            self._regale_fuellen()
            if hasattr(self, "deko_baum"):
                self._deko_fuellen()
            self._farben_fuellen()
            self.baum.clear()
            alle = dict(self.datei_werte or {})
            alle.update(dict(self.aenderungen))
            for k in sorted(alle):
                if k in kpl.BOOKSHELF_INTERN or alle[k] is None:
                    continue
                it = QTreeWidgetItem([("● " if k in self.aenderungen else "") + k, kpl.wert_text(alle[k])])
                it.setData(0, Qt.UserRole, k)
                self.baum.addTopLevelItem(it)
            waehlen(self.baum, self.auswahl.get("alle"))
        finally:
            self._laden = False
        self.stand_zeigen()

    def _wert_geaendert(self, schl):
        if self._laden or self.datei_werte is None:
            return
        __, __, __, art, vorgabe, wahl = next(x for x in kpl.BOOKSHELF_WERTE if x[0] == schl)
        vorgabe = kpl.bookshelf_vorgabe(schl, vorgabe, self.datei_werte, (self.info or {}).get("version"))
        f = self.felder[schl]
        if art == "an":
            w = bool(f.isChecked())
        elif art == "zahl":
            try:
                w = zahl_oder_leer(f.text())
            except ValueError:
                return
        else:
            i = f.currentIndex()
            w = wahl[i][0] if 0 <= i < len(wahl) else vorgabe
        self._setzen(schl, w, vorgabe, fuellen=art != "zahl")

    def _setzen(self, schl, w, vorgabe=None, neu_bauen=False, fuellen=True):
        im_profil = (self.datei_werte or {}).get(schl)
        if gleich(w, im_profil) or (w is not None and gleich(w, vorgabe) and im_profil is None):
            self.aenderungen.pop(schl, None)
        else:
            self.aenderungen[schl] = w
        if neu_bauen:
            self._dynamisch_bauen()
        if fuellen:
            self._formular_fuellen()
        else:
            self.stand_zeigen()
        self._planen(PAUSE_BOOKSHELF, self.ins_bild)

    def schluessel_waehlen(self, schl):
        self.auswahl["alle"] = schl
        waehlen(self.baum, schl)

    def schluessel_bearbeiten(self):
        schl = gewaehlt_id(self.baum)
        if not schl:
            return
        alt = self._wert(schl)
        if isinstance(alt, (dict, list)) or alt is None:
            self.app.status.set(_("{schluessel} is a table: change it in Bookshelf itself.").format(schluessel=schl))
            return
        text = dialogs.eingabe(self.app, "Bookshelf", _("New value for {schluessel}:").format(schluessel=schl),
                               kpl.wert_text(alt) if not isinstance(alt, bool) else ("true" if alt else "false"))
        if text is None:
            return
        try:
            w = kpl.wert_aus_text(text, alt)
        except ValueError:
            self.app.status.set(_("\"{text}\" does not fit the value ({art}).").format(text=text, art=type(alt).__name__))
            return
        self._setzen(schl, w)

    def schluessel_loeschen(self):
        schl = gewaehlt_id(self.baum)
        if schl:
            self._setzen(schl, None)

    def ungespeichert(self):
        return bool(self.aenderungen)

    def reiter_geaendert(self):
        erg = set()
        for schl, neu in self.aenderungen.items():
            if schl == "tabs":                       # feldgenau: ein Theme je Regal ist nur Aussehen (2.6-beta2)
                alt = (self.datei_werte or {}).get("tabs")
                if alt is None:
                    alt = kpl.liste_vorgabe("tabs", self.datei_werte or {})
                erg |= kpl.bookshelf_reiter(schl, alt, neu, vergleichen=True)
            else:
                erg |= kpl.bookshelf_reiter(schl)
        return erg

    # ------------------------------------------------------------------ Werkbank
    def in_kopie(self, ko):
        aenderungen = dict(self.aenderungen)
        from bookbench.preview import emulator as kv
        art = (kv.profil_stand(self.bereich.profil)["geraet"] or {}).get("art") or "kobo"
        hero = aenderungen.get("hero_regions", (self.datei_werte or {}).get("hero_regions"))
        lokal = kpl.hero_fuer_werkbank(hero, self.bereich.profil, art)    # Gerätepfade -> Schriften im Profil
        if lokal is not None:
            aenderungen["hero_regions"] = lokal
        if aenderungen:
            kpl.bookshelf_schreiben(ko, aenderungen)

    def ins_bild(self):
        """Bookshelf kann nicht neu laden: Werkbank neu starten (Startbildschirm), in_kopie() bringt den Entwurf mit."""
        if self.bereich.unterseite() != self.plugin:
            return
        if self.bereich.modus() != "bibliothek":
            self.bereich.modus_setzen("bibliothek")
        else:
            self.bereich.werkbank_starten(still=True)

    def beim_zeigen(self):
        if self.datei_werte is None:
            self.neu_laden()
        if self.bereich.modus() != "bibliothek":
            self.bereich.modus_setzen("bibliothek")

    def speichern(self):
        if not self.aenderungen:
            return False
        kpl.bookshelf_schreiben(self.ko, self.aenderungen)
        kpl._profil_geaendert(self.bereich.profil, "bookshelf")
        self.app.status.set(_("Bookshelf settings saved in the profile ({n} changed).").format(n=len(self.aenderungen)))
        self.neu_laden()
        return True

    def verwerfen(self):
        if not self.aenderungen or not self.verwerfen_ok():
            return
        self.neu_laden()
        self.ins_bild()
