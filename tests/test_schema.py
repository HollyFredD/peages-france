"""Tests du schéma Pydantic."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from peages_france.schema.models import ClasseVehicule, OperateurId, Tarif


def _tarif(**kw):
    base = dict(
        operateur=OperateurId.APRR,
        gare_depart="A",
        gare_arrivee="B",
        classe=ClasseVehicule.CLASSE_1,
        montant_eur=1.0,
        date_effet=date(2026, 2, 1),
    )
    base.update(kw)
    return Tarif(**base)


def test_montant_zero_autorise():
    assert _tarif(montant_eur=0.0).montant_eur == 0.0


def test_montant_negatif_rejete():
    with pytest.raises(ValidationError):
        _tarif(montant_eur=-0.01)


def test_montant_arrondi_au_centime():
    assert _tarif(montant_eur=12.3456).montant_eur == 12.35


def test_classe_enum():
    assert [c.value for c in ClasseVehicule] == [1, 2, 3, 4, 5]
