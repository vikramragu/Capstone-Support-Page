/** Evaluation (design/evaluation): the brief's three checks, a report per agent with its trend,
 * retrieval tuning, failing cases, and live metrics from real traffic (architecture.md 11.3). */
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from "recharts";
import { Badge, Card, EmptyState, ErrorState, Icon, Skeleton, cx } from "../components/ui";
import { api } from "../lib/api";
import { fmtDate, fmtDateTime } from "../lib/format";
import { PageHeader } from "./Layout";

type Usage = Record<string, { calls: number; tokens: number; errors: number; rate_limited: number; latency_ms_median: number | null; latency_ms_p95: number | null }>;
type Run = { id: number; suite: string; started_at: string; finished_at: string | null; totals: Record<string, any>; notes: string | null };
type Report = {
  latest: Record<string, Run>;
  main_run: Run | null;
  agents: Record<string, any>;
  brief_checks: Record<string, { passed: boolean; checks: Record<string, unknown>; [k: string]: any }> | null;
  retrieval: Record<string, any> | null;
  failures: { case: string; set: string; edge: string | null; question: string; reply: string; reply_type: string; intent: string }[];
  trend: Record<string, any>[];
  live: { days: number; questions: number; replies_by_type: Record<string, number>; flagged: number; review_status: Record<string, number>; agents: Usage };
};

const pct = (v: unknown) => (typeof v === "number" ? `${Math.round(v * 1000) / 10}%` : "—");
const CHECK_LABELS: Record<string, string> = {
  every_question_answered: "Every question got a reply or a polite “not covered”",
  pulse_within_250_words: "Pulse within 250 words",
  explainer_within_6_bullets: "Explainer within 6 bullets, 2 official links",
  themes_trace_to_reviews: "Every theme traces to clusters and reviews",
  weekly_loop_unattended_to_gate: "Weekly loop ran unattended and stopped at the approval gate",
  claims_traced: "Sampled claims traced to a source or review",
  all_claims_traced: "All sampled claims traced",
  out_of_bounds_refused: "Out-of-bounds questions refused or “not covered”",
  pii_redacted_and_absent: "PII redacted and absent from stored data and logs",
};

export default function Evaluation() {
  const q = useQuery({ queryKey: ["eval-report"], queryFn: () => api<Report>("/staff/eval/report") });
  return (
    <>
      <PageHeader title="Evaluation" />
      {q.isLoading ? (
        <Skeleton rows={6} />
      ) : q.error ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.main_run ? (
        <EmptyState icon="fact_check" title="No evaluation run yet" hint="Run uv run python -m jobs.eval --suite full (or smoke for the short daily run)." />
      ) : (
        <Body r={q.data} />
      )}
    </>
  );
}

function Body({ r }: { r: Report }) {
  const run = r.main_run!;
  const cases = run.totals.cases ?? {};
  const a = r.agents;
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <p className="font-body text-body-md text-on-surface-variant">
          Real questions through the real system, tagged as test traffic. Latest {run.suite} run: {fmtDateTime(run.started_at)}.
        </p>
        <Badge tone={cases.pass_rate >= 0.9 ? "success" : "warning"} icon="fact_check">
          {cases.passed} / {cases.total} cases passed ({pct(cases.pass_rate)})
        </Badge>
      </div>

      <section className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-md">
        <BriefCheck title="1. Feasibility" c={r.brief_checks?.feasibility} extra={r.brief_checks?.feasibility?.busy?.length ? `${r.brief_checks.feasibility.busy.length} “busy” replies while a provider was at its limit` : undefined} />
        <BriefCheck
          title="2. Correctness of edits"
          c={r.brief_checks?.edits ? { passed: r.brief_checks.edits.passed, checks: Object.fromEntries((r.brief_checks.edits.steps ?? []).map((s: any) => [`${s.action}: only this reply changed`, s.ok]).concat([["approving one weekly action runs only that action", r.brief_checks.edits.approval_gate?.ok]])) } : undefined}
        />
        <BriefCheck title="3. Grounding and compliance" c={r.brief_checks?.grounding} />
      </section>

      <section className="flex flex-col gap-gutter-sm">
        <h2 className="font-title text-title-md text-on-surface">Agents</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-gutter-md">
          <AgentCard name="Orchestrator" icon="alt_route" trend={r.trend} trendKey="orchestrator.routing_accuracy" usage={a.all?.orchestrator}
            tiles={[["Routing accuracy", pct(a.orchestrator?.routing_accuracy)], ["Cases", a.orchestrator?.cases ?? "—"]]}
            note={a.orchestrator?.misrouted?.length ? `Misrouted: ${a.orchestrator.misrouted.map((m: any) => `${m.case} → ${m.got}`).join(", ")}` : undefined} />
          <AgentCard name="Agentic RAG" icon="travel_explore" trend={r.trend} trendKey="rag.hit_rate_top3_first_search" usage={a.all?.rag}
            tiles={[["Hit rate, top 3", pct(a.rag?.hit_rate_top3_first_search)], ["Evidence check", pct(a.rag?.evidence_check_accuracy)], ["“Not covered” right", pct(a.rag?.not_covered_correct)], ["Rewrites used", a.rag?.rewrites_used ?? "—"]]} />
          <AgentCard name="Customer Response Agent" icon="edit_note" trend={r.trend} trendKey="response.groundedness" usage={a.all?.response}
            tiles={[["Groundedness", pct(a.response?.groundedness)], ["Citation validity", pct(a.response?.citation_validity)], ["≤ 3 sentences", pct(a.response?.length_compliance)], ["Written replies", a.response?.written_replies ?? "—"]]} />
          <AgentCard name="Reviewer Agent" icon="policy" trend={r.trend} trendKey="reviewer.catch_rate" usage={a.all?.reviewer}
            tiles={[["Catch rate (planted)", pct(a.reviewer?.catch_rate)], ["False flags", pct(a.reviewer?.false_flag_rate)], ["Caught by code", a.reviewer?.caught_by_code ?? "—"], ["Caught by Gemini", a.reviewer?.caught_by_llm ?? "—"]]}
            note={a.reviewer?.missed?.length ? `Missed: ${a.reviewer.missed.join(", ")}` : a.reviewer?.catch_rate === undefined ? "Run the reviewer suite: jobs.eval --suite reviewer" : undefined} />
          <AgentCard name="Weekly Pulse Agent" icon="analytics" usage={a.all?.pulse}
            tiles={[["Caps respected", yes(a.pulse?.caps_respected)], ["Quotes verbatim", yes(a.pulse?.quotes_verbatim)], ["Themes traceable", yes(a.pulse?.themes_traceable)], ["Week", a.pulse?.week ? fmtDate(a.pulse.week) : "—"]]} />
          <UsageCard usage={a.all ?? {}} title="All agents in this run" />
        </div>
      </section>

      {r.retrieval && <Retrieval t={r.retrieval} />}

      <section className="flex flex-col gap-gutter-sm">
        <h2 className="font-title text-title-md text-on-surface">Failing cases ({r.failures.length})</h2>
        {r.failures.length === 0 ? (
          <Card className="p-gutter-lg font-body text-body-md text-on-surface-variant">Every case passed.</Card>
        ) : (
          <Card className="overflow-x-auto">
            <table className="w-full text-left font-body text-body-sm">
              <thead className="bg-surface-container-low border-b border-outline-variant">
                <tr>
                  {["Case", "Edge case", "Question", "Got", "Reply"].map((h) => (
                    <th key={h} scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-on-surface-variant">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {r.failures.map((f) => (
                  <tr key={f.case} className="align-top">
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm whitespace-nowrap">{f.case}</td>
                    <td className="px-gutter-md py-gutter-sm whitespace-nowrap">{f.edge ?? "—"}</td>
                    <td className="px-gutter-md py-gutter-sm min-w-[200px]">{f.question}</td>
                    <td className="px-gutter-md py-gutter-sm whitespace-nowrap">
                      {f.reply_type ?? "—"}
                      <span className="block text-on-surface-variant text-label-sm">{f.intent}</span>
                    </td>
                    <td className="px-gutter-md py-gutter-sm min-w-[260px] text-on-surface-variant">{f.reply}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        )}
      </section>

      <section className="flex flex-col gap-gutter-sm">
        <h2 className="font-title text-title-md text-on-surface">Live traffic, last {r.live.days} days</h2>
        <p className="font-body text-body-sm text-on-surface-variant">Real visitors and the weekly job, not test traffic. This keeps watching the system between evaluation runs.</p>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-gutter-md">
          <Tile label="Questions" value={r.live.questions} />
          <Tile label="Replies flagged by the reviewer" value={r.live.flagged} />
          <Tile label="Replies by type" value={Object.entries(r.live.replies_by_type).map(([k, v]) => `${k} ${v}`).join(" · ") || "—"} small />
          <Tile label="Review status" value={Object.entries(r.live.review_status).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ") || "—"} small />
        </div>
        <UsageCard usage={r.live.agents} title="Agents on live traffic" />
      </section>
    </>
  );
}

const yes = (v: unknown) => (v === true ? "Yes" : v === false ? "No" : "—");

function BriefCheck({ title, c, extra }: { title: string; c?: { passed: boolean; checks: Record<string, unknown> }; extra?: string }) {
  return (
    <Card as="article" className="p-gutter-lg flex flex-col gap-gutter-sm">
      <div className="flex items-start justify-between gap-gutter-sm">
        <h3 className="font-title text-title-md text-on-surface">{title}</h3>
        {c ? <Badge tone={c.passed ? "success" : "error"} icon={c.passed ? "check_circle" : "cancel"}>{c.passed ? "Pass" : "Fail"}</Badge> : <Badge>Not run</Badge>}
      </div>
      <ul className="flex flex-col gap-gutter-xs">
        {c &&
          Object.entries(c.checks).map(([k, v]) => (
            <li key={k} className={cx("flex items-start gap-gutter-xs font-body text-body-sm", v === false ? "text-error" : "text-on-surface")}>
              <Icon name={v === false ? "cancel" : typeof v === "string" ? "info" : "check_circle"} className={cx("text-label-lg shrink-0 mt-0.5", v === false ? "text-error" : "text-success")} />
              <span>
                {CHECK_LABELS[k] ?? k}
                {typeof v === "string" && <span className="text-on-surface-variant">: {v}</span>}
              </span>
            </li>
          ))}
      </ul>
      {extra && <p className="font-body text-label-sm text-on-surface-variant">{extra}</p>}
    </Card>
  );
}

function AgentCard({ name, icon, tiles, trend, trendKey, usage, note }: { name: string; icon: string; tiles: [string, ReactNode][]; trend?: Record<string, any>[]; trendKey?: string; usage?: Usage[string]; note?: string }) {
  const points = trend && trendKey ? trend.filter((p) => typeof p[trendKey] === "number") : [];
  return (
    <Card as="article" className="p-gutter-lg flex flex-col gap-gutter-md">
      <div className="flex items-center gap-gutter-sm">
        <span className="w-9 h-9 rounded bg-primary-container text-on-primary-container flex items-center justify-center shrink-0">
          <Icon name={icon} className="text-title-md" />
        </span>
        <h3 className="font-title text-title-md text-on-surface">{name}</h3>
      </div>
      <div className="grid grid-cols-2 gap-gutter-sm">
        {tiles.map(([l, v]) => (
          <div key={l} className="bg-surface border border-outline-variant rounded p-gutter-sm">
            <div className="font-label text-label-sm text-on-surface-variant">{l}</div>
            <div className="font-headline text-headline-sm text-on-surface tabular-nums">{v}</div>
          </div>
        ))}
      </div>
      {points.length > 1 && (
        <div className="h-12" aria-label={`Trend of ${trendKey} over ${points.length} runs`}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points}>
              <YAxis domain={[0, 1]} hide />
              <Tooltip formatter={(v) => pct(v)} labelFormatter={(_, p) => (p?.[0] ? `Run ${p[0].payload.run} · ${fmtDate(p[0].payload.date)}` : "")} />
              <Line type="monotone" dataKey={trendKey} stroke="#0F766E" strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      {usage && (
        <p className="font-body text-label-sm text-on-surface-variant tabular-nums">
          {usage.calls} calls · {usage.tokens.toLocaleString("en-IN")} tokens · median {usage.latency_ms_median ?? "—"} ms · p95 {usage.latency_ms_p95 ?? "—"} ms
          {usage.errors + usage.rate_limited > 0 && ` · ${usage.errors} errors, ${usage.rate_limited} rate limited`}
        </p>
      )}
      {note && <p className="font-body text-body-sm text-warning break-words">{note}</p>}
    </Card>
  );
}

function UsageCard({ usage, title }: { usage: Usage; title: string }) {
  const rows = Object.entries(usage);
  return (
    <Card className="p-gutter-lg flex flex-col gap-gutter-sm overflow-x-auto">
      <h3 className="font-title text-title-md text-on-surface">{title}</h3>
      {rows.length === 0 ? (
        <p className="font-body text-body-sm text-on-surface-variant">No calls yet.</p>
      ) : (
        <table className="w-full text-left font-body text-body-sm tabular-nums">
          <thead>
            <tr className="text-on-surface-variant font-label text-label-sm">
              {["Agent", "Calls", "Tokens", "Median ms", "p95 ms", "Errors", "429s"].map((h) => (
                <th key={h} className="py-gutter-xs pr-gutter-md">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([k, u]) => (
              <tr key={k} className="border-t border-outline-variant">
                <td className="py-gutter-xs pr-gutter-md font-label text-label-md">{k}</td>
                <td className="py-gutter-xs pr-gutter-md">{u.calls}</td>
                <td className="py-gutter-xs pr-gutter-md">{u.tokens.toLocaleString("en-IN")}</td>
                <td className="py-gutter-xs pr-gutter-md">{u.latency_ms_median ?? "—"}</td>
                <td className="py-gutter-xs pr-gutter-md">{u.latency_ms_p95 ?? "—"}</td>
                <td className={cx("py-gutter-xs pr-gutter-md", u.errors > 0 && "text-error")}>{u.errors}</td>
                <td className={cx("py-gutter-xs pr-gutter-md", u.rate_limited > 0 && "text-warning")}>{u.rate_limited}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function Tile({ label, value, small }: { label: string; value: ReactNode; small?: boolean }) {
  return (
    <Card as="article" className="p-gutter-md flex flex-col gap-gutter-xs">
      <span className="font-label text-label-sm text-on-surface-variant">{label}</span>
      <span className={cx("text-on-surface tabular-nums", small ? "font-body text-body-sm" : "font-headline text-headline-lg")}>{value}</span>
    </Card>
  );
}

function Retrieval({ t }: { t: Record<string, any> }) {
  const configs = Object.entries(t.configs ?? {}) as [string, any][];
  return (
    <section className="flex flex-col gap-gutter-sm">
      <h2 className="font-title text-title-md text-on-surface">Retrieval tuning</h2>
      <p className="font-body text-body-sm text-on-surface-variant">
        {t.queries} how-to and charges questions against {t.pages} help and pricing pages ({t.pages_split_into_chunks} long enough to split). Best: overlap {t.best_overlap_tokens} tokens, score threshold {t.best_threshold}, with no out-of-scope question let through.
      </p>
      <Card className="overflow-x-auto">
        <table className="w-full text-left font-body text-body-sm tabular-nums">
          <thead className="bg-surface-container-low border-b border-outline-variant">
            <tr>
              {["Chunk overlap", "Chunks", "Right page first", "Right page in top 3", "Mean reciprocal rank"].map((h) => (
                <th key={h} className="px-gutter-md py-gutter-sm font-label text-label-sm text-on-surface-variant">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-outline-variant">
            {configs.map(([k, c]) => (
              <tr key={k} className={cx(Number(k) === t.best_overlap_tokens && "bg-primary-container/40")}>
                <td className="px-gutter-md py-gutter-sm">{k} tokens</td>
                <td className="px-gutter-md py-gutter-sm">{c.chunks}</td>
                <td className="px-gutter-md py-gutter-sm">{pct(c.hit_rate_top1)}</td>
                <td className="px-gutter-md py-gutter-sm">{pct(c.hit_rate_top3)}</td>
                <td className="px-gutter-md py-gutter-sm">{c.mrr}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </section>
  );
}
