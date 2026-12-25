"""Tests export et validation."""

from __future__ import annotations

import polars as pl

from peages_france.export import dump, to_frame
from peages_france.validate import validate_frame


def test_export_roundtrip(tmp_path, sample_tarifs):
    written = dump(sample_tarifs, tmp_path, base_name="test")
    assert {p.suffix for p in written} == {".parquet", ".csv", ".json"}
    df = pl.read_parquet(tmp_path / "test.parquet")
    assert df.height == 10
    assert "schema_version" in df.columns
    assert set(df["classe"].to_list()) == {1, 2, 3, 4, 5}


def test_validate_ok(sample_tarifs):
    report = validate_frame(to_frame(sample_tarifs))
    assert report.passed, report.render()


def test_validate_detecte_doublon(sample_tarifs):
    df = to_frame(sample_tarifs)
    bad = pl.concat([df, df.head(1)])
    report = validate_frame(bad)
    assert not report.passed
    assert any("unicité" in c.name for c in report.failures)


def test_validate_detecte_auto_paire(sample_tarifs):
    df = to_frame(sample_tarifs).with_columns(
        pl.when(pl.col("gare_depart") == "GARE A")
        .then(pl.col("gare_depart"))
        .otherwise(pl.col("gare_arrivee"))
        .alias("gare_arrivee")
    )
    report = validate_frame(df)
    assert not report.passed
    assert any("≠" in c.name for c in report.failures)


def test_validate_detecte_classe_manquante(sample_tarifs):
    df = to_frame(sample_tarifs).filter(pl.col("classe") != 5)
    report = validate_frame(df)
    assert not report.passed
    assert any("5 classes" in c.name for c in report.failures)


def test_validate_detecte_montant_negatif(sample_tarifs):
    df = to_frame(sample_tarifs).with_columns(
        pl.when(pl.col("classe") == 1)
        .then(pl.lit(-1.0))
        .otherwise(pl.col("montant_eur"))
        .alias("montant_eur")
    )
    report = validate_frame(df)
    assert not report.passed
    assert any("montant" in c.name for c in report.failures)


def test_validate_colonnes_manquantes():
    report = validate_frame(pl.DataFrame({"foo": [1]}))
    assert not report.passed
    assert report.checks[0].name == "colonnes requises"
