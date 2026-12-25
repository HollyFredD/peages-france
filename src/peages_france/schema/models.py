"""Modèles Pydantic du schéma tarifaire.

Le schéma est versionné via ``SCHEMA_VERSION``, embarqué dans les exports.
Les entités suivent le plan (PLAN.md) :

- ``Operateur`` (identifiant) : opérateur concessionnaire ;
- ``Gare`` : point de passage (pleine voie ou diffuseur) ;
- ``Tarif`` : ligne atomique d'un couple (départ, arrivée, classe) ;
- ``Source`` : traçabilité du document brut ;
- ``TarificationVersion`` : snapshot annuel par opérateur.

Les montants sont en euros TTC.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum, StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1.0"


class OperateurId(StrEnum):
    """Identifiants des concessionnaires ciblés (périmètre initial)."""

    APRR = "aprr"
    AREA = "area"
    COFIROUTE = "cofiroute"
    ASF = "asf"
    SANEF = "sanef"
    SAPN = "sapn"


class ClasseVehicule(int, Enum):
    """Classes de péage françaises."""

    CLASSE_1 = 1  # VL, Ht <= 2 m
    CLASSE_2 = 2  # intermédiaire, 2 m < Ht < 3 m
    CLASSE_3 = 3  # PL 2 essieux, Ht >= 3 m
    CLASSE_4 = 4  # PL 3 essieux et +
    CLASSE_5 = 5  # moto, side-car, trike


class TypeGare(StrEnum):
    """Type de point de péage."""

    PLEINE_VOIE = "pleine_voie"
    DIFFUSEUR = "diffuseur"


class Gare(BaseModel):
    """Point de passage : gare de péage ou barrière pleine voie."""

    model_config = ConfigDict(frozen=True)

    id: str | None = Field(
        default=None, description="Code gare numérique si fourni (ex. AREA), sinon None."
    )
    operateur: OperateurId
    nom: str
    lat: float | None = None
    lon: float | None = None
    type: TypeGare | None = None


class Tarif(BaseModel):
    """Ligne atomique de tarif : un couple (départ, arrivée) pour une classe."""

    model_config = ConfigDict(frozen=True)

    operateur: OperateurId
    gare_depart: str
    gare_arrivee: str
    code_depart: str | None = Field(
        default=None, description="Code gare d'entrée si fourni (ex. AREA)."
    )
    code_arrivee: str | None = Field(
        default=None, description="Code gare de sortie si fourni (ex. AREA)."
    )
    distance_km: float | None = Field(
        default=None, description="Distance tarifaire, absente chez certains opérateurs."
    )
    classe: ClasseVehicule
    montant_eur: float = Field(ge=0, description="Montant TTC en euros. 0 = section gratuite.")
    date_effet: date
    source_id: str | None = None

    @field_validator("montant_eur")
    @classmethod
    def _arrondir_centime(cls, v: float) -> float:
        return round(v, 2)


class Source(BaseModel):
    """Traçabilité d'un document brut collecté."""

    model_config = ConfigDict(frozen=True)

    id: str
    operateur: OperateurId
    url: str
    date_collecte: datetime
    checksum: str = Field(description="SHA-256 du fichier brut.")
    format: str = "pdf"
    date_publication: date | None = None


class TarificationVersion(BaseModel):
    """Snapshot annuel des tarifs d'un opérateur."""

    model_config = ConfigDict(frozen=True)

    operateur: OperateurId
    date_effet: date
    hash_document: str
