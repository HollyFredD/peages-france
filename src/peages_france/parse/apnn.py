"""Parser APRR / AREA (grilles pleines, PDF texte natif).

Une ligne par trajet, colonnes (gare d'entrée, gare de sortie, distance
tarifaire, classes 1 à 5). AREA ajoute un code gare numérique devant chaque
nom. Extraction positionnelle, seuils validés (sources/inventory.md).
"""

from __future__ import annotations

from datetime import date

import pymupdf

from peages_france.parse.common import (
    first_code,
    first_float,
    group_lines,
    join_words,
    split_columns,
)
from peages_france.schema.models import ClasseVehicule, OperateurId, Tarif

_AMOUNT_COLUMNS = ("c1", "c2", "c3", "c4", "c5")

# Layout par opérateur : (clé, x0_max).
_LAYOUTS: dict[OperateurId, list[tuple[str, float]]] = {
    OperateurId.APRR: [
        ("gare_depart", 150.0),
        ("gare_arrivee", 255.0),
        ("distance", 300.0),
        ("c1", 345.0),
        ("c2", 385.0),
        ("c3", 425.0),
        ("c4", 465.0),
        ("c5", float("inf")),
    ],
    OperateurId.AREA: [
        ("code_depart", 90.0),
        ("gare_depart", 190.0),
        ("code_arrivee", 245.0),
        ("gare_arrivee", 345.0),
        ("distance", 380.0),
        ("c1", 415.0),
        ("c2", 450.0),
        ("c3", 490.0),
        ("c4", 525.0),
        ("c5", float("inf")),
    ],
}


def parse_pdf(
    path: str,
    operateur: OperateurId,
    date_effet: date,
    source_id: str | None = None,
) -> list[Tarif]:
    """Parse une grille APRR ou AREA et renvoie les tarifs normalisés."""
    layout = _LAYOUTS[operateur]
    doc = pymupdf.open(path)
    tarifs: list[Tarif] = []

    for page in doc:
        lines = group_lines(page.get_text("words"))
        for key in sorted(lines):
            cols = split_columns(lines[key], layout)

            distance = first_float(cols["distance"])
            if distance is None:
                continue  # ligne d'en-tête ou non tarifaire

            montants = [first_float(cols[c]) for c in _AMOUNT_COLUMNS]
            if any(m is None for m in montants):
                continue  # ligne incomplète (liaison impossible, etc.)

            depart = join_words(cols["gare_depart"])
            arrivee = join_words(cols["gare_arrivee"])
            if not depart or not arrivee:
                continue

            for classe, montant in zip(ClasseVehicule, montants, strict=True):
                tarifs.append(
                    Tarif(
                        operateur=operateur,
                        gare_depart=depart,
                        gare_arrivee=arrivee,
                        code_depart=first_code(cols.get("code_depart", [])),
                        code_arrivee=first_code(cols.get("code_arrivee", [])),
                        distance_km=distance,
                        classe=classe,
                        montant_eur=montant,
                        date_effet=date_effet,
                        source_id=source_id,
                    )
                )

    doc.close()
    return tarifs
