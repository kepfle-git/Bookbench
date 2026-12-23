# -*- coding: utf-8 -*-
"""
app_books.py - Befehle des Hauptfensters rund um die Bücher (bis 2.7 direkt in app.py): Metadaten und
Klappentexte nachschlagen, Reihen verschieben, Werbezeilen entfernen, EPUB prüfen, Duplikate, Umbenennen,
Bücher hinzufügen, Bibliothek vom E-Reader, Calibre-Import.

  BuchBefehle   Mixin für App (class App(BuchBefehle, QMainWindow)); arbeitet nur über self, also mit
                App-Zustand (buecher, e, status, Bereiche) und App-Methoden (hintergrund, bereich_zeigen, ...)
"""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from bookbench.i18n import _, ngettext
from bookbench.core import blurbs
from bookbench.core import library as kd
from bookbench.core import markers as km
from bookbench.ui import dialogs
from bookbench.ui import threads


class BuchBefehle:
    # ================================================================ Befunde ignorieren (seit 2.8-beta2)
    def menue_ignorieren(self, m, buecher, befunde_fn):
        """Untermenü „Ignorieren ▸“ (Befunde der gewählten Bücher, die noch angezeigt werden) und
        „Nicht mehr ignorieren ▸“. befunde_fn(b) -> alle Befunde [(kennung, text)] samt ignorierten."""
        from bookbench.core import ignored
        offen, ign = {}, {}
        for b in buecher:
            ignoriert = getattr(b, "ignoriert", None) or {}
            for k, text in befunde_fn(b):
                if k not in ignored.IGNORIERBAR:
                    continue
                if ignoriert.get(k) == text:
                    ign.setdefault(k, []).append(b)
                else:
                    offen.setdefault(k, []).append((b, k, text))
        if not offen and not ign:
            return
        reihe = [k for k in km.ORDNUNG]
        if offen:
            u = m.addMenu(_("Ignore"))
            u.setToolTip(_("The pictogram disappears for these books; if the problem changes, it comes back."))
            for k in sorted(offen, key=reihe.index):
                n = len(offen[k])
                u.addAction(_(km.NAMEN[k]) + (f" ({n})" if len(buecher) > 1 else ""),
                            lambda k=k: self.ignorieren(offen[k]))
            if len(offen) > 1:
                u.addSeparator()
                u.addAction(_("All of these"), lambda: self.ignorieren([x for v in offen.values() for x in v]))
        if ign:
            u = m.addMenu(_("Stop ignoring"))
            for k in sorted(ign, key=reihe.index):
                n = len(ign[k])
                u.addAction(_(km.NAMEN[k]) + (f" ({n})" if len(buecher) > 1 else ""),
                            lambda k=k: self.nicht_ignorieren(ign[k], k))

    def ignorieren(self, eintraege):
        from bookbench.core import ignored
        ignored.setzen(eintraege)
        self._alles_neu_zeichnen()
        self.status.set(ngettext("{n} problem ignored. Right-click > Stop ignoring brings it back.",
                                 "{n} problems ignored. Right-click > Stop ignoring brings them back.",
                                 len(eintraege)).format(n=len(eintraege)))

    def nicht_ignorieren(self, buecher, kennung=None):
        from bookbench.core import ignored
        ignored.aufheben(buecher, kennung)
        self._alles_neu_zeichnen()
        self.status.set(_("Shown again."))

    def metadaten_nachschlagen(self, buecher=None):
        """Fenster „Metadaten nachschlagen“; ohne buecher die im Bereich Metadaten gewählten."""
        if buecher:
            self.bereich_zeigen("metadaten")
            if len(buecher) > 1:
                self.metadaten.mehrere_waehlen(buecher)
            else:
                self.metadaten.auswaehlen(buecher[0])
        return self.metadaten.nachschlagen(buecher)

    def metadaten_mehrere(self, buecher):
        """Bibliothek, Rechtsklick: mehrere Bücher im Bereich Metadaten zur Massenbearbeitung wählen."""
        self.bereich_zeigen("metadaten")
        self.metadaten.mehrere_waehlen(buecher)

    def entwuerfe_uebernehmen(self, arten=("kapitel", "meta", "klappentext"), fragen=True):
        """„Alle übernehmen“ in Bibliothek (alle Arten) und Metadaten (Metadaten und Klappentext), seit 2.8-beta4:
        alle Bücher in Bearbeitung (roter Punkt) übernehmen wie je Buch mit „Übernehmen“ - danach gelb, gespeichert
        wird mit Strg+S. Rückgabe: Zahl der übernommenen Bücher."""
        if self.kapitel.seite is not None:
            self.kapitel._bearbeitung_beenden()
        hat = {"kapitel": lambda b: b.entwurf is not None or b.tiefen_entwurf is not None,
               "meta": lambda b: b.meta_entwurf is not None,
               "klappentext": lambda b: b.klappentext_entwurf is not None}
        buecher = [b for b in self.buecher if not b.fehler and any(hat[a](b) for a in arten)]
        if not buecher:
            self.status.set(_("No book is being edited (red dot): nothing to apply."))
            return 0
        namen = "\n".join("  " + b.name for b in buecher[:8]) + ("\n  …" if len(buecher) > 8 else "")
        if fragen and not dialogs.frage(self, _("Apply all"), ngettext(
                "Apply the changes of {n} book being edited (red dot)? They are saved with Ctrl+S.",
                "Apply the changes of {n} books being edited (red dot)? They are saved with Ctrl+S.",
                len(buecher)).format(n=len(buecher)) + "\n\n" + namen):
            return 0
        tafel = getattr(self.metadaten, "klappentext", None)
        for b in buecher:
            if "kapitel" in arten and hat["kapitel"](b):
                self.kapitel._kapitel_uebernehmen(b)
            if "klappentext" in arten and hat["klappentext"](b):
                if tafel is not None and self.metadaten.seite is not None:
                    tafel.uebernehmen(b)
                else:
                    text = (b.klappentext_entwurf or "").strip()
                    b.klappentext_entwurf = None
                    b.klappentext_neu = None if text == b.klappentext.strip() else text
            if "meta" in arten and hat["meta"](b):
                self.metadaten.uebernehmen(b, km.meta_aktuell(b), mit_klappentext=False)
        if "kapitel" in arten:
            kd.json_speichern(kd.ENTSCHEIDUNGEN, self.entscheidungen)
        for b in buecher:
            self.buch_geaendert(b)
        self.alles_neu_zeichnen()
        if self.metadaten.seite is not None and self.metadaten.buch is not None:
            self.metadaten.anzeigen()
        self.status.set(ngettext("{n} book applied, not yet saved (Ctrl+S).", "{n} books applied, not yet saved "
                                 "(Ctrl+S).", len(buecher)).format(n=len(buecher)))
        return len(buecher)

    def menue_reihe(self, menue, buecher, text=None):
        """Untermenü „In Reihe verschieben“ (seit 2.5-beta4, wie „Zu Sammlung hinzufügen“): die vorhandenen Reihen
        (Bücher kommen ans Ende, gleich zur Vorschau), „Aus der Reihe nehmen“ und „Andere Reihe oder Nummern …“ (das
        Fenster mit allen Möglichkeiten)."""
        from bookbench.core import series as kse
        buecher = [b for b in buecher if not b.fehler]
        unter = menue.addMenu(text or ngettext("Move to series", "Move {n} books to series", len(buecher))
                              .format(n=len(buecher)))
        if not buecher:
            unter.setEnabled(False)
            return unter
        eigene = {kse.reihe_nummer(b)[0] for b in buecher}
        andere = [b for b in self.buecher if b not in buecher]
        namen = sorted({r.name for r in kse.reihen(andere) if not getattr(r, "ist_sammlung", False)}
                       | (eigene - {""}), key=str.casefold)
        for name in namen:
            a = unter.addAction(name, lambda n=name: self.in_reihe_verschieben(buecher, n, "anhaengen"))
            if eigene == {name}:                          # alle schon in dieser Reihe
                a.setEnabled(False)
        if namen:
            unter.addSeparator()
        if eigene - {""}:
            unter.addAction(_("Remove from series"), lambda: self.in_reihe_verschieben(buecher, "", "behalten"))
        unter.addAction(_("Other series or numbering …"), lambda: self.in_reihe_verschieben(buecher))
        return unter

    def in_reihe_verschieben(self, buecher, reihe=None, modus=None, start=1):
        """Rechtsklick in Bibliothek und Reihen (seit 2.4-beta2): Bücher in eine (andere oder neue) Reihe, mit
        Vorschau wie die Massenbearbeitung; übernommen (gelb), gespeichert wird mit Strg+S. Mit reihe und modus
        (Untermenü, seit 2.5-beta4) ohne das Fenster gleich zur Vorschau."""
        from bookbench.core import bulk_edit as kbe
        from bookbench.core import listing
        from bookbench.core import series as kse
        from bookbench.ui.bulk_edit import ReiheFenster
        buecher = [b for b in listing.links_sortiert(buecher) if not b.fehler]
        if not buecher:
            return
        if reihe is None or modus is None:
            andere = [b for b in self.buecher if b not in buecher]
            reihen = {r.name: r.hoechste for r in kse.reihen(andere)}
            eigene = {kse.reihe_nummer(b)[0] for b in buecher}
            f = ReiheFenster(self, len(buecher), reihen, eigene.pop() if len(eigene) == 1 else "")
            self._fenster_offen = f                                       # für Tests
            if f.exec() != QDialog.Accepted:
                return
            reihe, modus, start = f.werte()
        elif modus == "anhaengen":                        # Untermenü: hinter die höchste Nummer der Reihe
            andere = [b for b in self.buecher if b not in buecher]
            hoechste = next((r.hoechste for r in kse.reihen(andere) if r.name.casefold() == reihe.casefold()), None)
            modus, start = "ab", (int(hoechste) + 1 if hoechste is not None else 1.0)
        werte = [km.meta_aktuell(b) for b in buecher]
        plan = list(zip(buecher, werte, kbe.in_reihe(werte, reihe, modus, start)))
        self.metadaten._mit_vorschau(plan, ["reihe", "nummer", "nummer_bis"])

    def _bereich_mit_buch(self, kennung):
        """In einen Bereich wechseln und dort das gerade gewählte Buch zeigen (Befehle aus dem Menü)."""
        if self._aktuell != kennung:
            b = self.gewaehltes_buch()
            self.bereich_zeigen(kennung)
            if b:
                self.bereich_obj(kennung).auswaehlen(b)
        return self.bereich_obj(kennung)

    def cover_aktion(self, name):
        """Menü: Cover-Befehl im Bereich Metadaten (mit dem gewählten Buch); alle_ohne ohne Wechsel."""
        if name == "alle_ohne":
            if self.metadaten.seite is not None:
                self.metadaten.cover.alle_ohne()
            return
        getattr(self._bereich_mit_buch("metadaten").cover, name)()

    def metadaten_aktion(self, name):
        getattr(self._bereich_mit_buch("metadaten"), name)()

    # -- Klappentexte nachschlagen (core/blurb_lookup im Hilfsthread) -------------------------
    def klappentext_nachschlagen(self):
        """Knopf „Nachschlagen“ (seit 2.5-beta1 wie beim Cover): alle Quellen fragen (core/blurb_compare.nachschlagen);
        ein Treffer wird Entwurf, mehrere öffnen das Fenster zum Vergleichen (ui/blurb_compare_window)."""
        from bookbench.core import blurb_compare as kbc
        from bookbench.core import blurb_lookup as kbl
        b = self.metadaten.buch if self._aktuell == "metadaten" else None
        if not b:
            self.status.set(_("Look up: choose a book in the Metadata area."))
            return
        if self._arbeit:
            self.status.set(_("Still running: {arbeit}.").format(arbeit=self._arbeit))
            return
        client = None
        if kbc.claude_profil(b, self.e):
            client, __ = kbl.api_client(self.e)
        kbl.einstellungen_anwenden(self.e)
        e, cache, erg = dict(self.e), dict(self.cache), {}

        def melden(text):
            threads.im_hauptthread(lambda: self.status.set(f"{b.name}: {text}"))

        def arbeit():
            erg.update(kbc.nachschlagen(b, cache, e, client, melden))
            return ""

        self.hintergrund(_("Looking up blurbs"), arbeit, nachher=lambda: self._klappentext_gefunden(b, erg),
                         schreibt=False)

    def _klappentext_gefunden(self, b, erg):
        from bookbench.core import blurb_compare as kbc
        from bookbench.core import blurb_lookup as kbl
        if not erg:
            return
        schl = kbl.schluessel(b, self.e)
        neu = erg["fassungen"]
        merken = kbc.fuer_zwischenspeicher(b, self.e, erg)
        if merken and not (self.cache.get(schl) or {}).get("blurb"):   # bester Treffer für später (Ergänzen)
            self.cache[schl] = merken
            kd.json_speichern(kd.KLAPPENTEXT_CACHE, self.cache)
        kand = kbc.gefunden(b, kbc.vorhandene(b, self.cache, self.e), neu)
        teile = [f"{name}: " + (f if f else ngettext("{n} hit", "{n} hits", n).format(n=n))
                 for name, n, f in erg["bericht"]]
        if erg["fehler"]:
            teile.append(_("API error ({fehler})").format(fehler=erg["fehler"]))
        if erg["ohne_schluessel"]:
            teile.append(_("Claude was not asked (no API key)."))
        bericht = "; ".join(teile)
        b.kt_nachschlag = "" if kand else bericht
        if not kand:
            self.status.set(f"{b.name}: " + _("no other blurb found.") + (f" ({bericht})" if bericht else ""))
        elif len(kand) == 1:
            b.klappentext_entwurf = kand[0]["text"]
            b.klappentext_quelle = kand[0]["quelle"]
            self.status.set(f"{b.name}: " + _("blurb found ({quelle}), not yet applied.")
                            .format(quelle=blurbs.source_name(b.klappentext_quelle) or "?"))
        else:
            self.status.set(f"{b.name}: " + ngettext("{n} blurb found - choose in the window.",
                                                     "{n} blurbs found - choose in the window.",
                                                     len(kand)).format(n=len(kand)))
            self.metadaten.klappentexte_vergleichen([b], vorab={"fassungen": neu, "gesucht": erg["gesucht"],
                                                               "stand": bericht})
            return
        self.buch_geaendert(b)
        if b is self.metadaten.buch and self.metadaten.seite is not None:
            self.metadaten.klappentext.anzeigen()
            self.metadaten.aktualisieren()

    def klappentexte_alle(self):
        # Bücher, für die Calibre eine Beschreibung hat, nicht nachschlagen (dafür gibt es "Aus Calibre")
        offen = [b for b in self.buecher if not km.klappentext_aktuell(b).strip() and not b.fehler
                 and not (b.calibre and b.calibre.get("comments"))]
        if not offen:
            self.status.set(_("All books have a blurb."))
            return
        self._nachschlagen_starten(offen)

    def _nachschlagen_starten(self, buecher, einzeln=False):
        from bookbench.core import blurb_lookup as kbl
        if self._arbeit:
            self.status.set(_("Still running: {arbeit}.").format(arbeit=self._arbeit))
            return
        plan = kbl.plan(buecher, self.cache, self.e)
        mit_claude, mit_frei = kbl.zaehlen(plan)
        client, ohne_schluessel = None, False
        if mit_claude:
            client, fehler = kbl.api_client(self.e)
            if client is None:
                if not mit_frei:                    # ohne Schlüssel nur meckern, wenn es sonst nichts zu tun gibt
                    dialogs.fehler(self, _("Look up"), fehler)
                    return
                plan, mit_claude, ohne_schluessel = kbl.ohne_claude(plan), 0, True
        if not einzeln and mit_claude and not dialogs.frage(
                self, _("Look up all"),
                ngettext("{n} book without a blurb.", "{n} books without a blurb.", len(plan)).format(n=len(plan))
                + "\n" + (_("The free sources are asked first; Claude only for what they do not have.") + "\n"
                          if mit_frei else "")
                + ngettext("At most {n} book goes to Claude: up to about {kosten} $.",
                           "At most {n} books go to Claude: up to about {kosten} $.", mit_claude)
                .format(n=mit_claude, kosten=f"{mit_claude * float(self.e.get('kt_kosten', 0.015)):.2f}")
                + "\n\n" + _("Start?")):
            return
        kbl.einstellungen_anwenden(self.e)
        e = dict(self.e)

        def melden(text):
            threads.im_hauptthread(lambda: self.status.set(text))

        def ergebnis(b, schl, eintrag):
            def im_haupt():
                if eintrag is not None:
                    self.cache[schl] = eintrag
                    kd.json_speichern(kd.KLAPPENTEXT_CACHE, self.cache)
                self._klappentext_ergebnis(b.schluessel)
            threads.im_hauptthread(im_haupt)

        self.hintergrund(_("Looking up blurbs"),
                         lambda: kbl.ausfuehren(plan, client, e, melden, ergebnis, ohne_schluessel), schreibt=False)

    def _klappentext_ergebnis(self, schluessel):
        from bookbench.core import blurb_lookup as kbl
        b = self.nach_schluessel.get(schluessel)
        if not b:
            return
        treffer = self.cache.get(kbl.schluessel(b, self.e)) or {}
        if treffer.get("blurb"):
            b.klappentext_entwurf = treffer["blurb"]
            b.klappentext_quelle = treffer.get("source", "")
            self.status.set(f"{b.name}: " + _("blurb found ({quelle}), not yet applied.")
                            .format(quelle=blurbs.source_name(b.klappentext_quelle) or "?"))
        else:
            self.status.set(f"{b.name}: " + _("no blurb found.")
                            + (f" ({b.kt_nachschlag})" if getattr(b, "kt_nachschlag", "") else ""))
        self.buch_geaendert(b)
        if b is self.metadaten.buch and self.metadaten.seite is not None:
            self.metadaten.klappentext.anzeigen()
            self.metadaten.aktualisieren()

    # ================================================================ Werbezeilen entfernen (seit 2.1)
    def cleaner(self, buecher=None):
        """Fenster "Werbezeilen entfernen" (ui/cleaner_window) für buecher, sonst alle Bücher."""
        if not self.buecher:
            self.status.set(_("Open a library first."))
            return None
        from bookbench.ui import cleaner_window as kcw
        epubs = [b for b in (buecher if buecher else self.buecher) if not getattr(b, "pdf", False)]
        if not epubs:                                      # seit 3.2-beta1: PDFs haben keine Kapiteldateien
            self.status.set(_("Removing ad lines only works with EPUB books."))
            return None
        f = kcw.CleanerFenster(self, epubs)
        f.setAttribute(Qt.WA_DeleteOnClose)
        f.show()
        self._cleaner_fenster = f                       # für Tests
        return f

    # ================================================================ EPUB prüfen (seit 2.5-beta2)
    def epub_pruefen(self, buecher=None):
        """Fenster „EPUB-Dateien prüfen“ (ui/epub_check_window) für buecher, sonst die Bücher mit der Marke
        „EPUB-Probleme“ (keine: alle)."""
        if not self.buecher:
            self.status.set(_("Open a library first."))
            return None
        from bookbench.ui import epub_check_window as kew
        if not buecher:
            buecher = [b for b in self.buecher if getattr(b, "epub_probleme", None)] or self.buecher
        buecher = [b for b in buecher if not getattr(b, "pdf", False)]     # seit 3.2-beta1
        if not buecher:
            self.status.set(_("The check only works with EPUB books."))
            return None
        f = kew.PruefFenster(self, buecher)
        f.setAttribute(Qt.WA_DeleteOnClose)
        f.show()
        self._epub_fenster = f                          # für Tests
        return f

    def duplikate(self):
        """Fenster „Duplikate suchen“ (seit 2.4-beta5, ui/duplicates_window)."""
        if not self.buecher:
            self.status.set(_("Open a library first."))
            return None
        from bookbench.ui import duplicates_window as kdw
        f = kdw.DuplikateFenster(self)
        f.setAttribute(Qt.WA_DeleteOnClose)
        f.show()
        self._duplikate_fenster = f                     # für Tests
        return f

    # ================================================================ Bücher löschen (seit 2.8-beta2)
    def buecher_loeschen(self, buecher=None):
        """Gewählte Bücher samt .sdr in den Sicherungsordner (Gelöschte Bücher) schieben, dann neu einlesen."""
        from bookbench.core import delete as kdel
        buecher = [b for b in (buecher or []) if b.pfad.exists()]
        if not buecher:
            self.status.set(_("Choose the books to delete in the library first."))
            return False
        if self._arbeit:
            self.status.set(_("Still running: {arbeit}.").format(arbeit=self._arbeit))
            return False
        if self.offen():
            self.status.set(_("Save or discard the unsaved changes first (the library is read in again)."))
            return False
        ablage = Path(self.e.get("sicherungsordner") or "") / kdel.ABLAGE
        n = len(buecher)
        namen = "\n".join("  " + b.name for b in buecher[:8]) + ("\n  …" if n > 8 else "")
        if not dialogs.frage(self, _("Delete books"), ngettext(
                "Delete {n} book?", "Delete {n} books?", n).format(n=n) + "\n\n" + namen + "\n\n" + _(
                "The files and KOReader's book data next to them (reading position, highlights) go to {ordner}. "
                "Edit > Undo last deletion brings them back.").format(ordner=ablage), standard=False):
            return False
        erledigt, fehler = kdel.loeschen(self.ordner, [b.pfad for b in buecher], self.e.get("sicherungsordner"))
        text = ngettext("{n} book deleted (in the backup folder).", "{n} books deleted (in the backup folder).",
                        len(erledigt)).format(n=len(erledigt))
        if fehler:
            text += " " + _("Not possible: {liste}").format(liste="; ".join(f"{r} ({f})" for r, f in fehler[:3]))
        self.auf_reader_geschrieben()
        self.nach_vom_reader = text
        self.laden(self.ordner)
        return True

    def loeschen_rueckgaengig(self):
        from bookbench.core import delete as kdel
        z = kdel.zuletzt(self.e.get("sicherungsordner") or "")
        if not z:
            self.status.set(_("Nothing to undo: no deletion remembered."))
            return False
        if self.offen():
            self.status.set(_("Save or discard the unsaved changes first (the library is read in again)."))
            return False
        n = sum(1 for x in z["eintraege"] if len(x) < 3 or not x[2])     # ohne aufgehobene Kindle-Originale
        wurzeln = kdel.wurzeln(z)                       # nach einem Abgleich beide Seiten (seit 3.2-beta4)
        if not dialogs.frage(self, _("Undo last deletion"), ngettext(
                "Put {n} book deleted on {stand} back into {ordner}?",
                "Put {n} books deleted on {stand} back into {ordner}?", n).format(
                n=n, stand=z.get("stand", ""), ordner=", ".join(wurzeln))):
            return False
        erledigt, fehler = kdel.zurueckholen(self.e.get("sicherungsordner"))
        text = ngettext("{n} book is back.", "{n} books are back.", len(erledigt)).format(n=len(erledigt))
        if fehler:
            text += " " + _("Not possible: {liste}").format(liste="; ".join(f"{r} ({f})" for r, f in fehler[:3]))
        self.auf_reader_geschrieben(wurzeln)
        self.nach_vom_reader = text
        if self.ordner and any(Path(self.ordner).is_relative_to(w) for w in wurzeln):
            self.laden(self.ordner)
        else:
            self.status.set(text)
        return True

    # ================================================================ Nach Ordnerschema umbenennen (seit 2.6-beta2)
    def _bibliothek_auf_rechner(self):
        from bookbench.core import book_import as bi
        if not self.ordner or not self.buecher:
            self.status.set(_("Open a library first."))
            return False
        from bookbench.core import reading
        if not bi.ist_bibliothek(self.ordner) and reading._wurzel(self.ordner) is None:
            self.status.set(_("Renaming by folder scheme works in a library on this computer (File > New library "
                              "from e-reader …) or on an e-reader, not in a loose folder."))
            return False
        if self._arbeit:
            self.status.set(_("Still running: {arbeit}.").format(arbeit=self._arbeit))
            return False
        return True

    def umbenennen(self, buecher=None):
        """Fenster „Nach Ordnerschema umbenennen“ (ui/rename_window) für die gewählten Bücher bzw. alle."""
        if not self._bibliothek_auf_rechner():
            return None
        from bookbench.ui import rename_window as krw
        f = krw.UmbenennenFenster(self, buecher)
        f.setAttribute(Qt.WA_DeleteOnClose)
        f.show()
        self._umbenennen_fenster = f                    # für Tests
        return f

    def auf_reader_geschrieben(self, ordner=None):
        """Nach Umbenennen, Löschen oder Zurückholen im geöffneten Ordner: liegt er auf dem E-Reader, beim Beenden ans
        Auswerfen erinnern (seit 3.2-beta4; bis dahin nur nach dem Speichern und Abgleichen)."""
        kobo = self.bereich_obj("kobo")
        try:
            if kobo is None or not getattr(kobo, "wurzel", None):
                return
            if any(Path(o).resolve().is_relative_to(Path(kobo.wurzel).resolve()) for o in ordner or [self.ordner] if o):
                kobo.geschrieben = True
        except OSError:
            pass

    def umbenennen_fehler(self, titel, fehler):
        """Fehler beim Umbenennen als Fenster mit allen Zeilen (seit 3.2-beta4: in der Statuszeile standen sie nur
        einen Augenblick, das Einlesen danach überschrieb sie). Rückgabe: Kurzfassung für die Statuszeile."""
        text = ngettext("{n} problem while renaming.", "{n} problems while renaming.", len(fehler)).format(n=len(fehler))
        dialogs.fehler(self, titel, text, "\n".join(f"{a}: {t}" for a, t in fehler))
        return text

    def umbenennen_rueckgaengig(self):
        if not self._bibliothek_auf_rechner():
            return False
        from bookbench.core import rename as kr
        z = kr.zuletzt(self.ordner)
        if not z:
            self.status.set(_("Nothing to undo: no renaming remembered in this library."))
            return False
        if self.offen():
            self.status.set(_("Save or discard the unsaved changes first (the library is read in again)."))
            return False
        n = len(z["paare"])
        if not dialogs.frage(self, _("Undo last renaming"), ngettext(
                "Move {n} book back to where it was before the renaming of {stand}?",
                "Move {n} books back to where they were before the renaming of {stand}?", n).format(
                n=n, stand=z.get("stand", "")), standard=False):
            return False
        erledigt, fehler, aus = kr.rueckgaengig(self.ordner, self.e.get("sicherungsordner"),
                                                int(self.e.get("sicherungen_anzahl", 5) or 5))
        text = ngettext("{n} book moved back.", "{n} books moved back.", len(erledigt)).format(n=len(erledigt))
        if aus:
            text += " " + ngettext("{n} not (moved or deleted since, or the old place is taken).",
                                   "{n} not (moved or deleted since, or the old place is taken).",
                                   len(aus)).format(n=len(aus))
        if fehler:
            text += " " + self.umbenennen_fehler(_("Undo last renaming"), fehler)
        self.auf_reader_geschrieben()
        self.nach_vom_reader = text
        self.laden(self.ordner)
        return True

    def buch_nachladen(self, b):
        """Buch nach einer Änderung an der Datei neu einlesen und überall ersetzen (Rückgabe: das neue Buch)."""
        neu = kd.buch_laden(b.pfad, self.e["max_sub"], self.e["caps"], self.entscheidungen)
        kd.calibre_zuordnen([neu], self.calibre_wurzel, self.calibre_eintraege)
        neu.gespeichert = True
        neu.titel_anzeige = getattr(b, "titel_anzeige", None)
        if b in self.buecher:
            self.buecher[self.buecher.index(b)] = neu
        self.nach_schluessel[neu.schluessel] = neu
        self._alles_neu_zeichnen()
        kobo = self.bereich_obj("kobo")
        if hasattr(kobo, "vermerken"):
            kobo.vermerken(self.ordner)
        return neu

    def buecher_angleichen(self, wurzel, paare, danach=None):
        """Nach einem Abgleich, während andere Bücher ungespeicherte Änderungen haben (seit 3.2-beta4): nur die
        betroffenen Bücher umhängen, neu einlesen, dazunehmen oder herausnehmen. Vorher blieb die alte Liste stehen, und
        nach einem Umbenennen auf dem Rechner verweigerte Speichern alles („Datei fehlt“).
        paare: [(alter, neuer Pfad)] relativ zu wurzel (gleich, wenn nicht umbenannt)."""
        ordner = Path(self.ordner)
        fest, w = ordner.resolve(), Path(wurzel)
        wege = [((w / alt).resolve(), (w / neu).resolve()) for alt, neu in paare]
        einst = (self.e["max_sub"], self.e["caps"], dict(self.entscheidungen))
        eingelesen = {}

        def arbeit():
            for __, neu in wege:
                if neu.is_relative_to(fest) and neu.is_file():
                    eingelesen[neu] = kd.buch_laden(ordner / neu.relative_to(fest), *einst)

        def nachher():
            if self.ordner is None or Path(self.ordner) != ordner:
                return
            alte = {Path(b.pfad).resolve(): b for b in self.buecher}
            weg, neue = set(), []
            for alt, neu in wege:
                b = alte.get(alt)
                if b is not None and b.stand() in ("rot", "gelb"):     # inzwischen bearbeitet: nur der Pfad zieht um
                    if neu in eingelesen:
                        b.pfad = eingelesen[neu].pfad
                    continue
                if b is not None:
                    weg.add(id(b))
                n = eingelesen.get(neu)
                if n is not None:
                    n.lesen = getattr(b, "lesen", None)
                    neue.append(n)
            from bookbench.core import ignored
            ignored.anwenden(neue)
            kd.calibre_zuordnen(neue, self.calibre_wurzel, self.calibre_eintraege)
            self.buecher = sorted([b for b in self.buecher if id(b) not in weg] + neue,
                                  key=lambda b: str(b.pfad).casefold())
            self.nach_schluessel = {b.schluessel: b for b in self.buecher}
            self._alles_neu_zeichnen()
            if danach is not None:
                danach()
        self.hintergrund(_("Reading"), arbeit, nachher, schreibt=False)

    # ================================================================ Bücher hinzufügen (seit 2.1)
    def buecher_hinzufuegen(self, pfade=None):
        """Fenster "Bücher hinzufügen" (ui/import_window) öffnen bzw. nach vorn holen, pfade gleich hinein."""
        if not self.ordner:
            self.status.set(_("Open a library first (File > Open folder) or create one on this computer "
                              "(File > New library from e-reader …), then add books."))
            return None
        if self._arbeit:
            self.status.set(_("Still running: {arbeit}.").format(arbeit=self._arbeit))
            return None
        from bookbench.ui import import_window as kiw
        f = self._import_fenster
        if f is None or not f.isVisible():
            f = self._import_fenster = kiw.ImportFenster(self)
            f.show()
        f.raise_()
        f.activateWindow()
        if pfade:
            f.hinzufuegen(pfade)
        return f

    def bibliothek_vom_reader(self, ziel=None):
        """Erstbefüllung: alle Bücher des angeschlossenen E-Readers mit gleicher Ordnerstruktur in einen Ordner
        auf diesem Rechner kopieren, Ordnerschema erkennen, library.json anlegen, die neue Bibliothek öffnen."""
        from bookbench.core import book_import as bi
        from bookbench.core import folder_scheme as fs
        from bookbench.device import device as kg
        reader = self.kobo.wurzel if self.kobo else None
        if not reader:
            dialogs.info(self, _("New library from e-reader"), _(
                "No e-reader found. Connect it (USB), wait until it shows up in the E-reader area, then try again."))
            return
        if ziel is None:
            ziel = dialogs.ordner(self, _("Folder for the new library (empty, or a library from before)"),
                                  str(Path.home()))
            if not ziel:
                return
        ziel = Path(ziel)
        try:
            ziel.resolve().relative_to(Path(reader).resolve())
            dialogs.warnung(self, _("New library from e-reader"),
                            _("Choose a folder on this computer, not on the e-reader."))
            return
        except ValueError:
            pass
        fremd = [p for p in ziel.iterdir() if p.name != bi.ORDNER] if ziel.is_dir() else []
        if fremd and not bi.ist_bibliothek(ziel) and not dialogs.frage(self, _("New library from e-reader"), _(
                "The folder {ordner} is not empty. Copy the books into it anyway? Existing files are never "
                "overwritten.").format(ordner=ziel), standard=False):
            return
        if not self._aenderungen_verwerfen_ok():
            return
        info = kg.geraet_info(reader)
        standard = self.e.get("ordnerschema") or fs.STANDARD

        def arbeit():
            def schritt(i, n, rel):
                if i % 5 == 1 or i == n:
                    text = _("Copying books from the e-reader … {i}/{n}").format(i=i, n=n)
                    threads.im_hauptthread(lambda: self.status.set(text))
            anders = []                       # liegen schon anders in der Bibliothek: bleiben (seit 3.2-beta4)
            kopiert, uebersprungen, fehler = bi.vom_reader(reader, ziel, schritt, anders=anders)
            buecher = [bi.lesen(p) for p in kd.buecher_finden(ziel)]
            vorlage, treffer, gesamt = fs.erkennen(buecher, ziel)

            def schema_merken(x):
                x.setdefault("ordnerschema", vorlage if treffer else standard)
            d = bi.bibliothek_aendern(ziel, schema_merken)
            from bookbench.core import sync
            sync.verknuepfen(self.e, ziel, info, reader)       # Reader ↔ Bibliothek, Basis für den Abgleich
            sync.basis_setzen(ziel, reader, bi.reader_buecher(reader))
            # in KOReader bearbeitete Buchinfos (Reihe usw.) liegen im .sdr auf dem Reader - in die Kopien schreiben
            # (seit 2.8-beta4). Nach der Basis: der Abgleich bietet dann an, sie auch in die Dateien auf dem Reader zu
            # bringen („geändert auf dem Rechner“), sonst würde jede spätere Änderung dort zum Konflikt.
            threads.im_hauptthread(lambda: self.status.set(_("Taking over book information edited in KOReader …")))
            km_n, km_fehler = bi.koreader_uebernehmen(reader, ziel, self.e["sicherungsordner"],
                                                      int(self.e.get("sicherungen_anzahl", 5) or 5),
                                                      [r for r in bi.reader_buecher(reader) if r not in set(anders)])
            fehler += km_fehler
            if fehler:
                details = "\n".join(f"{r}: {t}" for r, t in fehler)
                text = ngettext("{n} file could not be copied:", "{n} files could not be copied:",
                                len(fehler)).format(n=len(fehler))
                threads.im_hauptthread(lambda: dialogs.warnung(self, _("New library from e-reader"), text, details))
            self.nach_vom_reader = _(
                "Library created in {ordner}: {k} copied, {u} already there. Folder scheme: {v} ({t} of {g} books "
                "match).").format(ordner=ziel, k=kopiert, u=uebersprungen, v=d["ordnerschema"], t=treffer, g=gesamt) + (
                " " + ngettext("{n} book differs from the one on the e-reader and was left as it is; the sync shows it.",
                               "{n} books differ from those on the e-reader and were left as they are; the sync shows "
                               "them.", len(anders)).format(n=len(anders)) if anders else "") + (
                " " + ngettext("{n} book got the information edited in KOReader (series, title …); the sync "
                               "offers to write it into the file on the e-reader too.",
                               "{n} books got the information edited in KOReader (series, title …); the sync "
                               "offers to write it into the files on the e-reader too.", km_n)
                .format(n=km_n) if km_n else "")
            return self.nach_vom_reader

        def nachher():
            self.laden(ziel)
            kobo = self.bereich_obj("kobo")
            if hasattr(kobo, "abgleich_reader_neu"):
                kobo.abgleich_reader_neu()
        self.hintergrund(_("New library from e-reader"), arbeit, nachher)

    def calibre_importieren(self):
        """Einmaliger Import aus einer Calibre-Bibliothek (ui/calibre_import)."""
        if not self.buecher:
            self.status.set(_("Open a folder with books first, then import from Calibre."))
            return None
        from bookbench.ui import calibre_import as kci
        d = self._import_dialog = kci.ImportDialog(self)
        d.show()
        return d

    def _calibre_aus(self):
        """True (mit Hinweis), wenn der Calibre-Abgleich abgeschaltet ist (Einstellungen > Bücher > Calibre)."""
        if self.e.get("calibre_an", True):
            return False
        self.status.set(_("The Calibre comparison is switched off (Settings > Books > Calibre)."))
        return True

    def calibre_uebernehmen(self):
        """Reihe/Nummer und Klappentext aus metadata.calibre übernehmen - nur, wo das EPUB nichts hat."""
        if self._calibre_aus():
            return
        if not self.calibre_eintraege:
            self.status.set(_("No metadata.calibre found (it is in the root folder of the e-reader when Calibre "
                              "transfers the books). Open the folder on the e-reader or copy the file into the books folder."))
            return
        reihen = texte = 0
        for b in self.buecher:
            reihe, text = kd.calibre_vorschlag(b)
            if reihe:
                b.reihe_neu = reihe
                b.reihe, b.nummer = reihe
                reihen += 1
            if text:
                b.klappentext_neu = text
                b.klappentext_quelle = "Calibre"
                texte += 1
        self._alles_neu_zeichnen()
        self.status.set(_("Taken from Calibre: {reihen} series, {texte} blurbs - not yet saved (Ctrl+S).")
                        .format(reihen=reihen, texte=texte)
                        if reihen or texte else _("Nothing to take from Calibre; the EPUBs already have everything."))
