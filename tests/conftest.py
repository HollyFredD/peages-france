"""Fixtures et marqueurs de test."""

from __future__ import annotations

from datetime import date

import pytest

from peages_france.schema.models import ClasseVehicule, OperateurId, Tarif


@pytest.fixture
def sample_tarifs() -> list[Tarif]:
    """Jeu minimal valide : 2 gares, 2 sens, 5 classes."""
    out: list[Tarif] = []
    for a, b in (("GARE A", "GARE B"), ("GARE B", "GARE A")):
        for classe in ClasseVehicule:
            out.append(
                Tarif(
                    operateur=OperateurId.APRR,
                    gare_depart=a,
                    gare_arrivee=b,
                    classe=classe,
                    montant_eur=float(classe.value),
                    date_effet=date(2026, 2, 1),
                )
            )
    return out
