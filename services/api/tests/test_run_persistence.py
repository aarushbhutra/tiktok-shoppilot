from packages.agent.engine import RunService
from packages.domain.models import Actor, Role, RunStatus, Workflow
from packages.persistence.runs import RunStore


def test_verified_run_survives_service_restart_before_owner_approval() -> None:
    run_store = RunStore("sqlite://")
    operator = Actor(user_id="operator", tenant_id="shop_lion", role=Role.OPERATOR)
    owner = Actor(user_id="owner", tenant_id="shop_lion", role=Role.OWNER)
    first_service = RunService(run_store=run_store)
    created = first_service.create_run(
        actor=operator,
        workflow=Workflow.LISTING_REJECTION,
        request="Persist this safe local repair.",
        listing_id="listing_gel_cleanser",
    )

    restarted_service = RunService(run_store=run_store)
    resumed = restarted_service.get_run(actor=operator, run_id=created.run_id)

    assert resumed.status is RunStatus.AWAITING_APPROVAL
    assert resumed.plan is not None
    completed = restarted_service.approve_run(
        actor=owner, run_id=resumed.run_id, plan_hash=resumed.plan.plan_hash
    )
    assert completed.status is RunStatus.COMPLETED
    assert run_store.get(run_id=created.run_id).receipt is not None
