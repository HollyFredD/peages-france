"""Export des tarifs vers CSV, JSON, Parquet."""

from __future__ import annotations

from pathlib import Path

import polars as pl

from peages_france.schema.models import SCHEMA_VERSION, Tarif


def _row(t: Tarif) -> dict:
    """Aplatit un Tarif en dictionnaire de types primitifs."""
    return {
        "operateur": t.operateur.value,
        "gare_depart": t.gare_depart,
        "gare_arrivee": t.gare_arrivee,
        "code_depart": t.code_depart,
        "code_arrivee": t.code_arrivee,
        "distance_km": t.distance_km,
        "classe": int(t.classe),
        "montant_eur": t.montant_eur,
        "date_effet": t.date_effet.isoformat(),
        "source_id": t.source_id,
        "schema_version": SCHEMA_VERSION,
    }


def to_frame(tarifs: list[Tarif]) -> pl.DataFrame:
    """Convertit une liste de Tarif en DataFrame Polars."""
    return pl.DataFrame([_row(t) for t in tarifs])


def dump(tarifs: list[Tarif], out_dir: str | Path, base_name: str = "tarifs") -> list[Path]:
    """Écrit les exports CSV, JSON et Parquet, renvoie les chemins créés."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    df = to_frame(tarifs)

    written: list[Path] = []
    for ext, writer in (
        (".parquet", lambda p: df.write_parquet(p)),
        (".csv", lambda p: df.write_csv(p)),
        (".json", lambda p: df.write_ndjson(p)),
    ):
        path = out_dir / f"{base_name}{ext}"
        writer(path)
        written.append(path)
    return written
