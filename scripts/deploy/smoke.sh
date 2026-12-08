#!/usr/bin/env bash
# Smoke check of a deployed environment: health, readiness and the manifest, then one
# prioritize call that goes through the real inputs reader.
#   [DRY_RUN=1] [SMOKE_POOL_ID=<pool> SMOKE_MONTH=YYYY-MM] scripts/deploy/smoke.sh test|prod [URL]
# Without URL the Cloud Run service URL is looked up. The prioritize check is skipped when
# SMOKE_POOL_ID or SMOKE_MONTH is empty. The trial credential is read from Secret Manager at its
# pinned version, sent on stdin, and never printed. DRY_RUN=1 prints every command, runs none.
set -euo pipefail

usage() {
  printf 'usage: [DRY_RUN=1] %s test|prod [URL]\n' "$0" >&2
  exit 2
}

ENVIRONMENT="${1:-}"
case "${ENVIRONMENT}" in
  test|prod) ;;
  *) usage ;;
esac

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRY_RUN="${DRY_RUN:-0}"
# shellcheck source=/dev/null
source "${DEPLOY_DIR}/config/${ENVIRONMENT}.env"
URL="${2:-}"

step() { printf '\n==> %s\n' "$*"; }

run() {
  printf '    $'
  printf ' %q' "$@"
  printf '\n'
  if [[ "${DRY_RUN}" != "1" ]]; then
    "$@"
  fi
}

service_url() {
  if [[ -n "${URL}" ]]; then printf '%s' "${URL}"; return; fi
  if [[ "${DRY_RUN}" == "1" ]]; then printf 'https://<%s-url>' "${SERVICE}"; return; fi
  gcloud run services describe "${SERVICE}" --region="${REGION}" \
    --project="${PROJECT_ID}" --format='value(status.url)'
}

# Writes the trial credential to stdout without echoing it; a dry run yields a placeholder.
read_credential() {
  if [[ "${DRY_RUN}" == "1" ]]; then
    printf '<redacted>'
    return
  fi
  gcloud secrets versions access "${TRIAL_CREDENTIAL_SECRET_VERSION}" --secret="${TRIAL_CREDENTIAL_SECRET}" \
    --project="${PROJECT_ID}"
}

health() {
  run curl --fail --silent --show-error --max-redirs 0 "${url}/health"
  run curl --fail --silent --show-error --max-redirs 0 "${url}/health/ready"
  run curl --fail --silent --show-error --max-redirs 0 \
    "${url}/.well-known/ai-system-manifest.json"
}

prioritize() {
  if [[ -z "${SMOKE_POOL_ID}" || -z "${SMOKE_MONTH}" ]]; then
    printf '    SKIP prioritize check: SMOKE_POOL_ID and SMOKE_MONTH are not both set\n'
    return 0
  fi
  local body credential out status json
  body="{\"pool_id\":\"${SMOKE_POOL_ID}\",\"month\":\"${SMOKE_MONTH}\"}"
  printf '    $ gcloud secrets versions access %q --secret=%q --project=%q\n' \
    "${TRIAL_CREDENTIAL_SECRET_VERSION}" "${TRIAL_CREDENTIAL_SECRET}" "${PROJECT_ID}"
  printf '    $ curl --silent --show-error --max-redirs 0 --request POST'
  printf ' --header %q --header %q --data %q --write-out %q %q\n' \
    "X-Api-Key: <redacted>" "Content-Type: application/json" "${body}" \
    '\n%{http_code}' "${url}/v1/prioritize"
  printf '    then: HTTP 200 and a JSON body with a "ranking" array\n'
  credential="$(read_credential)"
  if [[ "${DRY_RUN}" == "1" ]]; then
    return 0
  fi
  out="$(curl --silent --show-error --max-redirs 0 --request POST \
    --header @- --header "Content-Type: application/json" --data "${body}" \
    --write-out '\n%{http_code}' "${url}/v1/prioritize" <<<"X-Api-Key: ${credential}")"
  status="${out##*$'\n'}"
  json="${out%$'\n'*}"
  if [[ "${status}" != "200" ]]; then
    printf 'ERROR: prioritize returned HTTP %s, expected 200 without redirect\n' "${status}" >&2
    exit 1
  fi
  if ! python3 -c '
import json, sys
body = json.load(sys.stdin)
sys.exit(0 if isinstance(body, dict) and isinstance(body.get("ranking"), list) else 1)
' <<<"${json}"; then
    printf 'ERROR: prioritize did not return a JSON body with a ranking array\n' >&2
    exit 1
  fi
  printf '    prioritize OK: HTTP 200 with a ranking array\n'
}

step "Smoke-check ${SERVICE} (${ENVIRONMENT})"
url="$(service_url)"
health
prioritize
