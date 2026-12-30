"""Exports Parquet -> web/data.json (gares fusionnées, tarifs en centimes)."""

import json
import re
from pathlib import Path

import polars as pl

from peages_france.geo import _is_non_gare, slugify

ALIASES = {"la-folie-b-paris": "paris-la-folie-bessin", "bignon": "le-bignon",
           "barriere-de-montreuil-aux-lions": "montreuil-aux-lions"}


def gate_id(raw: str) -> str:
    s = re.sub(r"-n-?\d+(-\d+)?$", "", slugify(raw))
    return ALIASES.get(s, s)


def main() -> None:
    exports = Path("data/exports")
    tarifs = pl.concat(
        [pl.read_parquet(p) for p in sorted(exports.glob("tarifs_*.parquet"))],
        how="diagonal_relaxed",
    )
    gates: dict[str, dict] = {}
    # Ordre déterministe (l'ordre de `to_dicts()` dépend des group_by Polars).
    gares_rows = sorted(
        pl.read_parquet(exports / "gares.parquet").to_dicts(),
        key=lambda r: (r["operateur"], r["nom_brut"]),
    )
    for r in gares_rows:
        if _is_non_gare(r["nom_brut"]):
            continue
        g = gates.setdefault(gate_id(r["nom_brut"]), {
            "n": re.sub(r"\s*N\s*°\s*[\d.]+", "", r["nom_brut"]), "ops": set()})
        g["ops"].add(r["operateur"])
        if slugify(r["nom_brut"]) == gate_id(r["nom_brut"]):  # nom canonique, pas un alias
            g["n"] = re.sub(r"\s*N\s*°\s*[\d.]+", "", r["nom_brut"])
        if r["lat"] is not None and "ll" not in g:
            g["ll"] = [round(r["lat"], 5), round(r["lon"], 5)]
            g["t"] = r["type_gare"]
            g["approx"] = r["geo_precision"] != "gare"

    ids = sorted(gates)
    index = {s: i for i, s in enumerate(ids)}
    fares: dict[tuple[int, int], list] = {}
    kms: dict[tuple[int, int], float] = {}  # distance tarifaire (APRR, AREA)
    for r in tarifs.to_dicts():
        a, b = index.get(gate_id(r["gare_depart"])), index.get(gate_id(r["gare_arrivee"]))
        if a is None or b is None or a == b:
            continue
        cents = fares.setdefault((a, b), [None] * 5)
        if r.get("distance_km"):
            kms[a, b] = r["distance_km"]
        c, v = r["classe"] - 1, round(r["montant_eur"] * 100)
        # Doublon entre grilles : on garde le plus élevé (jamais sous-estimer).
        cents[c] = v if cents[c] is None else max(cents[c], v)

    # Prix officiels absents des grilles détaillées.
    for line in Path("sources/tarifs_complements.csv").read_text().splitlines()[1:]:
        a, b, *prix = line.split(",")[:7]
        fares[index[a], index[b]] = fares[index[b], index[a]] = [round(float(x) * 100) for x in prix]

    rows = [[a, b, *p, *([kms[a, b]] if (a, b) in kms else [])] for (a, b), p in sorted(fares.items())
            if not (a > b and fares.get((b, a)) == p)]
    links = []
    for line in Path("sources/liaisons_libres.csv").read_text().splitlines()[1:]:
        a, b, _ = line.split(",")
        links.append([index[a], index[b]])  # KeyError = nom de gare inconnu

    out = {
        "dates": dict(sorted(set(zip(tarifs["operateur"], map(str, tarifs["date_effet"]))))),
        "gates": [[s, g["n"], *g.get("ll", [None, None]), sorted(g["ops"]),
                   g.get("t"), int(g.get("approx", False))] for s, g in sorted(gates.items())],
        "fares": rows,
        "links": links,
    }
    Path("web/data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"web/data.json : {len(ids)} gares, {len(rows)} tarifs")


if __name__ == "__main__":
    main()
