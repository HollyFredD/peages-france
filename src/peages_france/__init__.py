"""peages-france — base de données ouverte des tarifs de péages en France."""

from __future__ import annotations

from peages_france.storage import (
    get_version,
    list_operateurs,
)
from peages_france.storage import query_gares as get_gares
from peages_france.storage import query_tarifs as get_tarifs

__version__ = "0.1.0"


def get_tarif(
    depart: str,
    arrivee: str,
    classe: int | None = None,
    operateur: str | None = None,
    date_effet: str | None = None,
) -> dict | None:
    """Renvoie le premier tarif correspondant à la requête, ou None."""
    from datetime import date as _date

    d = _date.fromisoformat(date_effet) if date_effet else None
    rows = get_tarifs(
        depart=depart,
        arrivee=arrivee,
        classe=classe,
        operateur=operateur,
        date_effet=d,
        limit=1,
    )
    return rows[0] if rows else None


__all__ = [
    "__version__",
    "get_tarif",
    "get_tarifs",
    "get_gares",
    "list_operateurs",
    "get_version",
]
