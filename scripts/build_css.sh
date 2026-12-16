#!/usr/bin/env bash
# Builds the CRM, portfolio, and public CSS bundles with Tailwind and DaisyUI.
# No Node needed. Downloads the pinned binaries once into git-ignored folders.
#   scripts/build_css.sh            # one build (minified)
#   scripts/build_css.sh --watch    # rebuild on every change while editing templates
# Commit updated CSS bundles: the runtime serves the checked-in builds.
set -o errexit
set -o pipefail
set -o nounset

TAILWIND_VERSION="4.3.3"
DAISYUI_VERSION="5.7.43"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/tools/bin/tailwindcss"
VENDOR="$ROOT/frontend/vendor"

mkdir -p "$ROOT/tools/bin" "$VENDOR"

if [ ! -x "$BIN" ] || [ "$("$BIN" --help 2>/dev/null | grep -oE 'v[0-9]+\.[0-9]+\.[0-9]+' | head -1)" != "v$TAILWIND_VERSION" ]; then
  echo "downloading tailwindcss v$TAILWIND_VERSION (linux-x64)"
  curl -sSL --fail -o "$BIN" \
    "https://github.com/tailwindlabs/tailwindcss/releases/download/v$TAILWIND_VERSION/tailwindcss-linux-x64"
  chmod +x "$BIN"
fi

for f in daisyui.mjs daisyui-theme.mjs; do
  if [ ! -s "$VENDOR/$f" ] || ! grep -q "$DAISYUI_VERSION" "$VENDOR/.version" 2>/dev/null; then
    echo "downloading daisyui v$DAISYUI_VERSION: $f"
    curl -sSL --fail -o "$VENDOR/$f" \
      "https://github.com/saadeghi/daisyui/releases/download/v$DAISYUI_VERSION/$f"
  fi
done
echo "$DAISYUI_VERSION" > "$VENDOR/.version"

cd "$ROOT"
if [ "${1:-}" = "--watch" ]; then
  "$BIN" -i frontend/site.css -o static/css/site.css --minify --watch &
  site_pid=$!
  "$BIN" -i frontend/portfolio.css -o static/css/portfolio.css --minify --watch &
  portfolio_pid=$!
  trap 'kill "$site_pid" "$portfolio_pid"' EXIT
  "$BIN" -i frontend/app.css -o static/css/app.css --minify --watch
  exit
fi
"$BIN" -i frontend/app.css -o static/css/app.css --minify
"$BIN" -i frontend/site.css -o static/css/site.css --minify
"$BIN" -i frontend/portfolio.css -o static/css/portfolio.css --minify
ls -l static/css/app.css static/css/portfolio.css static/css/site.css
