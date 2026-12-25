"""Tests d'intégration sur les documents bruts réels.

Exécutés seulement si ``sources/raw/`` contient les documents (non versionnés).
Vérifient les comptages et des valeurs repères (golden) pour chaque opérateur.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from peages_france.parse import parse_document
from peages_france.schema.models import OperateurId

RAW = Path("sources/raw")

# (fichier, opérateur, date-effet, nb tarifs attendu)
GOLDEN_COUNTS = [
    ("TARIFS_APRR.pdf", OperateurId.APRR, "2026-02-01", 107525),
    ("TARIFS_AREA.pdf", OperateurId.AREA, "2026-02-01", 4775),
    ("Cofiroute-Guide-tarifaire-2026.pdf", OperateurId.COFIROUTE, "2026-02-01", 55020),
    ("Tarifs_ASF.txt", OperateurId.ASF, "2026-06-01", 10265),
    ("Grille-Sanef.pdf", OperateurId.SANEF, "2026-02-01", 13640),
    ("Grille-SAPN.pdf", OperateurId.SAPN, "2026-02-01", 1550),
]


@pytest.mark.integration
@pytest.mark.parametrize("fichier,operateur,date_effet,expected", GOLDEN_COUNTS)
def test_comptage(fichier, operateur, date_effet, expected):
    path = RAW / fichier
    if not path.exists():
        pytest.skip(f"source absente: {path}")
    tarifs = parse_document(str(path), operateur, date.fromisoformat(date_effet))
    assert len(tarifs) == expected


@pytest.mark.integration
def test_valeurs_reperes_aprr():
    path = RAW / "TARIFS_APRR.pdf"
    if not path.exists():
        pytest.skip("source absente")
    tarifs = parse_document(str(path), OperateurId.APRR, date(2026, 2, 1))
    got = {
        int(t.classe): t.montant_eur
        for t in tarifs
        if t.gare_depart == "ALLAINES" and t.gare_arrivee == "AMBERIEU"
    }
    assert got == {1: 58.2, 2: 89.1, 3: 143.0, 4: 190.7, 5: 32.8}


@pytest.mark.integration
@pytest.mark.parametrize(
    "fichier,operateur,depart,arrivee,attendu",
    [
        (
            "Grille-Sanef.pdf",
            OperateurId.SANEF,
            "BOULOGNE EST (péage d'Herquelingue)",
            "BOULOGNE SUD N°28",
            1.1,
        ),
        (
            "Grille-SAPN.pdf",
            OperateurId.SAPN,
            "LE HAVRE N°5 / A131",
            "ST-ROMAIN-DE-COLBOSC N°6",
            1.2,
        ),
    ],
)
def test_valeurs_reperes_sanef_sapn(fichier, operateur, depart, arrivee, attendu):
    path = RAW / fichier
    if not path.exists():
        pytest.skip("source absente")
    tarifs = parse_document(str(path), operateur, date(2026, 2, 1))
    got = [
        t.montant_eur
        for t in tarifs
        if t.gare_depart == depart and t.gare_arrivee == arrivee and int(t.classe) == 1
    ]
    assert got == [attendu]
