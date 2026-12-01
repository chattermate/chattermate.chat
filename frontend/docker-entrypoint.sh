#!/bin/sh

# Generate config.js with runtime environment variables
cat <<EOF > /usr/share/nginx/html/config.js
// Runtime configuration generated at container startup.
// Assigned to \`self\`, not \`window\`: the page sees it as window.APP_CONFIG
// (self === window there), and the service worker can importScripts() this
// same file to read the Firebase config, which has no window object.
// Empty VITE_* values fall back to the app's same-origin defaults (see
// public/config.js and src/config/api.ts) — never localhost:8000.
self.APP_CONFIG = {
  // API URLs
  API_URL: "${VITE_API_URL:-}",
  WS_URL: "${VITE_WS_URL:-}",
  WIDGET_URL: "${VITE_WIDGET_URL:-}",
  
  // Firebase Configuration
  FIREBASE_API_KEY: "${VITE_FIREBASE_API_KEY:-}",
  FIREBASE_AUTH_DOMAIN: "${VITE_FIREBASE_AUTH_DOMAIN:-}",
  FIREBASE_PROJECT_ID: "${VITE_FIREBASE_PROJECT_ID:-}",
  FIREBASE_MESSAGING_SENDER_ID: "${VITE_FIREBASE_MESSAGING_SENDER_ID:-}",
  FIREBASE_APP_ID: "${VITE_FIREBASE_APP_ID:-}",
  FIREBASE_STORAGE_BUCKET: "${VITE_FIREBASE_STORAGE_BUCKET:-}",
  FIREBASE_MEASUREMENT_ID: "${VITE_FIREBASE_MEASUREMENT_ID:-}",
  FIREBASE_VAPID_KEY: "${VITE_FIREBASE_VAPID_KEY:-}",
  
  // Razorpay Checkout
  RAZORPAY_KEY_ID: "${VITE_RAZORPAY_KEY_ID:-}",
  // Google Tag Manager container (enables purchase/checkout analytics)
  GTM_ID: "${VITE_GTM_ID:-}",

  // Widget of the setup assistant docked beside onboarding; blank turns it off
  SETUP_WIDGET_ID: "${VITE_SETUP_WIDGET_ID:-}",

  // Google Fonts API
  GOOGLE_FONTS_API_KEY: "${VITE_GOOGLE_FONTS_API_KEY:-}",
  
  // Node Environment
  NODE_ENV: "${NODE_ENV:-development}",
  HOST: "${HOST:-0.0.0.0}"
};
EOF

# Point the /api/ proxy at the backend. Only these two variables are
# substituted, so nginx's own $host, $uri, ... stay as they are. Rendering in
# place is idempotent: a restarted container finds nothing left to replace.
export BACKEND_HOST="${BACKEND_HOST:-backend}"
export BACKEND_PORT="${BACKEND_PORT:-8000}"
NGINX_CONF=/etc/nginx/conf.d/default.conf
if [ -f "$NGINX_CONF" ]; then
  envsubst '${BACKEND_HOST} ${BACKEND_PORT}' < "$NGINX_CONF" > "$NGINX_CONF.tmp" \
    && cat "$NGINX_CONF.tmp" > "$NGINX_CONF"
  rm -f "$NGINX_CONF.tmp"
fi

# Start nginx
exec "$@" 