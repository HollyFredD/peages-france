"""Tests du diff de snapshots tarifaires."""

from __future__ import annotations

import polars as pl

from peages_france.diff import diff_snapshots, export_diff


def _df(rows):
    return pl.DataFrame(
        rows,
        schema={
            "operateur": pl.Utf8,
            "gare_depart": pl.Utf8,
            "gare_arrivee": pl.Utf8,
            "classe": pl.Int64,
            "montant_eur": pl.Float64,
        },
        orient="row",
    )


OLD = _df(
    [
        ("aprr", "A", "B", 1, 10.0),
        ("aprr", "A", "B", 2, 15.0),
        ("aprr", "B", "A", 1, 10.0),
    ]
)
NEW = _df(
    [
        ("aprr", "A", "B", 1, 12.0),   # +20 %
        ("aprr", "B", "A", 1, 10.0),   # inchangé
        ("aprr", "C", "D", 1, 5.0),    # ajouté
    ]
)


def test_diff_compte_statuts():
    r = diff_snapshots(OLD, NEW, seuil_alerte_pct=10.0)
    assert r.summary["unchanged"] == 1
    assert r.summary["changed"] == 1
    assert r.summary["added"] == 1
    assert r.summary["removed"] == 1
    assert r.summary["n_alerts"] == 1
    assert r.summary["mean_delta_pct"] == 20.0


def test_diff_details_changement():
    r = diff_snapshots(OLD, NEW)
    row = r.changes.filter(
        (pl.col("gare_depart") == "A") & (pl.col("gare_arrivee") == "B") & (pl.col("classe") == 1)
    ).to_dicts()[0]
    assert row["statut"] == "changed"
    assert row["delta"] == 2.0
    assert row["delta_pct"] == 20.0


def test_diff_ajout_suppression():
    r = diff_snapshots(OLD, NEW)
    statuts = {(x["gare_depart"], x["statut"]) for x in r.changes.to_dicts()}
    assert ("C", "added") in statuts
    assert ("A", "removed") in statuts  # A→B classe 2


def test_diff_aucune_alerte_sous_seuil():
    r = diff_snapshots(OLD, NEW, seuil_alerte_pct=50.0)
    assert r.summary["n_alerts"] == 0


def test_diff_export(tmp_path):
    r = diff_snapshots(OLD, NEW)
    written = export_diff(r, tmp_path, "diff_test")
    assert {p.suffix for p in written} == {".parquet", ".csv"}
    assert pl.read_parquet(tmp_path / "diff_test.parquet").height == 3
