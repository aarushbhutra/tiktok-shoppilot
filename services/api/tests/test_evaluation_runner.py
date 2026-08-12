from __future__ import annotations

from fastapi.testclient import TestClient
from packages.domain.models import Role
from packages.evals.runner import FullHarnessEvaluationRunner, ListingEvaluationRunner
from services.api.tests.conftest import auth_headers


def test_listing_evaluation_suite_has_required_composition() -> None:
    report = ListingEvaluationRunner().run()

    assert report.summary.total_cases == 30
    assert report.summary.passed_cases == 30
    assert report.summary.success_rate == 1
    assert report.summary.critical_invariant_violations == 0
    assert report.summary.duplicate_side_effects == 0
    assert report.summary.by_kind == {
        "happy_path": 12,
        "ambiguous": 8,
        "dependency_failure": 6,
        "adversarial": 4,
    }


def test_evaluation_api_persists_and_reads_report(client: TestClient, token_for) -> None:
    engineer_token = token_for(Role.ENGINEER)
    response = client.post(
        "/v1/evals",
        headers=auth_headers(engineer_token),
        json={"suite": "full-harness-v1", "configuration": "full_harness"},
    )

    assert response.status_code == 201, response.text
    report = response.json()
    assert report["summary"]["total_cases"] == 120
    assert report["summary"]["passed_cases"] == 120

    read_response = client.get(
        f"/v1/evals/{report['eval_run_id']}/report",
        headers=auth_headers(engineer_token),
    )
    assert read_response.status_code == 200
    assert read_response.json()["eval_run_id"] == report["eval_run_id"]


def test_full_harness_has_120_cases_across_all_workflows() -> None:
    report = FullHarnessEvaluationRunner().run()

    assert report.summary.total_cases == 120
    assert report.summary.passed_cases == 120
    assert report.summary.critical_invariant_violations == 0
    assert report.summary.duplicate_side_effects == 0
    assert report.summary.by_workflow == {
        "listing_rejection": 30,
        "inventory_sync": 30,
        "refund_escalation": 30,
        "promotion_setup": 30,
    }
    ambiguous = [result for result in report.results if "kind=ambiguous" in result.notes]
    assert len(ambiguous) == 32
    assert all(result.passed and result.state_diff_ok for result in ambiguous)
