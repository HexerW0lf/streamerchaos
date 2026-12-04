"""Clips öffentlich bereitstellen: Branch `clips` im GitHub-Repo, Abruf über raw.githubusercontent.com.

Der Branch hat immer nur einen Commit, damit das Repo nicht wächst. Videos früherer Läufe bleiben
erhalten, bis ihr Ordner aufgeräumt ist. Buffer lädt das Video erst zur Post-Zeit von dieser URL.
"""

from __future__ import annotations

import shutil
import subprocess
import tomllib
import urllib.parse
from pathlib import Path

from .config import PROJEKT

ROOT = PROJEKT.parent  # Repo-Wurzel ("GTA 6 Clips ai")
VEROEFF = PROJEKT / "veroeffentlichen"
BRANCH = "clips"
ARBEITSKOPIE = ROOT / ".clips-branch"


def repo_name() -> str:
    cfg = PROJEKT / "cloud.toml"
    if cfg.is_file():
        name = tomllib.loads(cfg.read_text(encoding="utf-8-sig")).get("github_repo", "").strip()
        if name and "/" in name:
            return name
    raise SystemExit("clipper/cloud.toml: github_repo = \"BENUTZER/REPO\" fehlt")


def raw_url(datei: str) -> str:
    """datei relativ zu clipper/, z. B. veroeffentlichen/123/01_x.mp4"""
    pfad = urllib.parse.quote(datei.split("veroeffentlichen/", 1)[-1])
    return f"https://raw.githubusercontent.com/{repo_name()}/{BRANCH}/{pfad}"


def _git(*args: str, cwd: Path = ROOT) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


def push() -> int:
    """Bringt veroeffentlichen/ in den Branch `clips` und pusht ihn (force, ein einziger Commit).

    Wichtig: Die Cloud läuft jedes Mal in einem frischen Container und hat nur die Videos des
    aktuellen Laufs. Darum wird vom bestehenden Branch ausgegangen: Videos früherer Läufe bleiben
    erhalten, solange ihr Ordner noch in veroeffentlichen/ steht (Buffer holt sie erst beim Posten).
    Ordner, die `auto aufraeumen` gelöscht hat, fliegen raus.
    """
    dateien = [p for p in VEROEFF.rglob("*") if p.is_file() and p.suffix in (".mp4", ".json")]
    ordner_aktiv = {p.name for p in VEROEFF.iterdir() if p.is_dir()} if VEROEFF.is_dir() else set()
    from .auto import nachholen_ordner  # Videos für neu eingeplante, früher fehlgeschlagene Posts behalten
    ordner_aktiv |= nachholen_ordner()
    if ARBEITSKOPIE.exists():
        try:
            _git("worktree", "remove", "--force", str(ARBEITSKOPIE))
        except RuntimeError:
            shutil.rmtree(ARBEITSKOPIE, ignore_errors=True)
            _git("worktree", "prune")
    try:
        _git("fetch", "-q", "origin", f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}")
        basis = f"origin/{BRANCH}"
    except RuntimeError:  # Branch gibt es noch nicht
        basis = None
    _git("worktree", "add", "--detach", str(ARBEITSKOPIE), *([basis] if basis else []))
    try:
        # orphan: Dateien des alten Branches bleiben im Arbeitsbaum, Historie wird aber nicht länger
        _git("checkout", "-q", "--orphan", "clips-neu", cwd=ARBEITSKOPIE)
        if not basis:
            _git("rm", "-rf", "--quiet", "--ignore-unmatch", ".", cwd=ARBEITSKOPIE)
        for p in ARBEITSKOPIE.iterdir():
            if p.name in (".git", "README.md"):
                continue
            if not basis or not p.is_dir() or p.name not in ordner_aktiv:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        for f in dateien:
            ziel = ARBEITSKOPIE / f.relative_to(VEROEFF)
            ziel.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, ziel)
        (ARBEITSKOPIE / "README.md").write_text("Automatisch erzeugt: fertige Clips für Buffer.\n", encoding="utf-8")
        _git("add", "-A", cwd=ARBEITSKOPIE)
        _git("-c", "user.name=StreamerChaos Clipper", "-c", "user.email=clipper@users.noreply.github.com",
             "commit", "-q", "-m", "Clips aktualisieren", cwd=ARBEITSKOPIE)
        _git("push", "-f", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=ARBEITSKOPIE)
        anzahl = sum(1 for p in ARBEITSKOPIE.rglob("*.mp4"))
    finally:
        try:
            _git("worktree", "remove", "--force", str(ARBEITSKOPIE))
        except RuntimeError:
            pass
        try:
            _git("branch", "-D", "clips-neu")
        except RuntimeError:
            pass
    return anzahl
