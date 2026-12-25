"""Helpers partagés par les parsers positionnels PDF."""

from __future__ import annotations


def group_lines(words: list[tuple], gap: float = 4.0) -> dict[int, list[tuple]]:
    """Regroupe les mots ``(x0, y0, x1, y1, word, ...)`` en lignes.

    Cluster par proximité verticale : deux mots appartiennent à la même ligne
    si leur écart vertical est <= ``gap``. Plus robuste qu'un simple arrondi,
    car les étiquettes d'une même ligne peuvent être légèrement décalées en y.
    Renvoie ``{index_ligne: [mots]}`` dans l'ordre de lecture.
    """
    ws = sorted(words, key=lambda w: (w[1], w[0]))
    lines: dict[int, list[tuple]] = {}
    cur: list[tuple] = []
    idx = 0
    last_y: float | None = None
    for w in ws:
        if last_y is not None and w[1] - last_y > gap:
            lines[idx] = cur
            idx += 1
            cur = []
        cur.append(w)
        last_y = w[1]
    if cur:
        lines[idx] = cur
    return lines


def split_columns(words: list[tuple], layout: list[tuple[str, float]]) -> dict[str, list[str]]:
    """Répartit les mots d'une ligne dans les colonnes du layout.

    ``layout`` est une liste de ``(clé, x0_max)`` ; un mot appartient à la
    première colonne dont la borne dépasse sa coordonnée x0.
    """
    cols: dict[str, list[str]] = {key: [] for key, _ in layout}
    for w in sorted(words, key=lambda w: w[0]):
        for key, limit in layout:
            if w[0] < limit:
                cols[key].append(w[4])
                break
    return cols


def first_float(tokens: list[str]) -> float | None:
    """Renvoie le premier token interprétable en float (virgule française)."""
    for tok in tokens:
        norm = tok.replace(",", ".").replace("\u202f", "").replace(" ", "")
        try:
            return float(norm)
        except ValueError:
            continue
    return None


def first_code(tokens: list[str]) -> str | None:
    """Renvoie le premier token entièrement numérique (code gare)."""
    for tok in tokens:
        if tok.isdigit():
            return tok
    return None


def join_words(tokens: list[str]) -> str:
    """Concatène les mots d'une colonne nom avec des espaces."""
    return " ".join(tokens).strip()
