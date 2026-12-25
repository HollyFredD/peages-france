"""Parser COFIROUTE (guide tarifaire PDF, texte natif).

Une ligne par trajet. Colonnes : autoroute, n°, gare (entrée), puis autoroute,
n°, gare (sortie), puis classes 1 à 5. Le n° peut être ``-`` (gare non numérotée)
ou décimal (``13.1``). Extraction positionnelle, seuils validés sur
``Cofiroute-Guide-tarifaire-2026.pdf``.
"""

from __future__ import annotations

from datetime import date

import pymupdf

from peages_france.parse.common import first_float, group_lines, join_words, split_columns
from peages_france.schema.models import ClasseVehicule, OperateurId, Tarif

_AMOUNT_COLUMNS = ("c1", "c2", "c3", "c4", "c5")

_LAYOUT: list[tuple[str, float]] = [
    ("autoroute_depart", 90.0),
    ("numero_depart", 110.0),
    ("gare_depart", 210.0),
    ("autoroute_arrivee", 240.0),
    ("numero_arrivee", 265.0),
    ("gare_arrivee", 375.0),
    ("c1", 405.0),
    ("c2", 435.0),
    ("c3", 470.0),
    ("c4", 505.0),
    ("c5", float("inf")),
]


def _compose_code(autoroute: list[str], numero: list[str]) -> str | None:
    """Compose l'identifiant ``A11:1`` depuis les colonnes autoroute + n°."""
    a = join_words(autoroute)
    if not a:
        return None
    n = join_words(numero)
    return f"{a}:{n}" if n else a


def parse_pdf(
    path: str,
    operateur: OperateurId,
    date_effet: date,
    source_id: str | None = None,
) -> list[Tarif]:
    """Parse le guide COFIROUTE et renvoie les tarifs normalisés."""
    doc = pymupdf.open(path)
    tarifs: list[Tarif] = []

    for page in doc:
        lines = group_lines(page.get_text("words"))
        for key in sorted(lines):
            cols = split_columns(lines[key], _LAYOUT)

            montants = [first_float(cols[c]) for c in _AMOUNT_COLUMNS]
            if any(m is None for m in montants):
                continue  # en-tête ou ligne non tarifaire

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
                        code_depart=_compose_code(
                            cols["autoroute_depart"], cols["numero_depart"]
                        ),
                        code_arrivee=_compose_code(
                            cols["autoroute_arrivee"], cols["numero_arrivee"]
                        ),
                        distance_km=None,
                        classe=classe,
                        montant_eur=montant,
                        date_effet=date_effet,
                        source_id=source_id,
                    )
                )

    doc.close()
    return tarifs
