#!/bin/sh
# Compile the stylesheet and interactive components into static/dist with Vite.
# Needs Node.js 20 or newer. Run after changing anything under frontend/ or templates/.
set -eu
PROJECT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$PROJECT_DIR/frontend"
if ! command -v npm >/dev/null 2>&1; then
  printf '%s\n' 'Node.js and npm are required to build the site assets (https://nodejs.org).' >&2
  exit 1
fi
if [ ! -d node_modules ]; then npm ci --no-audit --no-fund; fi
npm run build
