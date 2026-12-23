# -*- coding: utf-8 -*-
"""
device_sync.py - Abschnitt "Bücher: Rechner ↔ E-Reader" im Bereich E-Reader (seit 2.1-beta3). Logik in core/sync.py.

  AbgleichTeil      Mixin für EReaderBereich (ui/area_device.py): Zustand, Abschnitt, Vergleichen, Abgleichen
      Kopf:    verknüpfte Bibliothek, letzter Abgleich; Knöpfe Verknüpfen …/Neue Bibliothek vom E-Reader …,
               Vergleichen, n abgleichen
      Liste:   Buch | Stand | Aktion (Auswahlfeld) | Rechner | E-Reader, Haken je Zeile
      darunter: Unterschiede der gewählten Zeile (bei geändert/Konflikt: Metadaten, Kapitel, Dateien im EPUB)

Verglichen wird beim Anstecken (Ergebnis in der Statuszeile und als Marken abgleich/konflikt in der Seitenleiste
von E-Reader und Bibliothek), nach dem Speichern in der Bibliothek und auf Knopfdruck.
"""
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from bookbench.core import book_import as bi
from bookbench.core import sync
from bookbench.device import device as kg
from bookbench.i18n import N_, _, ngettext
from bookbench.ui import dialogs, threads

ZUSTAND_TEXT = {"neu_rechner": N_("new on the computer"), "neu_reader": N_("only on the e-reader"),
                "rechner_geaendert": N_("changed on the computer"), "reader_geaendert": N_("changed on the e-reader"),
                "konflikt": N_("changed on both sides"), "reader_geloescht": N_("deleted on the e-reader"),
                "rechner_geloescht": N_("deleted on the computer"),
                "rechner_umbenannt": N_("renamed on the computer"),
                "reader_umbenannt": N_("renamed on the e-reader")}
AKTION_TEXT = {"zum_reader": N_("→ to the e-reader"), "zum_rechner": N_("← to the computer"),
               "loeschen_reader": N_("Delete on the e-reader"), "loeschen_rechner": N_("Delete on the computer"),
               "umbenennen_reader": N_("Rename on the e-reader"), "umbenennen_rechner": N_("Rename on the computer"),
               "nichts": N_("Leave as it is")}
FELD_TEXT = {"titel": N_("Title"), "autoren": N_("Authors"), "autor_sort": N_("Author sort"), "reihe": N_("Series"),
             "nummer": N_("Number"), "verlag": N_("Publisher"), "sprache": N_("Language"), "isbn": N_("ISBN"),
             "datum": N_("Date"), "schlagwoerter": N_("Tags"), "klappentext": N_("Blurb"),
             "untertitel": N_("Subtitle")}


def _stand(st):
    if not st:
        return "–"
    return f"{kg.groesse_text(st[0])}, {datetime.fromtimestamp(st[1]).strftime('%d.%m.%Y %H:%M')}"


class AbgleichTeil:
    def abgleich_init(self):
        self.ab_bib = None               # verknüpfte Bibliothek (Path) für den angeschlossenen Reader
        self.ab_eintraege = []           # [sync.Eintrag]
        self.ab_stand = None             # Zeitpunkt des letzten Vergleichs
        self._ab_laeuft = False
        self._ab_melden = False          # nach dem Vergleich in der Statuszeile melden (beim Anstecken)
        self._ab_details = {}            # rel -> [(Art, Text)]
        self._ab_vorab = ""              # Meldung vor der Zusammenfassung (nach dem Abgleichen)
        self._ab_fehler = ""             # letzter Vergleich gescheitert: Text (gilt nur für diesen Reader)

    # ================================================================ Abschnitt
    def abgleich_bauen(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 6)
        t = QLabel(_("Books: computer ↔ e-reader"))
        t.setProperty("rolle", "abschnitt")
        lay.addWidget(t)
        kopf = QHBoxLayout()
        self.ab_info = QLabel("")
        self.ab_info.setProperty("rolle", "hinweis")
        self.ab_info.setWordWrap(True)
        self.ab_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        kopf.addWidget(self.ab_info, 1)
        self.ab_k_verknuepfen = QPushButton(_("Link library …"))
        self.ab_k_verknuepfen.setToolTip(_("Choose the library on this computer that belongs to this e-reader"))
        self.ab_k_verknuepfen.clicked.connect(self.abgleich_verknuepfen)
        kopf.addWidget(self.ab_k_verknuepfen)
        self.ab_k_neu = QPushButton(_("New library from e-reader …"))
        self.ab_k_neu.clicked.connect(lambda: self.app.bibliothek_vom_reader())
        kopf.addWidget(self.ab_k_neu)
        self.ab_k_vergleichen = QPushButton(_("Compare"))
        self.ab_k_vergleichen.clicked.connect(lambda: self.abgleich_vergleichen())
        kopf.addWidget(self.ab_k_vergleichen)
        self.ab_k_los = QPushButton("")
        self.ab_k_los.clicked.connect(lambda: self.abgleichen())      # nicht clicked(bool) als zu_tun
        kopf.addWidget(self.ab_k_los)
        lay.addLayout(kopf)
        self.ab_baum = QTreeWidget()
        self.ab_baum.setRootIsDecorated(False)
        self.ab_baum.setUniformRowHeights(True)
        self.ab_baum.setHeaderLabels([_("Book"), _("State"), _("Action"), _("Computer"), _("E-reader")])
        for i, breite in enumerate((330, 170, 190, 150)):
            self.ab_baum.setColumnWidth(i, breite)
        self.ab_baum.itemChanged.connect(self._ab_haken)
        self.ab_baum.currentItemChanged.connect(lambda *a: self._ab_details_zeigen())
        lay.addWidget(self.ab_baum, 1)
        self.ab_unterschiede = QLabel("")
        self.ab_unterschiede.setWordWrap(True)
        self.ab_unterschiede.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.ab_unterschiede.setProperty("rolle", "hinweis")
        lay.addWidget(self.ab_unterschiede)
        self._ab_still = False
        return w

    def abgleich_zeigen(self):
        if self.seite is None or not hasattr(self, "ab_baum"):
            return
        verbunden = bool(self.wurzel)
        if not verbunden:
            text = _("Connect the e-reader to compare its books with a library on this computer.")
        elif self.ab_bib is None:
            text = _("No library on this computer is linked to this e-reader yet. Link one (e.g. the library "
                     "you created with New library from e-reader), or create one now.")
        else:
            zuletzt = sync.basis_lesen(self.ab_bib).get("zuletzt")
            text = _("Library: {ordner}").format(ordner=self.ab_bib)
            if zuletzt:
                text += "  ·  " + _("last synced {zeit}").format(zeit=zuletzt)
            if self._ab_laeuft:
                text += "  ·  " + _("comparing …")
            elif self._ab_fehler:                           # seit 3.2-beta4: nie „alles abgeglichen“ nach Fehler
                text += "  ·  " + _("comparing failed: {fehler}").format(fehler=self._ab_fehler)
            elif self.ab_stand and not self.ab_eintraege:
                text += "  ·  " + _("everything is in sync")
        self.ab_info.setText(text)
        self.ab_k_verknuepfen.setVisible(verbunden)
        self.ab_k_verknuepfen.setText(_("Link library …") if self.ab_bib is None else _("Other library …"))
        self.ab_k_neu.setVisible(verbunden and self.ab_bib is None)
        self.ab_k_vergleichen.setEnabled(verbunden and self.ab_bib is not None and not self._ab_laeuft)
        self._ab_liste()

    def _ab_liste(self):
        self._ab_still = True
        aktuell = self.ab_baum.currentItem().data(0, Qt.UserRole) if self.ab_baum.currentItem() else None
        self.ab_baum.clear()
        for i, e in enumerate(self.ab_eintraege):
            it = QTreeWidgetItem(self.ab_baum)
            it.setData(0, Qt.UserRole, i)
            it.setText(0, self._ab_name(e))
            it.setToolTip(0, self._ab_name(e))
            it.setText(1, _(ZUSTAND_TEXT[e.zustand]))
            it.setText(3, _stand(e.rechner))
            it.setText(4, _stand(e.reader))
            if len(sync.AKTIONEN[e.zustand]) > 1:          # „auf dem Rechner umbenannt“: (noch) nichts zu tun
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Checked if e.an else Qt.Unchecked)
            box = QComboBox()
            for a in sync.AKTIONEN[e.zustand]:
                box.addItem(_(AKTION_TEXT[a]), a)
            box.setCurrentIndex(max(0, box.findData(e.aktion)))
            box.activated.connect(lambda __, e=e, box=box, it=it: self._ab_aktion(e, box.currentData(), it))
            self.ab_baum.setItemWidget(it, 2, box)
            if i == aktuell:
                self.ab_baum.setCurrentItem(it)
        self._ab_still = False
        self._ab_zaehlen()
        self._ab_details_zeigen()

    @staticmethod
    def _ab_name(e):
        """Buch: relativer Pfad; Sammlung (seit 2.4-beta2): „Sammlung: Name“."""
        if e.sammlung is None:
            return f"{e.alt} → {e.rel}" if getattr(e, "alt", None) else e.rel
        from bookbench.ui.area_collections import anzeigename
        return _("Collection: {name}").format(name=anzeigename(e.sammlung))

    def _ab_aktion(self, e, aktion, it):
        e.aktion = aktion
        e.an = aktion != "nichts"
        self._ab_still = True
        it.setCheckState(0, Qt.Checked if e.an else Qt.Unchecked)
        self._ab_still = False
        self._ab_zaehlen()

    def _ab_haken(self, it, spalte):
        if self._ab_still or spalte != 0:
            return
        e = self.ab_eintraege[it.data(0, Qt.UserRole)]
        e.an = it.checkState(0) == Qt.Checked
        if e.an and e.aktion == "nichts":                 # Haken bei "So lassen": erste echte Aktion nehmen
            e.aktion = next((a for a in sync.AKTIONEN[e.zustand] if a != "nichts"), "nichts")
            box = self.ab_baum.itemWidget(it, 2)
            box.setCurrentIndex(max(0, box.findData(e.aktion)))
        self._ab_zaehlen()

    def _ab_zu_tun(self):
        return [e for e in self.ab_eintraege if e.an and e.aktion != "nichts"]

    def _ab_zaehlen(self):
        n = len(self._ab_zu_tun())
        self.ab_k_los.setText(ngettext("Sync {n} book", "Sync {n} books", n).format(n=n))
        self.ab_k_los.setEnabled(bool(n) and not self._ab_laeuft and bool(self.wurzel))
        self.ab_k_los.setVisible(self.ab_bib is not None)

    def _ab_details_zeigen(self):
        it = self.ab_baum.currentItem()
        if it is None:
            self.ab_unterschiede.setText(_("Select a row to see what differs.") if self.ab_eintraege else "")
            return
        e = self.ab_eintraege[it.data(0, Qt.UserRole)]
        if e.zustand not in ("konflikt", "rechner_geaendert", "reader_geaendert"):
            self.ab_unterschiede.setText(self._ab_erklaerung(e))
            return
        if e.rel in self._ab_details:
            self.ab_unterschiede.setText(self._ab_details_text(e, self._ab_details[e.rel]))
            return
        self.ab_unterschiede.setText(_("Looking for differences …"))
        bib, reader = self.ab_bib, self.wurzel

        def arbeit():
            try:
                if e.sammlung is not None:
                    from bookbench.core import book_collections as kbc
                    from bookbench.core import book_import as bi
                    vorhanden = set(bi.reader_buecher(reader))
                    u = [("sammlung", x) for x in kbc.unterschiede(kbc.finden(kbc.laden(bib), e.sammlung),
                                                                   kbc.finden(kbc.lua_lesen(reader), e.sammlung),
                                                                   vorhanden)]
                else:
                    u = sync.unterschiede(bib / e.rel, reader / e.rel)
            except Exception as ex:
                u = [("info", str(ex))]
            self._ab_details[e.rel] = u
            threads.im_hauptthread(lambda: self._ab_details_zeigen() if self.ab_baum.currentItem() is it else None)
        threads.starten(arbeit)

    def _ab_erklaerung(self, e):
        return {"neu_rechner": _("New in the library; not on the e-reader yet."),
                "neu_reader": _("On the e-reader, not in the library (e.g. copied there by hand or with Calibre)."),
                "reader_geloescht": _("Was synced before and has since been deleted on the e-reader. Delete it on "
                                      "the computer too, or put it back on the e-reader."),
                "rechner_geloescht": _("Was synced before and has since been deleted on the computer. Delete it on "
                                       "the e-reader too (its KOReader data stays), or bring it back."),
                "rechner_umbenannt": _("Renamed on the computer (old name: {alt}). Rename it on the e-reader too: "
                                       "the file is moved together with KOReader's data (reading position, "
                                       "highlights), history and collections. If its content also changed here, "
                                       "the new version goes across right away.")
                                     .format(alt=e.alt or ""),
                "reader_umbenannt": _("Renamed on the e-reader (old name: {alt}). Rename it on the computer too; "
                                      "collections and the remembered reading state follow.").format(alt=e.alt or ""),
                }.get(e.zustand, "")

    def _ab_details_text(self, e, u):
        if not u:
            return _("Same metadata and chapters; only the file differs (e.g. text cleaned or packed differently).")
        zeilen, dateien = [], []
        for art, x in u:
            if art == "sammlung":
                was, namen = x
                if was == "reihenfolge":
                    zeilen.append(_("Same books, different order."))
                else:
                    namen = [_("series, blurb or cover") if x == "(metadata)" else x for x in namen]
                    zeilen.append((_("Only on the computer: {namen}") if was == "rechner" else
                                   _("Only on the e-reader: {namen}")).format(namen=", ".join(namen[:8])
                                                                              + (" …" if len(namen) > 8 else "")))
                continue
            if art == "meta":
                feld, a, b = x
                zeilen.append(_("{feld}: computer “{a}” · e-reader “{b}”").format(
                    feld=_(FELD_TEXT[feld]) if feld in FELD_TEXT else feld, a=a or "–", b=b or "–"))
            elif art == "kapitel":
                nr, a, b = x
                if nr == "anzahl":
                    zeilen.append(_("Chapters: {a} on the computer, {b} on the e-reader").format(a=a, b=b))
                else:
                    zeilen.append(_("Chapter {nr}: computer “{a}” · e-reader “{b}”").format(nr=nr, a=a, b=b))
            elif art == "datei":
                dateien.append(x[0].rsplit("/", 1)[-1])
            else:
                zeilen.append(str(x))
        if dateien:
            zeilen.append(ngettext("{n} file in the EPUB differs: {namen}", "{n} files in the EPUB differ: {namen}",
                                   len(dateien)).format(n=len(dateien), namen=", ".join(dateien[:8])
                                                        + (" …" if len(dateien) > 8 else "")))
        kopf = _("Differences:") if e.zustand != "konflikt" else _("Changed on both sides. Differences:")
        return kopf + "\n" + "\n".join(zeilen[:14]) + ("\n…" if len(zeilen) > 14 else "")

    # ================================================================ Verknüpfen, Vergleichen
    def abgleich_reader_neu(self):
        """Reader gewählt/angesteckt/abgezogen: Verknüpfung suchen, vergleichen."""
        self.ab_eintraege, self.ab_stand, self._ab_details, self._ab_fehler = [], None, {}, ""
        self.ab_bib = sync.verknuepft(self.app.e, self.info, self.wurzel) if self.wurzel else None
        if self.wurzel and self.ab_bib is None and self.app.ordner and bi.ist_bibliothek(self.app.ordner):
            d = bi.bibliothek_lesen(self.app.ordner).get("reader") or {}      # library.json kennt den Reader schon
            if d.get("seriennummer") and d.get("seriennummer") == self.info.get("seriennummer"):
                sync.verknuepfen(self.app.e, Path(self.app.ordner), self.info, self.wurzel)
                self.ab_bib = Path(self.app.ordner)
        self.abgleich_zeigen()
        self.app._zaehler()
        if self.ab_bib is not None:
            if self.app.e.get("abgleich_anstecken", "vergleichen") != "aus":    # seit 2.8-beta4 abschaltbar
                self.abgleich_vergleichen(melden=True)
            self.lesestand_holen()

    def lesestand_holen(self):
        """Lesestand (KOReader-Buchdaten und Statistik, nur lesend) vom Reader in die verknüpfte Bibliothek
        (library.json) übernehmen und die geöffnete Bibliothek auffrischen (seit 2.3-beta3)."""
        bib, wurzel = self.ab_bib, self.wurzel
        reader = self.info.get("modell") or self.info.get("artname") or ""
        if bib is None or not wurzel:
            return

        def arbeit():
            from bookbench.core import reading
            try:
                eintraege = reading.vom_reader(wurzel)
                herkunft = reading.merken(bib, eintraege, reader)
                from bookbench.core import reading_stats         # seit 2.6-beta1: Verlauf für den Bereich Lesestatistik
                reading_stats.merken(bib, reading_stats.vom_reader(wurzel), reader)
            except OSError:
                return
            threads.im_hauptthread(lambda: self.app.lesestand_anwenden(
                bib, eintraege, {"stand": herkunft["stand"], "reader": reader}))
        threads.starten(arbeit)

    def abgleich_verknuepfen(self):
        if not self.wurzel:
            return
        start = self.app.ordner if self.app.ordner and not kg.ist_geraet(self.app.ordner) else str(Path.home())
        ordner = dialogs.ordner(self.app, _("Library on this computer for this e-reader"), start)
        if not ordner:
            return
        self.verknuepfen_mit(Path(ordner))

    def verknuepfen_mit(self, ordner):
        try:
            Path(ordner).resolve().relative_to(Path(self.wurzel).resolve())
            dialogs.warnung(self.app, self.name(), _("Choose a folder on this computer, not on the e-reader."))
            return False
        except ValueError:
            pass
        if not bi.ist_bibliothek(ordner) and not dialogs.frage(self.app, self.name(), _(
                "{ordner} is not a Bookbench library yet. Use it as the library for this e-reader?").format(
                ordner=ordner)):
            return False
        sync.verknuepfen(self.app.e, Path(ordner), self.info, self.wurzel)
        self.ab_bib = Path(ordner)
        self.ab_eintraege, self._ab_details, self._ab_fehler = [], {}, ""
        self.abgleich_vergleichen()
        self.lesestand_holen()
        return True

    def abgleich_vergleichen(self, melden=False, leise=False):
        """leise (seit 2.8-beta4, Auffrischen von selbst): Statuszeile nicht überschreiben."""
        if not self.wurzel or self.ab_bib is None or self._ab_laeuft:
            return
        self._ab_laeuft = True
        self._ab_melden = melden
        self._ab_leise = leise
        self._ab_start = time.time()
        self.abgleich_zeigen()
        bib, reader = self.ab_bib, self.wurzel

        def arbeit():
            def schritt(i, n, rel):
                if leise:
                    return
                text = _("Comparing books with the e-reader … {i}/{n}").format(i=i, n=n)
                threads.im_hauptthread(lambda: self.app.status.set(text))
            try:
                erg = sync.vergleichen(bib, reader, schritt)
                fehler = ""
            except Exception as ex:                    # auch Unerwartetes: sonst hinge der Vergleich bis zum Neustart
                erg, fehler = [], str(ex) or ex.__class__.__name__
            threads.im_hauptthread(lambda: self._ab_verglichen(bib, reader, erg, fehler))
        threads.starten(arbeit)

    def _ab_verglichen(self, bib, reader, erg, fehler):
        self._ab_laeuft = False
        if bib != self.ab_bib or reader != self.wurzel:
            return
        self.ab_eintraege, self.ab_stand, self._ab_details = erg, time.time(), {}
        self._ab_fehler = fehler
        self.abgleich_zeigen()
        self.app._zaehler()
        vorab, self._ab_vorab = self._ab_vorab, ""
        gespeichert = getattr(self, "_ab_gespeichert", None)      # Zeit eines Speicherns, das abgleichen soll
        if gespeichert is not None and not fehler:
            if getattr(self, "_ab_start", 0) < gespeichert:      # Vergleich lief schon vor dem Speichern: noch einmal
                self.abgleich_vergleichen(melden=True)
                return
            self._ab_gespeichert = None
            self._ab_melden = True
        if getattr(self, "_ab_leise", False) and not vorab and not getattr(self, "_ab_melden", False):
            return
        if not fehler and getattr(self, "_ab_melden", False) and self.app.e.get("abgleich_anstecken") == "sicher" \
                and self._sicher_abgleichen():
            return
        if fehler:
            self.app.status.set(_("Comparing failed: {fehler}").format(fehler=fehler))
        else:
            self.app.status.set((vorab + " " if vorab else "") + self.abgleich_zusammenfassung())

    def abgleich_zusammenfassung(self):
        if not self.ab_eintraege:
            return _("Library and e-reader are in sync.")
        zahl = {}
        for e in self.ab_eintraege:
            zahl[e.zustand] = zahl.get(e.zustand, 0) + 1
        teile = []
        hin = zahl.get("neu_rechner", 0) + zahl.get("rechner_geaendert", 0)
        her = zahl.get("neu_reader", 0) + zahl.get("reader_geaendert", 0)
        weg = zahl.get("reader_geloescht", 0) + zahl.get("rechner_geloescht", 0)
        if hin:
            teile.append(ngettext("{n} to the e-reader", "{n} to the e-reader", hin).format(n=hin))
        if her:
            teile.append(ngettext("{n} to the computer", "{n} to the computer", her).format(n=her))
        if zahl.get("konflikt"):
            teile.append(ngettext("{n} changed on both sides", "{n} changed on both sides", zahl["konflikt"])
                         .format(n=zahl["konflikt"]))
        if weg:
            teile.append(ngettext("{n} deleted on one side", "{n} deleted on one side", weg).format(n=weg))
        return _("Sync with the e-reader: {teile} (E-reader area).").format(teile=", ".join(teile))

    def abgleich_marken(self):
        """[(kennung, anzahl)] für die Seitenleiste (E-Reader und Bibliothek)."""
        if not self.wurzel or self.ab_bib is None:
            return []
        konflikt = sum(1 for e in self.ab_eintraege if e.zustand == "konflikt")
        offen = sum(1 for e in self.ab_eintraege if e.zustand != "konflikt")
        return [m for m in (("konflikt", konflikt), ("abgleich", offen)) if m[1]]

    def abgleich_nach_speichern(self, pfad, leise=False, gespeichert=False):
        """Die Oberfläche hat unter pfad gespeichert (oder den Ordner neu eingelesen, z. B. nach Löschen oder
        Hinzufügen): liegt das in der verknüpften Bibliothek oder - seit 2.8-beta4 - auf dem E-Reader, neu
        vergleichen (Befund: Unterschiede erst nach Klick auf Vergleichen). gespeichert (Strg+S, seit 2.8-beta4):
        bei „Ungefährliches gleich abgleichen“ danach gleich abgleichen - auch wenn gerade ein Vergleich läuft."""
        if self.ab_bib is None or not self.wurzel:
            return
        try:
            p = Path(pfad).resolve()
            betrifft = p == self.ab_bib.resolve() or p.is_relative_to(Path(self.wurzel).resolve())
        except (OSError, ValueError):
            return
        if not betrifft:
            return
        if gespeichert and self.app.e.get("abgleich_anstecken") == "sicher":
            self._ab_gespeichert = time.time()
            if self._ab_laeuft:
                return                                 # _ab_verglichen vergleicht dann noch einmal
            self.abgleich_vergleichen(melden=True)
            return
        if self._ab_laeuft or self.app._arbeit:
            return
        self.abgleich_vergleichen(leise=leise)

    def abgleich_auffrischen(self):
        """Bereich E-Reader wird gezeigt (seit 2.8-beta4): ist der letzte Vergleich älter als eine Minute, neu
        vergleichen - Änderungen außerhalb von Bookbench (KOReader, Dateimanager) fallen sonst nicht auf.
        Nicht bei der Einstellung „beim Anstecken nichts tun“."""
        if self.ab_bib is None or not self.wurzel or self._ab_laeuft or self.app._arbeit \
                or self.app.e.get("abgleich_anstecken", "vergleichen") == "aus":
            return
        if self.ab_stand is None or time.time() - self.ab_stand > 60:
            self.abgleich_vergleichen(leise=True)

    # ================================================================ Abgleichen
    def _sicher_abgleichen(self):
        """Beim Anstecken (Einstellung abgleich_anstecken = "sicher", seit 2.8-beta4): einseitige Änderungen gleich
        abgleichen, mit der vorgeschlagenen Aktion, ohne Rückfrage. Löschen und Konflikte bleiben in der Liste,
        ebenso Bücher mit ungespeicherten Änderungen. True, wenn ein Abgleich läuft."""
        self._ab_melden = False
        if not self._sicher_liste():
            return False
        if self.app._arbeit or self._ab_laeuft:    # z. B. liest gerade die Bücher des Readers ein: später
            self._sicher_warten(60)
            return False
        return self.abgleichen(self._sicher_liste(), still=True)

    def _sicher_liste(self):
        return [e for e in self.ab_eintraege if e.zustand in sync.SICHER and e.an and e.aktion != "nichts"]

    def _sicher_warten(self, rest):
        """Warten, bis nichts mehr läuft; dann die AKTUELLE Liste nehmen (Befund: nach dem Einlesen der Reader-
        Bücher wird neu verglichen - die alten Einträge gab es dann nicht mehr, der Abgleich fiel still aus)."""
        from PySide6.QtCore import QTimer

        def nochmal():
            if not self.wurzel or self.ab_bib is None:
                return                                 # abgezogen
            if self.app._arbeit or self._ab_laeuft:
                if rest > 1:
                    self._sicher_warten(rest - 1)
                return
            zu_tun = self._sicher_liste()
            if zu_tun:
                self.abgleichen(zu_tun, still=True)
        QTimer.singleShot(1000, nochmal)

    def _offene_seite(self, bib, reader):
        """"rechner" oder "reader": auf welcher Seite des Abgleichs der geöffnete Ordner liegt, sonst ""."""
        if not self.app.ordner:
            return ""
        ordner = Path(self.app.ordner).resolve()
        return next((name for name, w in (("rechner", bib), ("reader", reader))
                     if ordner.is_relative_to(Path(w).resolve())), "")

    def abgleichen(self, zu_tun=None, still=False):
        """Angehakte Einträge abgleichen; still: ohne Rückfrage, gesperrte (ungespeichert) still auslassen."""
        if not self._bereit() or self.ab_bib is None:
            return False
        zu_tun = self._ab_zu_tun() if not isinstance(zu_tun, list) else zu_tun     # Qt reicht sonst bool durch
        if not zu_tun:
            self.app.status.set(_("Nothing checked to sync."))
            return False
        a = self.app
        bib, reader = self.ab_bib, self.wurzel
        seite = self._offene_seite(bib, reader)          # welche Seite ist gerade geöffnet?
        if seite:                                        # Bücher mit ungespeicherten Änderungen nicht anfassen
            offen = {str(Path(b.pfad).resolve()) for b in a.buecher if b.stand() in ("rot", "gelb")}
            gesperrt = [e for e in zu_tun if e.sammlung is None and e.aktion.endswith(seite)
                        and str(((bib if seite == "rechner" else reader) / (e.alt or e.rel)).resolve()) in offen]
            if gesperrt and still:
                zu_tun = [e for e in zu_tun if e not in gesperrt]
                if not zu_tun:
                    return False
            elif gesperrt:
                dialogs.warnung(a, self.name(), ngettext(
                    "{n} book has unsaved changes and would be overwritten, renamed or deleted. Save or discard "
                    "first:", "{n} books have unsaved changes and would be overwritten, renamed or deleted. Save or "
                    "discard first:", len(gesperrt)).format(n=len(gesperrt)),
                    "\n".join(e.rel for e in gesperrt))
                return False
        loeschen = [e for e in zu_tun if e.aktion.startswith("loeschen")]
        text = ngettext("Sync {n} book? Files that are overwritten or deleted are backed up first.",
                        "Sync {n} books? Files that are overwritten or deleted are backed up first.",
                        len(zu_tun)).format(n=len(zu_tun))
        if loeschen:
            text += "\n\n" + ngettext("{n} of them is deleted:", "{n} of them are deleted:", len(loeschen)).format(
                n=len(loeschen)) + "\n" + "\n".join(self._ab_name(e) for e in loeschen[:10]) + ("\n…" if len(loeschen) > 10 else "")
        if not still and not dialogs.frage(a, self.name(), text, standard=not loeschen):
            return False
        reader_seite = any(e.aktion.endswith("reader") for e in zu_tun)     # seit 3.2-beta4 auch Umbenennen
        offene = [e for e in zu_tun if seite and e.aktion.endswith(seite)]
        ordner, anzahl = a.e["sicherungsordner"], int(a.e["sicherungen_anzahl"])

        def arbeit():
            def schritt(i, n, e):
                text = _("Syncing … {i}/{n}: {buch}").format(i=i, n=n, buch=Path(e.rel).name if e.sammlung is None
                                                                   else self._ab_name(e))
                threads.im_hauptthread(lambda: a.status.set(text))
            erledigt, fehler = sync.ausfuehren(bib, reader, zu_tun, ordner, anzahl, schritt)
            if fehler:
                details = "\n".join(f"{r}: {t}" for r, t in fehler)
                threads.im_hauptthread(lambda: dialogs.fehler(a, self.name(), _("Not synced:"), details))
            self._ab_vorab = (ngettext("Connected: {n} book synced right away.", "Connected: {n} books synced right "
                                       "away.", len(erledigt)) if still else
                              ngettext("{n} book synced.", "{n} books synced.", len(erledigt))).format(n=len(erledigt))
            return self._ab_vorab + (" " + _("Backups in {ordner}.").format(ordner=ordner) if erledigt else "")

        def nachher():
            if reader_seite:
                self.geschrieben = True
            if offene and self._offene_seite(bib, reader) == seite:
                wurzel = bib if seite == "rechner" else reader
                if a.offen():                         # andere Bücher sind ungespeichert: nur die betroffenen (3.2-beta4)
                    a.buecher_angleichen(wurzel, [(e.alt or e.rel, e.rel) for e in offene if e.sammlung is None],
                                         self.abgleich_vergleichen)
                    return
                # erst nach dem Einlesen vergleichen: sonst entscheidet, wer zuerst fertig ist, über die Statuszeile
                a.nach_laden = self.abgleich_vergleichen
                a.laden(a.ordner)                     # Ordner neu einlesen (Zwischenspeicher: nur Geändertes)
                if a._arbeit and not a.buecher:       # Einlesen läuft
                    return
                a.nach_laden = None
            self.abgleich_vergleichen()
        a.hintergrund(self.name(), arbeit, nachher)
        return True
