"""API HTTP en lecture seule sur les exports Parquet (FastAPI)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query

from peages_france import __version__, storage

app = FastAPI(
    title="peages-france",
    description="Base de données ouverte des tarifs de péages en France.",
    version=__version__,
)


@app.get("/version")
def version() -> dict:
    """Version du paquet, du schéma et des exports disponibles."""
    try:
        return storage.get_version()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/operateurs")
def operateurs() -> list[dict]:
    return storage.list_operateurs()


@app.get("/gares")
def gares(
    operateur: Annotated[
        str | None, Query(description="Filtrer par opérateur.")
    ] = None,
) -> list[dict]:
    """Liste des gares (nom, coordonnées, type) filtrable par opérateur."""
    try:
        return storage.query_gares(operateur=operateur)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/tarifs")
def tarifs(
    depart: Annotated[
        str | None, Query(description="Gare de départ (nom ou nom normalisé).")
    ] = None,
    arrivee: Annotated[
        str | None, Query(description="Gare d'arrivée.")
    ] = None,
    classe: Annotated[
        int | None, Query(ge=1, le=5, description="Classe de véhicule 1..5.")
    ] = None,
    operateur: Annotated[
        str | None, Query(description="Opérateur.")
    ] = None,
    date_effet: Annotated[
        date | None, Query(description="Date d'effet (YYYY-MM-DD).")
    ] = None,
    limit: Annotated[
        int, Query(ge=1, le=10000, description="Nombre max de lignes.")
    ] = 1000,
) -> list[dict]:
    """Tarifs filtrés par départ, arrivée, classe, opérateur et date d'effet."""
    try:
        return storage.query_tarifs(
            depart=depart,
            arrivee=arrivee,
            classe=classe,
            operateur=operateur,
            date_effet=date_effet,
            limit=limit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
