#!/usr/bin/env bash
# Executa terraform plan em um ambiente específico
# Uso: ./scripts/plan.sh dev
set -euo pipefail

ENV="${1:-}"

if [[ -z "${ENV}" ]]; then
  echo "Uso: $0 <ambiente>  (dev | hml | prod)"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_DIR="${SCRIPT_DIR}/../environments/${ENV}"

if [[ ! -d "${ENV_DIR}" ]]; then
  echo "Ambiente '${ENV}' não encontrado em ${ENV_DIR}"
  exit 1
fi

echo "Executando plan no ambiente: ${ENV}"
terraform -chdir="${ENV_DIR}" plan -out="${ENV}.tfplan"
echo "Plan salvo em ${ENV_DIR}/${ENV}.tfplan"
