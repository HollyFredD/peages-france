"""Parser SANEF / SAPN (grilles demi-matrice triangulaires, PDF texte natif).

Structure :
- 1 page par classe (pages 1..5 = classes 1..5) ;
- plusieurs sous-tableaux (un par réseau) par page, chacun introduit par une
  ligne contenant ``AUTOROUTE(S)`` (parfois suivie de la 1re gare) ;
- chaque sous-tableau est une demi-matrice triangulaire symétrique : la ligne
  de la gare ``k`` porte les prix vers les gares ``0..k-1``, disposés en
  colonnes régulières, puis le nom de la gare ``k``.

Spécificités :
- les cellules à prix nul (liaisons gratuites) sont omises, et parfois une
  colonne entière n'est jamais imprimée : la grille est donc reconstruite par
  sous-tableau sous forme de progression arithmétique (x0 + i·pas), et chaque
  prix est rattaché à la colonne la plus proche ;
- le nom d'une gare peut se replier sur la ligne suivante (parenthèse) ;
- des gares isolées (0 prix affiché) restent des gares de la séquence ;
- des étiquettes d'autoroute (``A16``, ``A26 NORD``…) à droite sont coupées ;
- des barrières à système ouvert (prix forfaitaire) sont ignorées.

Les prix utilisent la virgule décimale.
"""

from __future__ import annotations

import re
import statistics
from datetime import date

import pymupdf

from peages_france.parse.common import group_lines
from peages_france.schema.models import ClasseVehicule, OperateurId, Tarif

_PRICE_RE = re.compile(r"^\d+,\d+$")
_CLASS_RE = re.compile(r"CLASSE\s+([1-5])")
_ROAD_RE = re.compile(r"^A\d+$")
_ROAD_GAP = 25.0  # blanc au-delà duquel une étiquette A### est détachée du nom
_CLUSTER_GAP = 7.0  # écart max au sein d'une même colonne de prix


def _is_price(tok: str) -> bool:
    return _PRICE_RE.match(tok) is not None


def _split_name(toks: list[str], xs: list[float]) -> list[str]:
    """Retire l'éventuelle étiquette d'autoroute détachée en fin de ligne.

    On ne coupe jamais sur ``NORD``/``SUD`` seul (présents dans des noms de
    gares comme ``SAINT-QUENTIN NORD``) ; seulement sur un ``A\\d+`` nu
    détaché par un blanc > _ROAD_GAP. Les étiquettes entre parenthèses ou
    précédées de ``/`` ``à`` restent dans le nom.
    """
    for i in range(1, len(toks)):
        if (
            xs[i] - xs[i - 1] > _ROAD_GAP
            and _ROAD_RE.match(toks[i])
            and toks[i - 1] not in ("/", "(", "à")
        ):
            return toks[:i]
    return list(toks)


def _build_grid(xs: list[float]) -> tuple[float, float, int]:
    """Reconstruit la grille de colonnes d'un sous-tableau.

    Renvoie ``(x0, pas, nb_colonnes)``. Les centres de colonnes sont d'abord
    regroupés (écart <= _CLUSTER_GAP), puis le pas est la médiane des écarts
    entre centres consécutifs. Les colonnes manquantes (jamais imprimées)
    sont ainsi comblées par la progression arithmétique.
    """
    vals = sorted(xs)
    clusters: list[list[float]] = []
    for v in vals:
        if clusters and v - clusters[-1][-1] <= _CLUSTER_GAP:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    centers = [sum(c) / len(c) for c in clusters]
    if len(centers) < 2:
        return (centers[0] if centers else 0.0), 1.0, len(centers)
    diffs = [b - a for a, b in zip(centers, centers[1:], strict=False) if b - a > _CLUSTER_GAP]
    step = statistics.median(diffs) if diffs else 1.0
    last = round((centers[-1] - centers[0]) / step)
    return centers[0], step, last + 1


def _column_of(grid: tuple[float, float, int], x: float) -> int | None:
    x0, step, ncols = grid
    j = round((x - x0) / step)
    if j < 0 or j >= ncols:
        return None
    if abs(x - (x0 + j * step)) > step * 0.4:
        return None
    return j


def _make(
    operateur: OperateurId,
    depart: str,
    arrivee: str,
    montant: float,
    classe: ClasseVehicule,
    date_effet: date,
    source_id: str | None,
) -> Tarif:
    return Tarif(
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


def parse_pdf(
    path: str,
    operateur: OperateurId,
    date_effet: date,
    source_id: str | None = None,
) -> list[Tarif]:
    """Parse une grille SANEF/SAPN et renvoie les tarifs normalisés."""
    doc = pymupdf.open(path)
    tarifs: list[Tarif] = []
    n_barrieres = 0
    n_anomalies = 0

    for page in doc:
        text = page.get_text()
        m = _CLASS_RE.search(text)
        if not m:
            continue  # page de garde
        classe = ClasseVehicule(int(m.group(1)))

        # 1) Classifie les lignes de la page.
        raw: list[tuple[str, object]] = []
        for _key in sorted(group_lines(page.get_text("words"))):
            words = sorted(
                group_lines(page.get_text("words"))[_key], key=lambda w: w[0]
            )
            toks = [w[4] for w in words]
            xs = [w[0] for w in words]

            if not toks or "TARIFS" in toks or "CLASSE" in toks:
                raw.append(("header", None))
            elif len(toks) == 1 and toks[0].isdigit():
                raw.append(("header", None))  # numéro de classe isolé
            elif _is_price(toks[0]):
                prices: list[tuple[float, float]] = []
                k = 0
                while k < len(toks) and _is_price(toks[k]):
                    prices.append((xs[k], float(toks[k].replace(",", "."))))
                    k += 1
                name = " ".join(_split_name(toks[k:], xs[k:])).strip()
                raw.append(("matrix", (prices, name)))
            elif any(t.startswith("AUTOROUTE") for t in toks):
                idx = min(i for i, t in enumerate(toks) if t.startswith("AUTOROUTE"))
                first = " ".join(toks[:idx]).strip()
                raw.append(("segment", first))
            elif any(_is_price(t) for t in toks):
                raw.append(("barrier", None))
            else:
                name = " ".join(_split_name(toks, xs)).strip()
                raw.append(("station", name))

        # 2) Fusionne les noms repliés (ligne parenthèse) dans la ligne matrice précédente.
        items: list[tuple[str, object]] = []
        for kind, payload in raw:
            if (
                kind == "station"
                and isinstance(payload, str)
                and payload.startswith("(")
                and items
                and items[-1][0] == "matrix"
            ):
                prev_prices, prev_name = items[-1][1]  # type: ignore[misc]
                items[-1] = ("matrix", (prev_prices, (prev_name + " " + payload).strip()))
            else:
                items.append((kind, payload))

        # 3) Découpe en segments (sous-tableaux) sur les lignes AUTOROUTE(S).
        segments: list[tuple[str, list[tuple[str, object]]]] = []
        cur_first = ""
        cur: list[tuple[str, object]] = []
        for kind, payload in items:
            if kind == "segment":
                if cur or cur_first:
                    segments.append((cur_first, cur))
                cur_first = payload if isinstance(payload, str) else ""
                cur = []
            else:
                cur.append((kind, payload))
        if cur or cur_first:
            segments.append((cur_first, cur))

        # 4) Traite chaque sous-tableau avec sa propre grille de colonnes.
        for first, seg in segments:
            price_xs = [
                x
                for kind, payload in seg
                if kind == "matrix"
                for x, _m in payload[0]  # type: ignore[index]
            ]
            grid = None
            if price_xs:
                grid = _build_grid(price_xs)

            gares: list[str] = [first] if first else []
            for kind, payload in seg:
                if kind in ("header", "segment"):
                    continue
                if kind == "barrier":
                    n_barrieres += 1
                    continue
                if kind == "station":
                    if payload:
                        gares.append(payload)  # type: ignore[arg-type]
                    continue
                if kind == "matrix":
                    prices, name = payload  # type: ignore[misc]
                    if not name:
                        n_anomalies += 1
                        continue
                    gares.append(name)
                    k = len(gares) - 1
                    for x0, montant in prices:
                        j = _column_of(grid, x0) if grid else None
                        if j is None or j >= k:
                            n_anomalies += 1
                            continue
                        tarifs.append(
                            _make(
                                operateur,
                                gares[k],
                                gares[j],
                                montant,
                                classe,
                                date_effet,
                                source_id,
                            )
                        )
                        tarifs.append(
                            _make(
                                operateur,
                                gares[j],
                                gares[k],
                                montant,
                                classe,
                                date_effet,
                                source_id,
                            )
                        )

    doc.close()
    if n_barrieres:
        print(f"[{operateur.value}] {n_barrieres} barrière(s) à système ouvert ignorée(s).")
    if n_anomalies:
        print(f"[{operateur.value}] {n_anomalies} cellule(s) anormale(s) ignorée(s).")
    return tarifs
