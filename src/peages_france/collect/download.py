"""Téléchargement des sources brutes avec traçabilité (checksum SHA-256)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx

_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/pdf,text/html,*/*",
}


def sha256(path: str | Path) -> str:
    """Calcule le SHA-256 hexadécimal d'un fichier."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def remote_sha256(url: str) -> str:
    """Calcule le SHA-256 d'une ressource distante sans l'écrire sur disque."""
    h = hashlib.sha256()
    with httpx.Client(follow_redirects=True, timeout=60.0, headers=_DEFAULT_HEADERS) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            for chunk in resp.iter_bytes():
                h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: str | Path) -> str:
    """Télécharge ``url`` vers ``dest`` et renvoie le checksum SHA-256.

    Crée les répertoires parents manquants. Suit les redirections.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=60.0, headers=_DEFAULT_HEADERS) as client:
        resp = client.get(url)
        resp.raise_for_status()
        dest.write_bytes(resp.content)
    return sha256(dest)
