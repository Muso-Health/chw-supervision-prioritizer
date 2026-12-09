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


SMOKE_POOL = "08466f80-61e9-564b-85d1-576eca0531d8"


def config_values(environment: str) -> dict[str, str]:
    lines = (CONFIG / f"{environment}.env").read_text().splitlines()
    pairs = (line.split("=", 1) for line in lines if line and not line.startswith("#"))
    return {key: value for key, value in pairs}


def test_test_smokes_a_known_pool_and_month_unless_the_environment_overrides() -> None:
    values = config_values("test")
    assert values["SMOKE_POOL_ID"] == "${SMOKE_POOL_ID:-" + SMOKE_POOL + "}"
    assert values["SMOKE_MONTH"] == "${SMOKE_MONTH:-2026-11}"


def test_the_test_smoke_body_is_a_valid_request() -> None:
    schema = json.loads((ROOT / "src/apps/api/contract/prioritize_request.schema.json").read_text())
    Draft202012Validator(schema).validate({"pool_id": SMOKE_POOL, "month": "2026-11"})


def test_prod_smoke_pool_and_month_are_empty_unless_the_environment_sets_them() -> None:
    values = config_values("prod")
    assert values["SMOKE_POOL_ID"] == "${SMOKE_POOL_ID:-}"
    assert values["SMOKE_MONTH"] == "${SMOKE_MONTH:-}"


@pytest.mark.parametrize("environment", ["test", "prod"])
def test_every_project_reference_is_musohealth(environment: str) -> None:
    values = config_values(environment)
    assert values["PROJECT_ID"] == "musohealth"
    assert values["BIGQUERY_PROJECT"] == "musohealth"
    assert values["REGISTRY"] == "europe-west1-docker.pkg.dev/musohealth/services"
    assert values["SERVICE_ACCOUNT"] == "chw-prioritizer-run@musohealth.iam.gserviceaccount.com"
    assert "chw-prioritizer-test" not in str(values)
    assert "chw-prioritizer-prod" not in str(values)


@pytest.mark.parametrize(("environment", "source"), [("test", "catalog"), ("prod", "file")])
def test_each_environment_loads_the_config_file_baked_into_the_image(
    environment: str, source: str
) -> None:
    assert config_values(environment)["CONFIG_SOURCE"] == source
    assert "COPY config.example.json ./" in (ROOT / "Dockerfile").read_text()


def test_test_reads_its_config_from_the_test_catalog() -> None:
    values = config_values("test")
    assert values["CONFIG_SOURCE"] == "catalog"
    assert values["CATALOG_AI_SYSTEM_SLUG"] == "chw-supervision-prioritizer"
    assert values["CATALOG_BASE_URL"] == "https://data-catalog-engine-test-uh7dztocmq-uc.a.run.app"
    assert values["CATALOG_API_KEY_SECRET"] == "prioritizer-catalog-service-key"
    assert values["CATALOG_API_KEY_SECRET_VERSION"] == "1"
    assert not values["CATALOG_BASE_URL"].rstrip("/").endswith("/service")


@pytest.mark.parametrize("environment", ["test", "prod"])
def test_each_environment_keeps_its_service_region_and_data_location(environment: str) -> None:
    values = config_values(environment)
    assert values["SERVICE"] == f"chw-supervision-prioritizer-{environment}"
    assert values["REGION"] == "europe-west1"
    assert values["IMAGE_NAME"] == "chw-supervision-prioritizer"
    assert values["BIGQUERY_DATASET"] == "chw_priority"
    assert values["TRIAL_CREDENTIAL_SECRET"] == "prioritizer-trial-credential"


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


def test_prod_keeps_the_file_source_and_the_catalog_placeholders() -> None:
    values = config_values("prod")
    assert values["CONFIG_SOURCE"] == "file"
    assert values["CATALOG_AI_SYSTEM_SLUG"] == "REPLACE_WITH_CATALOG_AI_SYSTEM_SLUG"
    assert values["CATALOG_BASE_URL"] == "https://catalog.example.org"
    assert values["CATALOG_API_KEY_SECRET"] == "prioritizer-catalog-api-key"
    assert values["CATALOG_API_KEY_SECRET_VERSION"] == "1"


def test_promote_refuses_the_catalog_source_with_the_placeholder_slug() -> None:
    body = text()
    guard = body.index(
        '"${CONFIG_SOURCE}" == "catalog" && "${CATALOG_AI_SYSTEM_SLUG}" == REPLACE_WITH_*'
    )
    assert guard < body.index("\nbuild\n")
    assert "exit 1" in body[guard : guard + 300]
