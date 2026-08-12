from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from packages.agent.engine import RunService
from packages.domain.models import Actor, Role, Workflow


def test_local_read_tool_sustains_one_hundred_requests_per_second() -> None:
    service = RunService()
    actor = Actor(user_id="capacity_operator", tenant_id="shop_lion", role=Role.OPERATOR)

    started = perf_counter()
    snapshots = [service.get_inventory(actor=actor, sku="sku_gel_cleanser") for _ in range(100)]
    elapsed = perf_counter() - started

    assert len(snapshots) == 100
    assert all(snapshot.available_quantity >= 0 for snapshot in snapshots)
    assert elapsed < 1


def test_local_graph_accepts_twenty_concurrent_planning_runs() -> None:
    service = RunService()
    actor = Actor(user_id="capacity_operator", tenant_id="shop_lion", role=Role.OPERATOR)

    def create(index: int) -> str:
        run = service.create_run(
            actor=actor,
            workflow=Workflow.LISTING_REJECTION,
            request=f"Capacity planning run {index}.",
            listing_id="listing_gel_cleanser",
        )
        return run.run_id

    started = perf_counter()
    with ThreadPoolExecutor(max_workers=20) as executor:
        run_ids = list(executor.map(create, range(20)))
    elapsed = perf_counter() - started

    assert len(set(run_ids)) == 20
    assert elapsed < 8
