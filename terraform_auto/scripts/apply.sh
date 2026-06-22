#!/usr/bin/env bash
# Executa terraform apply em um ambiente específico (requer plan prévio)
# Uso: ./scripts/apply.sh dev
set -euo pipefail

ENV="${1:-}"

if [[ -z "${ENV}" ]]; then
  echo "Uso: $0 <ambiente>  (dev | hml | prod)"
  exit 1
fi

# Proteção extra: exige confirmação para prod
if [[ "${ENV}" == "prod" ]]; then
  read -r -p "Você tem certeza que quer aplicar em PROD? Digite 'prod' para confirmar: " confirm
  if [[ "${confirm}" != "prod" ]]; then
    echo "Operação cancelada."
    exit 1
  fi
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_DIR="${SCRIPT_DIR}/../environments/${ENV}"
PLAN_FILE="${ENV_DIR}/${ENV}.tfplan"

if [[ ! -f "${PLAN_FILE}" ]]; then
  echo "Plan não encontrado. Execute ./scripts/plan.sh ${ENV} primeiro."
  exit 1
fi

echo "Aplicando plan no ambiente: ${ENV}"
terraform -chdir="${ENV_DIR}" apply "${ENV}.tfplan"
