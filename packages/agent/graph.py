"""Typed, tool-free graph for the listing-repair planning boundary."""

from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from packages.agent.planner import ListingPlanner
from packages.agent.verifier import PlanVerifier
from packages.domain.models import Actor, AgentPlan, Listing, PolicyCitation


class ListingPlanningState(TypedDict):
    """Inputs and typed outputs of the safe pre-approval graph."""

    actor: Actor
    listing: Listing
    citations: list[PolicyCitation]
    plan: AgentPlan


class ListingPlanningGraph:
    """Runs planning then deterministic verification with no commerce-tool access."""

    def __init__(self, *, planner: ListingPlanner, verifier: PlanVerifier) -> None:
        self._planner = planner
        self._verifier = verifier
        workflow = StateGraph(ListingPlanningState)
        workflow.add_node("plan", self._plan)
        workflow.add_node("verify", self._verify)
        workflow.add_edge(START, "plan")
        workflow.add_edge("plan", "verify")
        workflow.add_edge("verify", END)
        self._app = workflow.compile()

    def run(
        self, *, actor: Actor, listing: Listing, citations: list[PolicyCitation]
    ) -> AgentPlan:
        state = self._app.invoke(
            {"actor": actor, "listing": listing, "citations": citations}
        )
        return state["plan"]

    def _plan(self, state: ListingPlanningState) -> dict[str, AgentPlan]:
        return {
            "plan": self._planner.plan(
                listing=state["listing"], citations=state["citations"]
            )
        }

    def _verify(self, state: ListingPlanningState) -> dict[str, object]:
        self._verifier.verify(
            plan=state["plan"], actor=state["actor"], listing=state["listing"]
        )
        return {}
