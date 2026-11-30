#!/usr/bin/env bash
# Compila a interface web. Com internet: (cd frontend && npm install). Sem internet, aponte NODE_PATH para módulos locais.
set -euo pipefail
cd "$(dirname "$0")/../frontend"
node build.mjs --out ../build/frontend "$@"
