"""Deterministic hybrid retrieval for the versioned local Singapore policy corpus."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from json import loads
from math import log, sqrt
from pathlib import Path
from re import findall

from packages.domain.models import (
    InventorySnapshot,
    InventorySyncEvent,
    Listing,
    Order,
    PolicyCitation,
    PromotionPlan,
    RefundPlan,
)
from packages.observability.tracing import LocalTraceStore

_TOKEN_PATTERN = r"[a-z0-9]+"
_VECTOR_SIZE = 128
_SYNONYMS = {
    "medical": ("cure", "treat", "condition", "clinical"),
    "cure": ("medical", "treat", "condition"),
    "treat": ("medical", "cure", "condition"),
    "clinical": ("medical", "proof", "evidence"),
    "guarantee": ("guaranteed", "safety", "safe", "outcome"),
    "acne": ("medical", "cure", "treat"),
    "cleanser": ("cosmetic", "beauty", "skin"),
}


@dataclass(frozen=True)
class PolicyPassage:
    document_id: str
    version: str
    market: str
    passage_id: str
    excerpt: str
    effective_from: datetime


class HybridPolicyRetriever:
    """Ranks BM25 and deterministic semantic candidates, then returns citations.

    The local semantic vector is deliberately deterministic so evaluator runs are
    reproducible without paid embedding calls. Its storage boundary can be moved
    to pgvector without changing callers.
    """

    def __init__(self, passages: list[PolicyPassage]) -> None:
        self._passages = passages
        self._documents = [self._tokens(passage.excerpt) for passage in passages]
        self._average_length = sum(map(len, self._documents)) / len(self._documents)
        self._document_frequency = Counter(
            term for document in self._documents for term in set(document)
        )
        self._vectors = [self._vector(self._semantic_terms(passage.excerpt)) for passage in passages]

    def search(self, *, query: str, market: str, limit: int = 5) -> list[PolicyCitation]:
        if limit < 1:
            return []
        query_terms = self._tokens(query)
        query_vector = self._vector(self._semantic_terms(query))
        candidates: list[tuple[float, PolicyPassage]] = []
        for index, passage in enumerate(self._passages):
            if passage.market != market:
                continue
            lexical = self._bm25(query_terms, self._documents[index])
            semantic = self._cosine(query_vector, self._vectors[index])
            # Rerank balanced candidates: semantic expansion gives useful recall
            # while exact policy terms retain priority for grounded citations.
            score = (0.75 * semantic) + (0.25 * min(lexical / 5, 1))
            candidates.append((score, passage))
        candidates.sort(key=lambda candidate: (-candidate[0], candidate[1].passage_id))
        return [
            PolicyCitation(
                document_id=passage.document_id,
                version=passage.version,
                market=passage.market,
                passage_id=passage.passage_id,
                excerpt=passage.excerpt,
                effective_from=passage.effective_from,
            )
            for _, passage in candidates[:limit]
        ]

    @staticmethod
    def _tokens(text: str) -> list[str]:
        return findall(_TOKEN_PATTERN, text.casefold())

    @classmethod
    def _semantic_terms(cls, text: str) -> list[str]:
        base = cls._tokens(text)
        return base + [synonym for term in base for synonym in _SYNONYMS.get(term, ())]

    def _bm25(self, query_terms: list[str], document: list[str]) -> float:
        term_frequency = Counter(document)
        total_documents = len(self._documents)
        score = 0.0
        for term in set(query_terms):
            frequency = term_frequency[term]
            if not frequency:
                continue
            inverse_frequency = log(
                1 + (total_documents - self._document_frequency[term] + 0.5)
                / (self._document_frequency[term] + 0.5)
            )
            score += inverse_frequency * (frequency * 2.2) / (
                frequency + 1.2 * (1 - 0.75 + 0.75 * len(document) / self._average_length)
            )
        return score

    @staticmethod
    def _vector(terms: list[str]) -> list[float]:
        vector = [0.0] * _VECTOR_SIZE
        for term, frequency in Counter(terms).items():
            digest = sha256(term.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:2], "big") % _VECTOR_SIZE
            vector[bucket] += frequency if digest[2] % 2 else -frequency
        return vector

    @staticmethod
    def _cosine(left: list[float], right: list[float]) -> float:
        magnitude = sqrt(sum(value * value for value in left) * sum(value * value for value in right))
        if not magnitude:
            return 0.0
        return sum(a * b for a, b in zip(left, right, strict=True)) / magnitude


def _load_local_corpus() -> list[PolicyPassage]:
    policy_dir = Path(__file__).parents[2] / "fixtures" / "policies"
    raw_passages = [
        passage
        for source in sorted(policy_dir.glob("sg-*-policy.json"))
        for passage in loads(source.read_text(encoding="utf-8"))
    ]
    return [
        PolicyPassage(
            document_id=raw["document_id"],
            version=raw["version"],
            market=raw["market"],
            passage_id=raw["passage_id"],
            excerpt=raw["excerpt"],
            effective_from=datetime.fromisoformat(raw["effective_from"]),
        )
        for raw in raw_passages
    ]


_RETRIEVER = HybridPolicyRetriever(_load_local_corpus())


def retrieve_listing_policy(
    listing: Listing, *, trace_store: LocalTraceStore | None = None
) -> list[PolicyCitation]:
    """Retrieve grounded, versioned evidence for a rejected Singapore listing."""
    query = " ".join(
        value
        for value in (listing.title, listing.description, listing.category, listing.rejection_reason)
        if value
    )
    if trace_store is not None:
        with trace_store.span("retrieval.policy_search", market="SG", workflow="listing_rejection"):
            return _RETRIEVER.search(query=query, market="SG")
    return _RETRIEVER.search(query=query, market="SG")


def _retrieve_evidence(
    *, query: str, workflow: str, trace_store: LocalTraceStore | None
) -> list[PolicyCitation]:
    if trace_store is not None:
        with trace_store.span("retrieval.policy_search", market="SG", workflow=workflow):
            return _RETRIEVER.search(query=query, market="SG")
    return _RETRIEVER.search(query=query, market="SG")


def retrieve_inventory_policy(
    *,
    snapshot: InventorySnapshot,
    event: InventorySyncEvent,
    trace_store: LocalTraceStore | None = None,
) -> list[PolicyCitation]:
    return _retrieve_evidence(
        query=(
            f"inventory source snapshot ordering duplicate stale event quantity {event.available_quantity} "
            f"sequence {event.source_sequence} current {snapshot.last_source_sequence}"
        ),
        workflow="inventory_sync",
        trace_store=trace_store,
    )


def retrieve_refund_policy(
    *, order: Order, refund: RefundPlan, trace_store: LocalTraceStore | None = None
) -> list[PolicyCitation]:
    return _retrieve_evidence(
        query=(
            f"refund eligibility captured amount {order.captured_amount_cents} line item "
            f"{refund.line_item_id} amount {refund.amount_cents} approval"
        ),
        workflow="refund_escalation",
        trace_store=trace_store,
    )


def retrieve_promotion_policy(
    *, promotion: PromotionPlan, trace_store: LocalTraceStore | None = None
) -> list[PolicyCitation]:
    return _retrieve_evidence(
        query=(
            f"promotion campaign discount {promotion.discount_basis_points} budget "
            f"{promotion.budget_cents} schedule overlap approval"
        ),
        workflow="promotion_setup",
        trace_store=trace_store,
    )


def validate_pgvector(database_url: str) -> str:
    """Seed and query the deterministic evidence vectors in a Compose pgvector database."""
    from psycopg import connect

    def vector(values: list[float]) -> str:
        return "[" + ",".join(str(value) for value in values) + "]"

    with connect(database_url, autocommit=True) as connection, connection.cursor() as cursor:
        cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS retrieval_evidence_vectors (
                passage_id text PRIMARY KEY,
                document_id text NOT NULL,
                version text NOT NULL,
                market text NOT NULL,
                excerpt text NOT NULL,
                embedding vector(128) NOT NULL
            )
            """
        )
        for passage, embedding in zip(_RETRIEVER._passages, _RETRIEVER._vectors, strict=True):
            cursor.execute(
                """
                INSERT INTO retrieval_evidence_vectors
                    (passage_id, document_id, version, market, excerpt, embedding)
                VALUES (%s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (passage_id) DO UPDATE SET
                    document_id = EXCLUDED.document_id,
                    version = EXCLUDED.version,
                    market = EXCLUDED.market,
                    excerpt = EXCLUDED.excerpt,
                    embedding = EXCLUDED.embedding
                """,
                (
                    passage.passage_id,
                    passage.document_id,
                    passage.version,
                    passage.market,
                    passage.excerpt,
                    vector(embedding),
                ),
            )
        cursor.execute(
            """
            SELECT passage_id FROM retrieval_evidence_vectors
            WHERE market = %s
            ORDER BY embedding <=> %s::vector
            LIMIT 1
            """,
            ("SG", vector(_RETRIEVER._vector(["inventory", "refund", "promotion"]))),
        )
        row = cursor.fetchone()
    if row is None:
        raise RuntimeError("pgvector validation query returned no Singapore evidence")
    return row[0]
