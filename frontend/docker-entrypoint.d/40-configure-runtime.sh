#!/bin/sh
set -eu

PORT_VALUE="${PORT:-80}"
BACKEND_ORIGIN_VALUE="${BACKEND_ORIGIN:-}"
BACKEND_ORIGIN_VALUE="${BACKEND_ORIGIN_VALUE%/}"
API_BASE_VALUE="${VITE_API_BASE_URL:-${API_BASE_URL:-}}"

# Inject runtime API base URL into index.html <meta name="smm-api-base-url"> so
# changing Render environment variables works without rebuilding the Docker image.
if [ -n "$API_BASE_VALUE" ] && [ -f /usr/share/nginx/html/index.html ]; then
  CLEAN_API_BASE=$(printf '%s' "$API_BASE_VALUE" | sed -e 's#/*$##')
  case "$CLEAN_API_BASE" in
    http://*|https://*)
      # If set to bare backend origin without a path (e.g. https://backend.onrender.com), append /api
      NO_SCHEME="${CLEAN_API_BASE#*://}"
      case "$NO_SCHEME" in
        */*) ;;
        *) CLEAN_API_BASE="${CLEAN_API_BASE}/api" ;;
      esac
      ;;
  esac
  ESCAPED_API_BASE=$(printf '%s' "$CLEAN_API_BASE" | sed -e 's/&/\&amp;/g' -e 's/"/\&quot;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' -e 's/|/\\|/g')
  sed -i "s|<meta name=\"smm-api-base-url\" content=\"[^\"]*\"|<meta name=\"smm-api-base-url\" content=\"${ESCAPED_API_BASE}\"|g" /usr/share/nginx/html/index.html
fi

cat <<EOF > /etc/nginx/conf.d/default.conf
server {
    listen ${PORT_VALUE};
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    gzip on;
    gzip_types text/plain text/css application/json application/javascript text/xml application/xml text/javascript image/svg+xml;

    location = /healthz {
        access_log off;
        default_type text/plain;
        return 200 "ok\n";
    }

    location = /index.html {
        add_header Cache-Control "no-cache, no-store, must-revalidate";
        try_files \$uri =404;
    }

    location = /sw.js {
        add_header Cache-Control "no-cache, no-store, must-revalidate";
        try_files \$uri =404;
    }

    location ~* \.(?:js|css|svg|png|jpg|jpeg|gif|ico|woff2?)$ {
        expires 30d;
        add_header Cache-Control "public, immutable";
        try_files \$uri =404;
    }
EOF

if [ -n "$BACKEND_ORIGIN_VALUE" ]; then
  cat <<EOF >> /etc/nginx/conf.d/default.conf

    location /api/ {
        proxy_pass ${BACKEND_ORIGIN_VALUE};
        proxy_http_version 1.1;
        proxy_ssl_server_name on;
        proxy_set_header Host \$proxy_host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header X-Forwarded-Host \$http_host;
    }

    location /admin/ {
        proxy_pass ${BACKEND_ORIGIN_VALUE};
        proxy_http_version 1.1;
        proxy_ssl_server_name on;
        proxy_set_header Host \$proxy_host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header X-Forwarded-Host \$http_host;
    }
EOF
fi

cat <<EOF >> /etc/nginx/conf.d/default.conf

    location / {
        try_files \$uri \$uri/ /index.html;
    }
}
EOF
