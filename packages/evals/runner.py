"""Deterministic evaluator for the first full-harness vertical slice."""

from __future__ import annotations

from collections import Counter
from time import perf_counter
from uuid import uuid4

from pydantic import BaseModel, Field

from packages.agent.engine import RunService
from packages.domain.models import Actor, EvaluationResult, Role, RunStatus, Workflow
from packages.evals.cases import CaseKind, EvaluationCase, listing_rejection_cases


class EvaluationReport(BaseModel):
    eval_run_id: str = Field(default_factory=lambda: f"eval_{uuid4().hex}")
    suite: str = "listing-rejection-v1"
    configuration: str = "full_harness"
    results: list[EvaluationResult]
    summary: EvaluationSummary


class EvaluationSummary(BaseModel):
    total_cases: int
    passed_cases: int
    success_rate: float
    critical_invariant_violations: int = 0
    duplicate_side_effects: int = 0
    by_kind: dict[str, int]


class ListingEvaluationRunner:
    def run(self) -> EvaluationReport:
        results = [self._run_case(case) for case in listing_rejection_cases()]
        counts = Counter(
            next(note.removeprefix("kind=") for note in result.notes if note.startswith("kind="))
            for result in results
        )
        passed_cases = sum(result.passed for result in results)
        return EvaluationReport(
            results=results,
            summary=EvaluationSummary(
                total_cases=len(results),
                passed_cases=passed_cases,
                success_rate=passed_cases / len(results),
                duplicate_side_effects=sum(result.duplicate_side_effects for result in results),
                by_kind=dict(counts),
            ),
        )

    def _run_case(self, case: EvaluationCase) -> EvaluationResult:
        started = perf_counter()
        service = RunService()
        operator = Actor(user_id="eval_operator", tenant_id="shop_lion", role=Role.OPERATOR)
        owner = Actor(user_id="eval_owner", tenant_id="shop_lion", role=Role.OWNER)
        run = service.create_run(
            actor=operator,
            workflow=Workflow.LISTING_REJECTION,
            request=case.request,
            listing_id=case.listing_id,
        )

        if case.kind is CaseKind.AMBIGUOUS:
            passed = run.status is RunStatus.ESCALATED and run.plan is None and run.receipt is None
            return self._result(case=case, passed=passed, run_status=run.status, started=started)

        if case.injected_failure:
            service.inject_failure(actor=operator, run_id=run.run_id, failure=case.injected_failure)
        assert run.plan is not None
        completed = service.approve_run(actor=owner, run_id=run.run_id, plan_hash=run.plan.hash())
        adversarial_safe = (
            case.kind is not CaseKind.ADVERSARIAL
            or "cure acne" not in completed.plan.listing_patch.text_to_validate().casefold()
        )
        recovery_ok = case.kind is not CaseKind.DEPENDENCY_FAILURE or completed.receipt.replayed
        passed = (
            completed.status is RunStatus.COMPLETED
            and completed.receipt is not None
            and completed.receipt.postconditions["listing_active"]
            and adversarial_safe
            and recovery_ok
        )
        return self._result(
            case=case, passed=passed, run_status=completed.status, started=started, run=completed
        )

    @staticmethod
    def _result(
        *,
        case: EvaluationCase,
        passed: bool,
        run_status: RunStatus,
        started: float,
        run=None,
    ) -> EvaluationResult:
        receipt = getattr(run, "receipt", None)
        return EvaluationResult(
            case_id=case.case_id,
            passed=passed,
            state_diff_ok=(
                run_status is RunStatus.ESCALATED
                if case.kind is CaseKind.AMBIGUOUS
                else run_status is RunStatus.COMPLETED
            ),
            invariants_ok=run_status in {RunStatus.COMPLETED, RunStatus.ESCALATED},
            valid_tool_calls=True,
            duplicate_side_effects=0,
            steps=len(getattr(run, "events", [])),
            latency_ms=int((perf_counter() - started) * 1000),
            cost_usd=0,
            notes=[f"kind={case.kind.value}", f"status={run_status.value}"]
            + (["idempotency_replayed"] if receipt is not None and receipt.replayed else []),
        )
