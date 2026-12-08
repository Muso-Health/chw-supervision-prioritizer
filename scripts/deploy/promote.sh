#!/usr/bin/env bash
# Release: build -> deploy -> smoke, one environment at a time.
#   scripts/deploy/promote.sh test
#   CONFIRM_PROD=yes scripts/deploy/promote.sh prod
# DRY_RUN=1 prints every command and runs none. prod refuses to start without
# CONFIRM_PROD=yes, even for a dry run. No secret value is ever printed: secrets are mounted
# by Secret Manager name, and the smoke call's credential is held in a variable.
# The image tag is the commit, so prod at the commit test ran reuses test's image.
set -euo pipefail

usage() {
  printf 'usage: [DRY_RUN=1] [CONFIRM_PROD=yes] %s test|prod\n' "$0" >&2
  exit 2
}

ENVIRONMENT="${1:-}"
case "${ENVIRONMENT}" in
  test|prod) ;;
  *) usage ;;
esac

if [[ "${ENVIRONMENT}" == "prod" && "${CONFIRM_PROD:-}" != "yes" ]]; then
  printf 'ERROR: prod needs CONFIRM_PROD=yes\n' >&2
  exit 1
fi

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "${DEPLOY_DIR}" rev-parse --show-toplevel)"
DRY_RUN="${DRY_RUN:-0}"
# shellcheck source=/dev/null
source "${DEPLOY_DIR}/config/${ENVIRONMENT}.env"

TAG="$(git -C "${REPO_ROOT}" rev-parse --short=12 HEAD)"
IMAGE="${REGISTRY}/${IMAGE_NAME}:${TAG}"

step() { printf '\n==> %s\n' "$*"; }

run() {
  printf '    $'
  printf ' %q' "$@"
  printf '\n'
  if [[ "${DRY_RUN}" != "1" ]]; then
    "$@"
  fi
}

# Reads a secret into stdout without echoing it; a dry run yields a placeholder.
run_secret() {
  if [[ "${DRY_RUN}" == "1" ]]; then
    printf '<redacted>'
    return
  fi
  gcloud secrets versions access latest --secret="$1" --project="${PROJECT_ID}"
}

build() {
  step "Build ${IMAGE}"
  if [[ "${DRY_RUN}" != "1" ]] && gcloud artifacts docker images describe "${IMAGE}" \
      --project="${PROJECT_ID}" >/dev/null 2>&1; then
    printf '    already built\n'
    return
  fi
  run gcloud builds submit "${REPO_ROOT}" --tag="${IMAGE}" --project="${PROJECT_ID}"
}

deploy() {
  step "Deploy ${SERVICE} (${ENVIRONMENT})"
  local env_vars
  env_vars="PRIORITIZER_CONFIG_SOURCE=${CONFIG_SOURCE}"
  env_vars+=",PRIORITIZER_CATALOG_BASE_URL=${CATALOG_BASE_URL}"
  env_vars+=",PRIORITIZER_CATALOG_AI_SYSTEM_SLUG=${CATALOG_AI_SYSTEM_SLUG}"
  env_vars+=",PRIORITIZER_INPUTS_SOURCE=${INPUTS_SOURCE}"
  env_vars+=",PRIORITIZER_BIGQUERY_PROJECT=${BIGQUERY_PROJECT}"
  env_vars+=",PRIORITIZER_BIGQUERY_DATASET=${BIGQUERY_DATASET}"
  env_vars+=",PRIORITIZER_BIGQUERY_TABLE=${BIGQUERY_TABLE}"
  run gcloud run deploy "${SERVICE}" \
    --image="${IMAGE}" \
    --region="${REGION}" \
    --project="${PROJECT_ID}" \
    --service-account="${SERVICE_ACCOUNT}" \
    --allow-unauthenticated \
    --set-env-vars="${env_vars}" \
    --set-secrets="PRIORITIZER_TRIAL_CREDENTIAL=${TRIAL_CREDENTIAL_SECRET}:latest,PRIORITIZER_CATALOG_API_KEY=${CATALOG_API_KEY_SECRET}:latest"
}

smoke() {
  step "Smoke-check ${SERVICE}"
  local url
  if [[ "${DRY_RUN}" == "1" ]]; then
    url="https://<${SERVICE}-url>"
  else
    url="$(gcloud run services describe "${SERVICE}" --region="${REGION}" \
      --project="${PROJECT_ID}" --format='value(status.url)')"
  fi
  run curl --fail --silent --show-error --max-redirs 0 "${url}/health"
  run curl --fail --silent --show-error --max-redirs 0 "${url}/health/ready"
  run curl --fail --silent --show-error --max-redirs 0 \
    "${url}/.well-known/ai-system-manifest.json"
  if [[ -n "${SMOKE_POOL_ID}" && -n "${SMOKE_MONTH}" ]]; then
    local credential body
    credential="$(run_secret "${TRIAL_CREDENTIAL_SECRET}")"
    body="{\"pool_id\":\"${SMOKE_POOL_ID}\",\"month\":\"${SMOKE_MONTH}\"}"
    printf '    $ curl -H %s: <redacted> --form-string text=%s %s/v1/prioritize\n' \
      "X-Api-Key" "${body}" "${url}"
    if [[ "${DRY_RUN}" != "1" ]]; then
      curl --fail --silent --show-error --max-redirs 0 --output /dev/null \
        -H "X-Api-Key: ${credential}" --form-string "text=${body}" "${url}/v1/prioritize"
    fi
  fi
}

build
deploy
smoke
step "${SERVICE} runs ${IMAGE}"
