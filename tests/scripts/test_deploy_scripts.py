"""Static guards only: agents never execute the deploy script, not even as a dry run."""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROMOTE = ROOT / "scripts/deploy/promote.sh"
CONFIG = ROOT / "scripts/deploy/config"


def text() -> str:
    return PROMOTE.read_text()


def test_the_script_is_executable_and_parses() -> None:
    assert os.access(PROMOTE, os.X_OK)
    subprocess.run(["bash", "-n", str(PROMOTE)], check=True)


def test_it_takes_test_or_prod_only() -> None:
    assert re.search(r"test\|prod\)", text())
    assert "usage" in text().lower()


def test_prod_requires_confirmation_before_any_command() -> None:
    body = text()
    guard = body.index('CONFIRM_PROD:-}" != "yes"')
    first_cloud_call = min(body.index(word) for word in ("run gcloud", "run_secret"))
    assert guard < first_cloud_call


def test_every_cloud_command_goes_through_the_dry_run_wrapper_or_a_dry_run_check() -> None:
    lines = [line.strip() for line in text().splitlines()]
    for index, line in enumerate(lines):
        if line.startswith(("gcloud ", "curl ", "docker ")):
            assert any("DRY_RUN" in before for before in lines[max(0, index - 4) : index]), line
    assert 'DRY_RUN="${DRY_RUN:-0}"' in text()


def test_it_builds_then_deploys_then_smokes() -> None:
    body = text()
    assert body.index("\nbuild\n") < body.index("\ndeploy\n") < body.index("\nsmoke\n")


def test_secrets_are_mounted_by_name_and_never_printed() -> None:
    body = text()
    assert "--set-secrets" in body
    assert "--allow-unauthenticated" in body
    assert not re.search(r"(echo|printf)[^\n]*\$\{?(credential|CREDENTIAL|API_KEY)", body)
    assert "<redacted>" in body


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
