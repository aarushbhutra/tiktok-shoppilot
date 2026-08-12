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

from packages.domain.models import Listing, PolicyCitation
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
    source = Path(__file__).parents[2] / "fixtures" / "policies" / "sg-listing-content-policy.json"
    raw_passages = loads(source.read_text(encoding="utf-8"))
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
