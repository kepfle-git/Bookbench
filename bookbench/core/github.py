# -*- coding: utf-8 -*-
"""
github.py - GitHub für die Erweiterungen (seit 2.7-beta1): JSON von api.github.com, Dateien von
raw.githubusercontent.com und codeload.github.com, optional mit eigenem Token (Einstellung github_token).

Ohne Anmeldung erlaubt GitHub 60 API-Anfragen pro Stunde je Internetanschluss (Suche: 10 pro Minute), mit Token
5.000 pro Stunde (Suche: 30 pro Minute). Der Token braucht keine Rechte (öffentliche Repos) und geht nur an
api.github.com, nie an Downloads. raw/codeload zählen nicht gegen das API-Kontingent.

  json_holen(pfad_oder_url, token="")      dict/list; GitHubFehler mit .code und .bis (Kontingent leer bis)
  datei_holen(url, token="")               bytes (raw.githubusercontent.com, codeload.github.com, api.github.com)
  repo_aus_url(text)                        ("owner/repo", Pfad im Repo oder "", ref oder "") aus URL oder owner/repo
  blob_sha(daten)                           Git-Prüfsumme einer Datei (wie im Baum von /git/trees)
"""
import hashlib
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from bookbench.i18n import _

API = "https://api.github.com"            # in Tests ersetzbar
RAW = "https://raw.githubusercontent.com"
CODELOAD = "https://codeload.github.com"
AGENT = "Bookbench-Extensions"
ZEITLIMIT = 30


class GitHubFehler(Exception):
    def __init__(self, text, code=0, bis=0):
        super().__init__(text)
        self.code = code
        self.bis = bis                     # Unix-Zeit, ab der das Kontingent wieder reicht (0 = unbekannt)

    def kontingent(self):
        return bool(self.bis)


def quote(text):
    """Text für eine URL (Leerzeichen, #, Umlaute …; „/“ bleibt)."""
    return urllib.parse.quote(text, safe="/")


def roh_url(repo, ref, pfad):
    """Adresse einer Datei auf raw.githubusercontent.com (Patches heißen auch „2-my patch.lua“)."""
    return f"{RAW}/{quote(repo)}/{quote(ref)}/{quote(pfad)}"


def _api(url):
    return urllib.parse.urlsplit(url).netloc == urllib.parse.urlsplit(API).netloc


def _anfrage(url, token, accept):
    kopf = {"User-Agent": AGENT, "Accept": accept}
    if token and _api(url):                             # Token nur an die API
        kopf["Authorization"] = f"Bearer {token}"
    return urllib.request.Request(url, headers=kopf)


def _fehler(e, url):
    if isinstance(e, urllib.error.HTTPError):
        rest = e.headers.get("X-RateLimit-Remaining") if e.headers else None
        bis = int(e.headers.get("X-RateLimit-Reset") or 0) if e.headers else 0
        if e.code in (403, 429) and (rest == "0" or e.headers.get("Retry-After")):
            if not bis and e.headers.get("Retry-After"):
                bis = int(time.time()) + int(e.headers["Retry-After"])
            uhr = time.strftime("%H:%M", time.localtime(bis)) if bis else "?"
            return GitHubFehler(_("GitHub's limit of requests is used up until {uhr}. With your own GitHub token "
                                  "(Settings > Online services) the limit is much higher.").format(uhr=uhr),
                                e.code, bis or int(time.time()) + 600)
        if e.code == 401:
            return GitHubFehler(_("GitHub does not accept the token (Settings > Online services)."), 401)
        if e.code == 404:
            return GitHubFehler(_("Not found on GitHub: {url}").format(url=url), 404)
        return GitHubFehler(_("GitHub answered with error {code}.").format(code=e.code), e.code)
    return GitHubFehler(_("No connection to GitHub ({fehler}).").format(fehler=getattr(e, "reason", e)))


def _url(pfad):
    return pfad if pfad.startswith("http") else API + "/" + pfad.lstrip("/")


def json_holen(pfad, token="", accept="application/vnd.github+json"):
    url = _url(pfad)
    try:
        with urllib.request.urlopen(_anfrage(url, token, accept), timeout=ZEITLIMIT) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        raise _fehler(e, url) from e


def datei_holen(url, token=""):
    try:
        with urllib.request.urlopen(_anfrage(url, token, "application/octet-stream"), timeout=ZEITLIMIT) as r:
            return r.read()
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:     # HTTPException: ungültige Adresse
        raise _fehler(e, url) from e


_REPO = re.compile(r"^[\w.-]+/[\w.-]+$")


def repo_aus_url(text):
    """github.com/owner/repo[/blob|tree/ref/pfad], raw.githubusercontent.com/owner/repo/ref/pfad oder owner/repo
    → ("owner/repo", pfad, ref); sonst (None, "", "")."""
    t = (text or "").strip()
    if _REPO.match(t):
        return t.removesuffix(".git"), "", ""
    u = urllib.parse.urlsplit(t if "://" in t else "https://" + t)
    teile = [p for p in u.path.split("/") if p]
    host = (u.hostname or "").lower()           # genau der Host bzw. eine Subdomain (nicht evilgithub.com; seit 2.8.2)
    if host == "raw.githubusercontent.com" and len(teile) >= 3:
        return f"{teile[0]}/{teile[1]}", "/".join(teile[3:]), teile[2]
    if host in ("github.com", "www.github.com") and len(teile) >= 2:
        repo = f"{teile[0]}/{teile[1].removesuffix('.git')}"
        if len(teile) >= 4 and teile[2] in ("blob", "tree"):
            return repo, "/".join(teile[4:]), teile[3]
        return repo, "", ""
    return None, "", ""


def blob_sha(daten):
    return hashlib.sha1(b"blob %d\0" % len(daten) + daten).hexdigest()
