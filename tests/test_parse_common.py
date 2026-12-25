"""Tests des helpers de parsing positionnel."""

from __future__ import annotations

from peages_france.parse import common
from peages_france.parse.sanef import _build_grid, _column_of, _split_name


def test_group_lines_cluster_par_gap():
    words = [
        (0, 10.0, 5, 10, "a", 0, 0, 0),
        (10, 10.8, 15, 10, "b", 0, 0, 1),  # même ligne malgré l'écart 0.8
        (0, 20.0, 5, 20, "c", 0, 0, 0),
    ]
    lines = common.group_lines(words)
    assert [len(v) for v in lines.values()] == [2, 1]


def test_split_columns():
    layout = [("a", 10.0), ("b", 20.0), ("c", float("inf"))]
    words = [(1, 0, 0, 0, "x", 0, 0, 0), (12, 0, 0, 0, "y", 0, 0, 0), (25, 0, 0, 0, "z", 0, 0, 0)]
    cols = common.split_columns(words, layout)
    assert cols == {"a": ["x"], "b": ["y"], "c": ["z"]}


def test_first_float_virgule():
    assert common.first_float(["12,50", "€"]) == 12.5
    assert common.first_float(["abc"]) is None


def test_first_code():
    assert common.first_code(["3007"]) == "3007"
    assert common.first_code(["A11"]) is None


def test_split_name_ne_coupe_pas_sur_nord():
    # « SAINT-QUENTIN NORD » : NORD fait partie du nom (pas d'étiquette A###)
    toks = ["SAINT-QUENTIN", "NORD", "N°10"]
    xs = [145.0, 178.0, 191.0]
    assert _split_name(toks, xs) == toks


def test_split_name_coupe_etiquette_autoroute():
    toks = ["SAINT-QUENTIN", "N°10", "A26", "NORD"]
    xs = [145.0, 178.0, 300.0, 315.0]
    assert _split_name(toks, xs) == ["SAINT-QUENTIN", "N°10"]


def test_split_name_garde_parenthèse():
    toks = ["LA", "RIVIÈRE", "(A29)", "A29", "SUD"]
    xs = [10.0, 20.0, 40.0, 120.0, 135.0]
    assert _split_name(toks, xs) == ["LA", "RIVIÈRE", "(A29)"]


def test_build_grid_comble_colonne_manquante():
    # colonnes à 4, 25, 45, 66, 108, 128, 169 : la colonne ~87 manque
    xs = [4.0, 25.0, 45.0, 66.0, 108.0, 128.0, 169.0]
    grid = _build_grid(xs)
    assert _column_of(grid, 4.0) == 0
    assert _column_of(grid, 66.0) == 3
    assert _column_of(grid, 108.0) == 5
    assert _column_of(grid, 169.0) == 8
    assert _column_of(grid, 148.0) == 7


def test_column_of_hors_grille():
    grid = _build_grid([4.0, 25.0, 45.0])
    assert _column_of(grid, 200.0) is None
