"""Manifest des sources brutes : chargement et validation de forme."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from peages_france.schema.models import OperateurId

DEFAULT_MANIFEST = Path("sources/manifest.yaml")


@dataclass(frozen=True)
class SourceEntry:
    """Une grille tarifaire déclarée dans le manifest."""

    operateur: OperateurId
    url: str
    fichier: str
    format: str
    date_effet: date
    checksum: str = ""


@dataclass(frozen=True)
class Referential:
    """Référentiel non tarifaire (ex. fichier ministériel des gares)."""

    nom: str
    url: str
    fichier: str
    checksum: str = ""
    licence: str = ""


def load_manifest(path: str | Path = DEFAULT_MANIFEST) -> list[SourceEntry]:
    """Charge le manifest YAML et renvoie les entrées typées."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    entries: list[SourceEntry] = []
    for raw in data.get("sources", []):
        entries.append(
            SourceEntry(
                operateur=OperateurId(raw["operateur"]),
                url=raw["url"],
                fichier=raw["fichier"],
                format=raw.get("format", "pdf"),
                date_effet=date.fromisoformat(raw["date_effet"]),
                checksum=raw.get("checksum") or "",
            )
        )
    return entries


def load_referentials(path: str | Path = DEFAULT_MANIFEST) -> list[Referential]:
    """Charge la section ``referentiels`` du manifest."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    out: list[Referential] = []
    for raw in data.get("referentiels", []):
        out.append(
            Referential(
                nom=raw["nom"],
                url=raw["url"],
                fichier=raw["fichier"],
                checksum=raw.get("checksum") or "",
                licence=raw.get("licence") or "",
            )
        )
    return out
