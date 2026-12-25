"""Parsers par opérateur / format.

Chaque parser prend un document brut (PDF) et renvoie une liste de ``Tarif``
normalisés. ``parse_document`` sélectionne le bon parser selon l'opérateur.
"""

from __future__ import annotations

from datetime import date

from peages_france.parse import apnn, cofiroute, sanef, vinci_txt
from peages_france.schema.models import OperateurId, Tarif


def parse_document(
    path: str,
    operateur: OperateurId,
    date_effet: date,
    source_id: str | None = None,
) -> list[Tarif]:
    """Parse un document brut selon l'opérateur."""
    if operateur in (OperateurId.APRR, OperateurId.AREA):
        return apnn.parse_pdf(path, operateur, date_effet, source_id)
    if operateur is OperateurId.COFIROUTE:
        return cofiroute.parse_pdf(path, operateur, date_effet, source_id)
    if operateur is OperateurId.ASF:
        return vinci_txt.parse_txt(path, operateur, date_effet, source_id)
    if operateur in (OperateurId.SANEF, OperateurId.SAPN):
        return sanef.parse_pdf(path, operateur, date_effet, source_id)
    raise NotImplementedError(f"Pas de parser pour l'opérateur {operateur.value!r}.")


__all__ = ["parse_document"]
