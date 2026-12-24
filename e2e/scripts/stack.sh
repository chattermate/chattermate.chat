#!/usr/bin/env bash
# Runs the ChatterMate e2e stack natively (no Docker): a throwaway Postgres DB,
# the backend, a production build of the dashboard and the fake LLM — all on
# 127.0.0.1 ports that never collide with a dev stack on localhost.
#
#   stack.sh up            start everything in the background, wait until healthy
#   stack.sh down          stop what `up` started
#   stack.sh reset         fresh database (restarts the backend)
#   stack.sh check         stop with an error if another checkout holds one of the ports; starts nothing
#   stack.sh logs [name]   tail backend | frontend | fake-llm logs
#   stack.sh tick <worker> one pass of a background worker against the stack's DB:
#                          crm-sync | knowledge | ticket-lifecycle (tests call this
#                          instead of waiting on always-on workers' poll intervals)
#   stack.sh backend|frontend|fake-llm|fake-externals|fake-mcp|fake-sso|fake-smtp-relay|customer-site|mail   run one service in the foreground
#                                        (what playwright.config.ts webServer calls)
#   stack.sh python ARGS...  run python with the stack's backend settings (one-off jobs a test needs)
#
# Knobs (all optional):
#   E2E_EDITION=oss|enterprise   oss (default) blocks the enterprise submodule even if present;
#                                enterprise also applies the private suite's .env.e2e overlay
#                                and seed.sql (frontend/src/modules/enterprise/e2e)
#   E2E_PG_URL                   admin URL of a Postgres with pgvector, no db name
#                                (default postgresql://$USER@127.0.0.1:5432)
#   E2E_PYTHON                   python with backend deps (default backend/venv/bin/python, else python3)
#   E2E_FRONTEND_NODE_MODULES    frontend node_modules to build with (default frontend/node_modules)
#   E2E_REDIS_URL                run with Redis on (webhook dedupe, rate limits, socket.io fan-out),
#                                as production does. Use a database of its own, e.g. redis://127.0.0.1:6379/5:
#                                the stack shares its cors:origins cache with anything else on it
#   E2E_BACKEND_WORKERS          run the backend under gunicorn (--preload, as scripts/start.sh does)
#                                with this many workers, instead of a single uvicorn process
#   E2E_WIDGET_FRAME_URL         the widget frame's own cookieless host, as production runs it
#                                (default http://localhost:18000: not the dashboard's 127.0.0.1, so
#                                no dashboard cookies). Set it empty to frame the widget on the
#                                API's own origin, as a self-host without WIDGET_FRAME_URL does
#   FASTEMBED_CACHE_PATH         where the embedding model is cached (default e2e/.cache/fastembed;
#                                fastembed's own default is the OS temp dir, which macOS purges)
set -euo pipefail

E2E_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_DIR="$(cd "$E2E_DIR/.." && pwd)"
STATE_DIR="$E2E_DIR/.stack"
ENTERPRISE_E2E_DIR="$REPO_DIR/frontend/src/modules/enterprise/e2e"
CACHE_DIR="$E2E_DIR/.cache"
export FASTEMBED_CACHE_PATH="${FASTEMBED_CACHE_PATH:-$CACHE_DIR/fastembed}"

EDITION="${E2E_EDITION:-oss}"
DB_NAME="chattermate_e2e"
TPL_NAME="${DB_NAME}_tpl"
PG_URL="${E2E_PG_URL:-postgresql://${USER}@127.0.0.1:5432}"
PG_URL="${PG_URL%/}"

BACKEND_PORT=18000
FRONTEND_PORT=15173
FAKE_LLM_PORT=14010
FAKE_EXTERNALS_PORT=14020
FAKE_MCP_PORT=14030
FAKE_SSO_PORT=14040
CUSTOMER_SITE_PORT=13000
# The same site with the last release's loader; the only customer-site origin in CORS_ORIGINS
CUSTOMER_SITE_LEGACY_PORT=13001
MAIL_SMTP_PORT=11025
# The main relay, out of quota: refuses every message so each email goes out through Mailpit
FAKE_SMTP_RELAY_PORT=14050
FAKE_SMTP_RELAY_SMTP_PORT=11026
MAIL_WEB_PORT=18025
# In start order; `down` stops them in reverse
SERVICES=(fake-llm fake-externals fake-mcp fake-smtp-relay fake-sso customer-site mail backend frontend)
STOP_TIMEOUT=30  # seconds

if [[ -z "${E2E_PYTHON:-}" ]]; then
  if [[ -x "$REPO_DIR/backend/venv/bin/python" ]]; then E2E_PYTHON="$REPO_DIR/backend/venv/bin/python"; else E2E_PYTHON="python3"; fi
fi
NODE_MODULES="${E2E_FRONTEND_NODE_MODULES:-$REPO_DIR/frontend/node_modules}"

log() { printf '\033[36m[e2e]\033[0m %s\n' "$*" >&2; }
die() { printf '\033[31m[e2e]\033[0m %s\n' "$*" >&2; exit 1; }

case "$EDITION" in oss|enterprise) ;; *) die "E2E_EDITION must be oss or enterprise, got '$EDITION'";; esac
if [[ "$EDITION" == enterprise && ! -d "$ENTERPRISE_E2E_DIR" ]]; then
  die "E2E_EDITION=enterprise needs the enterprise_frontend submodule (with its e2e/ folder) checked out"
fi
# The suite drops and recreates this database on every run. Refuse anything that
# is not obviously a throwaway, so a typo can never point it at a dev DB.
[[ "$DB_NAME" == *_e2e ]] || die "refusing to manage database '$DB_NAME': name must end in _e2e"

service_ports() {
  case "$1" in
    fake-llm) echo "$FAKE_LLM_PORT" ;;
    fake-externals) echo "$FAKE_EXTERNALS_PORT" ;;
    fake-mcp) echo "$FAKE_MCP_PORT" ;;
    fake-smtp-relay) echo "$FAKE_SMTP_RELAY_PORT $FAKE_SMTP_RELAY_SMTP_PORT" ;;
    fake-sso) echo "$FAKE_SSO_PORT" ;;
    customer-site) echo "$CUSTOMER_SITE_PORT $CUSTOMER_SITE_LEGACY_PORT" ;;
    mail) echo "$MAIL_SMTP_PORT $MAIL_WEB_PORT" ;;
    backend) echo "$BACKEND_PORT" ;;
    frontend) echo "$FRONTEND_PORT" ;;
    *) die "no ports listed for service '$1'" ;;
  esac
}

service_pid() { cat "$STATE_DIR/$1.pid" 2>/dev/null || true; }
service_alive() { local pid; pid="$(service_pid "$1")"; [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; }

# Playwright runs services without start_bg, so each one also records itself (it is exec'd:
# this shell's pid becomes the server's). Kept apart from the .pid files `down` kills from,
# because Playwright leaves it behind; it only answers "is this port's holder ours?".
record_self() {
  # Already served by this checkout: this copy is about to fail to bind
  if service_holds_its_ports "$1"; then return; fi
  mkdir -p "$STATE_DIR"
  echo $$ >"$STATE_DIR/$1.self"
}

# Pids listening on a port. Can be empty for a port in use: no lsof or ss here, or
# another user's process.
port_pids() {
  if command -v lsof >/dev/null; then
    lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null || true
  elif command -v ss >/dev/null; then
    ss -Hltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u || true
  fi
}
port_answers() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
port_in_use() { [[ -n "$(port_pids "$1")" ]] || port_answers "$1"; }

# holds_port <port> <pid>...: every listener on the port is one of these pids, or a direct
# child of one (gunicorn's workers).
holds_port() {
  local port="$1" pids pid parent
  shift
  [[ $# -gt 0 ]] || return 1
  pids="$(port_pids "$port")"
  # Nothing here can name the listener: a live pid of ours is the best evidence there is
  if [[ -z "$pids" ]]; then kill -0 "$@" 2>/dev/null && port_answers "$port"; return; fi
  for pid in $pids; do
    parent="$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ' || true)"
    case " $* " in *" $pid "*|*" ${parent:-none} "*) ;; *) return 1 ;; esac
  done
}

service_holds_port() {
  # shellcheck disable=SC2046  # one argument per recorded pid
  holds_port "$2" $(cat "$STATE_DIR/$1.pid" "$STATE_DIR/$1.self" 2>/dev/null | sort -u)
}

service_holds_its_ports() {
  local port
  for port in $(service_ports "$1"); do service_holds_port "$1" "$port" || return 1; done
}

# "pid 123 (node) in /path/to/checkout", as much of it as this machine can tell
describe_port_holder() {
  local pid dir
  pid="$(port_pids "$1" | head -n 1)"
  if [[ -z "$pid" ]]; then echo "a process this user cannot identify"; return; fi
  dir="$(readlink "/proc/$pid/cwd" 2>/dev/null || lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')" || true
  # The service may run in a subfolder; name the checkout it belongs to
  if [[ -n "$dir" ]]; then dir="$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null || echo "$dir")"; fi
  echo "pid $pid ($(basename "$(ps -o comm= -p "$pid" 2>/dev/null || echo unknown)")) in ${dir:-an unknown folder}"
}

# Every checkout shares these ports and the one test database, and starting the backend
# recreates that database. So before anything starts, each port must be free or ours.
require_own_ports() { # <service>...
  local name port
  for name in "$@"; do
    for port in $(service_ports "$name"); do
      if port_in_use "$port" && ! service_holds_port "$name" "$port"; then
        die "not starting: port $port ($name) is held by $(describe_port_holder "$port").
If that is another checkout's stack, someone may be testing on it: wait, or ask before stopping it (e2e/scripts/stack.sh down in that folder)"
      fi
    done
  done
}

psql_admin() { psql "$PG_URL/postgres" -v ON_ERROR_STOP=1 -qtA "$@"; }
# SQLAlchemy needs the driver in the scheme; psql accepts both spellings.
db_url() { local base="${PG_URL#postgres://}"; base="${base#postgresql://}"; echo "postgresql+psycopg://$base/$1"; }

# The frame host the backend redirects frames to; the loader is built to ask it directly.
widget_frame_url() { echo "${E2E_WIDGET_FRAME_URL-http://localhost:$BACKEND_PORT}"; }

backend_env() {
  export ENV_FILE="$E2E_DIR/.env.e2e"
  WIDGET_FRAME_URL="$(widget_frame_url)"; export WIDGET_FRAME_URL
  export DATABASE_URL; DATABASE_URL="$(db_url "$1")"
  if [[ "$EDITION" == oss ]]; then
    export NO_ENTERPRISE=1
  else
    unset NO_ENTERPRISE
    # Enterprise-only settings (SMTP to Mailpit, default AI key, …) live with the
    # private suite; exported values override the shared .env.e2e.
    if [[ -f "$ENTERPRISE_E2E_DIR/.env.e2e" ]]; then set -a; source "$ENTERPRISE_E2E_DIR/.env.e2e"; set +a; fi
  fi
  if [[ -n "${E2E_REDIS_URL:-}" ]]; then
    export REDIS_ENABLED=true REDIS_URL="$E2E_REDIS_URL"
  fi
}

# Fingerprint of everything that shapes the schema: migration contents + edition.
# Contents, not names — amending an unmerged migration must rebuild the template.
schema_fingerprint() {
  {
    echo "$EDITION"
    cat "$REPO_DIR"/backend/alembic/versions/*.py
    if [[ "$EDITION" == enterprise ]]; then
      cat "$REPO_DIR"/backend/app/enterprise/migrations/versions/*.py "$ENTERPRISE_E2E_DIR/seed.sql" 2>/dev/null || true
    fi
  } | shasum | cut -c1-16
}

# The template DB holds a freshly migrated schema; every run clones it, which takes
# a second instead of re-running every migration.
ensure_template() {
  local fp current
  fp="$(schema_fingerprint)"
  current="$(psql_admin -c "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '$TPL_NAME'")"
  if [[ "$current" == "$fp" ]]; then return; fi

  log "building template database $TPL_NAME (schema changed or first run)"
  psql_admin -c "DROP DATABASE IF EXISTS $TPL_NAME"
  psql_admin -c "CREATE DATABASE $TPL_NAME"
  psql "$PG_URL/$TPL_NAME" -v ON_ERROR_STOP=1 -q -c "CREATE EXTENSION IF NOT EXISTS vector"
  (
    backend_env "$TPL_NAME"
    cd "$REPO_DIR/backend"
    "$E2E_PYTHON" -m alembic upgrade head
    if [[ "$EDITION" == enterprise ]]; then
      "$E2E_PYTHON" -m alembic -c app/enterprise/migrations/alembic.ini upgrade head
    fi
  ) >&2
  if [[ "$EDITION" == enterprise && -f "$ENTERPRISE_E2E_DIR/seed.sql" ]]; then
    psql "$PG_URL/$TPL_NAME" -v ON_ERROR_STOP=1 -q -f "$ENTERPRISE_E2E_DIR/seed.sql"
  fi
  psql_admin -c "COMMENT ON DATABASE $TPL_NAME IS '$fp'"
}

fresh_database() {
  ensure_template
  psql_admin -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$DB_NAME' AND pid <> pg_backend_pid()" >/dev/null
  psql_admin -c "DROP DATABASE IF EXISTS $DB_NAME"
  psql_admin -c "CREATE DATABASE $DB_NAME TEMPLATE $TPL_NAME"
  log "fresh database $DB_NAME"
}

run_backend() {
  require_own_ports "${SERVICES[@]}"
  # Free, not just ours: the database must not be recreated under our own running backend
  if port_in_use "$BACKEND_PORT"; then die "the backend is already running from this checkout (stack.sh reset restarts it on a fresh database)"; fi
  record_self backend
  fresh_database
  backend_env "$DB_NAME"
  # The frontend step builds the widget into this dir; the backend only needs it to exist.
  export WIDGET_ASSETS_DIR; WIDGET_ASSETS_DIR="$(widget_assets_dir)"
  mkdir -p "$WIDGET_ASSETS_DIR"
  cd "$REPO_DIR/backend"
  if [[ -n "${E2E_BACKEND_WORKERS:-}" ]]; then
    # The same server and flags as production (scripts/start.sh). On macOS, a
    # preloaded app that forks trips the Objective-C fork-safety abort.
    if [[ "$(uname)" == Darwin ]]; then export OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES; fi
    log "backend ($EDITION, gunicorn × $E2E_BACKEND_WORKERS${E2E_REDIS_URL:+, redis}) on http://127.0.0.1:$BACKEND_PORT"
    exec "$E2E_PYTHON" -m gunicorn app.main:app --workers "$E2E_BACKEND_WORKERS" \
      --worker-class uvicorn.workers.UvicornWorker --bind "127.0.0.1:$BACKEND_PORT" \
      --timeout 120 --keep-alive 5 --access-logfile - --error-logfile - --preload
  fi
  log "backend ($EDITION${E2E_REDIS_URL:+, redis}) on http://127.0.0.1:$BACKEND_PORT"
  exec "$E2E_PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$BACKEND_PORT"
}

# Python with the running stack's backend settings (database, ENV_FILE, edition),
# for one-off jobs a test needs - e.g. one run of the setup-email sender.
run_python() {
  backend_env "$DB_NAME"
  cd "$REPO_DIR/backend"
  exec "$E2E_PYTHON" "$@"
}

# Copies frontend/ into the cache so e2e builds never touch the developer's dist/,
# .env or the committed widget/loader bundles, and so the OSS edition can leave out
# the enterprise module. Prints rsync's change list (empty = nothing changed).
sync_frontend_copy() {
  local dest="$1"
  [[ -d "$NODE_MODULES" ]] || die "no frontend node_modules at $NODE_MODULES (run npm ci in frontend/, or set E2E_FRONTEND_NODE_MODULES)"
  mkdir -p "$dest"
  # The loader bundle is generated inside the copy (build_loader), so keep rsync off it.
  local excludes=(--exclude node_modules --exclude 'dist*' --exclude '.env*' --exclude e2e --exclude coverage
                  --exclude public/webclient/chattermate.min.js)
  if [[ "$EDITION" == oss ]]; then excludes+=(--exclude src/modules/enterprise); fi
  rsync -a --delete -i "${excludes[@]}" "$REPO_DIR/frontend/" "$dest/"
  ln -sfn "$NODE_MODULES" "$dest/node_modules"
}

widget_assets_dir() { echo "$CACHE_DIR/widget-assets-$EDITION"; }

# The widget bundle the backend serves at /assets, built from the current source
# (backend/assets holds the committed production build, which may lag the source).
build_widget() {
  local src="$1" out
  out="$(widget_assets_dir)"
  (cd "$src" && node_modules/.bin/vite build --config vite.widget.config.ts --outDir "$out" --emptyOutDir --logLevel warn) >&2
  # Same post-steps as scripts/build-widget.ts: the stylesheet can land in unused/,
  # and only widget.js + widget.css belong in the assets dir (vite also copies public/).
  if [[ ! -f "$out/widget.css" ]]; then cp "$(ls "$out"/unused/*.css | head -n 1)" "$out/widget.css"; fi
  find "$out" -mindepth 1 -maxdepth 1 ! -name widget.js ! -name widget.css -exec rm -rf {} +
}

# The embed loader (chattermate.min.js), built from source into the dashboard copy's
# public/ so vite ships it in the build — the same bundle build-webclient-*.ts make
# (scripts/loader-build.ts, which also compacts the loader's template-literal CSS).
build_loader() {
  local src="$1"
  (cd "$src" && node_modules/.bin/tsx scripts/loader-build.ts public/webclient/chattermate.min.js \
    "http://127.0.0.1:$BACKEND_PORT/api/v1" "$(widget_frame_url)") >&2
}

# One copy of frontend/ feeds all three builds: loader, widget, dashboard.
build_frontend() {
  local src="$CACHE_DIR/frontend-$EDITION" out="$CACHE_DIR/dist-$EDITION" changes
  # The loader has the frame host built in: a different one needs a fresh build
  local frame_stamp="$CACHE_DIR/frame-url-$EDITION"
  changes="$(sync_frontend_copy "$src")"
  if [[ -n "$changes" || ! -f "$out/index.html" || ! -f "$(widget_assets_dir)/widget.js" || -n "${E2E_REBUILD_FRONTEND:-}" \
        || "$(cat "$frame_stamp" 2>/dev/null)" != "$(widget_frame_url)" ]]; then
    log "building loader, widget and dashboard ($EDITION)"
    build_loader "$src"
    build_widget "$src"
    (cd "$src" && node_modules/.bin/vite build --outDir "$out" --emptyOutDir --logLevel warn) >&2
    widget_frame_url > "$frame_stamp"
  fi
  # Runtime config: what docker-entrypoint.sh writes in a real deployment.
  local setup_widget=""
  if [[ "$EDITION" != oss && -f "$ENTERPRISE_E2E_DIR/.env.e2e" ]]; then
    setup_widget="$(source "$ENTERPRISE_E2E_DIR/.env.e2e"; echo "${SETUP_WIDGET_ID:-}")"
  fi
  cat > "$out/config.js" <<EOF
self.APP_CONFIG = {
  API_URL: "http://127.0.0.1:$BACKEND_PORT/api/v1",
  WS_URL: "ws://127.0.0.1:$BACKEND_PORT",
  WIDGET_URL: "http://127.0.0.1:$BACKEND_PORT",
  SETUP_WIDGET_ID: "$setup_widget",
  NODE_ENV: "production"
};
EOF
}

run_frontend() {
  record_self frontend
  build_frontend
  cd "$CACHE_DIR/frontend-$EDITION"
  log "dashboard on http://127.0.0.1:$FRONTEND_PORT"
  exec node_modules/.bin/vite preview --outDir "$CACHE_DIR/dist-$EDITION" --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort
}

run_fake_llm() {
  record_self fake-llm
  cd "$E2E_DIR"
  exec node services/fake-llm/server.ts --port "$FAKE_LLM_PORT"
}

run_fake_externals() {
  record_self fake-externals
  cd "$E2E_DIR"
  exec node services/fake-externals/server.ts --port "$FAKE_EXTERNALS_PORT"
}

run_fake_mcp() {
  record_self fake-mcp
  cd "$E2E_DIR"
  exec node services/fake-mcp/server.ts --port "$FAKE_MCP_PORT"
}

run_fake_smtp_relay() {
  record_self fake-smtp-relay
  cd "$E2E_DIR"
  exec node services/fake-smtp-relay/server.ts --port "$FAKE_SMTP_RELAY_PORT" --smtp-port "$FAKE_SMTP_RELAY_SMTP_PORT"
}

run_fake_sso() {
  record_self fake-sso
  cd "$E2E_DIR"
  exec node services/fake-sso/server.ts --port "$FAKE_SSO_PORT"
}

run_customer_site() {
  record_self customer-site
  cd "$E2E_DIR"
  exec node services/customer-site/server.ts --port "$CUSTOMER_SITE_PORT" --legacy-port "$CUSTOMER_SITE_LEGACY_PORT" \
    --api "http://127.0.0.1:$BACKEND_PORT/api/v1" \
    --loader "http://127.0.0.1:$FRONTEND_PORT/webclient/chattermate.min.js"
}

# SMTP capture (Mailpit): everything the backend emails — email-channel replies,
# account emails, notifications — lands here, readable through its API
# (src/fakes/mailbox.ts).
run_mail() {
  command -v mailpit >/dev/null || die "mailpit not found (brew install mailpit, or see https://mailpit.axllent.org)"
  record_self mail
  cd "$E2E_DIR"
  exec mailpit --smtp "127.0.0.1:$MAIL_SMTP_PORT" --listen "127.0.0.1:$MAIL_WEB_PORT" --disable-version-check --quiet
}

# Python run before a knowledge tick: the SSRF guard lets through
# http://127.0.0.1:$CUSTOMER_SITE_PORT/ and judges every other URL as production does.
# The crawler checks twice, the URL and then the address it dials, so both are told.
trust_customer_site() {
  cat <<PY
import app.core.outbound_http as h
import app.knowledge.url_safety as u
_guarded, _vet = u.resolves_to_blocked_host, h._vet
u.resolves_to_blocked_host = lambda url: False if url.startswith('http://127.0.0.1:$CUSTOMER_SITE_PORT/') else _guarded(url)
h._vet = lambda host, port: [host] if (host, port) == ('127.0.0.1', $CUSTOMER_SITE_PORT) else _vet(host, port)
PY
}

# One pass of a worker production runs on a loop (docker-compose's knowledge_processor,
# ticket_investigator, crm_sync), with the backend's exact environment.
run_tick() {
  local import
  case "${1:-}" in
    crm-sync) import="from app.workers.crm_sync import run_sync_pass as tick" ;;
    # The crawler refuses loopback (SSRF guard), and the pretend customer site is
    # on loopback. Trust exactly that one origin, here in the harness only, so a
    # website source runs the real crawler against it.
    knowledge) import="$(trust_customer_site)
from app.workers.knowledge_processor import run_processor as tick" ;;
    # Its main() routes socket emits through Redis and loads extensions first; so must a tick.
    ticket-lifecycle) import="from app.core.socketio import configure_socketio; configure_socketio(); from app.channels.app_hooks import load_extensions; load_extensions(); from app.workers.ticket_investigator import run_ticket_lifecycle as tick" ;;
    *) die "unknown worker '${1:-}' (crm-sync | knowledge | ticket-lifecycle)" ;;
  esac
  backend_env "$DB_NAME"
  export WIDGET_ASSETS_DIR; WIDGET_ASSETS_DIR="$(widget_assets_dir)"
  cd "$REPO_DIR/backend"
  "$E2E_PYTHON" -c "import asyncio
$import
asyncio.run(tick())"
}

# Healthy means this checkout's own process answers: with its port taken, ours exits
# while whatever took it passes the health check.
wait_for() {
  local name="$1" url="$2" timeout="$3" i
  for ((i = 0; i < timeout; i++)); do
    if service_holds_its_ports "$name"; then
      if curl -fsS -o /dev/null "$url" 2>/dev/null; then log "$name is up"; return; fi
    elif ! service_alive "$name"; then
      tail -n 40 "$STATE_DIR/$name.log" >&2; die "$name exited during startup (log: $STATE_DIR/$name.log)"
    fi
    sleep 1
  done
  die "$name not healthy after ${timeout}s (log: $STATE_DIR/$name.log)"
}

start_bg() {
  local name="$1"
  if service_alive "$name" || service_holds_its_ports "$name"; then log "$name already running"; return; fi
  # Again, right before launching: another checkout may have started since the first check
  require_own_ports "$name"
  "$0" "$name" >"$STATE_DIR/$name.log" 2>&1 &
  echo $! >"$STATE_DIR/$name.pid"
}

signal_stop() {
  local pid
  pid="$(service_pid "$1")"
  [[ -n "$pid" ]] || return 0
  # The service is exec'd, so this pid is the server itself; its children go with it.
  pkill -TERM -P "$pid" 2>/dev/null || true
  kill -TERM "$pid" 2>/dev/null || true
}

# The pid file goes only once the ports are released, so an `up` straight after a
# `down` never finds a port held by a process it no longer knows as its own.
wait_stopped() {
  local name="$1" pid port i
  pid="$(service_pid "$name")"
  [[ -n "$pid" ]] || return 0
  for port in $(service_ports "$name"); do
    for ((i = 0; i < STOP_TIMEOUT; i++)); do
      holds_port "$port" "$pid" || break
      sleep 1
    done
    ((i < STOP_TIMEOUT)) || die "$name (pid $pid) still holds port $port after ${STOP_TIMEOUT}s"
  done
  rm -f "$STATE_DIR/$name.pid" "$STATE_DIR/$name.self"
}

cmd_up() {
  require_own_ports "${SERVICES[@]}"
  mkdir -p "$STATE_DIR"
  start_bg fake-llm
  wait_for fake-llm "http://127.0.0.1:$FAKE_LLM_PORT/health" 30
  start_bg fake-externals
  wait_for fake-externals "http://127.0.0.1:$FAKE_EXTERNALS_PORT/health" 30
  start_bg fake-mcp
  wait_for fake-mcp "http://127.0.0.1:$FAKE_MCP_PORT/health" 30
  start_bg fake-smtp-relay
  wait_for fake-smtp-relay "http://127.0.0.1:$FAKE_SMTP_RELAY_PORT/health" 30
  start_bg fake-sso
  wait_for fake-sso "http://127.0.0.1:$FAKE_SSO_PORT/health" 30
  start_bg customer-site
  wait_for customer-site "http://127.0.0.1:$CUSTOMER_SITE_PORT/health" 30
  wait_for customer-site "http://127.0.0.1:$CUSTOMER_SITE_LEGACY_PORT/health" 30
  start_bg mail
  wait_for mail "http://127.0.0.1:$MAIL_WEB_PORT/livez" 30
  start_bg backend
  wait_for backend "http://127.0.0.1:$BACKEND_PORT/health" 180
  start_bg frontend
  wait_for frontend "http://127.0.0.1:$FRONTEND_PORT/config.js" 300
  log "stack ready — dashboard http://127.0.0.1:$FRONTEND_PORT"
}

# Playwright reuses whatever answers on the ports, so it runs this first and waits for the
# line on stdout (portCheck in playwright.config.ts).
cmd_check() {
  require_own_ports "${SERVICES[@]}"
  echo "ports ok"
}

cmd_down() {
  local i
  for ((i = ${#SERVICES[@]} - 1; i >= 0; i--)); do signal_stop "${SERVICES[i]}"; done
  for ((i = ${#SERVICES[@]} - 1; i >= 0; i--)); do wait_stopped "${SERVICES[i]}"; done
  log "stack stopped"
}

cmd_reset() {
  require_own_ports "${SERVICES[@]}"
  mkdir -p "$STATE_DIR"
  signal_stop backend
  wait_stopped backend
  if port_in_use "$BACKEND_PORT"; then die "cannot reset: this checkout's backend was not started by stack.sh up; stop it where it runs"; fi
  start_bg backend
  wait_for backend "http://127.0.0.1:$BACKEND_PORT/health" 180
}

case "${1:-}" in
  up) cmd_up ;;
  down) cmd_down ;;
  reset) cmd_reset ;;
  check) cmd_check ;;
  logs) tail -n 100 -f "$STATE_DIR/${2:-backend}.log" ;;
  tick) run_tick "${2:-}" ;;
  backend) run_backend ;;
  frontend) run_frontend ;;
  fake-llm) run_fake_llm ;;
  fake-externals) run_fake_externals ;;
  fake-mcp) run_fake_mcp ;;
  fake-smtp-relay) run_fake_smtp_relay ;;
  fake-sso) run_fake_sso ;;
  customer-site) run_customer_site ;;
  mail) run_mail ;;
  python) shift; run_python "$@" ;;
  *) sed -n '2,22p' "$0"; exit 1 ;;
esac
