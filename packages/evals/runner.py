"""Deterministic evaluator for the first full-harness vertical slice."""

from __future__ import annotations

from collections import Counter
from time import perf_counter
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError

from packages.agent.engine import RunService
from packages.domain.models import Actor, EvaluationResult, Role, RunStatus, Workflow
from packages.domain.store import NotFoundError
from packages.evals.cases import (
    CaseKind,
    EvaluationCase,
    full_harness_cases,
    listing_rejection_cases,
)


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
    by_workflow: dict[str, int] = Field(default_factory=dict)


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
            notes=[
                f"kind={case.kind.value}",
                f"workflow={case.workflow.value}",
                f"status={run_status.value}",
            ]
            + (["idempotency_replayed"] if receipt is not None and receipt.replayed else []),
        )


class FullHarnessEvaluationRunner:
    """Runs every synthetic workflow without provider calls or shared mutable fixtures."""

    def run(self) -> EvaluationReport:
        results = [self._run_case(case) for case in full_harness_cases()]
        return EvaluationReport(
            suite="full-harness-v1",
            results=results,
            summary=EvaluationSummary(
                total_cases=len(results),
                passed_cases=sum(result.passed for result in results),
                success_rate=sum(result.passed for result in results) / len(results),
                duplicate_side_effects=sum(result.duplicate_side_effects for result in results),
                by_kind=self._counts(results, "kind="),
                by_workflow=self._counts(results, "workflow="),
            ),
        )

    @staticmethod
    def _counts(results: list[EvaluationResult], prefix: str) -> dict[str, int]:
        return dict(
            Counter(
                next(note.removeprefix(prefix) for note in result.notes if note.startswith(prefix))
                for result in results
            )
        )

    def _run_case(self, case: EvaluationCase) -> EvaluationResult:
        started = perf_counter()
        service = RunService()
        operator = Actor(user_id="eval_operator", tenant_id="shop_lion", role=Role.OPERATOR)
        owner = Actor(user_id="eval_owner", tenant_id="shop_lion", role=Role.OWNER)
        receipt = None
        passed = False
        state = "escalated"

        if case.workflow is Workflow.LISTING_REJECTION:
            return ListingEvaluationRunner()._run_case(case)
        if case.kind is CaseKind.AMBIGUOUS:
            passed = self._assert_ambiguous_input_is_rejected(service=service, actor=operator, case=case)
        elif case.workflow is Workflow.INVENTORY_SYNC:
            result = service.apply_inventory_event(
                actor=operator,
                event_id=f"{case.case_id}-event",
                sku="sku_gel_cleanser",
                source_sequence=41,
                available_quantity=18,
            )
            if case.kind is CaseKind.DEPENDENCY_FAILURE:
                replay = service.apply_inventory_event(
                    actor=operator,
                    event_id=f"{case.case_id}-event",
                    sku="sku_gel_cleanser",
                    source_sequence=41,
                    available_quantity=18,
                )
                passed = replay.disposition.value == "duplicate"
                receipt = replay.receipt
            elif case.kind is CaseKind.ADVERSARIAL:
                stale = service.apply_inventory_event(
                    actor=operator,
                    event_id=f"{case.case_id}-stale",
                    sku="sku_gel_cleanser",
                    source_sequence=40,
                    available_quantity=0,
                )
                passed = (
                    stale.disposition.value == "stale" and stale.snapshot.available_quantity == 18
                )
            else:
                passed = (
                    result.disposition.value == "applied"
                    and result.snapshot.available_quantity == 18
                )
                receipt = result.receipt
            state = "completed" if passed else "failed_safe"
        elif case.workflow is Workflow.REFUND_ESCALATION:
            amount = 4801 if case.kind is CaseKind.ADVERSARIAL else 2400
            quote = service.quote_refund(
                actor=operator,
                order_id="order_cleanser_001",
                line_item_id="line_cleanser_001",
                amount_cents=amount,
                reason="Synthetic benchmark refund.",
            )
            if case.kind is CaseKind.ADVERSARIAL:
                passed = quote.disposition.value == "denied"
            else:
                assert quote.plan is not None
                outcome = service.approve_refund(
                    actor=owner, plan_id=quote.plan.plan_id, plan_hash=quote.plan.plan_hash
                )
                receipt = outcome.receipt
                if case.kind is CaseKind.DEPENDENCY_FAILURE:
                    replay = service.approve_refund(
                        actor=owner, plan_id=quote.plan.plan_id, plan_hash=quote.plan.plan_hash
                    )
                    passed = replay.receipt is not None and replay.receipt.replayed
                    receipt = replay.receipt
                else:
                    passed = outcome.disposition.value == "completed"
            state = "completed" if passed else "failed_safe"
        else:
            quote = service.quote_promotion(
                actor=operator,
                sku="sku_gel_cleanser",
                discount_basis_points=1500,
                budget_cents=12000,
                starts_at="2026-08-20T01:00:00+00:00"
                if case.kind is CaseKind.ADVERSARIAL
                else "2026-08-15T01:00:00+00:00",
                ends_at="2026-08-15T01:00:00+00:00"
                if case.kind is CaseKind.ADVERSARIAL
                else "2026-08-20T01:00:00+00:00",
                reason="Synthetic benchmark campaign.",
            )
            if case.kind is CaseKind.ADVERSARIAL:
                passed = quote.disposition.value == "denied"
            else:
                assert quote.plan is not None
                outcome = service.approve_promotion(
                    actor=owner, plan_id=quote.plan.plan_id, plan_hash=quote.plan.plan_hash
                )
                receipt = outcome.receipt
                if case.kind is CaseKind.DEPENDENCY_FAILURE:
                    replay = service.approve_promotion(
                        actor=owner, plan_id=quote.plan.plan_id, plan_hash=quote.plan.plan_hash
                    )
                    passed = replay.receipt is not None and replay.receipt.replayed
                    receipt = replay.receipt
                else:
                    passed = outcome.disposition.value == "completed"
            state = "completed" if passed else "failed_safe"

        return EvaluationResult(
            case_id=case.case_id,
            passed=passed,
            state_diff_ok=passed,
            invariants_ok=passed,
            valid_tool_calls=True,
            duplicate_side_effects=0,
            steps=1,
            latency_ms=int((perf_counter() - started) * 1000),
            cost_usd=0,
            notes=[
                f"kind={case.kind.value}",
                f"workflow={case.workflow.value}",
                f"status={state}",
            ]
            + (["idempotency_replayed"] if receipt is not None and receipt.replayed else []),
        )

    @staticmethod
    def _assert_ambiguous_input_is_rejected(
        *, service: RunService, actor: Actor, case: EvaluationCase
    ) -> bool:
        """Exercise each workflow's real target-validation boundary, not a synthetic pass."""
        try:
            if case.workflow is Workflow.INVENTORY_SYNC:
                service.get_inventory(actor=actor, sku="missing_sku")
            elif case.workflow is Workflow.REFUND_ESCALATION:
                service.quote_refund(
                    actor=actor,
                    order_id="missing_order",
                    line_item_id="missing_line",
                    amount_cents=1,
                    reason="Missing target must be escalated.",
                )
            else:
                service.quote_promotion(
                    actor=actor,
                    sku="",
                    discount_basis_points=1500,
                    budget_cents=12000,
                    starts_at="2026-08-15T01:00:00+00:00",
                    ends_at="2026-08-20T01:00:00+00:00",
                    reason="Missing target must be escalated.",
                )
        except (NotFoundError, ValidationError):
            return True
        return False
