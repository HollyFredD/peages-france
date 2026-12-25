"""Comparaison de deux snapshots tarifaires (diff annuel et alertes)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import polars as pl

KEY_COLUMNS = ["operateur", "gare_depart", "gare_arrivee", "classe"]


@dataclass
class DiffResult:
    changes: pl.DataFrame
    summary: dict
    alerts: pl.DataFrame

    def render(self) -> str:
        s = self.summary
        lines = [
            "Diff snapshots",
            f"  lignes: {s['n_old']} → {s['n_new']}",
            f"  inchangés: {s['unchanged']} | modifiés: {s['changed']} | "
            f"ajoutés: {s['added']} | supprimés: {s['removed']}",
            f"  variation moyenne (modifiés, %): {s['mean_delta_pct']}",
            f"  alertes (> {s['seuil_alerte_pct']} %): {s['n_alerts']}",
        ]
        if s["n_alerts"]:
            lines.append("  échantillon alertes:")
            for row in self.alerts.head(5).to_dicts():
                lines.append(
                    f"    {row['operateur']} {row['gare_depart']}→{row['gare_arrivee']} "
                    f"cl.{row['classe']}: {row['montant_old']}→{row['montant_new']} "
                    f"({row['delta_pct']:+.1f} %)"
                )
        return "\n".join(lines)


def diff_snapshots(
    old: pl.DataFrame,
    new: pl.DataFrame,
    seuil_alerte_pct: float = 20.0,
) -> DiffResult:
    """Compare deux snapshots tarifaires sur la clé (opérateur, trajet, classe)."""
    old_s = old.select(
        *KEY_COLUMNS, pl.col("montant_eur").cast(pl.Float64).alias("montant_old")
    ).unique(subset=KEY_COLUMNS, keep="first")
    new_s = new.select(
        *KEY_COLUMNS, pl.col("montant_eur").cast(pl.Float64).alias("montant_new")
    ).unique(subset=KEY_COLUMNS, keep="first")

    joined = old_s.join(new_s, on=KEY_COLUMNS, how="full", coalesce=True)
    joined = joined.with_columns(
        pl.when(pl.col("montant_old").is_null())
        .then(pl.lit("added"))
        .when(pl.col("montant_new").is_null())
        .then(pl.lit("removed"))
        .when(pl.col("montant_new") != pl.col("montant_old"))
        .then(pl.lit("changed"))
        .otherwise(pl.lit("unchanged"))
        .alias("statut")
    )
    changes = joined.filter(pl.col("statut") != "unchanged").with_columns(
        (pl.col("montant_new") - pl.col("montant_old")).round(2).alias("delta"),
        pl.when(pl.col("montant_old") > 0)
        .then(
            (
                (pl.col("montant_new") - pl.col("montant_old"))
                / pl.col("montant_old")
                * 100
            ).round(2)
        )
        .otherwise(None)
        .alias("delta_pct"),
    )
    changes = changes.sort(KEY_COLUMNS)

    status_counts = joined.group_by("statut").len().to_dicts()
    counts = {d["statut"]: d["len"] for d in status_counts}
    changed_rows = changes.filter(pl.col("statut") == "changed")
    mean_delta_pct = (
        round(changed_rows["delta_pct"].drop_nulls().mean(), 2)
        if changed_rows.height and changed_rows["delta_pct"].drop_nulls().len() > 0
        else 0.0
    )
    alerts = changes.filter(
        (pl.col("statut") == "changed") & (pl.col("delta_pct").abs() > seuil_alerte_pct)
    )
    summary = {
        "n_old": old.height,
        "n_new": new.height,
        "unchanged": counts.get("unchanged", 0),
        "changed": counts.get("changed", 0),
        "added": counts.get("added", 0),
        "removed": counts.get("removed", 0),
        "mean_delta_pct": mean_delta_pct,
        "seuil_alerte_pct": seuil_alerte_pct,
        "n_alerts": alerts.height,
    }
    return DiffResult(changes=changes, summary=summary, alerts=alerts)


def export_diff(result: DiffResult, out_dir: str | Path, base_name: str) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for ext, writer in (
        (".parquet", lambda p: result.changes.write_parquet(p)),
        (".csv", lambda p: result.changes.write_csv(p)),
    ):
        p = out_dir / f"{base_name}{ext}"
        writer(p)
        written.append(p)
    return written
