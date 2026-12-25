# Plan — peages-france

Base de données ouverte des tarifs de péages en France.

## Décisions actées

- Granularité : matrice trajet complet (gare départ → gare arrivée, par classe de véhicule)
- Collecte : scraping automatisé
- Diffusion : API + package
- Stack : Python 3.12, Polars, Pydantic/Pandera, FastAPI, uv

## 1. Modèle de données (schéma normalisé, versionné)

| Entité | Champs clés | Notes |
|---|---|---|
| `operateur` | id, nom, site_url | APRR, AREA, COFIROUTE, ASF/VINCI, SANEF/SAPN |
| `gare` | id, operateur_id, nom, geom (lat/lon), type | plein voie / diffuseur ; coords OSM |
| `trajet` | id, gare_depart, gare_arrivee, operateur_id | couple ordonné |
| `tarif` | trajet_id, classe_vehicule (1..5), montant_eur, date_effet, source_id | ligne atomique |
| `source` | id, operateur_id, url, date_collecte, checksum, format, date_publication | traçabilité |
| `tarification_version` | operateur_id, date_effet, hash_document | snapshot annuel |

Clé de version : `(operateur_id, date_effet)`. Schéma versionné via champ `schema_version` dans les exports.

Classes véhicules FR : 1=VL, 2=intermédiaire, 3=PL 2 essieux, 4=PL 3+ essieux, 5=moto.

## 2. Architecture du pipeline

```
sources/*.yaml (manifest : url, format, opérateur)
        │
        ▼
[1] collect   httpx + Playwright (si JS) → data/raw/ + checksum
        ▼
[2] parse     par opérateur/format → lignes tarif normalisées
        ▼
[3] geo       jointure gares ↔ OSM (Overpass/geocode), attribution ODbL
        ▼
[4] validate  Pydantic (schéma) + Pandera (invariants)
        ▼
[5] export    data/exports/{date}/ : .parquet .csv .json + manifest
        ▼
[6] release   package PyPI + API servie
```

CLI unique : `peages collect|parse|validate|export|serve`. Runner léger (Makefile + typer).

## 3. Validation automatique (invariants)

- `montant_eur >= 0` (0 = liaison gratuite, présente dans les sources)
- `classe_vehicule ∈ 1..5`
- `gare_depart ≠ gare_arrivee` (matrice) ; intégrité `gare → operateur`
- unicité `(trajet, classe, date_effet)`
- couverture : gares attendues vs parsées (écart signalé)
- régression : diff vs snapshot précédent, taux de variation anormal → alerte

## 4. API (FastAPI)

```
GET /operateurs
GET /gares?operateur=
GET /tarifs?depart=&arrivee=&classe=&date_effet=
GET /version
```

Backend : DuckDB/Parquet en lecture. Package `peages-france` sur PyPI : Parquet embarqué + loader (`peages.get_tarif(...)`).

## 5. Structure du repo

```
peages-france/
├── src/peages_france/
│   ├── collect/        # un scraper par opérateur
│   ├── parse/          # un parser par format (PDF/HTML/XLS)
│   ├── schema/         # modèles Pydantic/Pandera
│   ├── validate/
│   ├── geo/
│   ├── export/
│   └── api/
├── sources/            # manifests .yaml (URL + format par opérateur)
├── data/{raw,normalized,exports}/
├── tests/
├── pyproject.toml      # uv, deps épinglées
├── Makefile
└── .github/workflows/  # lint, test, validate, build, release
```

## 6. Feuille de route

1. **Phase 0 — inventaire sources** : pour chaque opérateur, URL exacte, format, structure. Pilote : APRR.
2. **Phase 1 — pilote** : schéma + collect + parse APRR → premier export validé.
3. **Phase 2 — industrialisation** : validation, CI, exports versionnés, tests de régression.
4. **Phase 3 — extension** : AREA, COFIROUTE, ASF/VINCI, SANEF/SAPN.
5. **Phase 4 — diffusion** : FastAPI + package PyPI + doc.
6. **Phase 5 — pérennité** : mise à jour annuelle, détection de changement (checksum), monitoring.

## 7. Risques

- **PDF tables** : extraction fragile (camelot/pdfplumber). Prévoir repli manuel + tests par format.
- **Formats hétérogènes** : chaque opérateur diffère → parsers isolés, interface commune.
- **Légal/ToS** : docs publics, respect `robots.txt`, pas de contournement.
- **ODbL** : données OSM géo = share-alike, attribution « © OpenStreetMap contributors » obligatoire.
- **Détection annuelle** : changements de format/URL → manifest versionné + alerte.
