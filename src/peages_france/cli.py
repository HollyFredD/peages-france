"""Interface en ligne de commande : ``peages``."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Annotated

import polars as pl
import typer

from peages_france.collect import download, remote_sha256, sha256
from peages_france.diff import diff_snapshots, export_diff
from peages_france.export import dump
from peages_france.geo import (
    COMPLEMENTS_DEFAULT_PATH,
    OSM_DEFAULT_PATH,
    build_gares,
    ensure_osm_cache,
    export_gares,
    geocode_complements,
    geocode_gares,
    geocode_osm_fallback,
    summarize_geo,
)
from peages_france.manifest import DEFAULT_MANIFEST, SourceEntry, load_manifest, load_referentials
from peages_france.parse import parse_document
from peages_france.schema.models import OperateurId
from peages_france.validate import validate_frame

app = typer.Typer(help="Base de données ouverte des tarifs de péages en France.")

RAW_DIR = Path("sources/raw")
EXPORT_DIR = Path("data/exports")


def _read_frame(path: Path) -> pl.DataFrame:
    if path.suffix == ".parquet":
        return pl.read_parquet(path)
    if path.suffix == ".csv":
        return pl.read_csv(path)
    if path.suffix in (".json", ".ndjson", ".jsonl"):
        return pl.read_ndjson(path)
    raise typer.BadParameter(f"Format non supporté: {path.suffix}")


def _parse_entry(entry: SourceEntry, out_dir: Path) -> int:
    src = RAW_DIR / entry.fichier
    if not src.exists():
        typer.echo(f"[{entry.operateur.value}] source absente: {src}", err=True)
        return 1
    tarifs = parse_document(src, entry.operateur, entry.date_effet)
    if not tarifs:
        typer.echo(f"[{entry.operateur.value}] aucun tarif extrait", err=True)
        return 1
    written = dump(
        tarifs,
        out_dir,
        base_name=f"tarifs_{entry.operateur.value}_{entry.date_effet}",
    )
    typer.echo(f"[{entry.operateur.value}] {len(tarifs)} tarifs → {written[0]}")
    return 0


@app.command()
def collect(
    url: Annotated[str, typer.Argument(help="URL du document brut.")],
    dest: Annotated[str, typer.Argument(help="Chemin de destination.")],
) -> None:
    """Télécharge un document brut et affiche son checksum SHA-256."""
    checksum = download(url, dest)
    typer.echo(f"checksum  {checksum}")
    typer.echo(f"fichier   {dest}")


@app.command("collect-all")
def collect_all(
    manifest: Annotated[Path, typer.Option("--manifest", help="Manifest YAML.")] = DEFAULT_MANIFEST,
    force: Annotated[bool, typer.Option("--force", help="Retélécharge même si présent.")] = False,
) -> None:
    """Télécharge toutes les sources du manifest et vérifie les checksums."""
    errors = 0
    for entry in load_manifest(manifest):
        dest = RAW_DIR / entry.fichier
        if dest.exists() and not force:
            actual = sha256(dest)
            status = "OK" if actual == entry.checksum else "CHECKSUM DIFFÉRENT"
        else:
            actual = download(entry.url, dest)
            status = "OK" if actual == entry.checksum else f"ATTENDU {entry.checksum or '(vide)'}"
        typer.echo(f"[{entry.operateur.value}] {entry.fichier} {status}")
        if status != "OK":
            errors += 1
    for ref in load_referentials(manifest):
        dest = RAW_DIR / ref.fichier
        if dest.exists() and not force:
            actual = sha256(dest)
            status = "OK" if actual == ref.checksum else "CHECKSUM DIFFÉRENT"
        else:
            actual = download(ref.url, dest)
            status = "OK" if actual == ref.checksum else f"ATTENDU {ref.checksum or '(vide)'}"
        typer.echo(f"[référentiel] {ref.fichier} {status}")
        if status != "OK":
            errors += 1
    if errors:
        typer.echo(f"{errors} problème(s) de source.", err=True)
        raise typer.Exit(code=1)


@app.command()
def parse(
    path: Annotated[str, typer.Argument(help="Chemin du document brut.")],
    operateur: Annotated[OperateurId, typer.Option("--operateur", "-o", help="Opérateur.")],
    date_effet: Annotated[
        date,
        typer.Option("--date-effet", "-d", formats=["%Y-%m-%d"], help="Date d'effet des tarifs."),
    ],
    out_dir: Annotated[str, typer.Option("--out", help="Répertoire de sortie.")] = "data/exports",
    source_id: Annotated[
        str | None, typer.Option("--source", help="Identifiant de source.")
    ] = None,
) -> None:
    """Parse une grille tarifaire et exporte CSV, JSON, Parquet."""
    tarifs = parse_document(path, operateur, date_effet, source_id)
    if not tarifs:
        typer.echo("Aucun tarif extrait.", err=True)
        raise typer.Exit(code=1)

    written = dump(tarifs, out_dir, base_name=f"tarifs_{operateur.value}_{date_effet}")
    typer.echo(f"{len(tarifs)} tarifs extraits.")
    for p in written:
        typer.echo(f"  {p}")


@app.command()
def validate(
    path: Annotated[Path, typer.Argument(help="Export à valider (.parquet/.csv/.json).")],
) -> None:
    """Applique les invariants de validation à un export."""
    report = validate_frame(_read_frame(path))
    typer.echo(report.render())
    if not report.passed:
        raise typer.Exit(code=1)


@app.command()
def pipeline(
    manifest: Annotated[Path, typer.Option("--manifest", help="Manifest YAML.")] = DEFAULT_MANIFEST,
    out_dir: Annotated[Path, typer.Option("--out", help="Répertoire de sortie.")] = EXPORT_DIR,
) -> None:
    """Enchaîne parse → validation → export pour toutes les sources du manifest."""
    errors = 0
    for entry in load_manifest(manifest):
        if _parse_entry(entry, out_dir) != 0:
            errors += 1
            continue
        export_path = out_dir / f"tarifs_{entry.operateur.value}_{entry.date_effet}.parquet"
        report = validate_frame(pl.read_parquet(export_path))
        typer.echo(report.render())
        if not report.passed:
            errors += 1
    if errors:
        typer.echo(f"{errors} étape(s) en échec.", err=True)
        raise typer.Exit(code=1)


@app.command()
def geo(
    exports_dir: Annotated[
        Path, typer.Option("--exports", help="Répertoire des exports.")
    ] = EXPORT_DIR,
    official: Annotated[
        Path,
        typer.Option("--official", help="CSV ministériel des gares de péage."),
    ] = Path("sources/raw/gares-peage-2025.csv"),
    osm_path: Annotated[
        Path, typer.Option("--osm-file", help="Cache JSON Overpass des barrières OSM.")
    ] = OSM_DEFAULT_PATH,
    no_osm: Annotated[
        bool, typer.Option("--no-osm", help="Désactive le repli OSM.")
    ] = False,
    complements: Annotated[
        Path,
        typer.Option("--complements", help="CSV de compléments géographiques (communes)."),
    ] = COMPLEMENTS_DEFAULT_PATH,
    out_dir: Annotated[Path, typer.Option("--out", help="Répertoire de sortie.")] = EXPORT_DIR,
) -> None:
    """Construit la table des gares normalisées et les géocode (ministériel + OSM)."""
    gares = build_gares(exports_dir)
    if gares.height == 0:
        typer.echo("Aucun export tarifaire trouvé.", err=True)
        raise typer.Exit(code=1)
    if not official.exists():
        typer.echo(f"Fichier officiel absent: {official}", err=True)
        raise typer.Exit(code=1)
    gares, _summary = geocode_gares(gares, official)
    if not no_osm:
        try:
            osm_cache = ensure_osm_cache(osm_path)
        except Exception as exc:  # réseau / Overpass indisponible
            osm_cache = None
            typer.echo(
                f"AVERTISSEMENT: cache OSM indisponible ({exc}) ; repli OSM ignoré.",
                err=True,
            )
        if osm_cache is not None:
            gares = geocode_osm_fallback(gares, osm_cache)
    if complements.exists():
        gares = geocode_complements(gares, complements)
    summary = summarize_geo(gares)
    written = export_gares(gares, out_dir)
    (out_dir / "gares_geo_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    typer.echo(
        f"{summary['total']} gares, {summary['matched']} géocodées "
        f"({summary['coverage_pct']} %), {summary['unmatched']} sans coordonnées."
    )
    typer.echo(f"  sources: {summary['par_source']}")
    typer.echo(f"  précisions: {summary['par_precision']}")
    for p in written:
        typer.echo(f"  {p}")


@app.command("check-updates")
def check_updates(
    manifest: Annotated[Path, typer.Option("--manifest", help="Manifest YAML.")] = DEFAULT_MANIFEST,
) -> None:
    """Vérifie en ligne si les sources du manifest ont changé (checksum distant)."""
    changed = 0
    for entry in list(load_manifest(manifest)) + list(load_referentials(manifest)):
        label = entry.fichier
        try:
            actual = remote_sha256(entry.url)
        except Exception as exc:  # réseau, HTTP
            typer.echo(f"[ERREUR] {label}: {exc}", err=True)
            changed += 1
            continue
        if entry.checksum and actual == entry.checksum:
            typer.echo(f"[OK] {label}")
        else:
            typer.echo(f"[CHANGÉ] {label} — nouveau checksum {actual}")
            if not entry.checksum:
                typer.echo("    (checksum vide dans le manifest)")
            changed += 1
    if changed:
        typer.echo(f"{changed} source(s) modifiée(s) ou en erreur.", err=True)
        raise typer.Exit(code=1)
    typer.echo("Aucune source modifiée.")


@app.command()
def diff(
    old: Annotated[Path, typer.Argument(help="Ancien export (.parquet/.csv/.json).")],
    new: Annotated[Path, typer.Argument(help="Nouvel export (.parquet/.csv/.json).")],
    out_dir: Annotated[
        Path, typer.Option("--out", help="Répertoire de sortie du diff.")
    ] = EXPORT_DIR,
    seuil: Annotated[
        float, typer.Option("--seuil-alerte", help="Seuil d'alerte en % de variation.")
    ] = 20.0,
) -> None:
    """Compare deux snapshots tarifaires et écrit les changements."""
    result = diff_snapshots(_read_frame(old), _read_frame(new), seuil_alerte_pct=seuil)
    typer.echo(result.render())
    written = export_diff(result, out_dir, base_name=f"diff_{old.stem}_vs_{new.stem}")
    for p in written:
        typer.echo(f"  {p}")


@app.command()
def serve(
    host: Annotated[str, typer.Option("--host", help="Adresse d'écoute.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Port d'écoute.")] = 8000,
) -> None:
    """Lance l'API HTTP FastAPI (documentation sur /docs)."""
    import uvicorn

    from peages_france.api import app as api_app

    uvicorn.run(api_app, host=host, port=port)


if __name__ == "__main__":
    app()
