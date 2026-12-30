"""Étape geo : normalisation des gares et géocodage.

Source de coordonnées : « Gares de péage du réseau routier national concédé »
(Ministère de la Transition écologique, data.gouv.fr, ODC-BY, édition 2025).
Les coordonnées Lambert93 (EPSG:2154) sont converties en WGS84 (EPSG:4326).
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import polars as pl

OFFICIAL_SOURCE = "ministere-gares-peage-2025"
OFFICIAL_LICENSE = "ODC-BY 1.0 — Ministère de la Transition écologique"
OSM_SOURCE = "osm-overpass"
OSM_LICENSE = "ODbL 1.0 — © OpenStreetMap contributors"
NOMINATIM_SOURCE = "nominatim-osm"
COMPLEMENTS_DEFAULT_PATH = Path("sources/geo_complements.csv")
_ROAD_LIKE_RE = re.compile(r"^A?\d+[A-Z]?$")
_NON_GARE_RE = re.compile(
    r"^\s*(?:LIMITE\b|Syst[eè]me\s+Ouvert\b|ROCADE\s+EST\b|A\s*\d)", re.I
)


def _is_non_gare(raw: str) -> bool:
    """Marqueurs de grille qui ne sont pas des gares physiques."""
    return _NON_GARE_RE.match(raw) is not None


def strip_accents(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def normalize_name(raw: str) -> str:
    """Clé de comparaison canonique d'un nom de gare.

    Retire parenthèses, codes ``N°nn``, étiquettes autoroute, coupe aux
    séparateurs ``/``, ``,``, ``à`` (noms composés type ``X à Y``), développe
    ``ST``/``STE`` et retire la ponctuation.
    """
    s = raw.upper()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.split(r"\s+/\s+|\s+À\s+|,", s)[0]
    s = re.sub(r"\bN\s*°?\s*[\d.]+\b", " ", s)
    s = re.sub(r"\bA\s*\d+\b", " ", s)
    s = strip_accents(s)
    s = re.sub(r"\bST\b", "SAINT", s)
    s = re.sub(r"\bSTE\b", "SAINTE", s)
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", strip_accents(s).lower()).strip("-")


_QUALIFIER_RE = re.compile(
    r"(?i)\b(entree|sortie|bpv|sens\s*\d+|amont|aval|echangeur|annexe|principale"
    r"|ferme|fermee|ouvert|ouverte|systeme)\b"
)
_PREFIX_RE = re.compile(
    r"(?i)^\s*(?:gare\s+de\s+p[ée]age\s+(?:de\s+|du\s+|d')?"
    r"|p[ée]age\s+(?:de\s+|du\s+|d')?"
    r"|barri[eè]re\s+de\s+p[ée]age\s+(?:de\s+|du\s+|d')?)"
)
_DIR_ABBREV = {"N": "NORD", "S": "SUD", "E": "EST", "O": "OUEST", "W": "OUEST"}


def _clean_qualifiers(s: str) -> str:
    return _QUALIFIER_RE.sub(" ", _PREFIX_RE.sub("", s))


def _official_keys(raw: str) -> set[str]:
    """Clés normalisées d'un nom officiel (avec et sans qualificatifs)."""
    cleaned = _clean_qualifiers(raw)
    return {
        normalize_name(raw),
        normalize_name(cleaned),
        normalize_name(_direction_variant(cleaned)),
    }


def _direction_variant(s: str) -> str:
    """Développe les abréviations directionnelles (``-N``, ``NIMES-O``, ``EST F``…)."""
    out = re.sub(
        r"(?i)(?:-|\s)([NSEO])\b",
        lambda m: " " + _DIR_ABBREV[m.group(1).upper()],
        s,
    )
    return out


# Alias manuels : clé normalisée du nom brut -> noms cibles (officiel/OSM).
# Complète les variantes lexicales que la normalisation ne rapproche pas.
ALIASES: dict[str, tuple[str, ...]] = {
    "AMBOISE CH RENAULT": ("AMBOISE CHATEAU RENAULT",),
    "CHALONS MOURMELON": ("MOURMELON",),
    "CHALONS LA VEUVE": ("LA VEUVE",),
    "GIDY": ("SARAN GIDY",),
    "LA FOLIE B PARIS": ("LA FOLIE BESSIN DOURDAN",),
    "CHARMONT": ("CHARMONT SOUS BARBUISE",),
    "SAINT MARTIN BELLEVUE N": ("SAINT MARTIN DE BELLEVUE",),
    "SAINT MICHEL MAURIENNE BAR": ("SAINT MICHEL BARRIERE",),
    "SAINT MICHEL MAURIENNE ECH": ("SAINT MICHEL ECHANGEUR",),
    "AMBERIEU EN BUGEY": ("AMBERIEU EN BUGUEY",),
    "ANGERS": ("CORZE",),
    "BEAULIEU": ("BEAULIEU SUR LAYON",),
    "CLERMONT": ("CLERMONT BARRIERE",),
    "CRIMOLOIS": ("DIJON CRIMOLOIS",),
    "LE BIGNON": ("BIGNON",),
    "REIMS TAISSY": ("TAISSY",),
    "REIMS TINQUEUX": ("THILLOIS",),
    "SEICHES": ("SEICHES SUR LE LOIR",),
    "TANCARVILLE": ("PONT TANCARVILLE",),
    "BOULAY": ("BOULAY PSB",),
    "VIENNE SUD ENTREE": ("VIENNE",),
    "VIENNE SUD SORTIE": ("VIENNE",),
    "AGEN OUEST": ("AGEN",),
    "DOURDAN": ("DOURDAN SUD",),
    "MEUNG": ("MEUNG SUR LOIRE",),
    "SAINT HILAIRE": ("SAINT HILAIRE LES ANDRESIS",),
    "FONTENAY LOING": ("FONTENAY SUR LOING",),
    "SAVIGNY CLAIRIS": ("SAVIGNY SUR CLAIRIS",),
}


def _candidate_keys(raw: str) -> set[str]:
    """Clés candidates d'un nom brut.

    Inclut le nom principal, le contenu de chaque parenthèse, chaque segment
    séparé par ``/``, ``,`` ou ``à``, le nom sans préfixe « Barrière de », et
    les alias curés (``ALIASES``).
    Ex. ``SAUMUR (VIVY)`` → ``SAUMUR``, ``VIVY`` ; ``LE HAVRE N°5 / A131`` →
    ``LE HAVRE`` ; ``CHAUFOUR … à GAILLON …`` → ``CHAUFOUR``, ``GAILLON``.
    """
    cands: set[str] = set()

    def add(s: str) -> None:
        k = normalize_name(s)
        if len(k) >= 3 and not _ROAD_LIKE_RE.match(k):
            cands.add(k)

    add(raw)
    # variante avec directions développées (NIMES-O -> NIMES OUEST)
    add(_direction_variant(raw))
    # variante en gardant tout le nom (séparateurs / et parenthèses -> espaces)
    add(_direction_variant(re.sub(r"[()]", " ", raw).replace("/", " ")))
    # segments hors parenthèses
    no_paren = re.sub(r"\([^)]*\)", " ", raw)
    for seg in re.split(r"/|,|\s+à\s+|\s+-\s+", no_paren):
        add(seg)
        add(_direction_variant(seg))
    # variante sans qualificatifs (ENTREE/SORTIE/FERME/OUVERT…)
    cleaned = _QUALIFIER_RE.sub(" ", no_paren)
    cleaned = re.sub(r"\s+[OF]\s*$", " ", cleaned)  # suffixe TARARE EST F / ... O
    for seg in re.split(r"/|,|\s+à\s+|\s+-\s+", cleaned):
        add(seg)
        add(_direction_variant(seg))
    # contenu des parenthèses et nom de base + parenthèse (TOURS CENTRE CANDE)
    base = normalize_name(raw)
    for m in re.finditer(r"\(([^)]+)\)", raw):
        inner = re.sub(r"(?i)^\s*p[ée]age\s+(?:de\s+|d')?", "", m.group(1)).strip()
        add(inner)
        if base:
            add(base + " " + inner)
    m2 = re.match(r"(?i)barri[eè]re\s+de\s+(.+)", raw)
    if m2:
        add(m2.group(1))
    for alias in ALIASES.get(normalize_name(raw), ()):
        add(alias)
    if re.match(r"(?i)syst[eè]me\s+ouvert", raw):
        cands.add("SYSTEME OUVERT")
    return cands


@dataclass
class Match:
    key: str
    lat: float
    lon: float
    method: str
    official_name: str
    type_gare: str | None


def load_official(path: str | Path) -> tuple[dict[str, list[dict]], dict[str, list[str]]]:
    """Charge le fichier ministériel et indexe les gares par clé normalisée."""
    df = pl.read_csv(path, separator=";", decimal_comma=True)
    # Conversion Lambert93 -> WGS84
    from pyproj import Transformer

    transformer = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)
    rows: list[dict] = []
    for r in df.iter_rows(named=True):
        lon, lat = transformer.transform(r["x"], r["y"])
        rows.append(
            {
                "nomGare": r["nomGare"],
                "lat": lat,
                "lon": lon,
                "typeGare_lib": r.get("typeGare_lib"),
                "route": r.get("route"),
                "depPr": r.get("depPr"),
            }
        )

    by_key: dict[str, list[dict]] = defaultdict(list)
    keys_by_name: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        for key in _official_keys(r["nomGare"]):
            by_key[key].append(r)
            keys_by_name[r["nomGare"]].append(key)
    return by_key, keys_by_name


def _coords(records: list[dict]) -> tuple[float, float]:
    lat = sum(r["lat"] for r in records) / len(records)
    lon = sum(r["lon"] for r in records) / len(records)
    return lat, lon


def _match_type(records: list[dict]) -> str | None:
    libs = {r.get("typeGare_lib") for r in records}
    if "Pleine voie" in libs:
        return "pleine_voie"
    if "Echangeur" in libs:
        return "diffuseur"
    return None


def match_gare(raw: str, by_key: dict[str, list[dict]]) -> Match | None:
    """Tente de rattacher une gare brute à une gare officielle."""
    if _is_non_gare(raw):
        return None
    cands = _candidate_keys(raw)

    # 1) correspondance exacte
    for c in sorted(cands):
        if c in by_key:
            recs = by_key[c]
            lat, lon = _coords(recs)
            return Match(c, lat, lon, "exact", recs[0]["nomGare"], _match_type(recs))

    # 2) préfixe / inclusion bornée par un espace, ou inclusion de tokens
    best: tuple[float, str] | None = None
    for c in cands:
        ctoks = set(c.split())
        for k in by_key:
            ktoks = set(k.split())
            if len(c) >= 4 and (k.startswith(c + " ") or c.startswith(k + " ")):
                score = min(len(k), len(c)) / max(len(k), len(c))
            elif len(c) >= 4 and ctoks <= ktoks:
                score = len(ctoks & ktoks) / len(ctoks | ktoks) * 0.9
            else:
                continue
            if best is None or score > best[0]:
                best = (score, k)
    if best is not None and best[0] >= 0.7:
        recs = by_key[best[1]]
        lat, lon = _coords(recs)
        return Match(best[1], lat, lon, "prefix", recs[0]["nomGare"], _match_type(recs))

    # 3) similarité floue
    best_f: tuple[float, str] | None = None
    for c in cands:
        for k in by_key:
            ratio = SequenceMatcher(None, c, k).ratio()
            if best_f is None or ratio > best_f[0]:
                best_f = (ratio, k)
    if best_f is not None and best_f[0] >= 0.90:
        recs = by_key[best_f[1]]
        lat, lon = _coords(recs)
        return Match(
            best_f[1], lat, lon, f"fuzzy:{best_f[0]:.2f}", recs[0]["nomGare"], _match_type(recs)
        )
    return None


def build_gares(exports_dir: str | Path = "data/exports") -> pl.DataFrame:
    """Construit la table `gares` unique à partir des exports tarifaires."""
    rows: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for path in sorted(Path(exports_dir).glob("tarifs_*.parquet")):
        df = pl.read_parquet(path)
        if df.height == 0:
            continue
        for op in df["operateur"].unique().to_list():
            sub = df.filter(pl.col("operateur") == op)
            pairs = (
                sub.select(
                    pl.col("gare_depart").alias("nom_brut"),
                    pl.col("code_depart").alias("code"),
                )
                .vstack(
                    sub.select(
                        pl.col("gare_arrivee").alias("nom_brut"),
                        pl.col("code_arrivee").alias("code"),
                    )
                )
                .group_by("nom_brut")
                .agg(pl.col("code").drop_nulls().first().alias("code"))
            )
            for r in pairs.iter_rows(named=True):
                raw = r["nom_brut"]
                if (op, raw) in seen:
                    continue
                seen.add((op, raw))
                rows.append(
                    {
                        "id": f"{op}:{slugify(raw)}",
                        "operateur": op,
                        "nom_brut": raw,
                        "nom_normalise": normalize_name(raw),
                        "code": r["code"],
                    }
                )
    if not rows:
        return pl.DataFrame(
            schema={
                "id": pl.Utf8,
                "operateur": pl.Utf8,
                "nom_brut": pl.Utf8,
                "nom_normalise": pl.Utf8,
                "code": pl.Utf8,
            }
        )
    return pl.DataFrame(
        rows,
        schema={
            "id": pl.Utf8,
            "operateur": pl.Utf8,
            "nom_brut": pl.Utf8,
            "nom_normalise": pl.Utf8,
            "code": pl.Utf8,
        },
        orient="row",
    ).sort(["operateur", "id"])


def geocode_gares(gares: pl.DataFrame, official_path: str | Path) -> tuple[pl.DataFrame, dict]:
    """Ajoute les coordonnées officielles aux gares (quand trouvées)."""
    by_key, _ = load_official(official_path)
    out_rows: list[dict] = []
    for r in gares.iter_rows(named=True):
        m = match_gare(r["nom_brut"], by_key)
        row = dict(r)
        row["lat"] = round(m.lat, 6) if m else None
        row["lon"] = round(m.lon, 6) if m else None
        row["type_gare"] = m.type_gare if m else None
        row["source_geo"] = OFFICIAL_SOURCE if m else None
        row["geo_methode"] = m.method if m else None
        row["geo_nom"] = m.official_name if m else None
        row["geo_precision"] = "gare" if m else None
        out_rows.append(row)
    df = pl.DataFrame(
        out_rows,
        schema={
            "id": pl.Utf8,
            "operateur": pl.Utf8,
            "nom_brut": pl.Utf8,
            "nom_normalise": pl.Utf8,
            "code": pl.Utf8,
            "lat": pl.Float64,
            "lon": pl.Float64,
            "type_gare": pl.Utf8,
            "source_geo": pl.Utf8,
            "geo_methode": pl.Utf8,
            "geo_nom": pl.Utf8,
            "geo_precision": pl.Utf8,
        },
        orient="row",
    )
    return df, summarize_geo(df)


def summarize_geo(df: pl.DataFrame) -> dict:
    matched = df.filter(pl.col("lat").is_not_null()).height
    by_source = (
        df.filter(pl.col("lat").is_not_null())
        .group_by("source_geo")
        .len()
        .to_dicts()
    )
    summary = {
        "total": df.height,
        "matched": matched,
        "unmatched": df.height - matched,
        "coverage_pct": round(100 * matched / df.height, 1) if df.height else 0.0,
        "par_operateur": df.group_by("operateur")
        .agg(
            pl.len().alias("total"),
            pl.col("lat").is_not_null().sum().alias("matched"),
        )
        .sort("operateur")
        .to_dicts(),
        "par_source": {d["source_geo"]: d["len"] for d in by_source},
        "par_precision": (
            {d["geo_precision"]: d["len"] for d in df.filter(pl.col("lat").is_not_null())
             .group_by("geo_precision").len().to_dicts()}
            if "geo_precision" in df.columns
            else {}
        ),
        "source": OFFICIAL_SOURCE,
        "licence": f"{OFFICIAL_LICENSE} ; {OSM_LICENSE}",
    }
    return summary


# --- Source OSM (repli pour les gares non trouvées dans le fichier ministériel) ---

OSM_DEFAULT_PATH = Path("sources/raw/osm_toll_booths_fr.json")
_OSM_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
_OSM_QUERY = """[out:json][timeout:180];
(
  node["barrier"="toll_booth"](41.3,-5.2,51.2,9.7);
  way["barrier"="toll_booth"](41.3,-5.2,51.2,9.7);
);
out center tags;"""


def fetch_osm_toll_booths(dest: str | Path = OSM_DEFAULT_PATH) -> Path:
    """Télécharge les barrières de péage OSM (France métropolitaine) via Overpass."""
    import httpx

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    resp = httpx.post(
        _OSM_OVERPASS_URL,
        data={"data": _OSM_QUERY},
        headers={"User-Agent": "peages-france/0.1 (open data project)"},
        timeout=200.0,
    )
    resp.raise_for_status()
    dest.write_bytes(resp.content)
    return dest


def ensure_osm_cache(
    path: str | Path = OSM_DEFAULT_PATH, *, fetch: bool = True
) -> Path | None:
    """Retourne le cache OSM, en le téléchargeant via Overpass s'il est absent.

    Renvoie ``None`` si le cache est absent et que ``fetch`` est faux ; laisse
    remonter les erreurs réseau pour que l'appelant puisse les signaler.
    """
    p = Path(path)
    if p.exists():
        return p
    if not fetch:
        return None
    return fetch_osm_toll_booths(p)


def _osm_normalize(name: str) -> str:
    return normalize_name(_direction_variant(_clean_qualifiers(name)))


def _osm_operator(operator: str | None) -> str | None:
    o = (operator or "").upper()
    if "APRR" in o:
        return "aprr"
    if "AREA" in o:
        return "area"
    if "ASF" in o or "SUD DE LA FRANCE" in o:
        return "asf"
    if "COFIROUTE" in o or "ARCOUR" in o:
        return "cofiroute"
    if "SAPN" in o:
        return "sapn"
    if "SANEF" in o:
        return "sanef"
    return None


def load_osm(path: str | Path = OSM_DEFAULT_PATH) -> dict[str, list[dict]]:
    """Indexe les barrières OSM par nom normalisé."""
    import json

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    records: dict[str, list[dict]] = defaultdict(list)
    for e in data.get("elements", []):
        tags = e.get("tags", {})
        name = tags.get("name")
        if not name:
            continue
        if e.get("type") == "node":
            lat, lon = e.get("lat"), e.get("lon")
        else:
            c = e.get("center") or {}
            lat, lon = c.get("lat"), c.get("lon")
        if lat is None or lon is None:
            continue
        key = _osm_normalize(name)
        if not key:
            continue
        records[key].append(
            {"name": name, "operator": _osm_operator(tags.get("operator")), "lat": lat, "lon": lon}
        )
    return records


def _coords_records(recs: list[dict]) -> tuple[float, float]:
    lat = sum(r["lat"] for r in recs) / len(recs)
    lon = sum(r["lon"] for r in recs) / len(recs)
    return lat, lon


def match_osm(raw: str, operateur: str, records: dict[str, list[dict]]) -> dict | None:
    """Rattache une gare brute à une barrière OSM (priorité même opérateur)."""
    if _is_non_gare(raw):
        return None
    cands = _candidate_keys(raw)

    def same_op(recs: list[dict]) -> list[dict]:
        return [r for r in recs if r["operator"] in (operateur, None)]

    # 1) exact, même opérateur
    for c in sorted(cands, key=len, reverse=True):
        recs = same_op(records.get(c, []))
        if recs:
            return _osm_match(c, recs, "osm-exact")
    # 2) préfixe, même opérateur
    best: tuple[float, str, list[dict]] | None = None
    for c in cands:
        if len(c) < 4:
            continue
        for k, recs in records.items():
            recs_op = same_op(recs)
            if not recs_op:
                continue
            if k.startswith(c + " ") or c.startswith(k + " "):
                score = min(len(k), len(c)) / max(len(k), len(c))
                if score >= 0.7 and (best is None or score > best[0]):
                    best = (score, k, recs_op)
    if best is not None:
        return _osm_match(best[1], best[2], "osm-prefix")
    # 3) inclusion de tokens (le candidat est un sous-ensemble de la clé OSM)
    best_tok: tuple[float, str, list[dict]] | None = None
    for c in cands:
        ctoks = set(c.split())
        if len(ctoks) < 1 or len(c) < 4:
            continue
        for k, recs in records.items():
            recs_op = same_op(recs)
            if not recs_op:
                continue
            ktoks = set(k.split())
            if ctoks <= ktoks:
                score = len(ctoks & ktoks) / len(ctoks | ktoks)
                if best_tok is None or score > best_tok[0]:
                    best_tok = (score, k, recs_op)
    if best_tok is not None and best_tok[0] >= 0.5:
        return _osm_match(best_tok[1], best_tok[2], "osm-token")
    # 4) flou, même opérateur
    best_f: tuple[float, str, list[dict]] | None = None
    for c in cands:
        for k, recs in records.items():
            recs_op = same_op(recs)
            if not recs_op:
                continue
            ratio = SequenceMatcher(None, c, k).ratio()
            if best_f is None or ratio > best_f[0]:
                best_f = (ratio, k, recs_op)
    if best_f is not None and best_f[0] >= 0.85:
        return _osm_match(best_f[1], best_f[2], f"osm-fuzzy:{best_f[0]:.2f}")
    # 5) exact global (opérateur OSM inconnu ou différent : même lieu)
    for c in sorted(cands, key=len, reverse=True):
        recs = records.get(c, [])
        if recs:
            return _osm_match(c, recs, "osm-exact-global")
    return None


def _osm_match(key: str, recs: list[dict], method: str) -> dict:
    lat, lon = _coords_records(recs)
    return {"key": key, "lat": lat, "lon": lon, "method": method, "name": recs[0]["name"]}


def geocode_osm_fallback(
    gares: pl.DataFrame, osm_path: str | Path = OSM_DEFAULT_PATH
) -> pl.DataFrame:
    """Complète lat/lon des gares non géocodées avec les barrières OSM."""
    p = Path(osm_path)
    if not p.exists():
        return gares
    records = load_osm(p)
    out_rows: list[dict] = []
    for r in gares.iter_rows(named=True):
        row = dict(r)
        if row["lat"] is None:
            m = match_osm(row["nom_brut"], row["operateur"], records)
            if m:
                row["lat"] = round(m["lat"], 6)
                row["lon"] = round(m["lon"], 6)
                row["source_geo"] = "osm-overpass"
                row["geo_methode"] = m["method"]
                row["geo_nom"] = m["name"]
                row["geo_precision"] = "gare"
        out_rows.append(row)
    schema = {
        "id": pl.Utf8,
        "operateur": pl.Utf8,
        "nom_brut": pl.Utf8,
        "nom_normalise": pl.Utf8,
        "code": pl.Utf8,
        "lat": pl.Float64,
        "lon": pl.Float64,
        "type_gare": pl.Utf8,
        "source_geo": pl.Utf8,
        "geo_methode": pl.Utf8,
        "geo_nom": pl.Utf8,
        "geo_precision": pl.Utf8,
    }
    return pl.DataFrame(out_rows, schema=schema, orient="row")


def load_complements(path: str | Path = COMPLEMENTS_DEFAULT_PATH) -> list[dict]:
    """Charge la table de compléments géographiques (communes/lieu-dit)."""
    p = Path(path)
    if not p.exists():
        return []
    df = pl.read_csv(p)
    return df.to_dicts()


def geocode_complements(
    gares: pl.DataFrame, path: str | Path = COMPLEMENTS_DEFAULT_PATH
) -> pl.DataFrame:
    """Complète les coordonnées manquantes par des points de commune (approx.)."""
    comps = load_complements(path)
    if not comps:
        return gares
    use_raw = "nom_brut" in comps[0]
    by_key: dict[str, dict] = {}
    for c in comps:
        key = str(c["nom_brut"]) if use_raw else str(c["nom_normalise"])
        if key:
            by_key[key] = c

    out_rows: list[dict] = []
    for r in gares.iter_rows(named=True):
        row = dict(r)
        raw_key = row.get("nom_brut") or ""
        norm_key = row.get("nom_normalise") or ""
        key = raw_key if use_raw else norm_key
        c = by_key.get(key)
        force = str(c.get("prioritaire", "non")).lower() in ("oui", "true", "1") if c else False
        if c and (row.get("lat") is None or force):
            row["lat"] = round(float(c["lat"]), 6)
            row["lon"] = round(float(c["lon"]), 6)
            row["source_geo"] = str(c.get("source_geo") or NOMINATIM_SOURCE)
            row["geo_methode"] = str(c.get("methode") or "approx-commune")
            row["geo_nom"] = norm_key
            row["geo_precision"] = str(c.get("precision") or "commune")
        out_rows.append(row)
    schema = {
        "id": pl.Utf8,
        "operateur": pl.Utf8,
        "nom_brut": pl.Utf8,
        "nom_normalise": pl.Utf8,
        "code": pl.Utf8,
        "lat": pl.Float64,
        "lon": pl.Float64,
        "type_gare": pl.Utf8,
        "source_geo": pl.Utf8,
        "geo_methode": pl.Utf8,
        "geo_nom": pl.Utf8,
        "geo_precision": pl.Utf8,
    }
    return pl.DataFrame(out_rows, schema=schema, orient="row")


def export_gares(df: pl.DataFrame, out_dir: str | Path, base_name: str = "gares") -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for ext, writer in (
        (".parquet", lambda p: df.write_parquet(p)),
        (".csv", lambda p: df.write_csv(p)),
        (".json", lambda p: df.write_ndjson(p)),
    ):
        p = out_dir / f"{base_name}{ext}"
        writer(p)
        written.append(p)
    return written
