# Inventaire des sources — tarifs de péage

Phase 0. État : 2026-12-25.

## Synthèse par opérateur

| Opérateur | Page racine | Format | Structure | Date d'effet | Classes |
|---|---|---|---|---|---|
| APRR | voyage.aprr.fr/tarifs-de-peage | PDF | matrice entrée→sortie, 1 ligne = 1 trajet | 1er fév 2026 | 1–5 |
| AREA | voyage.aprr.fr/tarifs-de-peage | PDF | matrice, + code gare (ex 3007) | 1er fév 2026 | 1–5 |
| COFIROUTE | vinci-autoroutes.com | PDF + .txt | 1 ligne = 1 trajet, autoroute n° + gare | 1er fév 2026 | 1–5 |
| ASF / VINCI | vinci-autoroutes.com | PDF (1 par classe) | grille intersection, par classe | **1er juin 2026** | 1–5 |
| SANEF | autoroutes.sanef.com/grilles | PDF | matrice triangulaire (demi-matrice) | 1er fév 2026 | 1–5 |
| SAPN | autoroutes.sanef.com/grilles | PDF | matrice triangulaire | 1er fév 2026 | 1–5 |

## Détail des URLs

### APRR + AREA (groupe APRR, même page)

Page racine : `https://voyage.aprr.fr/tarifs-de-peage`

Fichiers directs :
- `https://voyage.aprr.fr/sites/default/files/2026-02/TARIFS_APRR.pdf`
- `https://voyage.aprr.fr/sites/default/files/2026-02/TARIFS_AREA.pdf`
- `https://voyage.aprr.fr/sites/default/files/2026-02/2026-%20Syst%C3%A8mes%20Ouverts%20APRR-AREA.pdf` (systèmes ouverts)
- `https://voyage.aprr.fr/sites/default/files/2026-02/TARIFS_TML.pdf` (tunnel Maurice-Lemaire)
- `https://voyage.aprr.fr/sites/default/files/2026-01/TARIFS_INTERNES_APRR.pdf` (tarifs internes, réseau APRR)

Structure (TARIFS_APRR.pdf) : 1 ligne par trajet. Colonnes : gare d'entrée, gare de sortie, distance tarifaire (km), classe 1, 2, 3, 4, 5. Montants en € TTC. AREA ajoute un code gare numérique (ex `3007 AIGUEBELETTE`).

### COFIROUTE (VINCI Autoroutes)

Page racine : `https://vinci-autoroutes.com/fr/conseils/autoroute-mode-demploi/tarifs-peage-vinci-autoroutes/`

Fichier direct :
- `https://public-content.vinci-autoroutes.com/PDF/Tarifs-peage-Cofiroute/Cofiroute-Guide-tarifaire-2026.pdf`

Structure : 1 ligne par trajet. Colonnes : autoroute n°, gare d'entrée, autoroute n°, gare de sortie, classe 1–5. Plus un fichier `.txt` des tarifs internes (Cofiroute / Arcour) accessible depuis la page. Couvre aussi Arcour (A10/A11/A71/A81) et A86 Duplex (date d'effet distincte : 1er janvier).

### ASF (VINCI Autoroutes)

Page racine : `https://vinci-autoroutes.com/fr/conseils/autoroute-mode-demploi/tarifs-peage-vinci-autoroutes/`

Fichiers directs :
- Grille par classe (5 fichiers) + guide tarifaire
- `https://public-content.vinci-autoroutes.com/PDF/Tarifs-peage-asf/ASF-Guide-tarifaire-2026-maj062026.pdf`

Structure : grille par classe — matrice d'intersection ligne/colonne d'échangeurs, 1 PDF par classe. Le prix se lit à l'intersection. Date d'effet distincte : **1er juin 2026** (mise à jour `maj062026`).

### SANEF + SAPN

Page racine : `https://www.autoroutes.sanef.com/fr/grilles-tarifs-de-peage`

Fichiers directs :
- `https://autoroutes.sanef.com/sites/default/files/2026-01/2026_02-Grille-Sanef.pdf`
- `https://autoroutes.sanef.com/sites/default/files/2026-01/2026_02-Grille-SAPN.pdf`
- `https://autoroutes.sanef.com/sites/default/files/2026-02/grille-modulee-01022026.pdf` (modulation de tarifs)

Structure : **demi-matrice triangulaire** — chaque gare listée en ligne, valeurs empilées pour chaque gare précédente. Plusieurs réseaux/sous-tableaux dans un même PDF (A16, A1, A4, A26, A13, A14, A29…). La page affiche « CLASSE 1 » : vérifier si les classes 2–5 figurent dans le même document ou séparément.

## Sources officielles transverses

- **Arrêtés Légifrance** : fixent les hausses annuelles et les rapports classe 2/3/4/5 ÷ classe 1. Pas de matrice complète, mais référence de contrôle.
  - APRR/AREA : `https://www.legifrance.gouv.fr/loda/id/JORFTEXT000053417671`
  - COFIROUTE : `https://www.legifrance.gouv.fr/loda/id/JORFTEXT000053423255`
  - ASF : `https://www.legifrance.gouv.fr/loda/id/JORFTEXT000053417660`
  - SANEF/SAPN : `https://www.legifrance.gouv.fr/loda/id/JORFTEXT000053417647`
- **data.gouv.fr** : jeu existant « Tarifs autoroutes APRR » (Licence Ouverte 2.0), extrait des PDF APRR. Référence de contrôle et/ou de diffusion croisée.
  - `https://www.data.gouv.fr/datasets/tarifs-autoroutes-aprr`
- **Fichier des gares de péage** (ministère / Direction des mobilités routières) : liste des gares avec coordonnées. À localiser précisément — sert pour l'étape `geo` (jointure gares ↔ coordonnées). Référencé par les agrégateurs (carbu.fr).

## Points d'attention (impact parsing / schéma)

1. **Dates d'effet hétérogènes** : 1er février pour la plupart, 1er juin pour ASF, 1er janvier pour A86 Duplex. Le champ `date_effet` est donc par opérateur, pas global.
2. **Formats de matrice différents** : pleine matrice (APRR/AREA/Cofiroute), grille intersection par classe (ASF), demi-matrice triangulaire (SANEF/SAPN). Trois parsers distincts minimum.
3. **Codes gare** : AREA fournit un code numérique ; SANEF/SAPN numérote (`N°28`…). APRR/Cofiroute/ASF n'ont que le nom. Prévoir identifiant gare stable par opérateur + nom.
4. **Systèmes ouverts / barrières pleine voie** : tarifs forfaitaires hors matrice (APRR/AREA, et barrières des autres réseaux). À traiter comme entité distincte (pas de couple entrée/sortie).
5. **Cas particuliers** : tunnel Maurice-Lemaire (APRR), A86 Duplex (Cofiroute), A14 (SAPN, tarif réduit horodaté), modulation de tarifs (SANEF). Risque de cas non conformes au schéma matrice.
6. **Distance tarifaire** : présente chez APRR/AREA, pas partout. Champ optionnel.
7. **Montants** : format français `58,20 €` / `0,80 €`. Les PDF SANEF/SAPN semblent en valeur sans symbole (`1,1`, `2,2`).

## Concurrents / références (pas des sources)

- carbu.fr (agrégateur, cite ses sources)
- francepeages.com
- webzine.voyage

À ne pas scraper : données de seconde main. Utiles seulement pour recouper.

## Validation pilote APRR (25/12/2026)

PDF `TARIFS_APRR.pdf` (1,66 Mo, 300 pages) téléchargé et testé.

- **Extraction texte : OK**, pas d'OCR nécessaire (PyMuPDF `get_text`). Couche texte native.
- **Structure** : 1 ligne = 1 trajet, 8 champs séparés par saut de ligne. Entrée répétée sur chaque ligne. Noms multi-mots sur une seule ligne (cellule).
- **Géométrie des colonnes** (coordonnées x, page 1) :

| Colonne | x0 (approx) | Alignement |
|---|---|---|
| Gare d'entrée | < 150 | gauche |
| Gare de sortie | 150–260 | gauche |
| Distance tarifaire | 260–300 | droite |
| Classe 1 | 300–340 | droite |
| Classe 2 | 340–380 | droite |
| Classe 3 | 380–420 | droite |
| Classe 4 | 420–460 | droite |
| Classe 5 | > 460 | droite |

- Montants en `€`, séparés en deux mots (nombre + `€`) → parser = reconstruire les lignes par position y, les colonnes par position x. Fiables, colonnes bien séparées.

## Étape geo (25/12/2026)

Table `gares` normalisée construite depuis les exports : 815 gares uniques
(`id = operateur:slug(nom)`), champs `nom_brut`, `nom_normalise`, `code`,
`lat`, `lon`, `type_gare`, `source_geo`, `geo_methode`, `geo_nom`, `geo_precision`.

Géocodage en cascade :

1. **Référentiel ministériel** « Gares de péage du réseau routier national
   concédé » (édition 2025, ODC-BY 1.0, data.gouv.fr), Lambert93 → WGS84
   (pyproj), fichier verrouillé dans le manifest (section `referentiels`).
2. **OSM** (Overpass, barrières `barrier=toll_booth`, ODbL, attribution
   « © OpenStreetMap contributors »), cache `sources/raw/osm_toll_booths_fr.json`,
   exploité via `peages geo` (repli pour les noms non trouvés au ministère).
3. **Compléments** `sources/geo_complements.csv` : coordonnées de commune ou
   lieu-dit (Nominatim/OSM, ODbL) pour les derniers noms sans barrière
   identifiée, avec `geo_precision = commune` (distinct de `gare`).

Résultat : **803 / 815 gares géocodées (98,5 %)** — 765 précision `gare`
(688 ministère + 77 OSM), 38 précision `commune` (compléments). Les 12 restantes
sont des marqueurs de grille non physiques, laissés sans coordonnées :
`Système Ouvert` (APRR, AREA), `A68/A680`, `A8: AIX-EN-PROVENCE`,
`A9: ESPAGNE`, `ROCADE EST` et 6 lignes `LIMITE …` (ASF).

| Opérateur | Gares | Géocodées |
|---|---|---|
| APRR | 177 | 176 |
| AREA | 51 | 50 |
| COFIROUTE | 252 | 252 |
| ASF | 214 | 204 |
| SANEF | 93 | 93 |
| SAPN | 28 | 28 |

Couverture : `data/exports/gares.{parquet,csv,json}` + `gares_geo_summary.json`.
Attribution à conserver dans toute réutilisation : ministère de la Transition
écologique (ODC-BY 1.0) et © OpenStreetMap contributors (ODbL 1.0).

## Phase 4 — API + loader (25/12/2026)

- `storage.py` : lecture Polars des exports Parquet (`PEAGES_DATA_DIR`, défaut `data/exports`), résolution des noms de gares (brut ou normalisé), requêtes filtrées.
- `api.py` : FastAPI `/version`, `/operateurs`, `/gares`, `/tarifs`, documentation `/docs` ; `peages serve`.
- Loader package : `peages.get_tarif`, `get_tarifs`, `get_gares`, `list_operateurs`, `get_version`.
- Tests `tests/test_api.py` (TestClient + loader) : 46 tests passent.

## Phase 5 — pérennité (25/12/2026)

- `diff.py` : comparaison de deux snapshots (`statut` added/removed/changed/unchanged, `delta`, `delta_pct`, alertes au-delà d'un seuil, défaut 20 %) ; export Parquet/CSV via `peages diff`.
- `peages check-updates` / `make check-updates` : recalcule le SHA-256 distant des sources et référentiels du manifest et signale tout changement (vérifié : toutes les sources OK).
- Procédure de mise à jour annuelle documentée dans le README.
- Tests : 51 tests passent (dont `tests/test_diff.py`).

## Reste à faire (hors périmètre actuel)

- Publication PyPI du paquet et embarquement éventuel des Parquet dans le wheel.
- Les 12 gares sans coordonnées sont des marqueurs de grille non physiques
  (`Système Ouvert`, `LIMITE …`, codes autoroutes) ; aucune gare physique ne
  reste à rattacher (803/815 géocodées, 98,5 %).
- Parsers des tarifs hors matrice (barrières à système ouvert, A86 Duplex, TML) si nécessaire.
- Normalisation fine des noms de gares (codes opérateurs dans certains exports).

## État d'implémentation (25/12/2026)

Pipeline fonctionnel : collecte + parse + export pour les 5 opérateurs.

| Opérateur | Parser | Format source | Tarifs | Gares | Statut |
|---|---|---|---|---|---|
| APRR | `apnn.py` (positionnel) | PDF matrice pleine | 107 525 | 176 | ✅ validé |
| AREA | `apnn.py` (codes gare) | PDF matrice pleine | 4 775 | 50 | ✅ validé |
| COFIROUTE | `cofiroute.py` | PDF matrice pleine | 55 020 | 251 | ✅ validé (carbu.fr) |
| ASF | `vinci_txt.py` | .txt CSV | 10 265 | 214 | ✅ validé (carbu.fr) |
| SANEF | `sanef.py` (triangulaire) | PDF demi-matrice | 13 640 | 93 | ✅ validé |
| SAPN | `sanef.py` (triangulaire) | PDF demi-matrice | 1 550 | 28 | ✅ validé |

Composants : `schema/models.py` (Pydantic v2), `parse/` (5 parsers), `collect/download.py` (httpx + SHA-256), `manifest.py` (sources/manifest.yaml), `validate.py` (invariants), `export.py` (CSV/JSON/Parquet), `cli.py` (typer : `collect`, `collect-all`, `parse`, `validate`, `pipeline`). Dépendances dans `pyproject.toml`, venv `.venv`.

Phase 2 industrialisation : manifest avec checksums, validation automatique (`peages validate`, 7 invariants), tests (`pytest` : unitaires + golden d'intégration si `sources/raw/` présent), `Makefile`, CI GitHub Actions (`.github/workflows/ci.yml`). `data/` est ignoré par git (reconstructible par `make pipeline`).

### Limites connues

1. **Liaisons gratuites omises (SANEF/SAPN)** : les cellules à 0 € ne figurent pas dans les demi-matrices. L'index de gare est retrouvé par la colonne x de chaque prix (grille arithmétique reconstruite par sous-tableau, comblant les colonnes jamais imprimées), pas par comptage — les trous sont donc correctement ignorés, mais les trajets gratuits ne sont pas matérialisés.
2. **Barrières à système ouvert** : ignorées (entité distincte du plan). SANEF : 5 lignes ; SAPN : 15 barrières (A14 Montesson/Chambourcy, Ponts Normandie/Tancarville, A150).
3. **ASF** : la ligne dégénérée `SALON NORD→SALON NORD` (0 €, présente dans le .txt source) est écartée — d'où 2 053 trajets au lieu des 2 054 « tarifs » comptés par carbu.fr.
4. **Noms de gares** : conservés tels quels (avec `N°nn`, `/ A150`, `(A132)`). Normalisation en entité `Gare` (avec codes) à faire dans l'étape `geo`/normalisation.
5. **Invariant montant** : le PLAN indique `montant_eur > 0` ; la source contient des liaisons à 0,00 € (sections gratuites), l'invariant appliqué est donc `montant_eur >= 0`.

### Validation par échantillon

- APRR `ALLAINES→AMBERIEU` = 58,20 / 89,10 / 143,00 / 190,70 / 32,80 € ✓
- Cofiroute `A10:13 ARTENAY→A10:11` = 3,8 € (classe 1) ✓
- ASF `TOULOUSE EST→A68/A680` = 1,7 € ✓
- SANEF `BOULOGNE EST→BOULOGNE SUD` = 1,1 € ✓
- SAPN `LE HAVRE→ST-ROMAIN` = 1,2 € ✓
