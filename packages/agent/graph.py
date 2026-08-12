"""Typed, tool-free graph for the listing-repair planning boundary."""

from __future__ import annotations

from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from packages.agent.planner import ListingPlanner
from packages.agent.verifier import PlanVerifier
from packages.domain.models import Actor, AgentPlan, Listing, PolicyCitation
from packages.observability.tracing import LocalTraceStore


class ListingPlanningState(TypedDict):
    """Inputs and typed outputs of the safe pre-approval graph."""

    actor: Actor
    listing: Listing
    citations: list[PolicyCitation]
    plan: AgentPlan


class ListingPlanningGraph:
    """Runs planning then deterministic verification with no commerce-tool access."""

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
        self._checkpointer = InMemorySaver()
        workflow = StateGraph(ListingPlanningState)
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
        state = self._app.invoke(
            {"actor": actor, "listing": listing, "citations": citations},
            {"configurable": {"thread_id": thread_id}},
        )
        return state["plan"]

    def checkpoint_count(self, *, thread_id: str) -> int:
        return len(
            list(self._app.get_state_history({"configurable": {"thread_id": thread_id}}))
        )

    def _plan(self, state: ListingPlanningState) -> dict[str, AgentPlan]:
        if self._trace_store is not None:
            with self._trace_store.span(
                "agent.plan", workflow="listing_rejection", tenant=state["listing"].tenant_id
            ):
                return self._plan_listing(state)
        return self._plan_listing(state)

    def _plan_listing(self, state: ListingPlanningState) -> dict[str, AgentPlan]:
        return {
            "plan": self._planner.plan(
                listing=state["listing"], citations=state["citations"]
            )
        }

    def _verify(self, state: ListingPlanningState) -> dict[str, object]:
        if self._trace_store is not None:
            with self._trace_store.span(
                "agent.verify", workflow="listing_rejection", tenant=state["listing"].tenant_id
            ):
                self._verify_plan(state)
                return {}
        self._verify_plan(state)
        return {}

    def _verify_plan(self, state: ListingPlanningState) -> None:
        self._verifier.verify(
            plan=state["plan"], actor=state["actor"], listing=state["listing"]
        )
