from packages.agent.openrouter import OpenRouterError
from packages.agent.planner import ListingPlanner
from packages.agent.replay import RecordedReplayCatalog
from packages.domain.models import Listing, ListingStatus
from packages.retrieval.policy import retrieve_listing_policy
from packages.tools.runtime import (
    InMemoryFailureRegistry,
    RedisFailureRegistry,
    create_failure_registry,
)
from redis.exceptions import RedisError


class FailingModelClient:
    def generate_json(self, *, system: str, user: str, risk: str) -> dict[str, str]:
        del system, user, risk
        raise OpenRouterError("synthetic provider outage")


def test_recorded_replay_is_used_when_the_provider_is_unavailable() -> None:
    listing = Listing(
        listing_id="listing_gel_cleanser",
        tenant_id="shop_lion",
        title="Acne Cure Gel Cleanser",
        description="Clinically proven to cure acne overnight.",
        category="Beauty & Personal Care",
        status=ListingStatus.REJECTED,
        rejection_reason="Unsupported medical claim.",
        version=1,
    )

    plan = ListingPlanner(model_client=FailingModelClient()).plan(
        listing=listing, citations=retrieve_listing_policy(listing)
    )

    assert plan.model_trace == ["provider draft unavailable; recorded replay used"]
    assert plan.listing_patch is not None
    assert "cure" not in plan.listing_patch.description.casefold()


def test_in_memory_runtime_lock_is_token_checked_and_fault_is_one_shot() -> None:
    runtime = InMemoryFailureRegistry()
    token = runtime.acquire(run_id="run_1")

    assert token is not None
    assert runtime.acquire(run_id="run_1") is None
    runtime.release(run_id="run_1", token="wrong")
    assert runtime.acquire(run_id="run_1") is None
    runtime.release(run_id="run_1", token=token)
    assert runtime.acquire(run_id="run_1") is not None

    runtime.arm(run_id="run_1", failure="timeout_after_write")
    assert runtime.consume(run_id="run_1") == "timeout_after_write"
    assert runtime.consume(run_id="run_1") is None


def test_unknown_listing_replay_keeps_the_deterministic_safe_fallback() -> None:
    assert RecordedReplayCatalog.local_default().find(listing_id="unknown") is None


def test_unreachable_redis_falls_back_to_disposable_in_memory_runtime(monkeypatch) -> None:
    def unavailable(cls, url: str):
        del cls, url
        raise RedisError("synthetic Redis outage")

    monkeypatch.setattr(RedisFailureRegistry, "from_url", classmethod(unavailable))

    runtime = create_failure_registry(redis_enabled=True, redis_url="redis://unavailable")

    assert isinstance(runtime, InMemoryFailureRegistry)
