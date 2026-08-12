"""Recorded model-safe replay fixtures for offline local demos."""

from __future__ import annotations

from dataclasses import dataclass
from json import loads
from pathlib import Path


@dataclass(frozen=True)
class RecordedListingDraft:
    diagnosis: str
    description: str


class RecordedReplayCatalog:
    def __init__(self, drafts: dict[str, RecordedListingDraft]) -> None:
        self._drafts = drafts

    @classmethod
    def local_default(cls) -> RecordedReplayCatalog:
        source = Path(__file__).parents[2] / "fixtures" / "replays" / "listing_rejection.json"
        raw = loads(source.read_text(encoding="utf-8"))
        return cls(
            {
                item["listing_id"]: RecordedListingDraft(
                    diagnosis=item["diagnosis"], description=item["description"]
                )
                for item in raw
            }
        )

    def find(self, *, listing_id: str) -> RecordedListingDraft | None:
        return self._drafts.get(listing_id)
