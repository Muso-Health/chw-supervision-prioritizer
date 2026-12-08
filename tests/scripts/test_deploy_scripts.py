"""Static guards only: agents never execute the deploy script, not even as a dry run."""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
PROMOTE = ROOT / "scripts/deploy/promote.sh"
SMOKE = ROOT / "scripts/deploy/smoke.sh"
CONFIG = ROOT / "scripts/deploy/config"
SCRIPTS = [PROMOTE, SMOKE]


def text() -> str:
    return PROMOTE.read_text()


def smoke_text() -> str:
    return SMOKE.read_text()


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_the_script_is_executable_and_parses(script: Path) -> None:
    assert os.access(script, os.X_OK)
    subprocess.run(["bash", "-n", str(script)], check=True)


def test_it_takes_test_or_prod_only() -> None:
    assert re.search(r"test\|prod\)", text())
    assert "usage" in text().lower()


def test_prod_requires_confirmation_before_any_command() -> None:
    body = text()
    guard = body.index('CONFIRM_PROD:-}" != "yes"')
    first_cloud_call = min(body.index(word) for word in ("run gcloud", '/smoke.sh"'))
    assert guard < first_cloud_call


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_every_cloud_command_goes_through_the_dry_run_wrapper_or_a_dry_run_check(
    script: Path,
) -> None:
    body = script.read_text()
    lines = [line.strip() for line in body.splitlines()]
    for index, line in enumerate(lines):
        if re.match(r"(\S+=\"?\$\()?(gcloud|curl|docker) ", line):
            assert any("DRY_RUN" in before for before in lines[max(0, index - 4) : index]), line
    assert 'DRY_RUN="${DRY_RUN:-0}"' in body


def test_it_builds_then_deploys_then_smokes() -> None:
    body = text()
    assert body.index("\nbuild\n") < body.index("\ndeploy\n") < body.index("\nsmoke\n")
    assert '"${DEPLOY_DIR}/smoke.sh" "${ENVIRONMENT}"' in body
    assert "export DRY_RUN" in body


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_secrets_are_never_printed(script: Path) -> None:
    body = script.read_text()
    assert not re.search(r"(echo|printf)[^\n]*\$\{?(credential|CREDENTIAL|API_KEY)", body)


def test_secrets_are_mounted_at_pinned_versions_from_the_env() -> None:
    body = text()
    assert "--allow-unauthenticated" in body
    assert (
        '--set-secrets="PRIORITIZER_TRIAL_CREDENTIAL='
        "${TRIAL_CREDENTIAL_SECRET}:${TRIAL_CREDENTIAL_SECRET_VERSION},"
        "PRIORITIZER_CATALOG_API_KEY="
        '${CATALOG_API_KEY_SECRET}:${CATALOG_API_KEY_SECRET_VERSION}"'
    ) in body


@pytest.mark.parametrize("path", [*SCRIPTS, *CONFIG.glob("*.env")], ids=lambda p: p.name)
def test_no_secret_is_ever_read_or_mounted_at_latest(path: Path) -> None:
    assert "latest" not in path.read_text().replace("latest `computed_at`", "")


@pytest.mark.parametrize("environment", ["test", "prod"])
def test_each_environment_pins_its_secret_versions(environment: str) -> None:
    config = (CONFIG / f"{environment}.env").read_text()
    assert "\nTRIAL_CREDENTIAL_SECRET_VERSION=1\n" in config
    assert "\nCATALOG_API_KEY_SECRET_VERSION=1\n" in config


def test_smoke_checks_health_readiness_and_the_manifest_first() -> None:
    body = smoke_text()
    checks = [body.index(p) for p in ('/health"', "/health/ready", "ai-system-manifest.json")]
    assert checks == sorted(checks)
    assert checks[-1] < body.index("/v1/prioritize")


def test_smoke_reads_the_trial_credential_at_its_pinned_version() -> None:
    body = smoke_text()
    assert (
        'gcloud secrets versions access "${TRIAL_CREDENTIAL_SECRET_VERSION}"'
        ' --secret="${TRIAL_CREDENTIAL_SECRET}"'
    ) in body


def test_smoke_posts_to_prioritize_with_the_credential_header_and_no_redirect() -> None:
    body = smoke_text()
    call = body[body.index("prioritize() {") :]
    assert "--max-redirs 0" in call
    assert "--request POST" in call
    assert "Content-Type: application/json" in call
    assert "--header @-" in call
    assert '<<<"X-Api-Key: ${credential}"' in call
    assert '"${url}/v1/prioritize"' in call
    assert '"${status}" != "200"' in call


def test_smoke_requires_a_ranking_array_in_a_json_body() -> None:
    body = smoke_text()
    assert "json.load" in body
    assert 'isinstance(body.get("ranking"), list)' in body


def test_smoke_body_follows_the_committed_request_schema() -> None:
    line = next(x for x in smoke_text().splitlines() if x.strip().startswith("body="))
    raw = line.split("=", 1)[1].strip().strip('"').replace('\\"', '"')
    sample = raw.replace("${SMOKE_POOL_ID}", "site-1").replace("${SMOKE_MONTH}", "2026-11")
    schema = json.loads((ROOT / "src/apps/api/contract/prioritize_request.schema.json").read_text())
    Draft202012Validator(schema).validate(json.loads(sample))


def test_smoke_skips_the_prioritize_check_without_a_pool_and_month() -> None:
    body = smoke_text()
    guard = body.index('if [[ -z "${SMOKE_POOL_ID}" || -z "${SMOKE_MONTH}" ]]; then')
    notice = body.index("SKIP", guard)
    assert body.index("return 0", notice) < body.index("credential=", guard)


def test_smoke_dry_run_prints_the_prioritize_call_with_the_credential_masked() -> None:
    call = smoke_text()[smoke_text().index("prioritize() {") :]
    assert "X-Api-Key: <redacted>" in call
    printed = call.index("X-Api-Key: <redacted>")
    assert printed < call.index('if [[ "${DRY_RUN}" == "1" ]]; then')
    assert "printf '<redacted>'" in smoke_text()


@pytest.mark.parametrize("environment", ["test", "prod"])
def test_smoke_pool_and_month_can_come_from_the_environment(environment: str) -> None:
    config = (CONFIG / f"{environment}.env").read_text()
    assert "\nSMOKE_POOL_ID=${SMOKE_POOL_ID:-}\n" in config
    assert "\nSMOKE_MONTH=${SMOKE_MONTH:-}\n" in config


@pytest.mark.parametrize("environment", ["test", "prod"])
def test_each_environment_has_a_config_without_secret_values(environment: str) -> None:
    config = (CONFIG / f"{environment}.env").read_text()
    for key in ("PROJECT_ID=", "REGION=", "SERVICE=", "TRIAL_CREDENTIAL_SECRET="):
        assert key in config
    assert not re.search(r"(?i)(password|api_key)=\S", config)


@pytest.mark.parametrize("environment", ["test", "prod"])
def test_each_environment_names_the_bigquery_table(environment: str) -> None:
    config = (CONFIG / f"{environment}.env").read_text()
    assert "BIGQUERY_TABLE=mali_rci_c40_chw_level_supervision_priority_inputs\n" in config


def test_the_bigquery_table_is_mapped_like_the_dataset() -> None:
    body = text()
    assert 'env_vars+=",PRIORITIZER_BIGQUERY_DATASET=${BIGQUERY_DATASET}"' in body
    assert 'env_vars+=",PRIORITIZER_BIGQUERY_TABLE=${BIGQUERY_TABLE}"' in body
