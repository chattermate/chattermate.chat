#!/bin/sh
# Smoke test: the dashboard page is revalidated on every open, so an upgrade
# reaches browsers at once, and it keeps the server's security headers.
#
#   frontend/tests/nginx/page-cache.sh
set -eu

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
FRONT=cm-nginx-page-cache-$$
cleanup() { docker rm -f "$FRONT" >/dev/null 2>&1 || true; }
trap cleanup EXIT

# Same startup as the image. nginx:alpine's own index.html stands in for the
# dashboard; no API call is made, so the backend only has to be a valid address.
docker create --name "$FRONT" -p 127.0.0.1:0:80 -e BACKEND_HOST=127.0.0.1 \
  --entrypoint sh nginx:alpine /entrypoint.sh nginx -g 'daemon off;' >/dev/null
docker cp -q "$ROOT/nginx.conf" "$FRONT:/etc/nginx/conf.d/default.conf"
docker cp -q "$ROOT/docker-entrypoint.sh" "$FRONT:/entrypoint.sh"
docker start "$FRONT" >/dev/null

URL=http://127.0.0.1:$(docker port "$FRONT" 80/tcp | head -n1 | sed 's/.*://')
i=0
until curl -s -o /dev/null "$URL/"; do
  i=$((i + 1)); [ "$i" -gt 30 ] && { echo "frontend did not start"; docker logs "$FRONT"; exit 1; }
  sleep 1
done

FAIL=0
expect_header() { # path, header line (regex)
  if curl -s -o /dev/null -D - "$URL$1" | tr -d '\r' | grep -qiE "^$2"; then
    echo "PASS $1 sends $2"
  else
    echo "FAIL $1 does not send $2"; FAIL=1
  fi
}

# "/" is the page itself, "/ai-agents" reaches it through the SPA fallback.
for path in / /ai-agents; do
  expect_header "$path" 'cache-control: no-cache$'
  expect_header "$path" 'content-security-policy: '
  expect_header "$path" 'x-frame-options: DENY$'
done

ETAG=$(curl -s -o /dev/null -D - "$URL/" | tr -d '\r' | sed -n 's/^[Ee][Tt]ag: //p')
CODE=$(curl -s -o /dev/null -w '%{http_code}' -H "If-None-Match: $ETAG" "$URL/")
if [ "$CODE" = 304 ]; then
  echo "PASS an unchanged page answers 304"
else
  echo "FAIL an unchanged page answers $CODE"; FAIL=1
fi
exit "$FAIL"
