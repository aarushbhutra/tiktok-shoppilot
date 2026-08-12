"""In-process registry for local evaluation reports."""

from __future__ import annotations

from packages.domain.store import NotFoundError
from packages.evals.runner import (
    EvaluationReport,
    FullHarnessEvaluationRunner,
    ListingEvaluationRunner,
)


class EvaluationService:
    def __init__(self) -> None:
        self._reports: dict[str, EvaluationReport] = {}

    def run_listing_suite(self) -> EvaluationReport:
        report = ListingEvaluationRunner().run()
        self._reports[report.eval_run_id] = report
        return report

    def run_full_suite(self) -> EvaluationReport:
        report = FullHarnessEvaluationRunner().run()
        self._reports[report.eval_run_id] = report
        return report

    def get_report(self, eval_run_id: str) -> EvaluationReport:
        report = self._reports.get(eval_run_id)
        if report is None:
            raise NotFoundError(f"evaluation run {eval_run_id} was not found")
        return report
