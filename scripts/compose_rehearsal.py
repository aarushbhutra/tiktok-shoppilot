"""Verify the Compose API, pgvector evidence table, and deterministic benchmark."""

from __future__ import annotations

import argparse
from json import dumps

import httpx
from psycopg import connect


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument(
        "--database-url", default="postgresql://shoppilot:shoppilot@localhost:5432/shoppilot"
    )
    args = parser.parse_args()
    api_url = args.api_url.rstrip("/")

    health = httpx.get(f"{api_url}/health", timeout=10)
    health.raise_for_status()
    token_response = httpx.post(
        f"{api_url}/v1/dev/tokens",
        json={"user_id": "compose_rehearsal", "tenant_id": "shop_lion", "role": "engineer"},
        timeout=10,
    )
    token_response.raise_for_status()
    headers = {"Authorization": f"Bearer {token_response.json()['access_token']}"}
    benchmark = httpx.post(
        f"{api_url}/v1/evals",
        headers=headers,
        json={"suite": "full-harness-v1", "configuration": "full_harness"},
        timeout=30,
    )
    benchmark.raise_for_status()
    summary = benchmark.json()["summary"]
    if (summary["total_cases"], summary["passed_cases"]) != (120, 120):
        raise RuntimeError(f"unexpected benchmark result: {summary}")

    with connect(args.database_url) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT extname FROM pg_extension WHERE extname = 'vector'")
        if cursor.fetchone() is None:
            raise RuntimeError("pgvector extension is not enabled")
        cursor.execute("SELECT count(*) FROM retrieval_evidence_vectors WHERE market = 'SG'")
        evidence_count = cursor.fetchone()[0]
    if evidence_count < 8:
        raise RuntimeError(f"expected all versioned evidence in pgvector, found {evidence_count}")
    print(dumps({"health": health.json(), "benchmark": summary, "pgvector_evidence": evidence_count}))


if __name__ == "__main__":
    main()
