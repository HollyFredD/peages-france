# Déployer peages-france sur Proxmox (LXC + interface whiptail)

Installeur en une commande pour créer un conteneur **LXC Debian 13 non privilégié**
sur un nœud Proxmox VE et y déployer l'application complète :

- **site web statique** (`web/`, carte Leaflet + calcul de trajet FR/EN/JA) servi par nginx ;
- **API FastAPI** en lecture sur les exports Parquet, montée sous `/api/` (docs : `/docs`) ;
- **pipeline complet** : collecte des grilles tarifaires, parsing, validation, géocodage, génération de `web/data.json` ;
- **rafraîchissement hebdomadaire** (timer systemd : `check-updates` + reconstruction sûre des exports et du site) ;
- **commande `update`** (menu whiptail : système + app, app, données).

Le dépôt étant public, aucun token GitHub n'est nécessaire.

## Pré-requis

- Un nœud Proxmox VE (testé sur Proxmox 8/9) accessible en **root** ;
- un template `debian-13-standard` amd64/arm64 disponible via `pveam` (ou déjà en cache sur un storage `vztmpl`) ;
- accès réseau du futur conteneur vers Internet (collecte des sources et dépendances Python).

## Installation

Sur l'hôte Proxmox, en root :

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HollyFredD/peages-france/main/proxmox/peages.sh)"
```

L'assistant (whiptail) demande :

- l'**ID du conteneur** (proposé : prochain ID libre) ;
- le **hostname** ;
- le **mot de passe root** du CT ;
- le **réseau** : `dhcp` ou `static` (IP/CIDR, passerelle, DNS optionnel) ;
- puis un récapitulatif avant de lancer la création.

Par défaut : 1 vCPU, 1 Go de RAM, 512 Mo de swap, 8 Go de disque sur `local-lvm`,
bridge `vmbr0`, template `debian-13-standard`. Les constantes sont surchargeables
par variables d'environnement (`STORAGE`, `TEMPLATE_STORAGE`, `DISK_GB`, `CORES`,
`RAM_MB`, `SWAP_MB`, `BRIDGE`, `REPO_BRANCH`).

### Mode non-interactif

Pour un déploiement automatisé (SSH/CI) :

```bash
CTID=101 CT_HOSTNAME=homelab-lxc-peages ROOT_PASSWORD='...' \
NET_MODE=static STATIC_IP=192.168.0.30/24 STATIC_GW=192.168.0.254 \
NAMESERVER="192.168.0.13 192.168.0.14" \
TEMPLATE_STORAGE=stockage-os \
bash peages.sh --non-interactive
```

Options utiles : `INSTALL_FILE=/chemin/peages-install.sh` (pousse un script
d'installation local au lieu de le télécharger depuis GitHub), `TEMPLATE_FILE`,
`TEMPLATE_URL`.

## Après installation

L'installateur affiche l'IP du container. Par défaut :

- site : `http://<IP>:8080`
- API : `http://<IP>:8080/api/version` (Swagger : `http://<IP>:8080/docs`)
- directement dans le CT : `http://127.0.0.1:8001/version`

```bash
pct enter <CTID>
systemctl status peages-api nginx peages-refresh.timer
journalctl -u peages-refresh -n 50
```

### Données et emplacements dans le conteneur

| Élément | Emplacement |
|---|---|
| Code | `/opt/peages-france` (dépôt GitHub) |
| Sources brutes | `/opt/peages-france/sources/raw` |
| Exports Parquet | `/opt/peages-france/data/exports` |
| Site statique | `/opt/peages-france/web` |
| Service API | `peages-api.service` (uvicorn `127.0.0.1:8001`) |
| Site nginx | `/etc/nginx/sites-available/peages-france` (port 8080) |
| Refresh auto | `peages-refresh.timer` (lundi 04:00) + `peages-refresh.service` |
| Utilisateur système | `peages` |

### Mises à jour

```bash
pct exec <CTID> -- peages-update                    # menu interactif
pct exec <CTID> -- peages-update --full             # apt upgrade + git + pip + rebuild
pct exec <CTID> -- peages-update --app-only         # git + pip + rebuild
pct exec <CTID> -- peages-update --data-only        # check-updates + pipeline + site
pct exec <CTID> -- peages-update --app-only --no-ui # sans TUI (cron/SSH)
```

Dans le container (`pct enter <CTID>`), `update` et `peages-update` sont aussi disponibles.

`update` fait un rollback automatique vers le commit précédent si `pip install`
ou le démarrage de l'API échoue. La reconstruction des données se fait dans un
dossier de staging : en cas d'échec, les derniers exports valides restent servis.

Le timer `peages-refresh.timer` vérifie chaque lundi si les documents sources
ont changé (`peages check-updates`), puis rejoue collecte + pipeline + site avec
bascule atomique des exports. Si une source a changé ou est inaccessible, il
journalise l'alerte et poursuit avec les documents locaux dont les checksums
correspondent au manifest.

> **Note SANEF/SAPN** : `autoroutes.sanef.com` est protégé par un challenge
> Cloudflare qui peut bloquer `httpx`/`curl` (HTTP 403) depuis un serveur. Si
> `peages collect-all` échoue sur `Grille-Sanef.pdf` / `Grille-SAPN.pdf`,
> récupérez ces deux PDF depuis un navigateur puis déposez-les dans
> `/opt/peages-france/sources/raw/` (les checksums du manifest sont vérifiés
> au passage suivant), puis relancez `update --data-only`.

### Exposition via un reverse proxy

L'application écoute en HTTP sur le port 8080 du CT. Pour l'exposer en HTTPS :

- **reverse proxy interne** (Caddy, etc.) : `peages.example.net { reverse_proxy <IP>:8080 }` ;
- **tunnel public** (Pangolin/Newt, etc.) : cible `<IP>:8080`, SSO activé.

## Désinstallation

```bash
pct stop <CTID> && pct destroy <CTID>
```

Retirer ensuite le cas échéant le bloc reverse proxy / la ressource publique et
l'entrée DNS associés.
