"""Tests de l'étape geo (normalisation, matching, géocodage)."""

from __future__ import annotations

from pathlib import Path

import pytest

from peages_france.geo import (
    _candidate_keys,
    _official_keys,
    ensure_osm_cache,
    match_gare,
    normalize_name,
    slugify,
)

RAW = Path("sources/raw/gares-peage-2025.csv")


def test_normalize_retire_codes_et_parentheses():
    assert normalize_name("ABBEVILLE EST N°22") == "ABBEVILLE EST"
    assert normalize_name("BOULOGNE EST (péage d'Herquelingue)") == "BOULOGNE EST"
    assert normalize_name("ALBERT N°13.1") == "ALBERT"
    assert normalize_name("LE HAVRE N°5 / A131") == "LE HAVRE"


def test_normalize_developpe_saint():
    assert normalize_name("ST-ROMAIN-DE-COLBOSC N°6") == "SAINT ROMAIN DE COLBOSC"


def test_official_keys_retire_qualificatifs():
    keys = _official_keys("Bourneville BPV Principale Sens 1")
    assert "BOURNEVILLE" in keys


def test_candidate_keys_parenthese():
    cands = _candidate_keys("CALAIS (péage de Setques)")
    assert "SETQUES" in cands


def test_slugify():
    assert slugify("BOULOGNE EST (péage d'Herquelingue)") == "boulogne-est-peage-d-herquelingue"


def _fake_by_key():
    return {
        "BOULOGNE SUD": [
            {"nomGare": "Boulogne Sud", "lat": 50.7, "lon": 1.6, "typeGare_lib": "Echangeur"}
        ],
        "SETQUES": [
            {"nomGare": "Setques", "lat": 50.7, "lon": 2.1, "typeGare_lib": "Pleine voie"}
        ],
    }


def test_match_exact():
    m = match_gare("BOULOGNE SUD N°28", _fake_by_key())
    assert m is not None and m.method == "exact" and m.type_gare == "diffuseur"


def test_match_parenthese():
    m = match_gare("CALAIS (péage de Setques)", _fake_by_key())
    assert m is not None and m.key == "SETQUES" and m.type_gare == "pleine_voie"


def test_match_aucun():
    assert match_gare("XYZ INCONNU", _fake_by_key()) is None


@pytest.mark.integration
def test_geocodage_fichier_officiel():
    if not RAW.exists():
        pytest.skip("fichier officiel absent")
    from peages_france.geo import load_official

    by_key, _ = load_official(RAW)
    m = match_gare("BOULOGNE EST (péage d'Herquelingue)", by_key)
    assert m is not None
    assert 49.5 < m.lat < 51.5 and -5.0 < m.lon < 10.0


def test_ensure_osm_cache_existant_ne_telecharge_pas(tmp_path, monkeypatch):
    cache = tmp_path / "osm.json"
    cache.write_text("{}", encoding="utf-8")

    def boom(*args, **kwargs):
        raise AssertionError("ne doit pas télécharger un cache existant")

    monkeypatch.setattr("peages_france.geo.fetch_osm_toll_booths", boom)
    assert ensure_osm_cache(cache) == cache


def test_ensure_osm_cache_absent_telecharge(tmp_path, monkeypatch):
    cache = tmp_path / "osm.json"

    def fake_fetch(dest):
        dest.write_text('{"elements": []}', encoding="utf-8")
        return dest

    monkeypatch.setattr("peages_france.geo.fetch_osm_toll_booths", fake_fetch)
    assert ensure_osm_cache(cache) == cache
    assert cache.exists()


def test_ensure_osm_cache_sans_fetch(tmp_path):
    cache = tmp_path / "osm.json"
    assert ensure_osm_cache(cache, fetch=False) is None
    assert not cache.exists()


def test_complements_remplissent_et_forcent(tmp_path):
    import polars as pl

    from peages_france.geo import geocode_complements

    comp = tmp_path / "complements.csv"
    comp.write_text(
        "nom_normalise,lat,lon,source_geo,methode,precision,prioritaire\n"
        "GARE X,48.0,2.0,nominatim-osm,approx-commune,commune,non\n"
        "GARE FORCEE,49.0,3.0,nominatim-osm,approx-commune,commune,oui\n",
        encoding="utf-8",
    )
    schema = {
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
        "geo_precision": pl.Utf8,
    }
    df = pl.DataFrame(
        [
            ("aprr:x", "aprr", "GARE X", "GARE X", None, None, None, None, None, None, None, None),
            (
                "aprr:y",
                "aprr",
                "GARE FORCEE",
                "GARE FORCEE",
                None,
                1.0,
                1.0,
                None,
                "old",
                "old",
                "old",
                "gare",
            ),
        ],
        schema=schema,
        orient="row",
    )
    out = geocode_complements(df, comp)
    x = out.filter(pl.col("nom_normalise") == "GARE X").to_dicts()[0]
    assert x["lat"] == 48.0 and x["geo_precision"] == "commune"
    y = out.filter(pl.col("nom_normalise") == "GARE FORCEE").to_dicts()[0]
    assert y["lat"] == 49.0 and y["source_geo"] == "nominatim-osm"
