import asyncio

import httpx
from services.api.app.main import app


def test_twenty_listing_runs_plan_concurrently_over_the_http_boundary() -> None:
    async def exercise() -> None:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                token_response = await client.post(
                    "/v1/dev/tokens",
                    json={
                        "user_id": "concurrent_operator",
                        "tenant_id": "shop_lion",
                        "role": "operator",
                    },
                )
                token = token_response.json()["access_token"]
                responses = await asyncio.gather(
                    *[
                        client.post(
                            "/v1/runs",
                            headers={"Authorization": f"Bearer {token}"},
                            json={
                                "workflow": "listing_rejection",
                                "request": f"Concurrent planning request {index}.",
                                "listing_id": "listing_gel_cleanser",
                            },
                        )
                        for index in range(20)
                    ]
                )

        assert all(response.status_code == 201 for response in responses)
        assert {response.json()["status"] for response in responses} == {"awaiting_approval"}
        assert len({response.json()["run_id"] for response in responses}) == 20

    asyncio.run(exercise())


def test_same_listing_run_cannot_execute_twice_concurrently_over_http() -> None:
    async def exercise() -> None:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                operator_token = (
                    await client.post(
                        "/v1/dev/tokens",
                        json={
                            "user_id": "concurrent_operator",
                            "tenant_id": "shop_lion",
                            "role": "operator",
                        },
                    )
                ).json()["access_token"]
                owner_token = (
                    await client.post(
                        "/v1/dev/tokens",
                        json={
                            "user_id": "concurrent_owner",
                            "tenant_id": "shop_lion",
                            "role": "owner",
                        },
                    )
                ).json()["access_token"]
                run = (
                    await client.post(
                        "/v1/runs",
                        headers={"Authorization": f"Bearer {operator_token}"},
                        json={
                            "workflow": "listing_rejection",
                            "request": "Prepare a concurrent approval test.",
                            "listing_id": "listing_gel_cleanser",
                        },
                    )
                ).json()
                responses = await asyncio.gather(
                    *[
                        client.post(
                            f"/v1/runs/{run['run_id']}/approve",
                            headers={"Authorization": f"Bearer {owner_token}"},
                            json={"plan_hash": run["plan"]["plan_hash"]},
                        )
                        for _ in range(2)
                    ]
                )

        assert sorted(response.status_code for response in responses) == [200, 409]
        completed = next(response.json() for response in responses if response.status_code == 200)
        assert completed["receipt"]["entity_version_after"] == 15

    asyncio.run(exercise())
