# peages-france

Base de données ouverte des tarifs de péages en France.

## Objectif

Collecter, structurer et publier les tarifs des réseaux autoroutiers concédés français à partir des documents publics des concessionnaires, avec :

- un schéma de données normalisé et versionné ;
- une traçabilité des sources (URL, date, checksum) ;
- une validation automatique ;
- des exports exploitables (CSV, JSON, Parquet) ;
- une mise à jour annuelle reproductible.

## Périmètre initial

Opérateurs ciblés en priorité :

1. APRR
2. AREA
3. COFIROUTE
4. ASF / VINCI
5. SANEF / SAPN

## Licence

- Code : MIT (`LICENSE`)
- Données : ODbL-1.0 (`LICENSE-DATA`)

Les données géographiques issues d'OpenStreetMap (barrières OSM via Overpass et compléments Nominatim) restent soumises à ODbL et exigent l'attribution « © OpenStreetMap contributors ». Le géocodage principal utilise le référentiel ministériel des gares de péage (ODC-BY 1.0, Ministère de la Transition écologique).

## État du projet

Pipeline opérationnel pour les 5 opérateurs ciblés (APRR, AREA, COFIROUTE, ASF, SANEF/SAPN) :
collecte (manifest + checksums), parsing PDF/txt, validation, exports CSV/JSON/Parquet, tests et CI.

```bash
make install        # crée le venv et installe le paquet
make collect-all    # télécharge sources/raw/ et vérifie les SHA-256
make pipeline       # parse → validation → export dans data/exports/
make geo            # table des gares normalisées + géocodage (ministère ODC-BY + repli OSM automatique)
make serve          # API FastAPI sur http://127.0.0.1:8000 (docs : /docs)
make check-updates  # vérifie en ligne si les sources du manifest ont changé
make test           # tests unitaires (les tests d'intégration nécessitent sources/raw/)
```

> **Sources protégées par Cloudflare** : les PDF SANEF/SAPN
> (`autoroutes.sanef.com`) peuvent répondre `403` depuis un script ou un
> datacenter. `make collect-all` vérifie d'abord les fichiers déjà présents
> dans `sources/raw/` ; sinon, télécharger les PDF depuis un navigateur et les
> déposer dans `sources/raw/` (leur SHA-256 est contrôlé par le manifest).
> `make geo` télécharge pour sa part le cache OSM via Overpass s'il est
> absent ; en cas d'échec réseau, le géocodage continue avec le seul
> référentiel ministériel.

### Mise à jour annuelle

1. Mettre à jour les URL et `date_effet` dans `sources/manifest.yaml`.
2. `make check-updates` pour détecter les changements de documents (checksum distant).
3. `make collect-all` (ou `peages collect-all --force`) pour télécharger et enregistrer les nouveaux checksums.
4. `make pipeline` puis `make geo`.
5. `peages diff data/exports/<ancien>.parquet data/exports/<nouveau>.parquet` pour les variations et alertes de régression (> 20 % par défaut).

### API et loader

```bash
curl http://127.0.0.1:8000/version
curl "http://127.0.0.1:8000/tarifs?depart=allaines&arrivee=amberieu&classe=1"
curl "http://127.0.0.1:8000/gares?operateur=aprr"
```

```python
import peages_france as peages

peages.get_tarif("ALLAINES", "AMBERIEU", classe=1)
peages.get_tarifs(operateur="aprr", limit=10)
peages.get_gares(operateur="aprr")
```

Les exports sont lus depuis `PEAGES_DATA_DIR` (défaut : `data/exports`).

Voir `PLAN.md` (feuille de route) et `sources/inventory.md` (sources, parsers, limites connues).

## Site web (`web/`)

Site statique (carte, recherche, calcul de trajet, FR/EN/JA). `make web` régénère `web/data.json` (versionné : à recommiter après une mise à jour des tarifs), `make web-serve` le sert sur http://localhost:8080, `node --test web/route.test.js` compare le calcul aux prix officiels. Pour publier : copier le contenu de `web/` chez l'hébergeur.

Les trajets sans tarif direct sont composés à partir des liaisons sans péage déclarées dans `sources/liaisons_libres.csv` ; les prix officiels absents des grilles sont dans `sources/tarifs_complements.csv`.

## Déploiement sur Proxmox (LXC)

Un installateur interactif (whiptail) crée un container LXC Debian et déploie le site, l'API, le pipeline complet et son rafraîchissement hebdomadaire :

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HollyFredD/peages-france/main/proxmox/peages.sh)"
```

Voir [`proxmox/README.md`](proxmox/README.md) pour le détail (options, mode non-interactif, mises à jour, désinstallation).

Le site compare aussi le prix « d’une traite » avec 1 à 3 sorties/entrées aux échangeurs de la route. APRR et AREA publient les distances (gares sûres) ; ailleurs la position est estimée et signalée « à vérifier ».
