"""Tests du manifest."""

from __future__ import annotations

from peages_france.manifest import DEFAULT_MANIFEST, load_manifest, load_referentials
from peages_france.schema.models import OperateurId


def test_manifest_contient_les_6_operateurs():
    entries = load_manifest(DEFAULT_MANIFEST)
    assert {e.operateur for e in entries} == set(OperateurId)
    assert all(e.checksum for e in entries)
    assert all(e.date_effet for e in entries)


def test_manifest_contient_le_referentiel_gares():
    refs = load_referentials(DEFAULT_MANIFEST)
    assert any(r.fichier == "gares-peage-2025.csv" and r.checksum for r in refs)
