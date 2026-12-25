"""Accès aux exports (Polars/Parquet) : couche commune API + loader package."""

from __future__ import annotations

import os
from datetime import date
from functools import lru_cache
from pathlib import Path

import polars as pl

from peages_france.geo import normalize_name
from peages_france.schema.models import OperateurId

DEFAULT_DATA_DIR = Path("data/exports")
DATA_DIR_ENV = "PEAGES_DATA_DIR"


def data_dir(path: str | Path | None = None) -> Path:
    """Répertoire des exports : argument, variable d'env PEAGES_DATA_DIR, sinon data/exports."""
    if path is not None:
        return Path(path)
    env = os.environ.get(DATA_DIR_ENV)
    if env:
        return Path(env)
    return DEFAULT_DATA_DIR


@lru_cache(maxsize=8)
def _scan_tarifs(directory: str) -> pl.LazyFrame:
    files = sorted(Path(directory).glob("tarifs_*.parquet"))
    if not files:
        raise FileNotFoundError(f"Aucun export tarifaire dans {directory}")
    return pl.concat([pl.scan_parquet(f) for f in files], how="diagonal_relaxed")


def tarifs_frame(directory: str | Path | None = None) -> pl.LazyFrame:
    return _scan_tarifs(str(data_dir(directory).resolve()))


@lru_cache(maxsize=8)
def _read_gares_cached(path: str) -> pl.DataFrame:
    p = Path(path)
    if not p.exists():
        return pl.DataFrame()
    return pl.read_parquet(p)


def gares_frame(directory: str | Path | None = None) -> pl.DataFrame:
    d = data_dir(directory)
    return _read_gares_cached(str((d / "gares.parquet").resolve()))


def clear_cache() -> None:
    _scan_tarifs.cache_clear()
    _read_gares_cached.cache_clear()


def _match_names(directory: Path, query: str) -> list[str]:
    """Résout un nom de gare (brut ou normalisé) vers les noms bruts des tarifs."""
    gares = gares_frame(directory)
    if gares.height == 0:
        return [query]
    key = normalize_name(query)
    norm = gares.filter(pl.col("nom_normalise") == key)
    if norm.height:
        return norm["nom_brut"].to_list()
    upper = query.upper()
    alt = gares.filter(pl.col("nom_brut").str.to_uppercase() == upper)
    if alt.height:
        return alt["nom_brut"].to_list()
    return [query]


def query_tarifs(
    depart: str | None = None,
    arrivee: str | None = None,
    classe: int | None = None,
    operateur: str | None = None,
    date_effet: date | None = None,
    limit: int | None = None,
    directory: str | Path | None = None,
) -> list[dict]:
    """Interroge les tarifs avec filtres optionnels."""
    d = data_dir(directory)
    lf = tarifs_frame(d)
    if operateur:
        lf = lf.filter(pl.col("operateur") == operateur)
    if classe is not None:
        lf = lf.filter(pl.col("classe") == classe)
    if date_effet is not None:
        lf = lf.filter(pl.col("date_effet") == date_effet.isoformat())
    if depart is not None:
        names = _match_names(d, depart)
        lf = lf.filter(pl.col("gare_depart").is_in(names))
    if arrivee is not None:
        names = _match_names(d, arrivee)
        lf = lf.filter(pl.col("gare_arrivee").is_in(names))
    df = lf.collect()
    df = df.sort(["operateur", "gare_depart", "gare_arrivee", "classe"])
    if limit is not None:
        df = df.head(limit)
    return df.to_dicts()


def query_gares(
    operateur: str | None = None,
    directory: str | Path | None = None,
) -> list[dict]:
    df = gares_frame(directory)
    if df.height == 0:
        return []
    if operateur:
        df = df.filter(pl.col("operateur") == operateur)
    return df.to_dicts()


def list_operateurs() -> list[dict]:
    return [{"id": op.value, "nom": op.name} for op in OperateurId]


def get_version(directory: str | Path | None = None) -> dict:
    from peages_france import __version__
    from peages_france.schema.models import SCHEMA_VERSION

    d = data_dir(directory)
    files = sorted(d.glob("tarifs_*.parquet"))
    dates = []
    ops = set()
    for f in files:
        stem = f.stem  # tarifs_<op>_<date>
        parts = stem.split("_")
        if len(parts) >= 3:
            ops.add(parts[1])
            dates.append(parts[2])
    return {
        "version": __version__,
        "schema_version": SCHEMA_VERSION,
        "operateurs": sorted(ops),
        "dates_effet": sorted(set(dates)),
        "exports": [f.name for f in files],
    }
