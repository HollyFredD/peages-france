#!/usr/bin/env bash
# Réglages système idempotents, appliqués à l'installation ET à chaque update.
# Attend APP_USER, APP_DIR, APP_PORT et API_PORT dans l'environnement.

# Site nginx : statique (web/) + API FastAPI montée sous /api/.
install_nginx_site() {
  cat > /etc/nginx/sites-available/peages-france <<EOF
server {
    listen ${APP_PORT} default_server;
    listen [::]:${APP_PORT} default_server;
    server_name _;

    root ${APP_DIR}/web;
    index index.html;

    location / {
        try_files \$uri \$uri/ =404;
    }

    # API FastAPI (uvicorn sur 127.0.0.1:${API_PORT}) : /api/version -> /version
    location /api/ {
        proxy_pass http://127.0.0.1:${API_PORT}/;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }

    # Documentation Swagger/ReDoc de l'API
    location = /docs {
        proxy_pass http://127.0.0.1:${API_PORT}/docs;
        proxy_set_header Host \$host;
    }
    location = /redoc {
        proxy_pass http://127.0.0.1:${API_PORT}/redoc;
        proxy_set_header Host \$host;
    }
    location = /openapi.json {
        proxy_pass http://127.0.0.1:${API_PORT}/openapi.json;
        proxy_set_header Host \$host;
    }
}
EOF
  ln -sf /etc/nginx/sites-available/peages-france /etc/nginx/sites-enabled/peages-france
  rm -f /etc/nginx/sites-enabled/default
  nginx -t >/dev/null
}

# Service API en lecture sur les exports Parquet.
install_api_service() {
  cat > /etc/systemd/system/peages-api.service <<EOF
[Unit]
Description=peages-france API (FastAPI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${APP_USER}
Group=${APP_USER}
WorkingDirectory=${APP_DIR}
Environment=PEAGES_DATA_DIR=${APP_DIR}/data/exports
ExecStart=${APP_DIR}/.venv/bin/peages serve --host 127.0.0.1 --port ${API_PORT}
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
}

# Rafraîchissement hebdomadaire des sources + reconstruction des exports.
# Le helper root reste hors du dépôt et n'exécute que le script en ${APP_USER},
# puis redémarre le service API (deux commandes fixes, pas d'escalade).
install_refresh_timer() {
  cat > /usr/local/sbin/peages-refresh <<EOF
#!/usr/bin/env bash
# Déclenché par peages-refresh.service. Exécute le refresh en ${APP_USER}
# puis redémarre l'API si (et seulement si) la reconstruction a réussi.
set -euo pipefail
runuser -u ${APP_USER} -- ${APP_DIR}/proxmox/peages-refresh.sh "\$@"
systemctl restart peages-api.service
EOF
  chmod 0755 /usr/local/sbin/peages-refresh

  cat > /etc/systemd/system/peages-refresh.service <<EOF
[Unit]
Description=peages-france - vérification des sources et reconstruction des exports
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/peages-refresh
Nice=10
TimeoutStartSec=1800
EOF

  cat > /etc/systemd/system/peages-refresh.timer <<EOF
[Unit]
Description=peages-france - refresh hebdomadaire (lundi 04:00)

[Timer]
OnCalendar=Mon *-*-* 04:00:00
Persistent=true
RandomizedDelaySec=600

[Install]
WantedBy=timers.target
EOF

  systemctl daemon-reload
  systemctl enable --now peages-refresh.timer >/dev/null 2>&1
}

install_logrotate() {
  cat > /etc/logrotate.d/peages-france <<EOF
/var/log/nginx/*.log {
    weekly
    rotate 8
    compress
    delaycompress
    missingok
    notifempty
}
EOF
}

# Commande de mise à jour dans le container.
install_update_command() {
  chmod +x "${APP_DIR}/proxmox/peages-install.sh" \
    "${APP_DIR}/proxmox/peages-update.sh" \
    "${APP_DIR}/proxmox/peages-refresh.sh" 2>/dev/null || true
  ln -sf "${APP_DIR}/proxmox/peages-update.sh" /usr/local/bin/peages-update
  ln -sf "${APP_DIR}/proxmox/peages-update.sh" /usr/local/bin/update
  # pct exec utilise un PATH minimal (/sbin:/bin:/usr/sbin:/usr/bin) : lien
  # supplémentaire dans /usr/bin pour que `pct exec <CTID> -- peages-update` marche.
  ln -sf "${APP_DIR}/proxmox/peages-update.sh" /usr/bin/peages-update
}
