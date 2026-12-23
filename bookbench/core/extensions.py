# -*- coding: utf-8 -*-
"""
extensions.py - Erweiterungen (seit 2.7-beta1): fremde Patches und Plugins von KOReader auf dem E-Reader und im
KOReader-Profil - Bestand, Herkunft (GitHub-Repo), Updates, an/aus, löschen. Ohne Oberfläche (ui/area_extensions).

  Patches   <ko>/patches/<Ziffern>-….lua (aus: ….lua.disabled, wie KOReaders Patchverwaltung)
  Plugins   <ko>/plugins/<name>.koplugin mit _meta.lua; KOReaders eigene (EINGEBAUT) zählen nicht;
            aus: settings.reader.lua plugins_disabled = {name = true}
  Herkunft  <ko>/settings/bookbench_extensions.json {"patch:<datei>"|"plugin:<name>": Quelle}
            Quelle {"repo", "pfad" (im Repo; Plugin: Ordner mit _meta.lua, "" = Wurzel), "art" ("release" oder
            "zweig"), "stand", "ref", "geprueft", "dateien" (bei Update zu holen)} - stand: aktuell, update,
            fehler; dazu "eigen" für Bookbenchs eigene Patches (Vergleich mit der mitgebrachten Datei)

Update erkennen: nicht über Versionsnummern, sondern Datei für Datei: GitHub liefert für einen Stand (neuestes
Release, sonst der Standard-Zweig) mit einer Abfrage die Git-Prüfsummen aller Dateien (/git/trees/<ref>?
recursive=1), Bookbench rechnet sie lokal nach (github.blob_sha). Abweichende oder fehlende Dateien = Update.
Plugins: Dateien, die es nur lokal gibt, bleiben (manche Plugins legen Daten in ihren Ordner).

Vorschläge für die Herkunft ohne eigene Suche: BEKANNT (Bookshelf, Bookends), koreader/contrib (.gitmodules über
raw.githubusercontent.com, ohne API-Kontingent), Patch-Sammlungen (SAMMLUNGEN, Dateiname im Baum).

  bestand(ko, ort)                  [Erweiterung]
  Pruefer(token)                    Zwischenspeicher je Lauf: stand_fuer, baum, contrib, vorschlag, pruefen
  verknuepfen(e, quelle) / loesen(e)
  aktualisieren(e, pruefer, sicherungsordner, anzahl)
  umschalten(e, sicherung) / loeschen(e, sicherungsordner, anzahl)
  kopieren(e, ko, ort, sicherungsordner, anzahl)   an den anderen Ort (Profil ↔ E-Reader), mit Herkunft (2.7)
  zaehlen_updates(liste)
"""
import io
import os
import re
import shutil
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from bookbench.core import files
from bookbench.core import github as gh
from bookbench.core import lua_data

LINKS = "bookbench_extensions.json"
# KOReaders mitgelieferte Plugins (koreader/koreader plugins/, Stand 02.12.2026) und ältere eingebaute
EINGEBAUT = {
    "SSH", "archiveviewer", "autodim", "autostandby", "autosuspend", "autoturn", "autowarmth", "batterystat",
    "bookshortcuts", "calibre", "cloudstorage", "coverbrowser", "coverimage", "docsettingtweak", "exporter",
    "externalkeyboard", "gestures", "hello", "hotkeys", "httpinspector", "japanese", "keepalive", "kosync",
    "movetoarchive", "newsdownloader", "opds", "perceptionexpander", "profiles", "qrclipboard", "readtimer",
    "statistics", "systemstat", "terminal", "texteditor", "timesync", "vocabbuilder", "wallabag",
    # früher eingebaut
    "backgroundrunner", "evernote", "goodreads", "kobolight", "send2ebook", "storagestat", "zsync", "frontlight",
    "readwise", "synchronizewithcalibre", "keepalive",
}
BEKANNT = {"bookshelf": "AndyHazz/bookshelf.koplugin", "bookends": "AndyHazz/bookends.koplugin"}
# bekannte Patch-Sammlungen (für Vorschläge über den Dateinamen; der Katalog in 2.7-beta2 ersetzt das)
SAMMLUNGEN = ("sebdelsol/KOReader.patches", "joshuacant/KOReader.patches", "advokatb/KOReader-Patches",
              "qewer33/koreader-patches", "omer-faruq/koreader-user-patches", "SeriousHornet/KOReader.patches",
              "loeffner/KOReader.patches", "Pixxel123/KOReader.patches")
CONTRIB = "koreader/contrib"
PATCH = re.compile(r"^\d+-.+\.lua(\.disabled)?$")
STANDE = ("update", "fehler", "aktuell", "")


@dataclass
class Erweiterung:
    art: str                  # "patch" oder "plugin"
    name: str                 # Patch: "2-x.lua" (ohne .disabled); Plugin: Ordnername ohne .koplugin
    ort: str                  # "reader" oder "profil"
    ko: Path                  # KOReader-Ordner
    pfad: Path                # Datei bzw. Ordner
    an: bool = True
    titel: str = ""
    beschreibung: str = ""
    version: str = ""
    quelle: dict = field(default_factory=dict)
    eigen: bool = False       # Bookbenchs eigener Patch
    fehlt: bool = False       # eigener Patch, an diesem Ort nicht installiert (seit 2.7-beta2)
    stufe: str = ""           # Patch: erste Ziffer (KOReaders Gruppen: 0 sehr früh … 8 beim Beenden)
    anders: str = ""          # seit 2.8-beta4: am anderen Ort anders - "neuer_dort", "aelter_dort", "anders"

    @property
    def schluessel(self):
        return f"{self.art}:{self.name}"

    def stand(self):
        return (self.quelle or {}).get("stand", "")

    def repo(self):
        return (self.quelle or {}).get("repo", "")


# ------------------------------------------------------------------------------- Bestand
def _links_pfad(ko):
    return Path(ko) / "settings" / LINKS


def links_lesen(ko):
    try:
        return files.json_lesen(_links_pfad(ko), 2)
    except OSError:
        return {}


def links_schreiben(ko, d):
    files.json_schreiben(_links_pfad(ko), d)


def _speichern(e):
    d = files.json_lesen(_links_pfad(e.ko))           # nicht lesbar: OSError statt alle Herkünfte zu verlieren
    if e.quelle:
        d[e.schluessel] = {k: v for k, v in e.quelle.items() if k != "eigen"}
    else:
        d.pop(e.schluessel, None)
    links_schreiben(e.ko, d)


def _deaktiviert(ko):
    try:
        d = lua_data.datei_lesen(Path(ko) / "settings.reader.lua").get("plugins_disabled")
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


_META_FELD = re.compile(r"""\b(name|fullname|description|version)\s*=\s*(?:_\(\s*)?(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|\[\[(.*?)\]\]|([\d.]+))""",
                        re.S)


def _meta(ordner):
    """name, fullname, description, version aus _meta.lua. Die meisten Plugins schreiben dort fullname = _("…")
    (gettext) - das kann lua_data nicht lesen, daher über Muster; die erste Fundstelle je Feld zählt."""
    try:
        text = (Path(ordner) / "_meta.lua").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    erg = {}
    for m in _META_FELD.finditer(text):
        wert = next((g for g in m.groups()[1:] if g is not None), "")
        erg.setdefault(m.group(1), wert.replace('\\"', '"').replace("\\'", "'").replace("\\n", " ").strip())
    return erg


def bestand(ko, ort):
    """Fremde Patches und Plugins in einem KOReader-Ordner (Reader oder KOReader-Profil)."""
    from bookbench.preview import koreader_settings as kks
    ko = Path(ko)
    links = links_lesen(ko)
    erg = []
    pd = ko / "patches"
    for p in sorted(pd.iterdir() if pd.is_dir() else [], key=lambda x: x.name.casefold()):
        if not p.is_file() or not PATCH.match(p.name):
            continue
        name = p.name.removesuffix(".disabled")
        if name in kks.EIGENE or "bookbench-probe" in name:
            continue
        e = Erweiterung("patch", name, ort, ko, p, an=not p.name.endswith(".disabled"), titel=name,
                        stufe=name[0])
        e.eigen = name in kks.MITGEBRACHT
        e.quelle = dict(links.get(e.schluessel) or {})
        if e.eigen:
            e.quelle.setdefault("repo", "Bookbench")
            e.beschreibung = kks.MITGEBRACHT[name]
        erg.append(e)
    for m in kks.mitgebracht(ko):                    # seit 2.7-beta2: Bookbenchs Patches, die hier fehlen
        if m["stand"] == "fehlt":
            erg.append(Erweiterung("patch", m["name"], ort, ko, pd / m["name"], an=False, titel=m["name"],
                                   beschreibung=m["beschreibung"], quelle={"repo": "Bookbench"}, eigen=True,
                                   fehlt=True, stufe=m["name"][0]))
    aus = _deaktiviert(ko)
    pl = ko / "plugins"
    for p in sorted(pl.iterdir() if pl.is_dir() else [], key=lambda x: x.name.casefold()):
        if not p.is_dir() or not p.name.endswith(".koplugin"):
            continue
        name = p.name.removesuffix(".koplugin")
        if name in EINGEBAUT:
            continue
        m = _meta(p)
        e = Erweiterung("plugin", name, ort, ko, p, an=not aus.get(name), titel=str(m.get("fullname") or name),
                        beschreibung=str(m.get("description") or ""), version=str(m.get("version") or ""))
        e.quelle = dict(links.get(e.schluessel) or {})
        erg.append(e)
    return erg


def _abdruck(e):
    """(Inhalt-Prüfsumme, jüngste Änderungszeit) einer Erweiterung; Plugin: alle Dateien des Ordners."""
    import hashlib
    h, zeit = hashlib.sha1(), 0.0
    dateien = [e.pfad] if e.pfad.is_file() else sorted(
        (p for p in e.pfad.rglob("*") if p.is_file() and "__pycache__" not in p.parts),
        key=lambda p: p.relative_to(e.pfad).as_posix())
    for p in dateien:
        try:
            if p != e.pfad:
                h.update(p.relative_to(e.pfad).as_posix().encode("utf-8") + b"\0")
            h.update(p.read_bytes())
            zeit = max(zeit, p.stat().st_mtime)
        except OSError:
            pass
    return h.hexdigest(), zeit


def orte_vergleichen(liste):
    """Gleiche Erweiterung auf dem E-Reader und im KOReader-Profil mit anderem Inhalt: e.anders setzen (seit
    2.8-beta4; Befund: Bookends war auf dem Reader aktuell, im Profil alt). Welche Seite neuer ist: Version aus
    _meta.lua, sonst die jüngste Änderungszeit der Dateien."""
    from bookbench.core import updater as ku
    je = {}
    for e in liste:
        e.anders = ""
        if not e.fehlt:
            je.setdefault(e.schluessel, []).append(e)
    for paar in je.values():
        if len(paar) != 2 or {x.ort for x in paar} != {"reader", "profil"}:
            continue
        a, b = paar
        (ha, za), (hb, zb) = _abdruck(a), _abdruck(b)
        if ha == hb:
            continue
        if a.version and b.version and ku.version_tupel(a.version) and not ku.gleich(a.version, b.version):
            a_neuer = ku.neuer(a.version, b.version)
        elif abs(za - zb) > 2:
            a_neuer = za > zb
        else:
            a.anders = b.anders = "anders"
            continue
        a.anders, b.anders = ("aelter_dort", "neuer_dort") if a_neuer else ("neuer_dort", "aelter_dort")


def zaehlen_updates(liste):
    return sum(1 for e in liste if e.stand() == "update" and not e.fehlt)


# ------------------------------------------------------------------------------- Patches (seit 2.7-beta2, aus der
# früheren Werkbank-Seite „Patches“)
def alle_aus(ko):
    """KOReaders Schalter „alle Patches aus“ (Datei patches/.patches_disabled)."""
    from bookbench.preview import koreader_settings as kks
    return kks.alle_aus(ko)


def alle_aus_setzen(ko, aus):
    from bookbench.preview import koreader_settings as kks
    kks.patches_anwenden(ko, {}, alle=bool(aus))


def text(e):
    """Quelltext eines Patches (bzw. main.lua eines Plugins)."""
    p = e.pfad if e.art == "patch" else e.pfad / "main.lua"
    if e.fehlt:
        from bookbench.preview import koreader_settings as kks
        p = kks.MITGEBRACHT_ORDNER / e.name
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError as f:
        return str(f)


def patch_name(dateiname):
    """Name, unter dem KOReader einen Patch ausführt: .lua anhängen, ohne Stufe vorne "2-" (sonst nie)."""
    name = dateiname if dateiname.endswith(".lua") else dateiname + ".lua"
    return name if re.match(r"^\d+-", name) else "2-" + name


def patch_schreiben(ko, name, daten):
    """Patch in <ko>/patches schreiben; eine ausgeschaltete Fassung gleichen Namens wird ersetzt und bleibt aus."""
    d = Path(ko) / "patches"
    d.mkdir(parents=True, exist_ok=True)
    aus = d / (name + ".disabled")
    ziel = aus if aus.is_file() else d / name
    tmp = ziel.with_name(ziel.name + ".tmp")
    tmp.write_bytes(daten)
    os.replace(tmp, ziel)
    return ziel


def mitgebracht_installieren(e):
    from bookbench.preview import koreader_settings as kks
    kks.mitgebracht_einspielen(e.ko, e.name)
    e.fehlt, e.an = False, True


# ------------------------------------------------------------------------------- GitHub
class Pruefer:
    """Ein Lauf gegen GitHub mit Zwischenspeicher (Stand je Repo, Bäume, contrib)."""

    def __init__(self, token=""):
        self.token = token or ""
        self._stand = {}
        self._baum = {}
        self._ohne = {}
        self._contrib = None

    def stand_fuer(self, repo):
        """(ref, art): neuestes Release, sonst der Standard-Zweig."""
        if repo not in self._stand:
            try:
                tag = gh.json_holen(f"repos/{repo}/releases/latest", self.token).get("tag_name")
            except gh.GitHubFehler as f:
                if f.code != 404:
                    raise
                tag = None
            if tag:
                self._stand[repo] = (tag, "release")
            else:
                self._stand[repo] = (gh.json_holen(f"repos/{repo}", self.token).get("default_branch") or "main",
                                     "zweig")
        return self._stand[repo]

    def baum(self, repo, ref):
        """{Pfad: Git-Prüfsumme} aller Dateien des Stands."""
        k = (repo, ref)
        if k not in self._baum:
            d = gh.json_holen(f"repos/{repo}/git/trees/{ref}?recursive=1", self.token)
            self._baum[k] = {x["path"]: x["sha"] for x in d.get("tree") or [] if x.get("type") == "blob"}
        return self._baum[k]

    def ohne_archiv(self, repo, ref):
        """export-ignore-Muster aus der .gitattributes des Repos: diese Dateien fehlen in Release-Zips und im
        Download (codeload = git archive), also auch im installierten Plugin (seit 2.8-beta4; Befund: Bookshelf
        meldete bei jedem Anstecken ein Update, weil tests/, tools/ … „fehlten“)."""
        k = (repo, ref)
        if k not in self._ohne:
            muster = []
            if ".gitattributes" in self.baum(repo, ref):
                try:
                    text = gh.datei_holen(f"{gh.RAW}/{repo}/{ref}/.gitattributes").decode("utf-8", "replace")
                except gh.GitHubFehler:
                    text = ""
                for z in text.splitlines():
                    teile = z.split("#", 1)[0].split()
                    if len(teile) >= 2 and "export-ignore" in teile[1:]:
                        muster.append(teile[0])
            self._ohne[k] = muster
        return self._ohne[k]

    def contrib(self):
        """{Pluginname: "owner/repo"} aus koreader/contrib (.gitmodules)."""
        if self._contrib is None:
            self._contrib = {}
            try:
                text = gh.datei_holen(f"{gh.RAW}/{CONTRIB}/master/.gitmodules").decode("utf-8", "replace")
            except gh.GitHubFehler:
                return self._contrib
            pfad = None
            for zeile in text.splitlines():
                z = zeile.strip()
                if z.startswith("path ="):
                    pfad = z.split("=", 1)[1].strip()
                elif z.startswith("url =") and pfad:
                    url = z.split("=", 1)[1].strip()
                    m = re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
                    if m and pfad.endswith(".koplugin"):
                        self._contrib[pfad.removesuffix(".koplugin")] = f"{m.group(1)}/{m.group(2)}"
                    pfad = None
        return self._contrib

    # -------------------------------------------------- Herkunft
    def plugin_ordner(self, repo, ref, name):
        """Ordner mit _meta.lua im Repo: einer mit passendem Namen, sonst die Wurzel, sonst der einzige."""
        metas = [p[:-len("_meta.lua")].rstrip("/") for p in self.baum(repo, ref)
                 if p == "_meta.lua" or p.endswith("/_meta.lua")]
        for m in metas:
            if Path(m).name in (f"{name}.koplugin", name):
                return m
        if "" in metas:
            return ""
        return metas[0] if len(metas) == 1 else None

    def vorschlag(self, e):
        """Quelle für eine Erweiterung ohne Herkunft oder None."""
        if e.art == "plugin":
            repo = BEKANNT.get(e.name) or self.contrib().get(e.name) or self.suche_plugin(e.name)
            if not repo:
                return None
            ref, art = self.stand_fuer(repo)
            ordner = self.plugin_ordner(repo, ref, e.name)
            return None if ordner is None else {"repo": repo, "pfad": ordner, "art": art}
        for repo in SAMMLUNGEN:
            try:
                ref, art = self.stand_fuer(repo)
                treffer = [p for p in self.baum(repo, ref) if Path(p).name == e.name]
            except gh.GitHubFehler as f:
                if f.kontingent():
                    raise
                continue
            if treffer:
                return {"repo": repo, "pfad": sorted(treffer, key=len)[0], "art": art}
        return None

    def suche_plugin(self, name):
        """GitHub-Suche nach einem Repo „<name>.koplugin“ (seit 2.7-beta2; fand z. B. Silverfish, das nicht in
        contrib steht): genau dieser Name, keine Forks, die meisten Sterne."""
        try:
            d = gh.json_holen(f"search/repositories?q={gh.quote(name)}.koplugin+in:name&per_page=20", self.token)
        except gh.GitHubFehler as f:
            if f.kontingent():
                raise
            return None
        treffer = [x for x in d.get("items") or [] if x.get("name", "").casefold() in
                   (f"{name}.koplugin".casefold(), name.casefold()) and not x.get("fork")]
        treffer.sort(key=lambda x: -int(x.get("stargazers_count") or 0))
        return treffer[0]["full_name"] if treffer else None

    def quelle_aus_url(self, e, text):
        """Quelle aus einer eingegebenen URL bzw. owner/repo; Patch: Datei gleichen Namens im Repo suchen."""
        repo, pfad, ref = gh.repo_aus_url(text)
        if not repo:
            return None
        stand, art = self.stand_fuer(repo)
        baum = self.baum(repo, ref or stand)
        if e.art == "patch":
            if pfad and pfad in baum:
                return {"repo": repo, "pfad": pfad, "art": "zweig" if ref else art, **({"zweig": ref} if ref else {})}
            treffer = sorted((p for p in baum if Path(p).name == e.name), key=len)
            return {"repo": repo, "pfad": treffer[0], "art": art} if treffer else None
        ordner = pfad.rstrip("/") if pfad and (pfad.rstrip("/") + "/_meta.lua") in baum else \
            self.plugin_ordner(repo, ref or stand, e.name)
        return None if ordner is None else {"repo": repo, "pfad": ordner, "art": "zweig" if ref else art,
                                            **({"zweig": ref} if ref else {})}

    # -------------------------------------------------- Prüfen
    def _ref(self, q):
        if q.get("zweig"):                                # fest auf einen Zweig verknüpft
            return q["zweig"], "zweig"
        return self.stand_fuer(q["repo"])

    def pruefen(self, e):
        """Stand einer Erweiterung mit Herkunft ermitteln und merken; Rückgabe stand."""
        q = e.quelle
        if e.fehlt:
            return ""
        if e.eigen:
            from bookbench.preview import koreader_settings as kks
            mit = kks.MITGEBRACHT_ORDNER / e.name
            q["stand"] = "aktuell" if mit.is_file() and mit.read_bytes() == e.pfad.read_bytes() else "update"
            q["geprueft"] = int(time.time())
            return q["stand"]
        if not q.get("repo"):
            return ""
        try:
            ref, art = self._ref(q)
            baum = self.baum(q["repo"], ref)
        except gh.GitHubFehler as f:
            if f.kontingent():
                raise
            q.update(stand="fehler", fehler=str(f), geprueft=int(time.time()))
            _speichern(e)
            return "fehler"
        q.pop("fehler", None)
        if e.art == "patch":
            sha = baum.get(q.get("pfad", ""))
            if not sha:
                q.update(stand="fehler", fehler="missing")
                dateien = []
            else:
                dateien = [] if gh.blob_sha(e.pfad.read_bytes()) == sha else [[q["pfad"], sha]]
        else:
            vorne = (q.get("pfad") or "").rstrip("/")
            vorne = vorne + "/" if vorne else ""
            ohne = self.ohne_archiv(q["repo"], ref)
            entfernt = {p[len(vorne):]: s for p, s in baum.items() if p.startswith(vorne) and not _ignoriert(p, ohne)}
            if "_meta.lua" not in entfernt:
                q.update(stand="fehler", fehler="missing")
                dateien = []
            else:
                dateien = []
                for rel, s in sorted(entfernt.items()):
                    lokal = e.pfad / rel
                    if not lokal.is_file() or gh.blob_sha(lokal.read_bytes()) != s:
                        dateien.append([vorne + rel, s])
        if q.get("fehler") != "missing":
            q["stand"] = "update" if dateien else "aktuell"
        q.update(ref=ref, art=art if not q.get("zweig") else "zweig", geprueft=int(time.time()), dateien=dateien)
        _speichern(e)
        return q["stand"]


def _ignoriert(pfad, muster):
    """Passt pfad (vom Repo aus) auf ein export-ignore-Muster? Wie git: „ordner/“ = alles darunter, Muster mit „/“
    vom Repo aus, sonst der Dateiname (oder ein Ordner) auf jeder Ebene."""
    import fnmatch
    teile = pfad.split("/")
    for m in muster:
        m = m.lstrip("/") if m.startswith("/") else m
        if m.endswith("/"):
            m = m.rstrip("/")
            if "/" in m:
                if any(fnmatch.fnmatch("/".join(teile[:k]), m) for k in range(1, len(teile))):
                    return True
            elif any(fnmatch.fnmatch(x, m) for x in teile[:-1]):
                return True
        elif "/" in m:
            if fnmatch.fnmatch(pfad, m) or pfad.startswith(m + "/"):
                return True
        elif any(fnmatch.fnmatch(x, m) for x in teile):
            return True
    return False


# ------------------------------------------------------------------------------- Ändern
def verknuepfen(e, quelle):
    e.quelle = {k: v for k, v in (quelle or {}).items() if k in ("repo", "pfad", "art", "zweig")}
    _speichern(e)


def loesen(e):
    e.quelle = {}
    _speichern(e)


def _sicherung_von(pfad, sicherungsordner, anzahl):
    """Datei oder Ordner in den Sicherungsordner (Ordner als ZIP)."""
    from bookbench.core import library as kd
    if not sicherungsordner or not Path(pfad).exists():
        return
    pfad = Path(pfad)
    if pfad.is_file():
        kd.sicherung_anlegen(pfad, sicherungsordner, anzahl)
        return
    with tempfile.TemporaryDirectory() as tmp:
        z = Path(tmp) / (pfad.name + ".zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in pfad.rglob("*"):
                if f.is_file():
                    zf.write(f, f.relative_to(pfad.parent).as_posix())
        kd.sicherung_anlegen(z, sicherungsordner, anzahl, herkunft=pfad)     # z liegt jedes Mal woanders


def kopieren(e, ko, ort, sicherungsordner=None, anzahl=5):
    """Erweiterung an einen anderen Ort kopieren (z. B. aus dem KOReader-Profil auf den E-Reader, seit 2.7).
    Patch: Datei mit gleichem an/aus; Plugin: ganzer Ordner (an/aus bleibt am Ziel, wie es war). Was am Ziel
    schon liegt, kommt vorher in den Sicherungsordner. Die Herkunft geht mit. Rückgabe: Erweiterung am Ziel."""
    ko = Path(ko)
    if e.art == "patch":
        ordner = ko / "patches"
        ziel = ordner / e.pfad.name
        alte = [a for a in (ordner / e.name, ordner / (e.name + ".disabled")) if a.is_file()]
        for alt in alte:
            _sicherung_von(alt, sicherungsordner, anzahl)
        files.kopieren(e.pfad, ziel)                    # erst das Neue ganz, dann das Alte weg (seit 3.2-beta4)
        for alt in alte:
            if alt != ziel:
                alt.unlink()
    else:
        ziel = ko / "plugins" / e.pfad.name
        _sicherung_von(ziel, sicherungsordner, anzahl)
        neu_o, alt_o = ko / f".{ziel.name}.bookbench-neu", ko / f".{ziel.name}.bookbench-alt"
        for o in (neu_o, alt_o):
            shutil.rmtree(o, ignore_errors=True)
        ziel.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(e.pfad, neu_o)
            if ziel.exists():
                os.replace(ziel, alt_o)
            os.replace(neu_o, ziel)
        except OSError:
            if alt_o.exists() and not ziel.exists():
                os.replace(alt_o, ziel)
            shutil.rmtree(neu_o, ignore_errors=True)
            raise
        shutil.rmtree(alt_o, ignore_errors=True)
    neu = Erweiterung(e.art, e.name, ort, ko, ziel, an=e.an if e.art == "patch" else True, titel=e.titel,
                      beschreibung=e.beschreibung, version=e.version, quelle=dict(e.quelle), eigen=e.eigen,
                      stufe=e.stufe)
    if neu.quelle and not neu.eigen:
        _speichern(neu)
    return neu


def aktualisieren(e, pruefer, sicherungsordner=None, anzahl=5):
    """Update einspielen (vorher pruefen). Patch: Datei ersetzen (aus bleibt aus); Plugin: geänderte Dateien
    schreiben, nur lokale bleiben. Vorher Sicherung."""
    if e.eigen:
        from bookbench.preview import koreader_settings as kks
        _sicherung_von(e.pfad, sicherungsordner, anzahl)
        shutil.copy2(kks.MITGEBRACHT_ORDNER / e.name, e.pfad)
        e.quelle["stand"] = "aktuell"
        return
    q = e.quelle
    if q.get("stand") != "update" or not q.get("dateien"):
        return
    repo, ref = q["repo"], q.get("ref")
    _sicherung_von(e.pfad, sicherungsordner, anzahl)
    if e.art == "patch":
        daten = gh.datei_holen(gh.roh_url(repo, ref, q["pfad"]))
        tmp = e.pfad.with_name(e.pfad.name + ".tmp")
        tmp.write_bytes(daten)
        os.replace(tmp, e.pfad)
    else:
        daten = gh.datei_holen(f"{gh.CODELOAD}/{repo}/zip/{ref}")
        vorne = (q.get("pfad") or "").rstrip("/")
        vorne = vorne + "/" if vorne else ""
        with zipfile.ZipFile(io.BytesIO(daten)) as zf:
            namen = zf.namelist()
            oben = namen[0].split("/", 1)[0] + "/" if namen else ""
            for n in namen:
                if n.endswith("/") or not n.startswith(oben + vorne):
                    continue
                rel = n[len(oben + vorne):]
                if not rel or ".." in Path(rel).parts:
                    continue
                ziel = e.pfad / rel
                ziel.parent.mkdir(parents=True, exist_ok=True)
                ziel.write_bytes(zf.read(n))
        m = _meta(e.pfad)
        e.version = str(m.get("version") or "")
    q.update(stand="aktuell", dateien=[], installiert=ref, aktualisiert=int(time.time()))
    _speichern(e)


def umschalten(e, sicherung=None):
    """An/aus wie KOReader: Patch umbenennen (.disabled), Plugin in settings.reader.lua plugins_disabled."""
    if e.art == "patch":
        neu = e.pfad.with_name(e.name if not e.an else e.name + ".disabled")
        e.pfad.rename(neu)
        e.pfad, e.an = neu, not e.an
        return
    from bookbench.preview import plugins as kpl
    datei = e.ko / "settings.reader.lua"
    aus = dict(_deaktiviert(e.ko))
    if e.an:
        aus[e.name] = True
    else:
        aus.pop(e.name, None)
    if sicherung and datei.exists():
        sicherung(datei)
    if aus:
        kpl.einstellungen_schreiben(datei, {"plugins_disabled": aus})
    else:
        kpl.einstellungen_schreiben(datei, None, ["plugins_disabled"])
    e.an = not e.an


def loeschen(e, sicherungsordner=None, anzahl=5):
    _sicherung_von(e.pfad, sicherungsordner, anzahl)
    if e.pfad.is_dir():
        shutil.rmtree(e.pfad)
    else:
        e.pfad.unlink()
    e.quelle = {}
    _speichern(e)
