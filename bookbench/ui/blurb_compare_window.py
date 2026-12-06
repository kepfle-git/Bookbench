# -*- coding: utf-8 -*-
"""
blurb_compare_window.py - Fenster „Klappentext nachschlagen“ (seit 2.5-beta1). Logik in core/blurb_compare.py.
Öffnet sich wie die Cover-Auswahl, wenn der Knopf „Nachschlagen“ mehr als einen Treffer hat (App.klappentext_
nachschlagen, Gefundenes kommt als vorab mit, es wird nicht neu gesucht), oder über Mehrere Bücher ▾ >
Klappentexte nachschlagen … als Durchlauf (dann sucht es je Buch selbst).

Links alle Fassungen des Klappentexts: was noch nicht gespeichert ist, die Datei, Calibre, frühere Treffer aus dem
Zwischenspeicher und die Treffer von Google Books/Open Library (beim Öffnen in der Sprache des Buchs und der
eingestellten Nachschlage-Sprache gesucht, weitere Sprachen über „Suchen“). Claude wird nur auf Knopfdruck gefragt
(kostet). Gleiche Texte sind zusammengelegt.

Rechts oben die gewählte Fassung (auf Wunsch ist markiert, was im Ergebnis noch fehlt); darunter das Ergebnis
(bearbeitbar): „Diese Fassung nehmen“ (Doppelklick) ersetzt es, „Markiertes einfügen“ setzt einen markierten Teil
an die Schreibmarke - so lässt sich ein Text aus mehreren Fassungen zusammensetzen. Übernehmen trägt das Ergebnis
als übernommen ein (gelb, Strg+S speichert), wie das Nachschlagefenster.

Mehrere Bücher: Durchlauf mit „Übernehmen und weiter“ (Strg+Enter) bzw. „Überspringen“.

  VergleichFenster(app, bereich, buecher, vorab=None)   bereich = MetadatenBereich; open() zeigt es (modal, nicht
                                                        blockierend); vorab {"fassungen", "gesucht", "stand"}
"""
import html
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from bookbench.core import blurb_compare as kbc
from bookbench.core import blurbs
from bookbench.core import library as kd
from bookbench.core import markers as km
from bookbench.core import meta_lookup as kml
from bookbench.i18n import _, ngettext
from bookbench.ui import theme, threads



def woerter(text):
    return len((text or "").split())


class VergleichFenster(QDialog):
    def __init__(self, app, bereich, buecher, vorab=None):
        super().__init__(app)
        self.vorab = vorab
        self.app, self.bereich = app, bereich
        self.buecher = [b for b in buecher if not b.fehler]
        self.i = 0
        self.lauf = 0                        # Nummer des Buchs/Durchgangs; ältere Ergebnisse werden verworfen
        self.erledigt = 0
        self.roh = []                        # alle Fassungen des Buchs (vor dem Zusammenlegen)
        self.fassungen = []                  # zusammengelegt, wie in der Liste
        self.gesucht = set()                 # Sprachen, in denen schon gesucht wurde
        self.claude_laeuft = False
        self.quelle = ""                     # Herkunft der zuletzt genommenen Fassung
        self.setWindowTitle(_("Look up blurbs") if len(buecher) > 1 else _("Look up blurb"))
        self.setModal(True)
        self.resize(1100, 720)
        lay = QVBoxLayout(self)
        self.kopf = QLabel("")
        self.kopf.setProperty("rolle", "abschnitt")
        lay.addWidget(self.kopf)

        z = QHBoxLayout()
        z.addWidget(QLabel(_("Search in:")))
        self.sprache = QComboBox()
        z.addWidget(self.sprache)
        self.k_suchen = QPushButton(_("Search"))
        self.k_suchen.setToolTip(_("Ask Google Books and Open Library for blurbs in this language (free)"))
        self.k_suchen.clicked.connect(lambda: self.suchen(self.sprache.currentData()))
        z.addWidget(self.k_suchen)
        z.addSpacing(16)
        self.k_claude = QPushButton(_("Ask Claude"))
        self.k_claude.clicked.connect(self.claude_fragen)
        z.addWidget(self.k_claude)
        z.addStretch(1)
        lay.addLayout(z)

        teiler = QSplitter(Qt.Horizontal)
        self.liste = QListWidget()
        self.liste.setWordWrap(True)
        self.liste.setSpacing(2)
        self.liste.currentRowChanged.connect(lambda *a: self._fassung_zeigen())
        self.liste.itemDoubleClicked.connect(lambda *a: self.nehmen())
        teiler.addWidget(self.liste)
        rechts = QWidget()
        rl = QVBoxLayout(rechts)
        rl.setContentsMargins(6, 0, 0, 0)
        kz = QHBoxLayout()
        self.f_titel = QLabel("")
        self.f_titel.setProperty("rolle", "ueberschrift")
        kz.addWidget(self.f_titel, 1)
        self.markieren = QCheckBox(_("Mark differences to the result"))
        self.markieren.setChecked(bool(self.app.e.get("kt_vergleich_markieren", True)))
        self.markieren.toggled.connect(self._markieren_umgeschaltet)
        kz.addWidget(self.markieren)
        rl.addLayout(kz)
        self.anzeige = QTextBrowser()
        self.anzeige.setOpenExternalLinks(True)
        rl.addWidget(self.anzeige, 3)
        self.f_info = QLabel("")
        self.f_info.setProperty("rolle", "hinweis")
        self.f_info.setWordWrap(True)
        self.f_info.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.f_info.setOpenExternalLinks(True)
        rl.addWidget(self.f_info)
        kz = QHBoxLayout()
        self.k_nehmen = QPushButton(_("Use this version"))
        self.k_nehmen.setToolTip(_("Replace the result with this version (double-click in the list)"))
        self.k_nehmen.clicked.connect(self.nehmen)
        kz.addWidget(self.k_nehmen)
        self.k_teil = QPushButton(_("Insert selection"))
        self.k_teil.setToolTip(_("Insert the text selected above at the cursor in the result"))
        self.k_teil.clicked.connect(self.teil_einfuegen)
        kz.addWidget(self.k_teil)
        kz.addStretch(1)
        rl.addLayout(kz)
        t = QLabel(_("Result"))
        t.setProperty("rolle", "ueberschrift")
        rl.addWidget(t)
        self.ergebnis = QPlainTextEdit()
        self.ergebnis.setTabChangesFocus(True)
        self.ergebnis.textChanged.connect(self._ergebnis_geaendert)
        rl.addWidget(self.ergebnis, 2)
        self.e_info = QLabel("")
        self.e_info.setProperty("rolle", "hinweis")
        rl.addWidget(self.e_info)
        teiler.addWidget(rechts)
        teiler.setSizes([360, 740])
        lay.addWidget(teiler, 1)
        self.anzeige.selectionChanged.connect(self._knoepfe)

        unten = QHBoxLayout()
        self.stand = QLabel("")
        self.stand.setWordWrap(True)
        unten.addWidget(self.stand, 1)
        self.k_weiter = QPushButton(_("Skip"))
        self.k_weiter.setAutoDefault(False)
        self.k_weiter.clicked.connect(self.weiter)
        unten.addWidget(self.k_weiter)
        self.k_ok = QPushButton("")
        self.k_ok.setAutoDefault(False)
        self.k_ok.clicked.connect(self.uebernehmen)
        unten.addWidget(self.k_ok)
        k = QPushButton(_("Close"))
        k.setAutoDefault(False)
        k.clicked.connect(self.close)
        unten.addWidget(k)
        lay.addLayout(unten)
        for taste in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(taste), self, activated=self.uebernehmen)
        mehrere = len(self.buecher) > 1
        self.k_weiter.setVisible(mehrere)
        self.k_ok.setText(_("Apply and next") if mehrere else _("Apply"))
        self.buch_zeigen()

    # ================================================================ Buch
    def buch(self):
        return self.buecher[self.i] if 0 <= self.i < len(self.buecher) else None

    def buch_zeigen(self):
        b = self.buch()
        if b is None:
            self.close()
            return
        self.lauf += 1
        self.gesucht = set()
        self.claude_laeuft = False
        if len(self.buecher) > 1:
            self.kopf.setText(_("Book {i} of {n}: {name}").format(i=self.i + 1, n=len(self.buecher), name=b.titel))
        else:
            self.kopf.setText(b.titel)
        buchsprache = kbc.kme_sprache(b)
        self.sprache.clear()
        for k, text in kml.SPRACHEN:
            name = _(text)
            if k == "buch":
                name += f" ({buchsprache})" if buchsprache else ""
            self.sprache.addItem(name, "" if k == "buch" else k)
        self.roh = kbc.vorhandene(b, self.app.cache, self.app.e)
        self.ergebnis.blockSignals(True)
        self.ergebnis.setPlainText(km.klappentext_aktuell(b).strip())
        self.ergebnis.blockSignals(False)
        self.quelle = b.klappentext_quelle
        self._liste_fuellen(waehlen=0)
        self._claude_knopf()
        self._ergebnis_geaendert()
        self.stand.setText("")
        vorab, self.vorab = self.vorab, None
        if vorab is not None:                          # schon gesucht (Knopf Nachschlagen): nicht noch einmal
            self.roh += vorab.get("fassungen", [])
            self.gesucht = set(vorab.get("gesucht", ()))
            self._liste_fuellen(waehlen=self._erste_gefundene())
            self.stand.setText(vorab.get("stand", ""))
            return
        for sp, abweichend in kbc.sprachen(b, self.app.e):
            self.suchen(sp if abweichend else "")

    def _erste_gefundene(self):
        """Die erste Fassung, die nicht schon im Buch steht (sonst 0)."""
        for i, f in enumerate(self.fassungen):
            if not {kbc.ART_JETZT, kbc.ART_DATEI} & set(f.get("arten", [f["art"]])):
                return i
        return 0

    # ================================================================ Liste
    def _liste_fuellen(self, waehlen=None):
        alt = self.aktuelle()
        self.fassungen = kbc.zusammenlegen(self.roh)
        ergebnis = self.ergebnis.toPlainText()
        self.liste.blockSignals(True)
        self.liste.clear()
        for f in self.fassungen:
            zeile2 = ngettext("{n} word", "{n} words", woerter(f["text"])).format(n=woerter(f["text"]))
            if ergebnis.strip():
                if kbc.norm(f["text"]) == kbc.norm(ergebnis):
                    zeile2 += "  ·  " + _("= result")
                else:
                    zeile2 += "  ·  " + _("{p} % like the result").format(p=round(kbc.aehnlichkeit(ergebnis, f["text"]) * 100))
            it = QListWidgetItem(f"{f['name']}\n{zeile2}")
            it.setToolTip(" ".join(f["text"].split())[:300])
            self.liste.addItem(it)
        self.liste.blockSignals(False)
        if waehlen is None and alt is not None:
            waehlen = next((i for i, f in enumerate(self.fassungen) if kbc.norm(f["text"]) == kbc.norm(alt["text"])), 0)
        if self.fassungen:
            self.liste.setCurrentRow(min(waehlen or 0, len(self.fassungen) - 1))
        self._fassung_zeigen()

    def aktuelle(self):
        i = self.liste.currentRow()
        return self.fassungen[i] if 0 <= i < len(self.fassungen) else None

    def _fassung_zeigen(self):
        f = self.aktuelle()
        if f is None:
            self.f_titel.setText(_("No blurb found yet"))
            self.anzeige.setHtml("")
            self.f_info.setText("")
            self._knoepfe()
            return
        self.f_titel.setText(f["name"])
        self.anzeige.setHtml(self._html(f["text"]))
        teile = []
        q = f.get("quelle", "")
        if q.startswith("http"):
            teile.append(_("Source: {quelle}").format(
                quelle=f'<a href="{html.escape(q)}">{html.escape(blurbs.source_name(q))}</a>'))
        elif q:
            teile.append(_("Source: {quelle}").format(quelle=html.escape(q)))
        if f.get("sprache"):
            teile.append(_("Language: {sprache}").format(sprache=f["sprache"]))
        self.f_info.setText("  ·  ".join(teile))
        self._knoepfe()

    def _html(self, text):
        ergebnis = self.ergebnis.toPlainText()
        if not self.markieren.isChecked() or not ergebnis.strip() or kbc.norm(ergebnis) == kbc.norm(text):
            return "<p>" + html.escape(text).replace("\n\n", "</p><p>").replace("\n", "<br>") + "</p>"
        # Nur markieren, was im Ergebnis fehlt; Wörter, die nur im Ergebnis stehen, werden nicht eingeblendet,
        # damit der angezeigte Text genau die Fassung ist (Markiertes einfügen nimmt sonst Fremdes mit).
        farbe = "#2e5e34" if theme.dunkel() else "#c8f0c8"
        teile = []
        for art, stueck in kbc.unterschiede(ergebnis, text):
            s = html.escape(stueck)
            if art == "+":
                teile.append(f'<span style="background-color:{farbe}">{s}</span>')
            elif art == "=":
                teile.append(s)
        return "<p>" + " ".join(teile).replace(" \n\n ", "</p><p>").replace("\n\n", "</p><p>") + "</p>"

    def _markieren_umgeschaltet(self, an):
        self.app.e["kt_vergleich_markieren"] = bool(an)
        self._fassung_zeigen()

    # ================================================================ Ergebnis
    def _ergebnis_geaendert(self):
        text = self.ergebnis.toPlainText().strip()
        b = self.buch()
        if b is None:
            return
        aktuell = km.klappentext_aktuell(b).strip()
        n = woerter(text)
        info = ngettext("{n} word", "{n} words", n).format(n=n)
        if kbc.norm(text) != kbc.norm(aktuell):
            info += "  ·  " + _("differs from the book's blurb")
        self.e_info.setText(info)
        if not getattr(self, "_im_aufbau", False):
            self._im_aufbau = True
            try:
                i = self.liste.currentRow()
                self._liste_fuellen(waehlen=i if i >= 0 else 0)
            finally:
                self._im_aufbau = False
        self._knoepfe()

    def nehmen(self):
        f = self.aktuelle()
        if f is None:
            return
        self.quelle = f.get("quelle", "")
        self.ergebnis.setPlainText(f["text"])

    def teil_einfuegen(self):
        teil = self.anzeige.textCursor().selectedText().replace(" ", "\n").strip()
        if not teil:
            return
        c = self.ergebnis.textCursor()
        vorher = self.ergebnis.toPlainText()[:c.position()]
        if vorher and not vorher.endswith((" ", "\n")):
            teil = " " + teil
        c.insertText(teil)
        self.ergebnis.setTextCursor(c)
        f = self.aktuelle()
        if f is not None and not self.quelle:
            self.quelle = f.get("quelle", "")

    def _knoepfe(self):
        f = self.aktuelle()
        self.k_nehmen.setEnabled(f is not None)
        self.k_teil.setEnabled(f is not None and self.anzeige.textCursor().hasSelection())

    # ================================================================ Suchen
    def suchen(self, sprache=""):
        """Freie Quellen in einer Sprache ("" = die des Buchs) befragen; die Treffer kommen zur Liste dazu."""
        b = self.buch()
        if b is None:
            return
        sp, abweichend = kbc.mit_sprache(b, sprache)
        schl = sp if abweichend else ""
        if schl in self.gesucht:
            self.stand.setText(_("Already searched in this language."))
            return
        self.gesucht.add(schl)
        lauf = self.lauf
        titel, autor, isbn = kbc.suchwerte(b)
        from bookbench.core import blurb_lookup as kbl
        kbl.einstellungen_anwenden(self.app.e)
        self.stand.setText(_("Searching …"))

        def arbeit():
            bericht = []
            erg = kml.suchen(titel, autor, isbn, sp, abweichend, bericht=bericht)
            threads.im_hauptthread(lambda: self._gefunden(lauf, sp, erg, bericht))
        threads.starten(arbeit)

    def _gefunden(self, lauf, sp, erg, bericht):
        if lauf != self.lauf:
            return
        neu = kbc.aus_treffern(erg, sp)
        self.roh += neu
        self._liste_fuellen()
        teile = []
        for name, n, fehler in bericht:
            teile.append(f"{name}: " + (fehler if fehler else ngettext("{n} hit", "{n} hits", n).format(n=n)))
        mit = len(neu)
        self.stand.setText((f"[{sp}] " if sp else "") + "; ".join(teile) + ". " +
                           ngettext("{n} with a blurb.", "{n} with a blurb.", mit).format(n=mit))

    # ================================================================ Claude
    def _claude_knopf(self):
        b = self.buch()
        p = kbc.claude_profil(b, self.app.e) if b else None
        self.k_claude.setEnabled(bool(p) and not self.claude_laeuft)
        if p:
            kosten = f"{float(self.app.e.get('kt_kosten', 0.015)):.2f}"
            self.k_claude.setToolTip(_("Ask Claude with the source profile \"{profil}\" (about {kosten} $)")
                                     .format(profil=p.get("name", "?"), kosten=kosten))
        else:
            self.k_claude.setToolTip(_("No source profile fits this book (Settings > Books > Blurbs)"))

    def claude_fragen(self):
        b = self.buch()
        if b is None or self.claude_laeuft:
            return
        from bookbench.core import blurb_lookup as kbl
        from bookbench.ui import dialogs
        profil = kbc.claude_profil(b, self.app.e)
        if not profil:
            return
        client, fehler = kbl.api_client(self.app.e)
        if client is None:
            dialogs.fehler(self, _("Ask Claude"), fehler)
            return
        sp, abweichend = kbc.mit_sprache(b, self.sprache.currentData())
        kbl.einstellungen_anwenden(self.app.e)
        args = SimpleNamespace(model=self.app.e["modell"])
        lauf = self.lauf
        self.claude_laeuft = True
        self._claude_knopf()
        self.stand.setText(_("Asking Claude …"))
        titel, autor, reihe = b.titel, b.autor, b.reihe

        def arbeit():
            try:
                t = blurbs.look_up(client, args, titel, autor, reihe, profil, sp,
                                   **({"fest": True} if abweichend else {}))
                fehler_text = ""
            except Exception as ex:
                t, fehler_text = None, str(ex)
            threads.im_hauptthread(lambda: self._claude_fertig(lauf, b, sp, t, fehler_text))
        threads.starten(arbeit)

    def _claude_fertig(self, lauf, b, sp, treffer, fehler_text):
        self.claude_laeuft = False
        if lauf != self.lauf:
            return
        self._claude_knopf()
        if fehler_text:
            self.stand.setText(_("API error ({fehler})").format(fehler=fehler_text))
            return
        if not treffer:
            self.stand.setText(_("Claude found no blurb."))
            return
        schl = kbc.claude_schluessel(b, sp)
        if not (self.app.cache.get(schl) or {}).get("blurb"):         # nichts Gefundenes überschreiben
            self.app.cache[schl] = treffer
            kd.json_speichern(kd.KLAPPENTEXT_CACHE, self.app.cache)
        name = _("Claude") + (f" ({sp})" if sp else "")
        self.roh.append({"art": kbc.ART_CLAUDE, "name": name, "text": treffer["blurb"].strip(),
                         "quelle": treffer.get("source", ""), "sprache": sp})
        self._liste_fuellen()
        i = next((i for i, f in enumerate(self.fassungen) if kbc.ART_CLAUDE in f.get("arten", [])), None)
        if i is not None:
            self.liste.setCurrentRow(i)
        self.stand.setText(_("Claude found a blurb ({quelle}).").format(
            quelle=blurbs.source_name(treffer.get("source", "")) or "?"))

    # ================================================================ Übernehmen
    def uebernehmen(self):
        b = self.buch()
        if b is None:
            return
        text = self.ergebnis.toPlainText().strip()
        aktuell = km.klappentext_aktuell(b).strip()
        if not text and not aktuell and self.aktuelle() is not None:
            # Buch ohne Klappentext, Ergebnis leer, eine Fassung gewählt: die nehmen (seit 2.8-beta4; Befund: erst
            # Doppelklick, dann Übernehmen nötig)
            self.nehmen()
            text = self.ergebnis.toPlainText().strip()
        if text == aktuell:
            self.app.status.set(f"{b.name}: " + _("blurb unchanged."))
        else:
            b.klappentext_entwurf = None
            b.klappentext_neu = None if text == b.klappentext.strip() else text
            if b.klappentext_neu is None:
                b.klappentext_quelle = b.klappentext_quelle_datei
            elif kbc.norm(text) != kbc.norm(aktuell):
                b.klappentext_quelle = self.quelle
            self.erledigt += 1
            self.app.buch_geaendert(b)
            self.app.status.set(f"{b.name}: " + _("blurb applied, not yet saved (Ctrl+S)."))
        self.weiter()

    def weiter(self):
        self.i += 1
        if self.i >= len(self.buecher):
            if len(self.buecher) > 1:
                self.app.status.set(ngettext("Comparison done: {erledigt} of {n} blurb changed, not yet saved (Ctrl+S).",
                                             "Comparison done: {erledigt} of {n} blurbs changed, not yet saved (Ctrl+S).",
                                             len(self.buecher)).format(erledigt=self.erledigt, n=len(self.buecher)))
            self.close()
            return
        self.buch_zeigen()

    def closeEvent(self, ev):
        self.lauf += 1
        if self.bereich.seite is not None:
            self.bereich.anzeigen()
        super().closeEvent(ev)
