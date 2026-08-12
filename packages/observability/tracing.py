"""In-memory OpenTelemetry tracing for the local simulator."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import BaseModel


class TraceRecord(BaseModel):
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    name: str
    attributes: dict[str, str | int | bool]


@dataclass
class LocalTraceStore:
    """Captures redacted spans locally; no telemetry leaves the developer machine."""

    def __init__(self) -> None:
        self._exporter = InMemorySpanExporter()
        self._provider = TracerProvider(
            resource=Resource.create({"service.name": "shoppilot-local"})
        )
        self._provider.add_span_processor(SimpleSpanProcessor(self._exporter))
        self._tracer = self._provider.get_tracer("shoppilot")

    @contextmanager
    def span(self, name: str, **attributes: str | int | bool) -> Iterator[None]:
        with self._tracer.start_as_current_span(name) as span:
            span.set_attributes(attributes)
            yield

    def records(self, *, limit: int = 100) -> list[TraceRecord]:
        spans = self._exporter.get_finished_spans()[-limit:]
        return [
            TraceRecord(
                trace_id=f"{span.context.trace_id:032x}",
                span_id=f"{span.context.span_id:016x}",
                parent_span_id=(
                    f"{span.parent.span_id:016x}" if span.parent is not None else None
                ),
                name=span.name,
                attributes={
                    str(key): value
                    for key, value in span.attributes.items()
                    if isinstance(value, (str, int, bool))
                },
            )
            for span in reversed(spans)
        ]
