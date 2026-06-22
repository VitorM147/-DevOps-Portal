#!/usr/bin/env bash
# Inicializa todos os ambientes de uma vez
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENVS_DIR="${SCRIPT_DIR}/../environments"

for env in dev hml prod; do
  echo "=============================="
  echo " terraform init → ${env}"
  echo "=============================="
  terraform -chdir="${ENVS_DIR}/${env}" init -upgrade
done

echo "Todos os ambientes inicializados com sucesso."
