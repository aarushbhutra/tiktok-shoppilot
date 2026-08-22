"""Typed, tool-free planning graphs for every protected workflow."""

from __future__ import annotations

from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from packages.agent.planner import ListingPlanner
from packages.agent.verifier import PlanVerifier
from packages.domain.models import (
    Actor,
    AgentPlan,
    InventorySyncEvent,
    Listing,
    Order,
    PolicyCitation,
    PromotionPlan,
    RefundPlan,
    Workflow,
)
from packages.observability.tracing import LocalTraceStore

_CHECKPOINT_TYPES = tuple(
    ("packages.domain.models", name)
    for name in (
        "Actor",
        "AgentPlan",
        "InventorySyncEvent",
        "Listing",
        "ListingPatch",
        "ListingStatus",
        "Order",
        "PlanStep",
        "PolicyCitation",
        "PromotionPlan",
        "RefundPlan",
        "RiskLevel",
        "Role",
        "Workflow",
    )
)


class WorkflowPlanningState(TypedDict):
    actor: Actor
    workflow: Workflow
    citations: list[PolicyCitation]
    listing: Listing | None
    inventory_event: InventorySyncEvent | None
    order: Order | None
    refund_plan: RefundPlan | None
    promotion_plan: PromotionPlan | None
    plan: AgentPlan


class WorkflowPlanningGraph:
    """Plans then verifies with no commerce-tool access or side effects."""

    def __init__(
        self,
        *,
        planner: ListingPlanner,
        verifier: PlanVerifier,
        trace_store: LocalTraceStore | None = None,
    ) -> None:
        self._planner = planner
        self._verifier = verifier
        self._trace_store = trace_store
        self._checkpointer = InMemorySaver(
            serde=JsonPlusSerializer(allowed_msgpack_modules=_CHECKPOINT_TYPES)
        )
        workflow = StateGraph(WorkflowPlanningState)
        workflow.add_node("plan", self._plan)
        workflow.add_node("verify", self._verify)
        workflow.add_edge(START, "plan")
        workflow.add_edge("plan", "verify")
        workflow.add_edge("verify", END)
        self._app = workflow.compile(checkpointer=self._checkpointer)

    def run(
        self,
        *,
        actor: Actor,
        listing: Listing,
        citations: list[PolicyCitation],
        thread_id: str,
    ) -> AgentPlan:
        """Compatibility entry point for the existing listing workflow."""
        return self._invoke(
            actor=actor,
            workflow=Workflow.LISTING_REJECTION,
            citations=citations,
            listing=listing,
            inventory_event=None,
            order=None,
            refund_plan=None,
            promotion_plan=None,
            thread_id=thread_id,
        )

    def run_inventory(
        self,
        *,
        actor: Actor,
        event: InventorySyncEvent,
        citations: list[PolicyCitation],
        thread_id: str,
    ) -> AgentPlan:
        return self._invoke(
            actor=actor,
            workflow=Workflow.INVENTORY_SYNC,
            citations=citations,
            listing=None,
            inventory_event=event,
            order=None,
            refund_plan=None,
            promotion_plan=None,
            thread_id=thread_id,
        )

    def run_refund(
        self,
        *,
        actor: Actor,
        order: Order,
        refund: RefundPlan,
        citations: list[PolicyCitation],
        thread_id: str,
    ) -> AgentPlan:
        return self._invoke(
            actor=actor,
            workflow=Workflow.REFUND_ESCALATION,
            citations=citations,
            listing=None,
            inventory_event=None,
            order=order,
            refund_plan=refund,
            promotion_plan=None,
            thread_id=thread_id,
        )

    def run_promotion(
        self,
        *,
        actor: Actor,
        promotion: PromotionPlan,
        citations: list[PolicyCitation],
        thread_id: str,
    ) -> AgentPlan:
        return self._invoke(
            actor=actor,
            workflow=Workflow.PROMOTION_SETUP,
            citations=citations,
            listing=None,
            inventory_event=None,
            order=None,
            refund_plan=None,
            promotion_plan=promotion,
            thread_id=thread_id,
        )

    def checkpoint_count(self, *, thread_id: str) -> int:
        return len(list(self._app.get_state_history({"configurable": {"thread_id": thread_id}})))

    def _invoke(self, *, thread_id: str, **state: object) -> AgentPlan:
        result = self._app.invoke(state, {"configurable": {"thread_id": thread_id}})
        return result["plan"]

    def _plan(self, state: WorkflowPlanningState) -> dict[str, AgentPlan]:
        if self._trace_store is not None:
            with self._trace_store.span(
                "agent.plan", workflow=state["workflow"].value, tenant=state["actor"].tenant_id
            ):
                return self._make_plan(state)
        return self._make_plan(state)

    def _make_plan(self, state: WorkflowPlanningState) -> dict[str, AgentPlan]:
        workflow = state["workflow"]
        if workflow is Workflow.LISTING_REJECTION and state["listing"] is not None:
            plan = self._planner.plan(listing=state["listing"], citations=state["citations"])
        elif workflow is Workflow.INVENTORY_SYNC and state["inventory_event"] is not None:
            plan = self._planner.plan_inventory(
                event=state["inventory_event"], citations=state["citations"]
            )
        elif workflow is Workflow.REFUND_ESCALATION and state["refund_plan"] is not None:
            plan = self._planner.plan_refund(
                refund=state["refund_plan"], citations=state["citations"]
            )
        elif workflow is Workflow.PROMOTION_SETUP and state["promotion_plan"] is not None:
            plan = self._planner.plan_promotion(
                promotion=state["promotion_plan"], citations=state["citations"]
            )
        else:
            raise ValueError(f"missing typed context for {workflow.value}")
        return {"plan": plan}

    def _verify(self, state: WorkflowPlanningState) -> dict[str, object]:
        if self._trace_store is not None:
            with self._trace_store.span(
                "agent.verify", workflow=state["workflow"].value, tenant=state["actor"].tenant_id
            ):
                self._verify_plan(state)
                return {}
        self._verify_plan(state)
        return {}

    def _verify_plan(self, state: WorkflowPlanningState) -> None:
        self._verifier.verify(
            plan=state["plan"],
            actor=state["actor"],
            listing=state["listing"],
            inventory_event=state["inventory_event"],
            order=state["order"],
            refund_plan=state["refund_plan"],
            promotion_plan=state["promotion_plan"],
        )


# Existing imports remain valid while the graph now covers all protected workflows.
ListingPlanningGraph = WorkflowPlanningGraph
