# -*- coding: utf-8 -*-
"""
area_extensions.py - Bereich Erweiterungen (seit 2.7-beta1): fremde Patches und Plugins von KOReader auf dem
E-Reader und im Vorschau-Profil, mit Herkunft (GitHub) und Updates. Logik: core/extensions.py, core/github.py.

Platz in der Seitenleiste (Wunsch des Nutzers, „dynamisch“): wo es die Vorschau gibt (Linux/macOS), ein Unterpunkt
der Vorschau (eltern() = "vorschau": App._zaehler zeigt ihn dort als Kind, seine Marken an der Vorschau-Zeile);
sonst (Windows) ein eigener Bereich.

  oben        Ort (alle / E-Reader / Vorschau-Profil), Filter (alle / Updates / ohne Herkunft / aus), Suche
  Tabelle     Name, Art, Ort, an/aus, Herkunft, Stand (Piktogramm „erweiterung“ bei Update)
  Details     Beschreibung, Version, Herkunft mit Link, Pfad, zuletzt geprüft, Fehler; Knöpfe Update, Herkunft …,
              Herkunft lösen, An/Aus, Löschen
  Werkzeuge   Auf Updates prüfen, Alle Updates einspielen, Herkunft vorschlagen (für alle ohne)
  Anstecken   geraet_da(wurzel): Updates der Reader-Erweiterungen im Hintergrund prüfen (Einstellung
              erweiterungen_pruefen, höchstens einmal je Stunde je Gerät) → Statuszeile + Marke
Netz immer im Hilfsthread; ist GitHubs Kontingent leer, sagt die Statuszeile bis wann (und nennt den Token).
"""
import time
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from bookbench.core import extensions as kx
from bookbench.core import github as gh
from bookbench.i18n import N_, _, ngettext
from bookbench.ui import dialogs, markers as um, threads
from bookbench.ui.area import Bereich

ORT_TEXT = {"reader": N_("E-reader"), "profil": N_("Preview profile")}
ART_TEXT = {"patch": N_("Patch"), "plugin": N_("Plugin")}
STAND_TEXT = {"update": N_("Update available"), "aktuell": N_("Up to date"), "fehler": N_("Check failed"),
              "": N_("Not checked")}
SPALTEN = (N_("Name"), N_("Kind"), N_("Place"), N_("On"), N_("Source"), N_("State"))
PRUEF_ABSTAND = 3600                     # Sekunden: beim Anstecken höchstens so oft prüfen


class ErweiterungenBereich(Bereich):
    kennung = "erweiterungen"
    titel = N_("Extensions")
    symbol = "erweiterungen"

    def __init__(self, app):
        super().__init__(app)
        self.liste = []                       # [Erweiterung]
        self.ort, self.filter, self.suche = "alle", "alle", ""
        self._laeuft = False
        self.baum = None

    def eltern(self):
        """Unterpunkt der Vorschau, wo es sie gibt (sonst eigener Bereich)."""
        return "vorschau" if self.app.bereich_obj("vorschau") is not None else None

    # ================================================================ Orte
    def orte(self):
        """[(ort, KOReader-Ordner)]: angeschlossener E-Reader, Vorschau-Profil (falls vorhanden)."""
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
        if self.baum is not None:
            self._fuellen()
        self.app._zaehler()

    # ================================================================ Aufbau
    def bauen(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 4, 0, 4)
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
                     ("aus", _("Switched off"))):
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

        teiler = QSplitter(Qt.Vertical)
        self.baum = QTreeWidget()
        self.baum.setRootIsDecorated(False)
        self.baum.setHeaderLabels([_(s) for s in SPALTEN])
        self.baum.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.baum.setSortingEnabled(True)
        for i, b in enumerate((260, 70, 120, 40, 260)):
            self.baum.setColumnWidth(i, b)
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
        for k, text, fn in (("update", _("Update"), self.aktualisieren), ("herkunft", _("Source …"), self.herkunft),
                            ("loesen", _("Remove source"), self.loesen), ("an", _("On/off"), self.umschalten),
                            ("weg", _("Delete …"), self.loeschen)):
            b = QPushButton(text)
            b.clicked.connect(lambda *a, fn=fn: fn())
            knoepfe.addWidget(b)
            self.k[k] = b
        knoepfe.addStretch(1)
        ul.addLayout(knoepfe)
        teiler.addWidget(unten)
        teiler.setSizes([420, 200])
        lay.addWidget(teiler, 1)
        self.leer = QLabel("")
        self.leer.setWordWrap(True)
        self.leer.setProperty("rolle", "hinweis")
        lay.addWidget(self.leer)
        self.seite = w
        self.einlesen()
        return w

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
        return "erweiterungen"

    def beim_zeigen(self):
        self.einlesen()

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
            it = QTreeWidgetItem([e.titel if e.art == "plugin" else e.name, _(ART_TEXT[e.art]), _(ORT_TEXT[e.ort]),
                                  "☑" if e.an else "☐", e.repo() or "—",
                                  _(STAND_TEXT.get(e.stand(), "")) if (e.repo() or e.eigen) else _("Unknown source")])
            it.setData(0, Qt.UserRole, (e.ort, e.schluessel))
            if e.stand() == "update":
                it.setIcon(5, um.bild("erweiterung"))
            elif e.stand() == "fehler":
                it.setToolTip(5, e.quelle.get("fehler", ""))
            b.addTopLevelItem(it)
            if (e.ort, e.schluessel) in gewaehlt:
                it.setSelected(True)
        b.setSortingEnabled(True)
        orte = self.orte()
        if not orte:
            self.leer.setText(_("Connect the e-reader to see its patches and plugins.") + (
                " " + _("Or build the preview profile (Preview > From the e-reader).")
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
            return
        self.k["update"].setEnabled(any(e.stand() == "update" for e in g))
        self.k["loesen"].setEnabled(any(e.repo() and not e.eigen for e in g))
        self.k["herkunft"].setEnabled(len(g) == 1 and not g[0].eigen)
        if len(g) > 1:
            self.detail.setText(ngettext("{n} selected", "{n} selected", len(g)).format(n=len(g)))
            return
        e = g[0]
        zeilen = [f"<b>{_esc(e.titel)}</b>" + (f" &nbsp; {_esc(e.version)}" if e.version else "")]
        if e.beschreibung:
            zeilen.append(_esc(e.beschreibung))
        if e.eigen:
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
        zeilen.append(f"<span style='color:gray'>{_esc(str(e.pfad))}</span>")
        self.detail.setText("<br>".join(zeilen))

    # ================================================================ Netz
    def _token(self):
        return (self.app.e.get("github_token") or "").strip()

    def _im_hintergrund(self, text, arbeit, danach=None):
        """arbeit(pruefer) im Hilfsthread; Kontingent/Netz-Fehler in die Statuszeile."""
        if self._laeuft:
            self.app.status.set(_("Still busy with GitHub …"))
            return
        self._laeuft = True
        self.app.status.set(text)
        pruefer = kx.Pruefer(self._token())

        def lauf():
            fehler, erg = None, None
            try:
                erg = arbeit(pruefer)
            except gh.GitHubFehler as f:
                fehler = str(f)
            except OSError as f:
                fehler = str(f)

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
            if any(e.ort == "profil" for e in liste):
                vs = self.app.bereich_obj("vorschau")
                if vs is not None and vs.werkbank_laeuft():
                    vs.werkbank_starten(still=True)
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

    def umschalten(self):
        from bookbench.core import library as kd
        sich = self.app.e.get("sicherungsordner")
        anzahl = int(self.app.e.get("sicherungen_anzahl", 5) or 5)
        for e in self.gewaehlt():
            try:
                kx.umschalten(e, (lambda p: kd.sicherung_anlegen(p, sich, anzahl)) if sich else None)
            except OSError as f:
                self.app.status.set(str(f))
        self._fuellen()
        self.app.status.set(_("Switched; KOReader takes it over at its next start."))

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
        for e in g:
            try:
                kx.loeschen(e, self.app.e.get("sicherungsordner"), int(self.app.e.get("sicherungen_anzahl", 5) or 5))
            except OSError as f:
                self.app.status.set(str(f))
        self.einlesen()

    # ================================================================ Anstecken
    def geraet_da(self, wurzel, info=None):
        """E-Reader angesteckt/gewählt: Liste neu, Updates im Hintergrund prüfen (höchstens stündlich je Gerät)."""
        self.einlesen()
        if not self.app.e.get("erweiterungen_pruefen", True):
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


def _esc(t):
    return (str(t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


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
