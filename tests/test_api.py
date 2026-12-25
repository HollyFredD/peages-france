"""Tests de l'API FastAPI et du loader package."""

from __future__ import annotations

import polars as pl
import pytest
from fastapi.testclient import TestClient

from peages_france import get_tarif, get_tarifs, get_version, storage
from peages_france.api import app
from peages_france.export import dump
from peages_france.geo import normalize_name


@pytest.fixture
def data_env(tmp_path, monkeypatch, sample_tarifs):
    # Exports tarifaires
    dump(sample_tarifs, tmp_path, base_name="tarifs_aprr_2026-02-01")
    # Table gares minimale
    rows = []
    for raw in ("GARE A", "GARE B"):
        rows.append(
            {
                "id": f"aprr:{raw.lower().replace(' ', '-')}",
                "operateur": "aprr",
                "nom_brut": raw,
                "nom_normalise": normalize_name(raw),
                "code": None,
                "lat": 45.0,
                "lon": 5.0,
                "type_gare": "diffuseur",
                "source_geo": "test",
                "geo_methode": "exact",
                "geo_nom": raw,
            }
        )
    gares = pl.DataFrame(
        rows,
        schema={
            "id": pl.Utf8,
            "operateur": pl.Utf8,
            "nom_brut": pl.Utf8,
            "nom_normalise": pl.Utf8,
            "code": pl.Utf8,
            "lat": pl.Float64,
            "lon": pl.Float64,
            "type_gare": pl.Utf8,
            "source_geo": pl.Utf8,
            "geo_methode": pl.Utf8,
            "geo_nom": pl.Utf8,
        },
        orient="row",
    )
    gares.write_parquet(tmp_path / "gares.parquet")
    monkeypatch.setenv(storage.DATA_DIR_ENV, str(tmp_path))
    storage.clear_cache()
    yield tmp_path
    storage.clear_cache()


def test_version(data_env):
    client = TestClient(app)
    r = client.get("/version")
    assert r.status_code == 200
    body = r.json()
    assert body["schema_version"] == "1.0"
    assert "aprr" in body["operateurs"]
    assert "2026-02-01" in body["dates_effet"]


def test_operateurs(data_env):
    r = TestClient(app).get("/operateurs")
    assert r.status_code == 200
    assert {"aprr", "asf", "sanef"} <= {o["id"] for o in r.json()}


def test_gares(data_env):
    client = TestClient(app)
    r = client.get("/gares", params={"operateur": "aprr"})
    assert r.status_code == 200
    assert len(r.json()) == 2
    r0 = client.get("/gares", params={"operateur": "asf"})
    assert r0.json() == []


def test_tarifs_filtre_trajet_et_classe(data_env):
    client = TestClient(app)
    r = client.get(
        "/tarifs",
        params={"depart": "gare a", "arrivee": "GARE B", "classe": 1},
    )
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["montant_eur"] == 1.0
    assert rows[0]["operateur"] == "aprr"


def test_tarifs_param_invalide(data_env):
    r = TestClient(app).get("/tarifs", params={"classe": 9})
    assert r.status_code == 422


def test_loader_package(data_env):
    rows = get_tarifs(depart="GARE A", arrivee="GARE B", classe=5)
    assert len(rows) == 1 and rows[0]["montant_eur"] == 5.0
    one = get_tarif("GARE B", "GARE A", classe=2)
    assert one is not None and one["montant_eur"] == 2.0
    assert get_tarif("GARE B", "GARE A", classe=2, date_effet="2026-02-01") is not None
    v = get_version()
    assert v["schema_version"] == "1.0"
