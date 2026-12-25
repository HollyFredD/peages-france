"""Parser des fichiers .txt « tarifs internes » VINCI (ASF, Escota, A86, …).

Format CSV à séparateur ``;``, une ligne par trajet :

    autoroute_entree;nom_entree;autoroute_sortie;nom_sortie;classe1;...;classe5

Les lignes contenant ``#N/A`` (tarif non publié, ex. tunnel du Puymorens) sont
ignorées. Les montants utilisent la virgule décimale.
"""

from __future__ import annotations

import csv
from datetime import date

from peages_france.schema.models import ClasseVehicule, OperateurId, Tarif

_EXPECTED_COLUMNS = 9


def _to_float(token: str) -> float | None:
    norm = token.replace(",", ".").replace("\u202f", "").replace(" ", "").strip()
    try:
        return float(norm)
    except ValueError:
        return None


def parse_txt(
    path: str,
    operateur: OperateurId,
    date_effet: date,
    source_id: str | None = None,
) -> list[Tarif]:
    """Parse un fichier .txt VINCI et renvoie les tarifs normalisés."""
    tarifs: list[Tarif] = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        header = next(reader, None)
        if header is None:
            return tarifs
        for row in reader:
            if len(row) < _EXPECTED_COLUMNS:
                continue
            depart = row[1].strip()
            arrivee = row[3].strip()
            if depart == arrivee:
                continue  # trajet dégénéré (ex. SALON NORD→SALON NORD, 0 €)
            montants = [_to_float(v) for v in row[4:9]]
            if any(m is None for m in montants):
                continue  # #N/A, cellule vide, etc.
            if not depart or not arrivee:
                continue

            for classe, montant in zip(ClasseVehicule, montants, strict=True):
                tarifs.append(
                    Tarif(
                        operateur=operateur,
                        gare_depart=depart,
                        gare_arrivee=arrivee,
                        code_depart=None,
                        code_arrivee=None,
                        distance_km=None,
                        classe=classe,
                        montant_eur=montant,
                        date_effet=date_effet,
                        source_id=source_id,
                    )
                )
    return tarifs
