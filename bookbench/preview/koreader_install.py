# -*- coding: utf-8 -*-
"""
koreader_install.py - Desktop-KOReader selbst herunterladen und hinlegen (seit 3.0-alpha1). Keine Oberfläche.

  Windows  nativer Port github.com/yiuf63/koreader-windows (koreader-win32-x86_64-*.zip), entpackt nach
           %LOCALAPPDATA%\\Programs\\KOReader (dort findet ihn emulator.koreader_finden auch von selbst)
  Linux    AppImage von github.com/koreader/koreader (koreader-appimage-<arch>[-linux-gnu]-v*.AppImage) nach
           ~/Applications, ausführbar gemacht
  macOS    nicht (dort gibt es nur das DMG; das installiert man selbst)

Gemerkt wird in <Einstellungsordner>/koreader_install.json: {"version", "pfad", "repo", "datei"} - daran erkennt
Bookbench seine eigene Installation (Update anbieten, altes AppImage wegräumen) und lässt fremde in Ruhe.

  quelle()                  (repo, Muster) für dieses System oder None
  neueste(token="")         {"version", "name", "url", "groesse", "repo", "seite"} der neuesten Veröffentlichung
  installiert(ordner)       Merkzettel oder None (nur wenn die Datei noch da ist)
  installieren(info, ordner, fortschritt=None, abbruch=None)   lädt, legt hin, gibt den Pfad zum Starten zurück
"""
import json
import os
import platform
import re
import shutil
import stat
import sys
import zipfile
from pathlib import Path

from bookbench.core import github
from bookbench.core import updater
from bookbench.i18n import _

MERKER = "koreader_install.json"
WINDOWS_REPO = "yiuf63/koreader-windows"
LINUX_REPO = "koreader/koreader"


def _arch():
    m = platform.machine().lower()
    return {"amd64": "x86_64", "x64": "x86_64", "arm64": "aarch64"}.get(m, m)


def quelle(plattform=None, arch=None):
    """(Repo, Muster des Dateinamens) für dieses System, oder None, wenn Bookbench hier nicht installieren kann."""
    plattform = plattform or sys.platform
    arch = arch or _arch()
    if plattform.startswith("win"):
        return (WINDOWS_REPO, re.compile(r"^koreader-win32-x86_64-.*\.zip$", re.I)) if arch == "x86_64" else None
    if plattform.startswith("linux") and arch in ("x86_64", "aarch64"):
        return LINUX_REPO, re.compile(rf"^koreader-appimage-{arch}(-linux-gnu)?-v.*\.AppImage$", re.I)
    return None


def ziel_windows():
    basis = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(basis) / "Programs" / "KOReader"


def ziel_linux():
    return Path.home() / "Applications"


def neueste(token="", plattform=None, arch=None):
    """Neueste (nicht vorab) Veröffentlichung mit passender Datei. RuntimeError mit lesbarer Meldung."""
    q = quelle(plattform, arch)
    if not q:
        raise RuntimeError(_("Bookbench cannot install KOReader on this system."))
    repo, muster = q
    try:
        rel = github.json_holen(f"repos/{repo}/releases/latest", token)
    except github.GitHubFehler as e:
        raise RuntimeError(str(e)) from e
    datei = next((a for a in rel.get("assets") or [] if muster.match(a.get("name") or "")), None)
    if not datei:
        raise RuntimeError(_("The newest release of {repo} ({version}) has no file for this system.").format(
            repo=repo, version=rel.get("tag_name") or "?"))
    return {"version": rel.get("tag_name") or "", "name": datei["name"], "url": datei["browser_download_url"],
            "groesse": int(datei.get("size") or 0), "repo": repo, "seite": rel.get("html_url") or ""}


def _merker(ordner):
    return Path(ordner) / MERKER


def installiert(ordner):
    try:
        m = json.loads(_merker(ordner).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and m.get("pfad") and Path(m["pfad"]).exists() else None


def _windows_hinlegen(zip_pfad, ziel):
    """ZIP neben dem Ziel entpacken, den Ordner mit koreader.exe an die Stelle des alten schieben."""
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    neu = ziel.with_name(ziel.name + ".neu")
    alt = ziel.with_name(ziel.name + ".alt")
    for p in (neu, alt):
        shutil.rmtree(p, ignore_errors=True)
    try:
        with zipfile.ZipFile(zip_pfad) as z:
            if z.testzip() is not None:
                raise RuntimeError(_("The downloaded KOReader is damaged. Please try again."))
            z.extractall(neu)
    except zipfile.BadZipFile as e:
        raise RuntimeError(_("The downloaded KOReader is damaged. Please try again.")) from e
    exe = next(iter(sorted(neu.rglob("koreader.exe"), key=lambda p: len(p.parts))), None)
    if exe is None:
        shutil.rmtree(neu, ignore_errors=True)
        raise RuntimeError(_("There is no koreader.exe in the downloaded file."))
    try:
        if ziel.exists():
            ziel.rename(alt)                       # scheitert, solange KOReader läuft (Dateien gesperrt)
    except OSError as e:
        shutil.rmtree(neu, ignore_errors=True)
        raise RuntimeError(_("KOReader could not be replaced; is it still running? ({fehler})").format(fehler=e)) from e
    exe.parent.rename(ziel)
    shutil.rmtree(neu, ignore_errors=True)
    shutil.rmtree(alt, ignore_errors=True)
    return ziel / "koreader.exe"


def _linux_hinlegen(datei, ziel_ordner, name, vorher=None):
    ziel_ordner = Path(ziel_ordner)
    ziel_ordner.mkdir(parents=True, exist_ok=True)
    ziel = ziel_ordner / name
    os.replace(datei, ziel)
    ziel.chmod(ziel.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if vorher and Path(vorher) != ziel and Path(vorher).parent == ziel_ordner:
        try:                                       # nur das eigene alte AppImage (Merkzettel), nichts Fremdes
            Path(vorher).unlink()
        except OSError:
            pass
    return ziel


def installieren(info, ordner, fortschritt=None, abbruch=None, plattform=None, ziel=None):
    """Lädt info["url"] herunter und legt KOReader hin. Gibt den Pfad zurück, mit dem er startet."""
    plattform = plattform or sys.platform
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    lade = ordner / "koreader_download" / info["name"]
    try:
        updater.herunterladen(info["url"], lade, fortschritt=fortschritt, abbruch=abbruch)
    except updater.UpdateFehler as e:
        raise RuntimeError(str(e)) from e
    try:
        if info.get("groesse") and lade.stat().st_size != info["groesse"]:
            raise RuntimeError(_("The downloaded KOReader is incomplete. Please try again."))
        vorher = (installiert(ordner) or {}).get("pfad")
        if plattform.startswith("win"):
            pfad = _windows_hinlegen(lade, ziel or ziel_windows())
        else:
            pfad = _linux_hinlegen(lade, ziel or ziel_linux(), info["name"], vorher)
    finally:
        shutil.rmtree(lade.parent, ignore_errors=True)
    _merker(ordner).write_text(json.dumps({"version": info["version"], "pfad": str(pfad), "repo": info["repo"],
                                           "datei": info["name"]}, ensure_ascii=False, indent=1) + "\n",
                               encoding="utf-8")
    return pfad
