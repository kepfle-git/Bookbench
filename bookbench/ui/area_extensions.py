# -*- coding: utf-8 -*-
"""
area_extensions.py - Bereich Erweiterungen (seit 2.7-beta1): fremde Patches und Plugins von KOReader auf dem
E-Reader und im KOReader-Profil, mit Herkunft (GitHub) und Updates. Logik: core/extensions.py, core/github.py.

Platz in der Seitenleiste (Wunsch des Nutzers, „dynamisch“): wo es den Bereich KOReader gibt (Linux/macOS), ein Unterpunkt
davon (eltern() = "vorschau": App._zaehler zeigt ihn dort als Kind, seine Marken an der KOReader-Zeile);
sonst (Windows) ein eigener Bereich.

Zwei Reiter (seit 2.7-beta2):
  Installiert  Ort, Filter, Suche; Tabelle Name, Art, Stufe, Ort, an/aus, Herkunft, Stand (Piktogramm
               „erweiterung“ bei Update, ⚠ wenn ein Patch in der Werkbank scheitert); „Alle Patches aus“ je Ort;
               Details; Knöpfe Installieren (Bookbenchs Patches, die fehlen), Update, Herkunft …, Herkunft lösen,
               An/Aus, Quelltext …, Hinzufügen … (Datei), Löschen. Übernimmt alles der früheren Werkbank-Seite
               „Patches“ (bis 2.7-beta1); An/Aus wirkt sofort, im Profil startet die Werkbank neu.
  Katalog      core/catalog: Plugins und Patch-Sammlungen (contrib + GitHub-Suche), Suche, Art, Ziel-Ort;
               rechts README bzw. die Patches einer Sammlung; Installieren, Quelltext …, Bei GitHub öffnen
  Werkzeuge   Auf Updates prüfen, Alle Updates einspielen, Herkunft vorschlagen (für alle ohne)
  Anstecken   geraet_da(wurzel): Updates der Reader-Erweiterungen im Hintergrund prüfen (Einstellung
              erweiterungen_pruefen, höchstens einmal je Stunde je Gerät) → Statuszeile + Marke
Netz immer im Hilfsthread; ist GitHubs Kontingent leer, sagt die Statuszeile bis wann (und nennt den Token).
„Von selbst bei GitHub fragen“ (Einstellung github_auto, Schalter rechts über den Reitern, seit 2.8-beta4): aus =
keine Prüfung beim Anstecken, Katalog nur aus dem Zwischenspeicher, README erst auf „README laden“ - GitHub nur
auf Knopfdruck (ohne Token sind es 60 Anfragen je Stunde).
"""
import time
import traceback
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontDatabase
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
                               QSplitter, QTabWidget, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from bookbench.core import catalog as kc
from bookbench.core import extensions as kx
from bookbench.core import github as gh
from bookbench.i18n import N_, _, ngettext
from bookbench.preview import koreader_settings as kks
from bookbench.ui import dialogs, markers as um, theme, threads
from bookbench.ui.area import Bereich
from bookbench.ui.columns import spalten_merken

ORT_TEXT = {"reader": N_("E-reader"), "profil": N_("KOReader profile")}
ART_TEXT = {"patch": N_("Patch"), "plugin": N_("Plugin")}
STAND_TEXT = {"update": N_("Update available"), "aktuell": N_("Up to date"), "fehler": N_("Check failed"),
              "": N_("Not checked")}
SPALTEN = (N_("Name"), N_("Kind"), N_("Stage"), N_("Place"), N_("On"), N_("Source"), N_("State"))
K_SPALTEN = (N_("Name"), N_("Kind"), N_("Stars"), N_("Last change"), N_("Installed"), N_("Description"))
PRUEF_ABSTAND = 3600                     # Sekunden: beim Anstecken höchstens so oft prüfen


class ErweiterungenBereich(Bereich):
    kennung = "erweiterungen"
    einstellungen_seite = "updates"                 # Zahnrad in der Werkzeugleiste (3.1-beta1)
    titel = N_("Extensions")
    symbol = "erweiterungen"

    def __init__(self, app):
        super().__init__(app)
        self.liste = []                       # [Erweiterung]
        self.ort, self.filter, self.suche = "alle", "alle", ""
        self._laeuft = False
        self.baum = None
        self.fehler = {}                      # Patchname -> Meldung aus der Werkbank (Profil)
        self.katalog = None                   # [kc.Eintrag] oder None (noch nicht geladen)
        self._k_pruefer = None                # Pruefer des Katalogs (Bäume zwischenspeichern)

    def eltern(self):
        """Unterpunkt von KOReader, wo es den Bereich gibt (sonst eigener Bereich)."""
        return "vorschau" if self.app.bereich_obj("vorschau") is not None else None

    # ================================================================ Orte
    def orte(self):
        """[(ort, KOReader-Ordner)]: angeschlossener E-Reader, KOReader-Profil (falls vorhanden)."""
        from bookbench.device import device as kg
        erg = []
        kobo = self.app.bereich_obj("kobo")
        w = getattr(kobo, "wurzel", None)
        if w and Path(w).exists():
            erg.append(("reader", Path(w) / kg.ko_ordner(kg.art_von(w))))
        vs = self.app.bereich_obj("vorschau")
        if vs is not None:
            from bookbench.preview import emulator as kv
            from bookbench.preview import plugins as kpl
            if kv.profil_stand(vs.profil)["vorhanden"]:
                erg.append(("profil", Path(kpl.ko_ordner(vs.profil))))
        return erg

    def einlesen(self):
        alt = {(e.ort, e.schluessel): e for e in self.liste}
        self.liste = []
        for ort, ko in self.orte():
            for e in kx.bestand(ko, ort):
                self.liste.append(e)
        del alt
        kx.orte_vergleichen(self.liste)                 # Reader ↔ Profil verschieden? (seit 2.8-beta4)
        self.fehler = {}
        vs = self.app.bereich_obj("vorschau")
        wb = getattr(vs, "werkbank", None) if vs is not None else None
        if wb is not None:                                # fehlgeschlagene Patches (wie die frühere Patch-Seite)
            from bookbench.preview import emulator as kv
            from bookbench.preview import koreader_settings as kks
            try:
                self.fehler = kks.patch_fehler((wb.arbeit / kv.LOG).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
        if self.baum is not None:
            self._fuellen()
        self.app._zaehler()

    # ================================================================ Aufbau
    def bauen(self):
        aussen = QWidget()
        al = QVBoxLayout(aussen)
        al.setContentsMargins(2, 4, 0, 4)
        self.reiter = QTabWidget()
        self.reiter.setDocumentMode(True)
        al.addWidget(self.reiter, 1)
        w = QWidget()
        self.reiter.addTab(w, _("Installed"))
        self.reiter.addTab(self._katalog_bauen(), _("Catalog"))
        if self.app.e.get("erweiterungen_reiter") == 1:          # gemerkter Reiter (seit 2.8-beta2); geladen
            self.reiter.setCurrentIndex(1)                       # wird der Katalog erst beim Zeigen
        self.reiter.currentChanged.connect(self._reiter_gewechselt)
        self.k_auto = QCheckBox(_("Ask GitHub by itself"))
        self.k_auto.setToolTip(_("Off: Bookbench only asks GitHub when you press a button (Check for updates, "
                                 "Reload catalog, Load README) - no check when the e-reader is connected, the "
                                 "catalog from the last download. Without a token GitHub allows 60 requests an "
                                 "hour."))
        self.k_auto.setChecked(self._auto())
        self.k_auto.toggled.connect(self._auto_setzen)
        self.reiter.setCornerWidget(self.k_auto, Qt.TopRightCorner)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        oben = QHBoxLayout()
        oben.addWidget(QLabel(_("Place:")))
        self.ortwahl = QComboBox()
        for k, t in (("alle", _("All places")), ("reader", _(ORT_TEXT["reader"])), ("profil", _(ORT_TEXT["profil"]))):
            if k != "profil" or self.app.bereich_obj("vorschau") is not None:
                self.ortwahl.addItem(t, k)
        self.ortwahl.currentIndexChanged.connect(lambda *a: self._filter_geaendert())
        oben.addWidget(self.ortwahl)
        oben.addSpacing(10)
        oben.addWidget(QLabel(_("Show:")))
        self.filterwahl = QComboBox()
        for k, t in (("alle", _("All")), ("update", _("Updates available")), ("ohne", _("Without source")),
                     ("aus", _("Switched off")), ("anders", _("Different at the other place"))):
            self.filterwahl.addItem(t, k)
        self.filterwahl.currentIndexChanged.connect(lambda *a: self._filter_geaendert())
        oben.addWidget(self.filterwahl)
        oben.addSpacing(10)
        self.suchfeld = QLineEdit()
        self.suchfeld.setPlaceholderText(_("Search …"))
        self.suchfeld.setClearButtonEnabled(True)
        self.suchfeld.textChanged.connect(lambda *a: self._filter_geaendert())
        oben.addWidget(self.suchfeld, 1)
        lay.addLayout(oben)
        aus = QHBoxLayout()                                  # KOReaders Schalter „alle Patches aus“ je Ort
        self.alle_aus = {}
        self.alle_aus_text = QLabel(_("Switch off all patches (like KOReader's switch):"))
        aus.addWidget(self.alle_aus_text)
        for ort in ("reader", "profil"):
            k = QCheckBox(_(ORT_TEXT[ort]))
            k.toggled.connect(lambda an, ort=ort: self._alle_aus_geaendert(ort, an))
            aus.addWidget(k)
            self.alle_aus[ort] = k
        aus.addStretch(1)
        lay.addLayout(aus)

        teiler = QSplitter(Qt.Vertical)
        self.baum = QTreeWidget()
        self.baum.setRootIsDecorated(False)
        self.baum.setHeaderLabels([_(s) for s in SPALTEN])
        self.baum.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.baum.setSortingEnabled(True)
        for i, b in enumerate((240, 60, 150, 120, 40, 220)):
            self.baum.setColumnWidth(i, b)
        spalten_merken(self.app, self.baum, "erweiterungen_spalten")     # seit 2.8-beta2
        self.baum.itemSelectionChanged.connect(self._details)
        self.baum.itemDoubleClicked.connect(lambda *a: self.herkunft())
        teiler.addWidget(self.baum)
        unten = QWidget()
        ul = QVBoxLayout(unten)
        ul.setContentsMargins(0, 4, 0, 0)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.RichText)
        self.detail.setOpenExternalLinks(True)
        self.detail.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        ul.addWidget(self.detail, 1)
        knoepfe = QHBoxLayout()
        self.k = {}
        for k, text, fn in (("install", _("Install"), self.eigene_installieren),
                            ("update", _("Update"), self.aktualisieren),
                            ("herkunft", _("Source …"), self.herkunft), ("loesen", _("Remove source"), self.loesen),
                            ("an", _("On/off"), self.umschalten), ("text", _("Source code …"), self.quelltext),
                            ("kopie", _("To the e-reader"), self.kopieren),
                            ("weg", _("Delete …"), self.loeschen)):
            b = QPushButton(text)
            b.clicked.connect(lambda *a, fn=fn: fn())
            knoepfe.addWidget(b)
            self.k[k] = b
        knoepfe.addStretch(1)
        dazu = QPushButton(_("Add patch …"))
        dazu.setToolTip(_("Add a patch file (.lua) from this computer"))
        dazu.clicked.connect(lambda: self.hinzufuegen())
        knoepfe.addWidget(dazu)
        ul.addLayout(knoepfe)
        teiler.addWidget(unten)
        teiler.setSizes([420, 200])
        lay.addWidget(teiler, 1)
        self.leer = QLabel("")
        self.leer.setWordWrap(True)
        self.leer.setProperty("rolle", "hinweis")
        lay.addWidget(self.leer)
        self.seite = aussen
        self.einlesen()
        return aussen

    def werkzeug(self):
        return [("neu_laden", _("Check for updates"), lambda: self.pruefen(),
                 _("Ask GitHub whether the patches and plugins with a known source have changed")),
                ("uebernehmen", _("Install all updates"), self.alle_aktualisieren,
                 _("Install every update found (with a backup before)")),
                ("suchen", _("Suggest sources"), self.vorschlagen,
                 _("Look for the source of patches and plugins without one: Bookshelf/Bookends, KOReader's list of "
                   "third-party plugins, known patch collections"))]

    def marken(self):
        n = kx.zaehlen_updates(self.liste)
        return [("erweiterung", n)] if n else []

    def marke_filtern(self, kennung):
        if kennung != "erweiterung" or self.baum is None:
            return False
        self.filterwahl.setCurrentIndex(max(0, self.filterwahl.findData("update")))
        return True

    def zaehler(self):
        return str(len(self.liste)) if self.liste else ""

    def hilfe_thema(self):
        if getattr(self, "reiter", None) is not None and self.reiter.currentIndex() == 1:
            return "erweiterungen_katalog"
        return "erweiterungen"

    def beim_zeigen(self):
        self.einlesen()
        if getattr(self, "k_auto", None) is not None:      # Einstellung kann sich geändert haben
            self.k_auto.blockSignals(True)
            self.k_auto.setChecked(self._auto())
            self.k_auto.blockSignals(False)
        if getattr(self, "reiter", None) is not None and self.reiter.currentIndex() == 1:
            self._k_ziele()
            if self.katalog is None:
                self.katalog_laden(von_selbst=True)
            else:
                self._k_fuellen()

    # ================================================================ Liste
    def _filter_geaendert(self):
        self.ort = self.ortwahl.currentData() or "alle"
        self.filter = self.filterwahl.currentData() or "alle"
        self.suche = self.suchfeld.text().strip().casefold()
        self._fuellen()

    def _passt(self, e):
        if self.ort != "alle" and e.ort != self.ort:
            return False
        if self.filter == "update" and e.stand() != "update":
            return False
        if self.filter == "ohne" and (e.repo() or e.eigen):
            return False
        if self.filter == "aus" and e.an:
            return False
        if self.filter == "anders" and not e.anders:
            return False
        if self.suche and self.suche not in f"{e.name} {e.titel} {e.repo()}".casefold():
            return False
        return True

    def _fuellen(self):
        gewaehlt = {(e.ort, e.schluessel) for e in self.gewaehlt()}
        b = self.baum
        b.setSortingEnabled(False)
        b.clear()
        for e in self.liste:
            if not self._passt(e):
                continue
            stufen = dict(kks.STUFEN)
            if e.fehlt:
                stand = _("Not installed")
            elif e.repo() or e.eigen:
                stand = _(STAND_TEXT.get(e.stand(), ""))
            else:
                stand = _("Unknown source")
            if e.ort == "profil" and e.art == "patch" and e.name in self.fehler:
                stand = "⚠ " + stand
            if e.anders:                                 # anderer Stand am anderen Ort (seit 2.8-beta4)
                stand += "  ·  " + self._anders_text(e)
            it = QTreeWidgetItem([e.titel if e.art == "plugin" else e.name, _(ART_TEXT[e.art]),
                                  _(stufen.get(e.stufe, e.stufe)) if e.art == "patch" else "", _(ORT_TEXT[e.ort]),
                                  "–" if e.fehlt else ("☑" if e.an else "☐"), e.repo() or "—", stand])
            it.setData(0, Qt.UserRole, (e.ort, e.schluessel))
            if e.stand() == "update" and not e.fehlt:
                it.setIcon(6, um.bild("erweiterung"))
            elif e.stand() == "fehler":
                it.setToolTip(6, e.quelle.get("fehler", ""))
            if e.fehlt:
                grau = QColor(theme.farben()["hinweis"])
                for sp in range(len(SPALTEN)):
                    it.setForeground(sp, grau)
            b.addTopLevelItem(it)
            if (e.ort, e.schluessel) in gewaehlt:
                it.setSelected(True)
        b.setSortingEnabled(True)
        orte = self.orte()
        da = dict(orte)
        self._still = True
        for ort, k in self.alle_aus.items():
            k.setVisible(ort in da)
            if ort in da:
                k.setChecked(kx.alle_aus(da[ort]))
        self._still = False
        self.alle_aus_text.setVisible(bool(orte))
        if not orte:
            self.leer.setText(_("Connect the e-reader to see its patches and plugins.") + (
                " " + _("Or build the KOReader profile (KOReader > From the e-reader).")
                if self.app.bereich_obj("vorschau") is not None else ""))
        elif not self.liste:
            self.leer.setText(_("No third-party patches or plugins found (KOReader's own plugins are not listed)."))
        else:
            n = kx.zaehlen_updates(self.liste)
            self.leer.setText(ngettext("{n} update available.", "{n} updates available.", n).format(n=n) if n else "")
        self._details()

    def gewaehlt(self):
        if self.baum is None:
            return []
        keys = {it.data(0, Qt.UserRole) for it in self.baum.selectedItems()}
        return [e for e in self.liste if (e.ort, e.schluessel) in keys]

    def _details(self):
        g = self.gewaehlt()
        for k in self.k.values():
            k.setEnabled(bool(g))
        if not g:
            self.detail.setText("")
            self.k["install"].setVisible(False)
            return
        fehlt = [e for e in g if e.fehlt]
        self.k["install"].setVisible(bool(fehlt))
        self.k["install"].setEnabled(bool(fehlt))
        for k in ("an", "weg", "loesen", "herkunft"):
            self.k[k].setEnabled(any(not e.fehlt for e in g))
        self.k["text"].setEnabled(len(g) == 1)
        orte = {e.ort for e in g}
        da = dict(self.orte())
        ziel = ({"profil": "reader", "reader": "profil"}.get(next(iter(orte))) if len(orte) == 1 else None)
        self.k["kopie"].setVisible(len(da) == 2)
        self.k["kopie"].setText(_("To the e-reader") if ziel != "profil" else _("To the KOReader profile"))
        self.k["kopie"].setEnabled(ziel in da and not fehlt)
        self.k["update"].setEnabled(any(e.stand() == "update" and not e.fehlt for e in g))
        self.k["loesen"].setEnabled(any(e.repo() and not e.eigen for e in g))
        self.k["herkunft"].setEnabled(len(g) == 1 and not g[0].eigen)
        if len(g) > 1:
            self.detail.setText(ngettext("{n} selected", "{n} selected", len(g)).format(n=len(g)))
            return
        e = g[0]
        zeilen = [f"<b>{_esc(e.titel)}</b>" + (f" &nbsp; {_esc(e.version)}" if e.version else "")]
        if e.beschreibung:
            zeilen.append(_esc(e.beschreibung))
        if e.fehlt:
            zeilen.append(_("Comes with Bookbench and is not installed here: \"Install\" copies it."))
        elif e.eigen:
            zeilen.append(_("Comes with Bookbench; an update copies the version of this Bookbench."))
        elif e.repo():
            url = f"https://github.com/{e.repo()}"
            q = e.quelle
            art = _("latest release {ref}") if q.get("art") == "release" else _("branch {ref}")
            zeilen.append(_("Source: {link}, compared with the {stand}").format(
                link=f'<a href="{url}">{_esc(e.repo())}</a>' + (f" ({_esc(q.get('pfad'))})" if q.get("pfad") else ""),
                stand=art.format(ref=_esc(q.get("ref", "?")))))
            if q.get("geprueft"):
                zeilen.append(_("Last checked: {wann}").format(
                    wann=time.strftime("%Y-%m-%d %H:%M", time.localtime(q["geprueft"]))))
            if e.stand() == "update":
                zeilen.append(ngettext("{n} file differs from the source.", "{n} files differ from the source.",
                                       len(q.get("dateien") or [])).format(n=len(q.get("dateien") or [])))
            if e.stand() == "fehler":
                zeilen.append(_("Not found in the source any more.") if q.get("fehler") == "missing"
                              else _esc(q.get("fehler", "")))
        else:
            zeilen.append(_("Source unknown: \"Source …\" links it with its GitHub repository, then Bookbench can "
                            "check for updates."))
        if e.anders:
            zeilen.append("≠ " + self._anders_text(e, lang=True))
        if e.ort == "profil" and e.art == "patch" and e.name in self.fehler:
            zeilen.append("⚠ " + _("Failed in the workbench: {meldung}").format(meldung=_esc(self.fehler[e.name]))
                          + " " + _("(Some patches need the e-reader and never run on the computer.)"))
        if not e.fehlt:
            zeilen.append(f"<span style='color:gray'>{_esc(str(e.pfad))}</span>")
        self.detail.setText("<br>".join(zeilen))

    # ================================================================ Netz
    def _token(self):
        return (self.app.e.get("github_token") or "").strip()

    def _im_hintergrund(self, text, arbeit, danach=None, pruefer=None):
        """arbeit(pruefer) im Hilfsthread; Kontingent/Netz-Fehler in die Statuszeile."""
        if self._laeuft:
            self.app.status.set(_("Still busy with GitHub …"))
            return
        self._laeuft = True
        self.app.status.set(text)
        pruefer = pruefer or kx.Pruefer(self._token())

        def lauf():
            fehler, erg = None, None
            try:
                erg = arbeit(pruefer)
            except gh.GitHubFehler as f:
                fehler = str(f)
            except Exception as f:                       # auch Unerwartetes: sonst bliebe _laeuft stehen
                traceback.print_exc()
                fehler = str(f) or f.__class__.__name__

            def fertig():
                self._laeuft = False
                if self.baum is not None:
                    self._fuellen()
                self.app._zaehler()
                if fehler:
                    self.app.status.set(fehler)
                elif danach:
                    danach(erg)
            threads.im_hauptthread(fertig)
        threads.starten(lauf)

    def pruefen(self, nur=None, still=False):
        """Updates prüfen für alle mit Herkunft (oder nur die übergebenen)."""
        if self.baum is None and nur is None:
            self.einlesen()
        liste = [e for e in (nur if nur is not None else self.liste) if e.repo() or e.eigen]
        if not liste:
            if not still:
                self.app.status.set(_("No patch or plugin with a known source - \"Suggest sources\" or \"Source …\" "
                                      "first."))
            return

        def arbeit(p):
            for e in liste:
                p.pruefen(e)
            return kx.zaehlen_updates(liste)

        def danach(n):
            if n or not still:
                self.app.status.set(ngettext("{n} update for patches and plugins (Extensions).",
                                             "{n} updates for patches and plugins (Extensions).", n).format(n=n)
                                    if n else _("All patches and plugins with a known source are up to date."))
        self._im_hintergrund(_("Checking {n} patches and plugins on GitHub …").format(n=len(liste)), arbeit, danach)

    def vorschlagen(self):
        ohne = [e for e in self.liste if not e.repo() and not e.eigen]
        if not ohne:
            self.app.status.set(_("Every patch and plugin already has a source."))
            return

        def arbeit(p):
            gefunden = 0
            for e in ohne:
                q = p.vorschlag(e)
                if q:
                    kx.verknuepfen(e, q)
                    p.pruefen(e)
                    gefunden += 1
            return gefunden

        def danach(n):
            self.app.status.set(_("Source found for {n} of {gesamt}; the others: select, then \"Source …\".")
                                .format(n=n, gesamt=len(ohne)))
        self._im_hintergrund(_("Looking for sources …"), arbeit, danach)

    def aktualisieren(self, liste=None):
        liste = [e for e in (liste if liste is not None else self.gewaehlt()) if e.stand() == "update"]
        if not liste:
            return
        sich = self.app.e.get("sicherungsordner")
        anzahl = int(self.app.e.get("sicherungen_anzahl", 5) or 5)

        def arbeit(p):
            fertig = 0
            for e in liste:
                p.pruefen(e)                                  # frisch, damit ref und Dateien stimmen
                if e.stand() == "update":
                    kx.aktualisieren(e, p, sich, anzahl)
                    fertig += 1
            return fertig

        def danach(n):
            text = ngettext("{n} patch or plugin updated.", "{n} patches and plugins updated.", n).format(n=n)
            if any(e.ort == "reader" for e in liste):
                text += " " + _("KOReader loads them at its next start (eject the e-reader first).")
            self._geaendert(liste)
            self.app.status.set(text)
            self.einlesen()
        self._im_hintergrund(_("Installing updates …"), arbeit, danach)

    def alle_aktualisieren(self):
        liste = [e for e in self.liste if e.stand() == "update"]
        if not liste:
            self.app.status.set(_("No updates found (yet) - \"Check for updates\" first."))
            return
        if dialogs.frage(self.app, _("Install all updates"), ngettext(
                "Install the update of {n} patch or plugin? A backup is made before.",
                "Install the updates of {n} patches and plugins? A backup is made before.", len(liste))
                .format(n=len(liste))):
            self.aktualisieren(liste)

    # ================================================================ Ohne Netz / Fenster
    def herkunft(self):
        g = self.gewaehlt()
        if len(g) != 1 or g[0].eigen:
            return
        e = g[0]
        f = HerkunftFenster(self, e)
        f.exec()

    def loesen(self):
        for e in self.gewaehlt():
            if not e.eigen:
                kx.loesen(e)
        self._fuellen()
        self.app._zaehler()

    def _geaendert(self, liste):
        """Nach einer Änderung an Dateien: im Profil merken (Rückweg zum Reader) und die Werkbank neu starten."""
        profil = [e for e in liste if e.ort == "profil"]
        vs = self.app.bereich_obj("vorschau")
        if profil and vs is not None:
            from bookbench.preview import plugins as kpl
            for art in {e.art for e in profil}:
                kpl._profil_geaendert(vs.profil, "patches" if art == "patch" else "plugins")
            if vs.werkbank_laeuft():
                vs.werkbank_starten(still=True)
        self.app._zaehler()

    def _meldung_neustart(self, liste):
        teile = []
        if any(e.ort == "reader" for e in liste):
            teile.append(_("KOReader on the e-reader takes it over at its next start."))
        if any(e.ort == "profil" for e in liste):
            teile.append(_("The workbench restarts with it."))
        return " ".join(teile)

    def umschalten(self):
        from bookbench.core import library as kd
        sich = self.app.e.get("sicherungsordner")
        anzahl = int(self.app.e.get("sicherungen_anzahl", 5) or 5)
        g = [e for e in self.gewaehlt() if not e.fehlt]
        for e in g:
            try:
                kx.umschalten(e, (lambda p: kd.sicherung_anlegen(p, sich, anzahl)) if sich else None)
            except OSError as f:
                self.app.status.set(str(f))
        self._fuellen()
        self._geaendert(g)
        self.app.status.set(_("Switched.") + " " + self._meldung_neustart(g))

    def _anders_text(self, e, lang=False):
        """Hinweis auf einen anderen Stand am anderen Ort, kurz (Spalte) oder mit dem passenden Knopf (Details)."""
        dort = _(ORT_TEXT["reader" if e.ort == "profil" else "profil"])
        if not lang:
            return {"neuer_dort": _("newer: {ort}"), "aelter_dort": _("older: {ort}"),
                    "anders": _("differs: {ort}")}[e.anders].format(ort=dort)
        hierhin = _("To the KOReader profile") if e.ort == "profil" else _("To the e-reader")   # Knopf des anderen
        dorthin = _("To the e-reader") if e.ort == "profil" else _("To the KOReader profile")   # Knopf von hier
        if e.anders == "neuer_dort":
            return _("A newer version is at: {ort}. Select it there and use \"{knopf}\" to bring it here.").format(
                ort=dort, knopf=hierhin)
        if e.anders == "aelter_dort":
            return _("An older version is at: {ort}. \"{knopf}\" brings this one there.").format(ort=dort,
                                                                                                knopf=dorthin)
        return _("It differs at: {ort}. \"{knopf}\" copies this one there.").format(ort=dort, knopf=dorthin)

    def kopieren(self):
        """Gewählte an den anderen Ort kopieren (meist: im Profil ausprobiert, jetzt auf den E-Reader)."""
        g = [e for e in self.gewaehlt() if not e.fehlt]
        orte = {e.ort for e in g}
        da = dict(self.orte())
        if len(orte) != 1:
            return
        ort = {"profil": "reader", "reader": "profil"}[orte.pop()]
        if ort not in da:
            return
        namen = ", ".join(e.name for e in g[:4]) + (" …" if len(g) > 4 else "")
        if not dialogs.frage(self.app, _(ORT_TEXT[ort]), _("Copy {namen} to: {ort}? What is there already goes to "
                                                        "the backup folder first.").format(namen=namen,
                                                                                          ort=_(ORT_TEXT[ort]))):
            return
        sich = self.app.e.get("sicherungsordner")
        anzahl = int(self.app.e.get("sicherungen_anzahl", 5) or 5)
        neu = []
        for e in g:
            try:
                neu.append(kx.kopieren(e, da[ort], ort, sich, anzahl))
            except OSError as f:
                self.app.status.set(str(f))
                break
        self._geaendert(neu)
        self.einlesen()
        self.app.status.set(ngettext("{n} copied.", "{n} copied.", len(neu)).format(n=len(neu)) + " "
                            + self._meldung_neustart(neu))

    def eigene_installieren(self):
        g = [e for e in self.gewaehlt() if e.fehlt]
        for e in g:
            try:
                kx.mitgebracht_installieren(e)
            except OSError as f:
                self.app.status.set(str(f))
                return
        self._geaendert(g)
        self.einlesen()
        self.app.status.set(ngettext("{n} patch from Bookbench installed.", "{n} patches from Bookbench installed.",
                                     len(g)).format(n=len(g)) + " " + self._meldung_neustart(g))

    def quelltext(self):
        g = self.gewaehlt()
        if len(g) == 1:
            quelltext_zeigen(self.app, g[0].name if g[0].art == "patch" else f"{g[0].name}.koplugin/main.lua",
                             kx.text(g[0]))

    def _ort_waehlen(self, frage):
        """Ziel-Ort: der einzige vorhandene, sonst der gefilterte, sonst fragen. Rückgabe (ort, ko) oder None."""
        orte = self.orte()
        if not orte:
            self.app.status.set(_("Connect the e-reader first."))
            return None
        if len(orte) == 1:
            return orte[0]
        if self.ort in dict(orte):
            return self.ort, dict(orte)[self.ort]
        wahl = dialogs.auswahl(self.app, frage, _("Where to?"), [_(ORT_TEXT[o]) for o, __ in orte])
        return None if wahl is None else orte[wahl]

    def hinzufuegen(self, pfad=None):
        """Patch-Datei vom Rechner hinzufügen (wie die frühere Werkbank-Seite: ohne Stufe vorne „2-“)."""
        if pfad is None:
            pfad = dialogs.datei_oeffnen(self.app, _("Add a patch"), "", [(_("Lua patches"), "*.lua")])
        if not pfad:
            return
        ziel = self._ort_waehlen(_("Add a patch"))
        if ziel is None:
            return
        ort, ko = ziel
        pfad = Path(pfad)
        try:
            daten = pfad.read_bytes()
        except OSError as f:
            self.app.status.set(str(f))
            return
        warnung = kks.lua_pruefen(daten.decode("utf-8", "replace"))
        if warnung and not dialogs.frage(self.app, _("Add a patch"), warnung + "\n" + _("Add it anyway?")):
            return
        name = kx.patch_name(pfad.name)
        if any((Path(ko) / "patches" / n).exists() for n in (name, name + ".disabled")) and not dialogs.frage(
                self.app, _("Add a patch"), _("{name} is already there. Replace it?").format(name=name)):
            return
        kx.patch_schreiben(ko, name, daten)
        e = kx.Erweiterung("patch", name, ort, Path(ko), Path(ko) / "patches" / name)
        self._geaendert([e])
        self.einlesen()
        self.app.status.set(_("Patch {name} added.").format(name=name) + " " + self._meldung_neustart([e]))

    def _alle_aus_geaendert(self, ort, aus):
        if getattr(self, "_still", False):
            return
        ko = dict(self.orte()).get(ort)
        if ko is None:
            return
        kx.alle_aus_setzen(ko, aus)
        e = kx.Erweiterung("patch", "", ort, Path(ko), Path(ko))
        self._geaendert([e])
        self.app.status.set((_("All patches switched off.") if aus else _("Patches switched on again.")) + " "
                            + self._meldung_neustart([e]))

    def loeschen(self):
        g = self.gewaehlt()
        if not g:
            return
        namen = ", ".join(e.titel for e in g[:5]) + (" …" if len(g) > 5 else "")
        if not dialogs.frage(self.app, _("Delete"), ngettext(
                "Delete {namen}? It is copied to the backup folder first.",
                "Delete {n} patches and plugins ({namen})? They are copied to the backup folder first.", len(g))
                .format(n=len(g), namen=namen), standard=False):
            return
        g = [e for e in g if not e.fehlt]
        for e in g:
            try:
                kx.loeschen(e, self.app.e.get("sicherungsordner"), int(self.app.e.get("sicherungen_anzahl", 5) or 5))
            except OSError as f:
                self.app.status.set(str(f))
        self._geaendert(g)
        self.einlesen()

    # ================================================================ Katalog
    def _katalog_bauen(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        oben = QHBoxLayout()
        oben.addWidget(QLabel(_("Install to:")))
        self.k_ziel = QComboBox()
        self.k_ziel.currentIndexChanged.connect(lambda *a: self._k_knoepfe())
        oben.addWidget(self.k_ziel)
        oben.addSpacing(10)
        oben.addWidget(QLabel(_("Show:")))
        self.k_art = QComboBox()
        for k, t in (("alle", _("All")), ("plugin", _("Plugins")), ("patches", _("Patch collections")),
                     ("neu", _("Not installed"))):
            self.k_art.addItem(t, k)
        self.k_art.currentIndexChanged.connect(lambda *a: self._k_fuellen())
        oben.addWidget(self.k_art)
        self.k_latein = QCheckBox(_("Only Latin script"))
        self.k_latein.setToolTip(_("Hide entries whose name and description are mostly in other scripts "
                                   "(Chinese, Cyrillic …)"))
        self.k_latein.setChecked(bool(self.app.e.get("katalog_nur_latein", True)))
        self.k_latein.toggled.connect(self._k_latein_geaendert)
        oben.addWidget(self.k_latein)
        oben.addSpacing(10)
        self.k_suche = QLineEdit()
        self.k_suche.setPlaceholderText(_("Search …"))
        self.k_suche.setClearButtonEnabled(True)
        self.k_suche.textChanged.connect(lambda *a: self._k_fuellen())
        oben.addWidget(self.k_suche, 1)
        neu = QPushButton(_("Reload catalog"))
        neu.setToolTip(_("Ask GitHub again (otherwise the catalog is kept for a day)"))
        neu.clicked.connect(lambda: self.katalog_laden(neu=True))
        oben.addWidget(neu)
        lay.addLayout(oben)

        teiler = QSplitter(Qt.Horizontal)
        self.k_baum = QTreeWidget()
        self.k_baum.setRootIsDecorated(False)
        self.k_baum.setHeaderLabels([_(s) for s in K_SPALTEN])
        self.k_baum.setSortingEnabled(True)
        self.k_baum.sortByColumn(2, Qt.DescendingOrder)          # meiste Sterne zuerst
        for i, b in enumerate((200, 70, 60, 100, 110)):
            self.k_baum.setColumnWidth(i, b)
        spalten_merken(self.app, self.k_baum, "katalog_spalten")
        self.k_baum.itemSelectionChanged.connect(self._k_details)
        teiler.addWidget(self.k_baum)
        rechts = QWidget()
        rl = QVBoxLayout(rechts)
        rl.setContentsMargins(4, 0, 0, 0)
        self.k_kopf = QLabel("")
        self.k_kopf.setWordWrap(True)
        self.k_kopf.setTextFormat(Qt.RichText)
        self.k_kopf.setOpenExternalLinks(True)
        rl.addWidget(self.k_kopf)
        self.k_patches = QListWidget()
        self.k_patches.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.k_patches.itemSelectionChanged.connect(self._k_knoepfe)
        self.k_patches.itemDoubleClicked.connect(lambda *a: self.k_quelltext())
        rl.addWidget(self.k_patches, 1)
        self.k_liesmich = QTextBrowser()
        self.k_liesmich.setOpenLinks(False)          # selbst: Anker im README, relative Pfade auf GitHub (2.8-beta2)
        self.k_liesmich.anchorClicked.connect(self._k_link)
        rl.addWidget(self.k_liesmich, 2)
        self.k_laden = QPushButton(_("Load README"))            # nur ohne „Von selbst bei GitHub fragen“
        self.k_laden.clicked.connect(self._k_laden_knopf)
        self.k_laden.hide()
        rl.addWidget(self.k_laden, 0, Qt.AlignLeft)
        kn = QHBoxLayout()
        self.k_install = QPushButton(_("Install"))
        self.k_install.clicked.connect(lambda: self.k_installieren())
        kn.addWidget(self.k_install)
        self.k_text = QPushButton(_("Source code …"))
        self.k_text.clicked.connect(lambda: self.k_quelltext())
        kn.addWidget(self.k_text)
        self.k_github = QPushButton(_("Open on GitHub"))
        self.k_github.clicked.connect(lambda: self._k_eintrag() and QDesktopServices.openUrl(
            QUrl(f"https://github.com/{self._k_eintrag().repo}")))
        kn.addWidget(self.k_github)
        kn.addStretch(1)
        rl.addLayout(kn)
        teiler.addWidget(rechts)
        teiler.setSizes([520, 480])
        lay.addWidget(teiler, 1)
        self.k_hinweis = QLabel(_("Patches and plugins from other people run inside KOReader with all its rights. "
                                  "Install only what you trust; look at the source code if in doubt."))
        self.k_hinweis.setWordWrap(True)
        self.k_hinweis.setProperty("rolle", "hinweis")
        lay.addWidget(self.k_hinweis)
        self._k_inhalt = {}                       # repo -> {"liesmich": text, "patches": [pfad], "icons": bool}
        self._k_knoepfe()
        return w

    def _k_latein_geaendert(self, an):
        self.app.e["katalog_nur_latein"] = bool(an)
        self._k_fuellen()

    def _auto(self):
        return bool(self.app.e.get("github_auto", True))

    def _auto_setzen(self, an):
        self.app.e["github_auto"] = bool(an)
        self.app.status.set(_("Extensions ask GitHub by themselves again.") if an else
                            _("Extensions only ask GitHub when you press a button."))
        if an and self.reiter.currentIndex() == 1 and not self.katalog:
            self.katalog_laden()

    def _reiter_gewechselt(self, i):
        self.app.e["erweiterungen_reiter"] = i
        if i != 1:
            return
        self._k_ziele()
        if self.katalog is None:
            self.katalog_laden(von_selbst=True)
        else:
            self._k_fuellen()

    def _k_ziele(self):
        alt = self.k_ziel.currentData()
        self.k_ziel.blockSignals(True)
        self.k_ziel.clear()
        for ort, __ in self.orte():
            self.k_ziel.addItem(_(ORT_TEXT[ort]), ort)
        if not self.k_ziel.count():
            self.k_ziel.addItem(_("(connect the e-reader)"), None)
        i = self.k_ziel.findData(alt if alt else self.ort)
        self.k_ziel.setCurrentIndex(max(0, i))
        self.k_ziel.setEnabled(self.k_ziel.currentData() is not None)
        self.k_ziel.blockSignals(False)

    def katalog_laden(self, neu=False, von_selbst=False):
        if von_selbst and not self._auto():              # GitHub nur auf Knopfdruck: gespeicherten Katalog zeigen
            liste = kc.laden(nur_zwischenspeicher=True)
            self.katalog = liste or []
            self._k_fuellen()
            self.app.status.set(_("Catalog from the last download ({n} entries); Reload catalog asks GitHub.")
                                .format(n=len(liste)) if liste else
                                _("No catalog yet - Reload catalog loads it from GitHub."))
            return
        if self._k_pruefer is None or neu:
            self._k_pruefer = kx.Pruefer(self._token())
        if neu:
            self._k_inhalt = {}

        def arbeit(p):
            return kc.laden(self._token(), neu=neu)

        def danach(liste):
            self.katalog = liste
            self._k_fuellen()
            self.app.status.set(ngettext("Catalog: {n} entry.", "Catalog: {n} entries.", len(liste))
                                .format(n=len(liste)))
        self._im_hintergrund(_("Loading the catalog from GitHub …"), arbeit, danach, pruefer=self._k_pruefer)

    def _k_installiert(self, e):
        """Text der Spalte „Installiert“: Orte, an denen das Plugin bzw. Patches der Sammlung liegen."""
        if e.art == "plugin":
            orte = {x.ort for x in self.liste if x.art == "plugin" and (
                (x.repo() or "").casefold() == e.repo.casefold() or x.name.casefold() == (e.name or "").casefold())}
        else:
            orte = {x.ort for x in self.liste if x.art == "patch" and (x.repo() or "").casefold() == e.repo.casefold()}
        return ", ".join(_(ORT_TEXT[o]) for o in ("reader", "profil") if o in orte)

    def _k_fuellen(self):
        if self.katalog is None:
            return
        art = self.k_art.currentData()
        such = self.k_suche.text().strip().casefold()
        gew = self._k_eintrag()
        b = self.k_baum
        b.setSortingEnabled(False)
        b.clear()
        for i, e in enumerate(self.katalog):
            inst = self._k_installiert(e)
            if art in ("plugin", "patches") and e.art != art or art == "neu" and inst:
                continue
            if such and such not in f"{e.repo} {e.name} {e.beschreibung}".casefold():
                continue
            if self.k_latein.isChecked() and not kc.latein(e):
                continue
            it = _KZeile([e.name or e.repo.split("/", 1)[1] if e.art == "plugin" else e.repo,
                          _("Plugin") if e.art == "plugin" else _("Patches"), str(e.sterne or ""), e.stand, inst,
                          e.beschreibung])
            it.setData(0, Qt.UserRole, i)
            it.setData(2, Qt.UserRole, e.sterne)
            it.setToolTip(0, e.repo)
            it.setToolTip(5, e.beschreibung)
            b.addTopLevelItem(it)
            if gew is e:
                it.setSelected(True)
        b.setSortingEnabled(True)
        self._k_details()

    def _k_eintrag(self):
        if self.katalog is None:
            return None
        sel = self.k_baum.selectedItems()
        i = sel[0].data(0, Qt.UserRole) if sel else None
        return self.katalog[i] if self.katalog and i is not None and 0 <= i < len(self.katalog) else None

    def _k_details(self):
        e = self._k_eintrag()
        self.k_patches.clear()
        self.k_liesmich.clear()
        if e is None:
            self.k_kopf.setText("")
            self.k_patches.setVisible(False)
            self._k_knoepfe()
            return
        url = f"https://github.com/{e.repo}"
        zeilen = [f'<b><a href="{url}">{_esc(e.repo)}</a></b>']
        if e.beschreibung:
            zeilen.append(_esc(e.beschreibung))
        teile = []
        if "contrib" in e.quellen:
            teile.append(_("in KOReader's list of third-party plugins"))
        if e.archiviert:
            teile.append(_("archived (no longer maintained)"))
        if teile:
            zeilen.append(_esc(", ".join(teile)))
        self.k_kopf.setText("<br>".join(zeilen))
        self.k_patches.setVisible(e.art == "patches")
        inhalt = self._k_inhalt.get(e.repo)
        self.k_laden.setVisible(inhalt is None and not self._auto())
        if inhalt is None and not self._auto():
            self.k_liesmich.setPlainText(_("Load README asks GitHub for the description and the patches of this "
                                           "entry."))
        elif inhalt is None:
            self.k_liesmich.setPlainText(_("Loading …"))
            self._k_inhalt_holen(e)
        else:
            self._k_inhalt_zeigen(e, inhalt)
        self._k_knoepfe()

    def _k_laden_knopf(self):
        e = self._k_eintrag()
        if e is None:
            return
        self.k_laden.hide()
        self.k_liesmich.setPlainText(_("Loading …"))
        self._k_inhalt_holen(e)

    def _k_inhalt_holen(self, e):
        p = self._k_pruefer or kx.Pruefer(self._token())
        self._k_pruefer = p
        token = self._token()

        def lauf():
            inhalt = {"liesmich": "", "patches": [], "icons": False, "fehler": "", "brauchbar": True}
            try:                                         # contrib-Eintrag: Beschreibung und Sterne nachtragen
                inhalt["nachgetragen"] = kc.nachtragen(e, token)
            except (gh.GitHubFehler, OSError):
                inhalt["nachgetragen"] = False
            try:
                inhalt["liesmich"] = kc.liesmich(e, p)
                if e.art == "plugin":                    # die Suche findet auch Repos ohne Plugin (eigene Reader …)
                    ref, __ = p.stand_fuer(e.repo)
                    inhalt["ordner"] = p.plugin_ordner(e.repo, ref, e.name)
                    inhalt["brauchbar"] = inhalt["ordner"] is not None
                if e.art == "patches":
                    inhalt["patches"] = kc.patch_dateien(e, p)
                    ref, __ = p.stand_fuer(e.repo)
                    inhalt["icons"] = any("/icons/" in "/" + x for x in p.baum(e.repo, ref))
            except Exception as f:                       # Netz, Kontingent oder Unerwartetes: anzeigen
                inhalt["fehler"] = str(f) or f.__class__.__name__

            def fertig():
                if not inhalt["fehler"]:
                    self._k_inhalt[e.repo] = inhalt
                if inhalt.get("nachgetragen"):
                    self._k_zeile_auffrischen(e)
                if self._k_eintrag() is e:
                    if inhalt.get("nachgetragen"):
                        self._k_details()                # Kopf mit Beschreibung; Inhalt kommt aus _k_inhalt
                    else:
                        self._k_inhalt_zeigen(e, inhalt)
            threads.im_hauptthread(fertig)
        threads.starten(lauf)

    def _k_link(self, url):
        """Link im README: #Anker springt zur Überschrift, alles andere öffnet der Browser (relative Pfade als
        Datei im Repo auf GitHub). Vorher hat der QTextBrowser relative Links selbst „geöffnet“ - ein leeres Feld."""
        e = self._k_eintrag()
        art, ziel = kc.link_ziel(e.repo if e else "", url.toString())
        if art == "url":
            if ziel.startswith(("http://", "https://", "mailto:")):
                QDesktopServices.openUrl(QUrl(ziel))
            return
        doc = self.k_liesmich.document()
        block = doc.begin()
        while block.isValid():
            if block.blockFormat().headingLevel() > 0 and kc.anker(block.text()) == ziel:
                cur = self.k_liesmich.textCursor()
                cur.setPosition(block.position())
                self.k_liesmich.setTextCursor(cur)
                y = int(doc.documentLayout().blockBoundingRect(block).top())
                self.k_liesmich.verticalScrollBar().setValue(y)
                return
            block = block.next()
        self.app.status.set(_("This link points to a place that is not in the README."))

    def _k_zeile_auffrischen(self, e):
        """Zeile eines nachgetragenen Eintrags: Sterne, Stand, Beschreibung."""
        i = next((n for n, x in enumerate(self.katalog or []) if x is e), None)
        for k in range(self.k_baum.topLevelItemCount()):
            it = self.k_baum.topLevelItem(k)
            if it.data(0, Qt.UserRole) == i:
                it.setText(2, str(e.sterne or ""))
                it.setData(2, Qt.UserRole, e.sterne)
                it.setText(3, e.stand)
                it.setText(5, e.beschreibung)
                it.setToolTip(5, e.beschreibung)
                break

    def _k_inhalt_zeigen(self, e, inhalt):
        if inhalt.get("fehler"):
            self.k_liesmich.setPlainText(inhalt["fehler"])
        elif inhalt.get("liesmich"):
            self.k_liesmich.setMarkdown(kc.ohne_bilder(inhalt["liesmich"]))
        else:
            self.k_liesmich.setPlainText(_("No README."))
        self.k_patches.clear()
        da = {x.name for x in self.liste if x.art == "patch" and (x.repo() or "").casefold() == e.repo.casefold()}
        for pfad in inhalt.get("patches") or []:
            name = kx.patch_name(Path(pfad).name)
            it = QListWidgetItem(pfad + ("   ✓" if name in da else ""))
            it.setData(Qt.UserRole, pfad)
            self.k_patches.addItem(it)
        if not inhalt.get("fehler") and (not inhalt.get("brauchbar", True)
                                         or e.art == "patches" and not inhalt.get("patches")):
            self.k_kopf.setText(self.k_kopf.text() + "<br>⚠ " + _esc(
                _("No KOReader plugin (folder with _meta.lua) in this repository.") if e.art == "plugin"
                else _("No KOReader patches (files like 2-name.lua) in this repository.")))
        if e.art == "plugin" and inhalt.get("ordner"):          # z. B. readest: Plugin in einem Unterordner
            self.k_kopf.setText(self.k_kopf.text() + "<br>" + _esc(
                _("The KOReader plugin is in the folder {ordner} of this repository; only that folder is installed.")
                .format(ordner=inhalt["ordner"])))
        if inhalt.get("icons"):
            self.k_kopf.setText(self.k_kopf.text() + "<br>" + _esc(_(
                "This collection has an icons folder: some patches need its icons in KOReader's icons folder (copy "
                "them by hand).")))
        self._k_knoepfe()

    def _k_dateien(self):
        return [it.data(Qt.UserRole) for it in self.k_patches.selectedItems()]

    def _k_knoepfe(self):
        e = self._k_eintrag()
        ok = e is not None and self.k_ziel.currentData() is not None
        if e is not None and e.art == "patches":
            n = len(self._k_dateien())
            self.k_install.setEnabled(ok and n > 0)
            self.k_install.setText(ngettext("Install {n} patch", "Install {n} patches", n).format(n=n) if n
                                   else _("Install"))
            self.k_text.setEnabled(n == 1)
        else:
            inhalt = self._k_inhalt.get(e.repo) if e is not None else None
            self.k_install.setEnabled(ok and inhalt is not None and inhalt.get("brauchbar", True))
            self.k_install.setText(_("Install"))
            self.k_text.setEnabled(False)
        self.k_github.setEnabled(e is not None)
        self.k_install.setToolTip("" if self.k_ziel.currentData() is not None else _("Connect the e-reader first."))

    def k_quelltext(self):
        e, d = self._k_eintrag(), self._k_dateien()
        if e is None or len(d) != 1:
            return

        def arbeit(p):
            return kc.roh(e, d[0], p).decode("utf-8", "replace")
        self._im_hintergrund(_("Loading …"), arbeit, lambda t: (self.app.status.set(""),
                                                                quelltext_zeigen(self.app, d[0], t)),
                             pruefer=self._k_pruefer)

    def k_installieren(self):
        e = self._k_eintrag()
        ort = self.k_ziel.currentData()
        ko = dict(self.orte()).get(ort)
        if e is None or ko is None:
            return
        dateien = self._k_dateien() if e.art == "patches" else [None]
        if e.art == "patches" and not dateien:
            return
        namen = ", ".join(Path(d).name for d in dateien[:4]) + (" …" if len(dateien) > 4 else "") \
            if e.art == "patches" else (e.name or e.repo)
        if not dialogs.frage(self.app, _("Install"), _("Install {namen} from {repo} to: {ort}?").format(
                namen=namen, repo=e.repo, ort=_(ORT_TEXT[ort])) + (
                "\n\n" + _("A plugin of the same name is replaced (with a backup before).")
                if e.art == "plugin" and (Path(ko) / "plugins" / f"{e.name}.koplugin").exists() else "")):
            return
        sich = self.app.e.get("sicherungsordner")
        anzahl = int(self.app.e.get("sicherungen_anzahl", 5) or 5)

        def arbeit(p):
            erg, hinw = [], []
            for d in dateien:
                erw = kc.installieren(e, ko, ort, p, pfad=d, sicherungsordner=sich, anzahl=anzahl)
                erg.append(erw)
                if d is not None:
                    hinw += kc.hinweise(e, d, kx.text(erw), ko)
            return erg, hinw

        def danach(r):
            erg, hinw = r
            self._geaendert(erg)
            self.einlesen()
            self._k_fuellen()
            text = ngettext("{n} installed.", "{n} installed.", len(erg)).format(n=len(erg))
            fehlen = sorted({n for art, n in hinw if art == "plugin"})
            if fehlen:
                text += " " + _("The patch mentions plugins that are not installed there: {namen}.").format(
                    namen=", ".join(fehlen))
            self.app.status.set(text + " " + self._meldung_neustart(erg))
        self._im_hintergrund(_("Installing …"), arbeit, danach, pruefer=self._k_pruefer)

    # ================================================================ Anstecken
    def geraet_da(self, wurzel, info=None):
        """E-Reader angesteckt/gewählt: Liste neu, Updates im Hintergrund prüfen (höchstens stündlich je Gerät)."""
        self.einlesen()
        if not self.app.e.get("erweiterungen_pruefen", True) or not self._auto():
            return
        from bookbench.core import sync
        schl = sync.schluessel(info or {}, wurzel)
        zuletzt = (self.app.e.get("erweiterungen_geprueft") or {})
        if time.time() - float(zuletzt.get(schl, 0) or 0) < PRUEF_ABSTAND:
            return
        reader = [e for e in self.liste if e.ort == "reader" and (e.repo() or e.eigen)]
        if not reader:
            return
        self.app.e.setdefault("erweiterungen_geprueft", {})[schl] = time.time()
        self.pruefen(nur=reader, still=True)


def quelltext_zeigen(app, titel, text):
    """Quelltext (Patch, main.lua) in einem nicht modalen Fenster, nur lesen."""
    f = QDialog(app)
    f.setAttribute(Qt.WA_DeleteOnClose)
    f.setWindowTitle(titel)
    f.resize(780, 580)
    lay = QVBoxLayout(f)
    t = QPlainTextEdit(text)
    t.setReadOnly(True)
    t.setLineWrapMode(QPlainTextEdit.NoWrap)
    t.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
    lay.addWidget(t)
    f.show()
    return f


def _esc(t):
    return (str(t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


class _KZeile(QTreeWidgetItem):
    """Katalog-Zeile: Sterne nach Zahl sortieren."""

    def __lt__(self, other):
        # nicht super().__lt__: das landet in PySide wieder hier (Rekursion, Absturz bei vielen Zeilen; 2.7-beta2)
        baum = self.treeWidget()
        sp = baum.sortColumn() if baum is not None else 0
        if sp == 2:
            return (self.data(2, Qt.UserRole) or 0) < (other.data(2, Qt.UserRole) or 0)
        return self.text(sp).casefold() < other.text(sp).casefold()


class HerkunftFenster(QDialog):
    """Herkunft einer Erweiterung: Vorschlag holen oder URL/owner/repo eingeben."""

    def __init__(self, bereich, e):
        super().__init__(bereich.app)
        self.bereich, self.e = bereich, e
        self.setWindowTitle(_("Source of {name}").format(name=e.titel))
        self.resize(620, 220)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(_("GitHub repository of this patch or plugin: an address like "
                               "https://github.com/owner/repo (also the address of the file or folder) or just "
                               "owner/repo.")))
        z = QHBoxLayout()
        self.feld = QLineEdit(f"https://github.com/{e.repo()}" if e.repo() else "")
        self.feld.setPlaceholderText("https://github.com/owner/repo")
        z.addWidget(self.feld, 1)
        k = QPushButton(_("Suggest"))
        k.setToolTip(_("Bookshelf/Bookends, KOReader's list of third-party plugins, known patch collections"))
        k.clicked.connect(self._vorschlag)
        z.addWidget(k)
        lay.addLayout(z)
        self.meldung = QLabel("")
        self.meldung.setWordWrap(True)
        lay.addWidget(self.meldung)
        lay.addStretch(1)
        kn = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        kn.accepted.connect(self._ok)
        kn.rejected.connect(self.reject)
        o = QPushButton(_("Open on GitHub"))
        o.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self._url())))
        kn.addButton(o, QDialogButtonBox.ActionRole)
        lay.addWidget(kn)

    def _url(self):
        repo, __, __ = gh.repo_aus_url(self.feld.text())
        return f"https://github.com/{repo}" if repo else "https://github.com/search?q=" + self.e.name

    def _vorschlag(self):
        self.meldung.setText(_("Looking …"))
        try:
            q = kx.Pruefer(self.bereich._token()).vorschlag(self.e)
        except gh.GitHubFehler as f:
            self.meldung.setText(str(f))
            return
        if q:
            self.feld.setText(f"https://github.com/{q['repo']}")
            self.meldung.setText(_("Found: {repo} ({pfad})").format(repo=q["repo"], pfad=q.get("pfad") or "/"))
        else:
            self.meldung.setText(_("Nothing found. Search GitHub for the name (\"Open on GitHub\") and paste the "
                                   "address."))

    def _ok(self):
        text = self.feld.text().strip()
        if not text:
            kx.loesen(self.e)
            self.accept()
            self.bereich._fuellen()
            return
        try:
            q = kx.Pruefer(self.bereich._token()).quelle_aus_url(self.e, text)
        except gh.GitHubFehler as f:
            self.meldung.setText(str(f))
            return
        if not q:
            self.meldung.setText(_("This repository does not contain {name}.").format(
                name=self.e.name if self.e.art == "patch" else _("a plugin (_meta.lua)")))
            return
        kx.verknuepfen(self.e, q)
        self.accept()
        self.bereich.pruefen(nur=[self.e])
