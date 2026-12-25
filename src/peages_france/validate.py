"""Validation automatique des données tarifaires normalisées.

Invariants (voir PLAN.md) :

- schéma : colonnes requises présentes ;
- ``montant_eur`` numérique et >= 0 (0 = liaison gratuite, documentée) ;
- ``classe`` ∈ 1..5 ;
- ``gare_depart`` et ``gare_arrivee`` non vides et distinctes ;
- unicité de ``(operateur, gare_depart, gare_arrivee, classe, date_effet)`` ;
- complétude : chaque couple (départ, arrivée) porte les 5 classes.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import polars as pl

REQUIRED_COLUMNS = (
    "operateur",
    "gare_depart",
    "gare_arrivee",
    "classe",
    "montant_eur",
    "date_effet",
)

KEY_COLUMNS = ("operateur", "gare_depart", "gare_arrivee", "classe", "date_effet")


@dataclass
class CheckResult:
    """Résultat d'un invariant."""

    name: str
    passed: bool
    detail: str = ""
    sample: list[dict] = field(default_factory=list)

    def __str__(self) -> str:
        status = "OK " if self.passed else "KO "
        return f"[{status}] {self.name}" + (f" — {self.detail}" if self.detail else "")


@dataclass
class ValidationReport:
    """Rapport de validation complet."""

    checks: list[CheckResult]
    n_rows: int
    n_gares: int
    n_trajets: int

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def failures(self) -> list[CheckResult]:
        return [c for c in self.checks if not c.passed]

    def render(self) -> str:
        lines = [
            f"lignes={self.n_rows} trajets={self.n_trajets} gares={self.n_gares}",
            *[str(c) for c in self.checks],
            "RÉSULTAT: " + ("VALIDÉ" if self.passed else f"ÉCHEC ({len(self.failures)})"),
        ]
        return "\n".join(lines)


def _sample(df: pl.DataFrame, n: int = 5) -> list[dict]:
    return df.head(n).to_dicts()


def validate_frame(df: pl.DataFrame) -> ValidationReport:
    """Applique les invariants à un DataFrame normalisé."""
    checks: list[CheckResult] = []

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    checks.append(
        CheckResult(
            "colonnes requises",
            not missing,
            f"manquantes: {missing}" if missing else "toutes présentes",
        )
    )
    if missing:
        return ValidationReport(checks, df.height, 0, 0)

    # montant >= 0 et non nul
    bad_montant = df.filter(
        pl.col("montant_eur").is_null()
        | (~pl.col("montant_eur").cast(pl.Float64, strict=False).is_not_nan())
        | (pl.col("montant_eur") < 0)
    )
    checks.append(
        CheckResult(
            "montant_eur >= 0",
            bad_montant.is_empty(),
            f"{bad_montant.height} ligne(s) invalide(s)",
            _sample(bad_montant),
        )
    )

    # classe dans 1..5
    bad_classe = df.filter(~pl.col("classe").is_in([1, 2, 3, 4, 5]))
    checks.append(
        CheckResult(
            "classe ∈ 1..5",
            bad_classe.is_empty(),
            f"{bad_classe.height} ligne(s) invalide(s)",
            _sample(bad_classe),
        )
    )

    # gares non vides et distinctes
    empty = pl.col("gare_depart").is_null() | pl.col("gare_arrivee").is_null()
    blank = (
        (pl.col("gare_depart").cast(pl.Utf8).str.strip_chars() == "")
        | (pl.col("gare_arrivee").cast(pl.Utf8).str.strip_chars() == "")
    )
    bad_gares = df.filter(empty | blank)
    checks.append(
        CheckResult(
            "gares renseignées",
            bad_gares.is_empty(),
            f"{bad_gares.height} ligne(s) invalide(s)",
            _sample(bad_gares),
        )
    )

    self_trips = df.filter(pl.col("gare_depart") == pl.col("gare_arrivee"))
    checks.append(
        CheckResult(
            "gare_depart ≠ gare_arrivee",
            self_trips.is_empty(),
            f"{self_trips.height} auto-paire(s)",
            _sample(self_trips),
        )
    )

    # unicité de la clé
    dups = df.filter(pl.struct(list(KEY_COLUMNS)).is_duplicated())
    checks.append(
        CheckResult(
            "unicité (trajet, classe, date_effet)",
            dups.is_empty(),
            f"{dups.height} doublon(s)",
            _sample(dups),
        )
    )

    # complétude des 5 classes par couple
    pairs = df.group_by(["operateur", "gare_depart", "gare_arrivee", "date_effet"]).agg(
        pl.col("classe").n_unique().alias("n_classes")
    )
    incomplete = pairs.filter(pl.col("n_classes") != 5)
    checks.append(
        CheckResult(
            "5 classes par trajet",
            incomplete.is_empty(),
            f"{incomplete.height} trajet(s) incomplet(s)",
            _sample(incomplete),
        )
    )

    n_gares = (
        pl.concat([df["gare_depart"], df["gare_arrivee"]]).n_unique()
        if df.height
        else 0
    )
    return ValidationReport(
        checks=checks,
        n_rows=df.height,
        n_trajets=pairs.height,
        n_gares=n_gares,
    )
