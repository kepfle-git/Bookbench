# -*- coding: utf-8 -*-
"""
catalog.py - Katalog der Erweiterungen (seit 2.7-beta2): KOReader-Plugins und Patch-Sammlungen auf GitHub, zum
Durchsuchen und Installieren auf den E-Reader oder ins KOReader-Profil. Ohne Oberfläche (ui/area_extensions).

Quellen
  koreader/contrib   .gitmodules über raw.githubusercontent.com (kein API-Kontingent): ~140 Plugins
  GitHub-Suche       Repos mit Thema koreader-plugin / koreader-user-patch / koreader-patches und Namen wie
                     „….koplugin“, „KOReader.patches“ (Suche: ohne Token 10 Anfragen pro Minute)
Zwischenspeicher: <Bookbench-Daten>/extensions_catalog.json, gilt einen Tag (Neu laden auf Knopfdruck).

  laden(token="", neu=False)       [Eintrag] (aus dem Zwischenspeicher oder frisch)
  patch_dateien(eintrag, pruefer)  [(Pfad im Repo, Größe)] der Patches einer Sammlung (Baum des Stands)
  liesmich(eintrag, pruefer)       README als Markdown-Text ("" ohne)
  roh(eintrag, pfad, pruefer)      Datei aus dem Repo (Quelltext eines Patches)
  installieren(eintrag, ko, ort, pruefer, pfad=None, sicherungsordner=None, anzahl=5)
                                   Plugin (Ordner mit _meta.lua) bzw. Patch (pfad) installieren, Herkunft merken;
                                   Rückgabe Erweiterung
  nachtragen(eintrag, token="")    Beschreibung, Sterne, Stand eines Eintrags nur aus der contrib-Liste von GitHub
                                   holen (beim Anklicken, seit 2.8-beta2); True, wenn nachgetragen
  latein(eintrag)                  True, wenn Name und Beschreibung (fast) nur lateinische Schrift haben
  link_ziel(repo, href)            Link im README: ("anker", slug) für #…, sonst ("url", absolute Adresse); relative
                                   Pfade zeigen auf die Datei im Repo auf GitHub (seit 2.8-beta2)
  anker(text)                      Sprungziel einer Überschrift wie bei GitHub („Getting started“ → getting-started)
  ohne_bilder(markdown)            README ohne Bilder (QTextBrowser lädt keine aus dem Netz, zeigt sonst Platzhalter)
  hinweise(eintrag, pfad, text, ko)   [("plugin", Name)]: Plugins, die der Patch nennt und die am Ort fehlen
"""
import io
import json
import os
import re
import time
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from bookbench.core import extensions as kx
from bookbench.core import github as gh
from bookbench.i18n import _

GUELTIG = 24 * 3600
SUCHEN = (("topic:koreader-plugin", "plugin"), ("koplugin in:name", "plugin"),
          ("topic:koreader-user-patch", "patches"), ("topic:koreader-patches", "patches"),
          ("koreader patches in:name", "patches"), ("koreader.patches in:name", "patches"))


@dataclass
class Eintrag:
    repo: str
    art: str                       # "plugin" oder "patches"
    name: str = ""                 # Plugin: Ordnername ohne .koplugin (aus dem Repo-Namen geraten)
    beschreibung: str = ""
    sterne: int = 0
    stand: str = ""                # zuletzt gepusht (JJJJ-MM-TT)
    quellen: list = field(default_factory=list)      # "contrib", "suche"
    archiviert: bool = False


def _cache():
    from bookbench.core import library as kd
    return kd._datendatei("extensions_catalog.json")


def _plugin_name(repo):
    n = repo.split("/", 1)[1]
    n = re.sub(r"(?i)\.koplugin$|[-_.]?koplugin$", "", n)
    return n or repo.split("/", 1)[1]


def _art(x, vorschlag):
    name = (x.get("name") or "").casefold()
    themen = set(x.get("topics") or [])
    if name.endswith(".koplugin") or "koreader-plugin" in themen:
        return "plugin"
    if "patch" in name or themen & {"koreader-user-patch", "koreader-patches", "koreader-userpatch"}:
        return "patches"
    return vorschlag


def laden(token="", neu=False, fortschritt=None, nur_zwischenspeicher=False):
    """Katalog aus dem Zwischenspeicher (jünger als einen Tag) oder frisch von GitHub. nur_zwischenspeicher
    (GitHub nur auf Knopfdruck, seit 2.8-beta4): den gespeicherten Katalog in jedem Alter, sonst None."""
    pfad = _cache()
    if not neu:
        try:
            d = json.loads(Path(pfad).read_text(encoding="utf-8"))
            if nur_zwischenspeicher or time.time() - float(d.get("stand", 0)) < GUELTIG:
                return [Eintrag(**e) for e in d.get("eintraege") or []]
        except (OSError, ValueError, TypeError):
            pass
    if nur_zwischenspeicher:
        return None
    p = kx.Pruefer(token)
    alle = {}
    for name, repo in p.contrib().items():
        alle[repo.casefold()] = Eintrag(repo, "plugin", name=name, quellen=["contrib"])
    fehler = None
    for i, (q, art) in enumerate(SUCHEN):
        if fortschritt:
            fortschritt(i, len(SUCHEN))
        try:
            d = gh.json_holen(f"search/repositories?q={q.replace(' ', '+')}&sort=stars&per_page=100", token)
        except gh.GitHubFehler as f:
            if f.kontingent():
                fehler = f
                break
            continue
        for x in d.get("items") or []:
            if x.get("fork") or x.get("full_name", "").casefold() == "koreader/koreader":
                continue
            k = x["full_name"].casefold()
            e = alle.get(k) or Eintrag(x["full_name"], _art(x, art))
            e.beschreibung = e.beschreibung or (x.get("description") or "")
            e.sterne = int(x.get("stargazers_count") or 0)
            e.stand = (x.get("pushed_at") or "")[:10]
            e.archiviert = bool(x.get("archived"))
            if e.art == "plugin" and not e.name:
                e.name = _plugin_name(x["full_name"])
            if "suche" not in e.quellen:
                e.quellen.append("suche")
            alle[k] = e
    liste = sorted(alle.values(), key=lambda e: (-e.sterne, e.repo.casefold()))
    if fehler is None:
        try:
            Path(pfad).parent.mkdir(parents=True, exist_ok=True)
            tmp = Path(str(pfad) + ".tmp")
            tmp.write_text(json.dumps({"stand": time.time(), "eintraege": [asdict(e) for e in liste]},
                                      ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, pfad)
        except OSError:
            pass
    elif not liste:
        raise fehler
    return liste


def nachtragen(e, token=""):
    """Einträge nur aus koreader/contrib kennen weder Beschreibung noch Sterne (die .gitmodules hat nur die Adresse).
    Beim Anklicken: repos/<repo> fragen (eine Anfrage), Eintrag ergänzen und im Zwischenspeicher nachziehen."""
    if "suche" in e.quellen or "repo" in e.quellen:
        return False
    x = gh.json_holen(f"repos/{e.repo}", token)
    e.beschreibung = e.beschreibung or (x.get("description") or "")
    e.sterne = int(x.get("stargazers_count") or 0)
    e.stand = (x.get("pushed_at") or "")[:10]
    e.archiviert = bool(x.get("archived"))
    e.quellen.append("repo")
    try:                                              # Zwischenspeicher: nur diesen Eintrag ersetzen, Alter bleibt
        pfad = Path(_cache())
        d = json.loads(pfad.read_text(encoding="utf-8"))
        d["eintraege"] = [asdict(e) if (x.get("repo") or "").casefold() == e.repo.casefold() else x
                          for x in d.get("eintraege") or []]
        tmp = Path(str(pfad) + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, pfad)
    except (OSError, ValueError, TypeError):
        pass
    return True


def anker(text):
    """GitHubs Sprungziel einer Überschrift: klein, Satzzeichen weg (außer - und _), Leerzeichen → -."""
    t = re.sub(r"[^\w\- ]", "", (text or "").strip().lower())
    return t.replace(" ", "-")


def link_ziel(repo, href):
    """Wohin ein Link im README führt. Anker bleiben im Fenster; relative Pfade (docs/x.md, ./a.png) zeigen auf
    die Datei auf GitHub (HEAD = Standardzweig), absolute Adressen bleiben."""
    from urllib.parse import unquote, urljoin
    href = (href or "").strip()
    if href.startswith("#"):
        return "anker", unquote(href[1:]).lower()
    if re.match(r"(?i)^[a-z][a-z0-9+.-]*:", href):            # http:, https:, mailto: …
        return "url", href
    basis = f"https://github.com/{repo}/blob/HEAD/"
    if href.startswith("/"):
        href = href.lstrip("/")
    return "url", urljoin(basis, href)


def latein(e):
    """Name und Beschreibung in lateinischer Schrift? (Emojis und Satzzeichen zählen nicht; Filter im Katalog)"""
    text = f"{e.repo} {e.beschreibung}"
    buchst = [c for c in text if c.isalpha()]
    if not buchst:
        return True
    fremd = sum(1 for c in buchst if ord(c) > 0x24F)       # jenseits Latin Extended-B: CJK, Kyrillisch, Arabisch …
    return fremd <= len(buchst) * 0.1


_BILD_MD = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_BILD_REF = re.compile(r"!\[([^\]]*)\]\[[^\]]*\]")
_BILD_HTML = re.compile(r"(?is)<\s*(img|source|picture|/picture|video|/video)\b[^>]*>")
_LEERER_LINK = re.compile(r"\[\s*\]\([^)]*\)")


_BILD_LINK = re.compile(r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)")          # verlinkte Bilder: Abzeichen (Badges)


def ohne_bilder(md):
    md = _BILD_LINK.sub("", md)
    md = _BILD_MD.sub(lambda m: m.group(1) and f"[{m.group(1)}]", md)
    md = _BILD_REF.sub(lambda m: m.group(1) and f"[{m.group(1)}]", md)
    md = _BILD_HTML.sub("", md)
    return _LEERER_LINK.sub("", md)


# ------------------------------------------------------------------------------- Inhalt eines Repos
def patch_dateien(e, pruefer):
    ref, __ = pruefer.stand_fuer(e.repo)
    return sorted((p for p in pruefer.baum(e.repo, ref) if kx.PATCH.match(Path(p).name)),
                  key=lambda p: (Path(p).name.casefold(), len(p)))


def liesmich(e, pruefer):
    ref, __ = pruefer.stand_fuer(e.repo)
    baum = pruefer.baum(e.repo, ref)
    kandidaten = sorted((p for p in baum if "/" not in p and p.casefold().startswith("readme")),
                        key=lambda p: (not p.casefold().endswith(".md"), p))
    if not kandidaten:
        return ""
    return roh(e, kandidaten[0], pruefer).decode("utf-8", "replace")


def roh(e, pfad, pruefer):
    ref, __ = pruefer.stand_fuer(e.repo)
    return gh.datei_holen(f"{gh.RAW}/{e.repo}/{ref}/{pfad}")


def hinweise(e, pfad, text, ko):
    """Hinweise nach dem Installieren eines Patches: [("plugin", Name)] für genannte Plugins, die am Ort fehlen
    (die Icons einer Sammlung erwähnt die Oberfläche selbst)."""
    erg = []
    vorhanden = {p.name.removesuffix(".koplugin") for p in (Path(ko) / "plugins").glob("*.koplugin")} if ko else set()
    for name in sorted(set(re.findall(r"([A-Za-z0-9_\-]+)\.koplugin", text or ""))):
        if name not in vorhanden and name not in kx.EINGEBAUT:
            erg.append(("plugin", name))
    return erg


# ------------------------------------------------------------------------------- Installieren
def installieren(e, ko, ort, pruefer, pfad=None, sicherungsordner=None, anzahl=5):
    ko = Path(ko)
    ref, art = pruefer.stand_fuer(e.repo)
    if e.art == "patches":
        name = kx.patch_name(Path(pfad).name)
        daten = roh(e, pfad, pruefer)
        alt = next((p for p in (ko / "patches" / name, ko / "patches" / (name + ".disabled")) if p.is_file()), None)
        if alt is not None:
            kx._sicherung_von(alt, sicherungsordner, anzahl)
        ziel = kx.patch_schreiben(ko, name, daten)
        erw = kx.Erweiterung("patch", name, ort, ko, ziel, an=not ziel.name.endswith(".disabled"), titel=name,
                             stufe=name[0])
        kx.verknuepfen(erw, {"repo": e.repo, "pfad": pfad, "art": art})
    else:
        ordner = pruefer.plugin_ordner(e.repo, ref, e.name)
        if ordner is None:
            raise gh.GitHubFehler(_("{repo}: no plugin folder (with _meta.lua) found.").format(repo=e.repo))
        name = Path(ordner).name.removesuffix(".koplugin") if ordner else e.name
        ziel = ko / "plugins" / f"{name}.koplugin"
        if ziel.exists():
            kx._sicherung_von(ziel, sicherungsordner, anzahl)
        daten = gh.datei_holen(f"{gh.CODELOAD}/{e.repo}/zip/{ref}")
        vorne = (ordner.rstrip("/") + "/") if ordner else ""
        with zipfile.ZipFile(io.BytesIO(daten)) as zf:
            namen = zf.namelist()
            oben = namen[0].split("/", 1)[0] + "/" if namen else ""
            for n in namen:
                if n.endswith("/") or not n.startswith(oben + vorne):
                    continue
                rel = n[len(oben + vorne):]
                if not rel or ".." in Path(rel).parts:
                    continue
                z = ziel / rel
                z.parent.mkdir(parents=True, exist_ok=True)
                z.write_bytes(zf.read(n))
        m = kx._meta(ziel)
        erw = kx.Erweiterung("plugin", name, ort, ko, ziel, titel=str(m.get("fullname") or name),
                             beschreibung=str(m.get("description") or ""), version=str(m.get("version") or ""))
        kx.verknuepfen(erw, {"repo": e.repo, "pfad": ordner, "art": art})
    pruefer.pruefen(erw)
    return erw
