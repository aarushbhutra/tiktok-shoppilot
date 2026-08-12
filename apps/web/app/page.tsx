"use client";

import { useEffect, useMemo, useState } from "react";

type Listing = {
  listing_id: string;
  title: string;
  description: string;
  category: string;
  status: string;
  rejection_reason?: string;
  version: number;
};

type Citation = { document_id: string; passage_id: string; version: string; market: string; excerpt: string };
type PlanStep = { step_id: string; purpose: string; tool: string; requires_approval: boolean };
type RunEvent = { sequence: number; status: string; message: string; created_at: string };
type Run = {
  run_id: string;
  status: string;
  listing_id?: string;
  plan?: {
    diagnosis: string;
    citations: Citation[];
    plan_hash: string;
    listing_patch?: Partial<Listing>;
    steps: PlanStep[];
    risks: string[];
  };
  receipt?: {
    entity_version_before: number;
    entity_version_after: number;
    replayed: boolean;
    postconditions: Record<string, boolean>;
  };
  events: RunEvent[];
};

type ProtectedQuote = {
  disposition: string;
  message: string;
  plan?: {
    plan_id: string;
    plan_hash: string;
    sku?: string;
    order_id?: string;
    line_item_id?: string;
    amount_cents?: number;
    discount_basis_points?: number;
    budget_cents?: number;
    starts_at?: string;
    ends_at?: string;
    reason: string;
  };
  receipt?: Run["receipt"];
};

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function api<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers ?? {}),
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(payload.detail ?? "Request failed");
  }
  return response.json() as Promise<T>;
}

function statusLabel(status?: string): string {
  return (status ?? "not_started").replaceAll("_", " ");
}

export default function OperatorConsole() {
  const [operatorToken, setOperatorToken] = useState("");
  const [ownerToken, setOwnerToken] = useState("");
  const [issues, setIssues] = useState<Listing[]>([]);
  const [selectedIssue, setSelectedIssue] = useState<Listing | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [quote, setQuote] = useState<ProtectedQuote | null>(null);
  const [quoteKind, setQuoteKind] = useState<"refund" | "promotion" | null>(null);
  const [inventoryMessage, setInventoryMessage] = useState("");
  const [notice, setNotice] = useState("Connecting to local ShopPilot…");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void (async () => {
      try {
        const [operator, owner] = await Promise.all([
          api<{ access_token: string }>("/v1/dev/tokens", {
            method: "POST",
            body: JSON.stringify({ user_id: "operator_console", tenant_id: "shop_lion", role: "operator" }),
          }),
          api<{ access_token: string }>("/v1/dev/tokens", {
            method: "POST",
            body: JSON.stringify({ user_id: "owner_console", tenant_id: "shop_lion", role: "owner" }),
          }),
        ]);
        setOperatorToken(operator.access_token);
        setOwnerToken(owner.access_token);
        const queue = await api<Listing[]>("/v1/issues", {}, operator.access_token);
        setIssues(queue);
        setSelectedIssue(queue[0] ?? null);
        setNotice("Local sandbox ready. Select a rejected listing to inspect the evidence path.");
      } catch (error) {
        setNotice(error instanceof Error ? error.message : "Could not reach the local API.");
      }
    })();
  }, []);

  const activeIssue = useMemo(
    () => issues.find((issue) => issue.listing_id === run?.listing_id) ?? selectedIssue,
    [issues, run?.listing_id, selectedIssue],
  );

  async function startRun() {
    if (!selectedIssue || !operatorToken) return;
    setBusy(true);
    try {
      const nextRun = await api<Run>(
        "/v1/runs",
        {
          method: "POST",
          body: JSON.stringify({
            workflow: "listing_rejection",
            request: "Repair this rejected Singapore listing using current policy evidence.",
            listing_id: selectedIssue.listing_id,
          }),
        },
        operatorToken,
      );
      setRun(nextRun);
      setNotice("Evidence retrieved and plan verified. An owner approval is required before the write.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not start the run.");
    } finally {
      setBusy(false);
    }
  }

  async function injectTimeout() {
    if (!run || !operatorToken) return;
    setBusy(true);
    try {
      const nextRun = await api<Run>(
        `/v1/runs/${run.run_id}/inject`,
        { method: "POST", body: JSON.stringify({ failure: "timeout_after_write" }) },
        operatorToken,
      );
      setRun(nextRun);
      setNotice("Timeout injection armed. The write receipt will be reconciled by idempotency key.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not arm the failure injection.");
    } finally {
      setBusy(false);
    }
  }

  async function approveRun() {
    if (!run?.plan?.plan_hash || !ownerToken) return;
    setBusy(true);
    try {
      const nextRun = await api<Run>(
        `/v1/runs/${run.run_id}/approve`,
        { method: "POST", body: JSON.stringify({ plan_hash: run.plan.plan_hash }) },
        ownerToken,
      );
      setRun(nextRun);
      setIssues((current) => current.filter((issue) => issue.listing_id !== nextRun.listing_id));
      setNotice(
        nextRun.receipt?.replayed
          ? "Recovered safely: the lost write response was reconciled without a duplicate effect."
          : "Listing repaired, verified, and recorded in the audit trail.",
      );
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Approval could not complete the run.");
    } finally {
      setBusy(false);
    }
  }

  async function syncInventory() {
    if (!operatorToken) return;
    setBusy(true);
    try {
      const result = await api<{ disposition: string; snapshot: { available_quantity: number } }>(
        "/v1/inventory/events",
        {
          method: "POST",
          body: JSON.stringify({
            event_id: `console-${crypto.randomUUID()}`,
            sku: "sku_gel_cleanser",
            source_sequence: Date.now(),
            available_quantity: 18,
          }),
        },
        operatorToken,
      );
      setInventoryMessage(`${statusLabel(result.disposition)}: ${result.snapshot.available_quantity} units available.`);
      setNotice("Inventory source event was reconciled with version and duplicate protection.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Inventory reconciliation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function startQuote(kind: "refund" | "promotion") {
    if (!operatorToken) return;
    setBusy(true);
    try {
      const payload = kind === "refund"
        ? { order_id: "order_cleanser_001", line_item_id: "line_cleanser_001", amount_cents: 2400, reason: "Synthetic damaged-item scenario." }
        : { sku: "sku_gel_cleanser", discount_basis_points: 1500, budget_cents: 12000, starts_at: "2026-08-15T09:00:00+08:00", ends_at: "2026-08-20T09:00:00+08:00", reason: "Synthetic Singapore launch promotion." };
      const nextQuote = await api<ProtectedQuote>(
        `/v1/${kind === "refund" ? "refunds" : "promotions"}/quotes`,
        { method: "POST", body: JSON.stringify(payload) },
        operatorToken,
      );
      setRun(null);
      setQuoteKind(kind);
      setQuote(nextQuote);
      setNotice(nextQuote.message);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not prepare the protected action.");
    } finally {
      setBusy(false);
    }
  }

  async function approveQuote() {
    if (!quote?.plan || !quoteKind || !ownerToken) return;
    setBusy(true);
    try {
      const nextQuote = await api<ProtectedQuote>(
        `/v1/${quoteKind === "refund" ? "refunds" : "promotions"}/${quote.plan.plan_id}/approve`,
        { method: "POST", body: JSON.stringify({ plan_hash: quote.plan.plan_hash }) },
        ownerToken,
      );
      setQuote(nextQuote);
      setNotice(nextQuote.message);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Approval could not complete the protected action.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="paper-grain min-h-screen px-4 py-5 text-[var(--ink)] sm:px-7 lg:px-10">
      <header className="mx-auto flex max-w-[1680px] flex-col gap-5 border-b border-[var(--line)] pb-5 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="mono text-[11px] tracking-[0.22em] text-[var(--ink-muted)]">SINGAPORE / LOCAL SANDBOX / V0.1</p>
          <h1 className="mt-2 text-4xl font-black tracking-[-0.055em] text-[var(--navy)] sm:text-5xl">ShopPilot</h1>
          <p className="mt-2 max-w-xl text-sm leading-6 text-[var(--ink-muted)]">A controlled operations desk for merchant actions that must be explainable before they can be executed.</p>
        </div>
        <div className="flex items-center gap-3 self-start rounded-full border border-[var(--line)] bg-[var(--panel)] px-4 py-2 lg:self-auto">
          <span className="h-2.5 w-2.5 rounded-full bg-[var(--safe)]" aria-hidden="true" />
          <span className="mono text-xs font-bold uppercase tracking-[0.14em]">{statusLabel(run?.status ?? "local ready")}</span>
        </div>
      </header>

      <p className="mx-auto max-w-[1680px] py-4 text-sm text-[var(--ink-muted)]" role="status" aria-live="polite">{notice}</p>

      <div className="mx-auto grid max-w-[1680px] gap-4 xl:grid-cols-[0.95fr_1.35fr_1fr]">
        <section className="panel min-h-[620px] p-4" aria-labelledby="issue-queue-heading">
          <div className="flex items-start justify-between gap-3 border-b border-[var(--line)] pb-4">
            <div>
              <p className="mono text-[11px] tracking-[0.16em] text-[var(--ink-muted)]">01 / INTAKE</p>
              <h2 id="issue-queue-heading" className="mt-1 text-lg font-bold">Rejected listings</h2>
            </div>
            <span className="rounded-full bg-[var(--signal-soft)] px-2.5 py-1 text-xs font-bold text-[var(--navy)]">{issues.length} open</span>
          </div>
          <div className="mt-4 space-y-3">
            {issues.map((issue) => (
              <button key={issue.listing_id} type="button" aria-pressed={selectedIssue?.listing_id === issue.listing_id} onClick={() => setSelectedIssue(issue)} className={`w-full border p-4 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--navy)] ${selectedIssue?.listing_id === issue.listing_id ? "border-[var(--signal)] bg-[var(--signal-soft)]" : "border-[var(--line)] bg-white hover:border-[var(--navy)]"}`}>
                <p className="mono text-[10px] font-bold uppercase tracking-[0.14em] text-[var(--ink-muted)]">Version {issue.version} / {issue.category}</p>
                <p className="mt-2 text-sm font-bold leading-5">{issue.title}</p>
                <p className="mt-2 text-xs leading-5 text-[var(--ink-muted)]">{issue.rejection_reason}</p>
              </button>
            ))}
            {issues.length === 0 && <p className="py-10 text-center text-sm text-[var(--ink-muted)]">No rejected listings remain in this local shop.</p>}
          </div>
          <button type="button" disabled={!selectedIssue || busy} onClick={() => void startRun()} className="mt-5 w-full bg-[var(--navy)] px-4 py-3 text-sm font-bold text-white transition hover:bg-[#1c365f] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--navy)] disabled:cursor-not-allowed disabled:opacity-45">{busy ? "Working…" : "Inspect and plan repair"}</button>
          <div className="mt-5 border-t border-[var(--line)] pt-4">
            <p className="mono text-[10px] font-bold tracking-[0.14em] text-[var(--ink-muted)]">OTHER PROTECTED FLOWS</p>
            <div className="mt-3 grid gap-2">
              <button type="button" disabled={busy} onClick={() => void syncInventory()} className="border border-[var(--line)] bg-white px-3 py-2 text-left text-sm font-bold hover:border-[var(--navy)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--navy)] disabled:opacity-50">Reconcile inventory event</button>
              <button type="button" disabled={busy} onClick={() => void startQuote("refund")} className="border border-[var(--line)] bg-white px-3 py-2 text-left text-sm font-bold hover:border-[var(--navy)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--navy)] disabled:opacity-50">Prepare refund approval</button>
              <button type="button" disabled={busy} onClick={() => void startQuote("promotion")} className="border border-[var(--line)] bg-white px-3 py-2 text-left text-sm font-bold hover:border-[var(--navy)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--navy)] disabled:opacity-50">Prepare campaign approval</button>
            </div>
            {inventoryMessage && <p className="mt-3 text-xs leading-5 text-[var(--safe)]">{inventoryMessage}</p>}
          </div>
          <p className="mt-3 text-xs leading-5 text-[var(--ink-muted)]">No write begins from this panel. Starting a run only gathers evidence and verifies a plan.</p>
        </section>

        <section className="panel relative min-h-[620px] overflow-hidden p-4" aria-labelledby="timeline-heading">
          <div className="audit-beam absolute bottom-0 left-0 top-0 w-1.5" aria-hidden="true" />
          <div className="pl-3">
            <p className="mono text-[11px] tracking-[0.16em] text-[var(--ink-muted)]">02 / CONTROL TRACE</p>
            <h2 id="timeline-heading" className="mt-1 text-lg font-bold">Plan and state timeline</h2>
            {!run && <div className="mt-12 border-l-2 border-dashed border-[var(--line)] pl-5 text-sm leading-6 text-[var(--ink-muted)]">Choose a rejected listing, then inspect the policy evidence before any customer-facing change is proposed.</div>}
            {run && <>
              <div className="mt-5 border-b border-[var(--line)] pb-5">
                <p className="text-sm font-bold">Diagnosis</p>
                <p className="mt-2 text-sm leading-6 text-[var(--ink-muted)]">{run.plan?.diagnosis}</p>
              </div>
              <ol className="mt-5 space-y-0">
                {run.events.map((event) => <li key={event.sequence} className="relative border-l border-[var(--line)] pb-5 pl-5 last:pb-0"><span className={`absolute -left-[5px] top-1 h-2.5 w-2.5 rounded-full ${event.status === "completed" ? "bg-[var(--safe)]" : event.status === "awaiting_approval" ? "bg-[var(--amber)]" : "bg-[var(--navy)]"}`} aria-hidden="true" /><p className="mono text-[10px] font-bold uppercase tracking-[0.12em] text-[var(--ink-muted)]">{event.sequence.toString().padStart(2, "0")} / {statusLabel(event.status)}</p><p className="mt-1 text-sm leading-5">{event.message}</p></li>)}
              </ol>
              {run.plan?.steps && <div className="mt-6 border-t border-[var(--line)] pt-4"><p className="mono text-[10px] tracking-[0.14em] text-[var(--ink-muted)]">VERIFIED TOOL SCOPE</p>{run.plan.steps.map((step) => <div key={step.step_id} className="mt-3 flex items-start justify-between gap-3 text-sm"><span>{step.purpose}</span><span className="mono shrink-0 text-[10px] text-[var(--ink-muted)]">{step.tool}</span></div>)}</div>}
            </>}
          </div>
        </section>

        <section className="panel min-h-[620px] p-4" aria-labelledby="evidence-heading">
          <p className="mono text-[11px] tracking-[0.16em] text-[var(--ink-muted)]">03 / EVIDENCE & ACTION</p>
          <h2 id="evidence-heading" className="mt-1 text-lg font-bold">Approval inspector</h2>
          {!run && !quote && <p className="mt-12 text-sm leading-6 text-[var(--ink-muted)]">The inspector will show policy provenance, a field-level patch, action scope, and an approval control when a verified plan is ready.</p>}
          {quote && <>
            <div className="mt-5 rounded-sm bg-[var(--navy-soft)] p-4"><p className="mono text-[10px] font-bold tracking-[0.14em] text-[var(--navy)]">{quoteKind === "refund" ? "REFUND ELIGIBILITY" : "CAMPAIGN SIMULATION"}</p><p className="mt-3 text-sm leading-6">{quote.message}</p></div>
            {quote.plan && <div className="mt-5 border border-[var(--line)] bg-white p-3 text-sm"><p className="text-xs font-bold text-[var(--ink-muted)]">PROPOSED ACTION</p>{quoteKind === "refund" ? <><p className="mt-2">Order <span className="font-bold">{quote.plan.order_id}</span> / line {quote.plan.line_item_id}</p><p className="mt-2 text-[var(--safe)]">Refund ${((quote.plan.amount_cents ?? 0) / 100).toFixed(2)} SGD</p></> : <><p className="mt-2">{((quote.plan.discount_basis_points ?? 0) / 100).toFixed(0)}% discount / ${((quote.plan.budget_cents ?? 0) / 100).toFixed(2)} SGD budget</p><p className="mt-2 text-[var(--ink-muted)]">{quote.plan.starts_at} → {quote.plan.ends_at}</p></>}</div>}
            {quote.plan && <div className="mt-5 rounded-sm border border-[var(--line)] p-3"><p className="mono text-[10px] tracking-[0.14em] text-[var(--ink-muted)]">APPROVAL BINDING</p><p className="mt-2 text-sm">Scope: <span className="font-bold">{quoteKind} write</span></p><p className="mono mt-2 break-all text-[10px] text-[var(--ink-muted)]">{quote.plan.plan_hash}</p></div>}
            {quote.disposition === "awaiting_approval" && quote.plan && <button type="button" disabled={busy} onClick={() => void approveQuote()} className="mt-5 w-full bg-[var(--signal)] px-4 py-3 text-sm font-bold text-white hover:bg-[#d75330] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--navy)] disabled:opacity-50">Approve exact {quoteKind} plan</button>}
            {quote.receipt && <div className="mt-5 rounded-sm bg-[var(--safe-soft)] p-4 text-sm"><p className="font-bold text-[var(--safe)]">Verified receipt</p><p className="mt-2">{quote.receipt.replayed ? "Duplicate delivery was reconciled safely." : "Protected write completed with postconditions passed."}</p></div>}
          </>}
          {run && <>
            <div className="mt-5 rounded-sm bg-[var(--navy-soft)] p-4"><p className="mono text-[10px] font-bold tracking-[0.14em] text-[var(--navy)]">POLICY EVIDENCE</p>{run.plan?.citations.map((citation) => <div key={`${citation.document_id}:${citation.passage_id}`} className="mt-3 text-sm leading-5"><p className="font-bold">{citation.document_id} <span className="mono text-xs font-normal">v{citation.version}</span></p><p className="mt-1 text-[var(--ink-muted)]">{citation.excerpt}</p><p className="mt-2 mono text-[10px] tracking-[0.12em] text-[var(--ink-muted)]">MARKET / {citation.market}</p></div>)}</div>
            <div className="mt-5"><p className="mono text-[10px] font-bold tracking-[0.14em] text-[var(--ink-muted)]">FIELD-LEVEL PATCH</p><div className="mt-2 border border-[var(--line)] bg-white p-3"><p className="text-xs font-bold text-[var(--ink-muted)]">DESCRIPTION</p><p className="mt-2 text-sm leading-5 line-through decoration-[var(--signal)]">{activeIssue?.description}</p><p className="mt-3 text-sm leading-5 text-[var(--safe)]">{run.plan?.listing_patch?.description}</p></div></div>
            <div className="mt-5 rounded-sm border border-[var(--line)] p-3"><p className="mono text-[10px] tracking-[0.14em] text-[var(--ink-muted)]">APPROVAL BINDING</p><p className="mt-2 text-sm">Scope: <span className="font-bold">listing update</span></p><p className="mono mt-2 break-all text-[10px] text-[var(--ink-muted)]">{run.plan?.plan_hash}</p></div>
            {run.status === "awaiting_approval" && <div className="mt-5 grid gap-2"><button type="button" disabled={busy} onClick={() => void approveRun()} className="bg-[var(--signal)] px-4 py-3 text-sm font-bold text-white hover:bg-[#d75330] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--navy)] disabled:opacity-50">Approve exact plan</button><button type="button" disabled={busy} onClick={() => void injectTimeout()} className="border border-[var(--navy)] px-4 py-3 text-sm font-bold text-[var(--navy)] hover:bg-[var(--navy-soft)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--navy)] disabled:opacity-50">Inject timeout after write</button></div>}
            {run.receipt && <div className="mt-5 rounded-sm bg-[var(--safe-soft)] p-4 text-sm"><p className="font-bold text-[var(--safe)]">Verified receipt</p><p className="mt-2">Version {run.receipt.entity_version_before} → {run.receipt.entity_version_after}</p><p className="mt-1">{run.receipt.replayed ? "Idempotency reconciliation prevented a duplicate effect." : "Postconditions passed without recovery."}</p></div>}
          </>}
        </section>
      </div>
    </main>
  );
}
