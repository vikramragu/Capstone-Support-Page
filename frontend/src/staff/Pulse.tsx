/** Weekly Pulse (design/weekly_pulse): what Groww users said in Play Store reviews this week. */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Bar, BarChart, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Card, CountPill, Drawer, EmptyState, ErrorState, Icon, Skeleton, SourceChip, Banner, type Tone } from "../components/ui";
import { api } from "../lib/api";
import { fmtDate, hostOf, weekLabel } from "../lib/format";
import { PageHeader } from "./Layout";

type Week = { id: number; week_start: string; status: string };
type Theme = { id: number; name: string; summary: string; review_count: number; rank: number; clusters: string[] };
type TopTheme = { name: string; review_count: number; insight: string; quote: string | null };
type PulseData = {
  pulse: { id: number; week_start: string; body: string; word_count: number; status: string } | null;
  details?: {
    headline: string;
    total_reviews: number | null;
    with_topic: number | null;
    themes_total?: number;
    fetch_failed?: boolean;
    top_themes: TopTheme[];
    repeated: { text: string; count: number }[];
    actions: string[];
  };
  themes?: Theme[];
  explainer?: { id: number; topic: string; bullets: string[]; links: string[]; status: string } | null;
  approvals?: { id: number; action: string; status: string }[];
};
type ThemeReviews = {
  theme: { id: number; name: string; review_count: number };
  clusters: { id: number; label: string | null; reviews: { id: string; text: string; score: number | null; date: string }[] }[];
};

const PULSE_STATUS: Record<string, [string, Tone, string]> = {
  pending_approval: ["Pending approval", "warning", "schedule"],
  approved: ["Added to the Google Doc", "success", "check_circle"],
  rejected: ["Rejected", "neutral", "block"],
  draft: ["Draft", "neutral", "edit"],
};
const MAX_WORDS = 250;

export default function Pulse() {
  const [params, setParams] = useSearchParams();
  const week = params.get("week") ?? "";
  const [openTheme, setOpenTheme] = useState<Theme | null>(null);
  const weeks = useQuery({ queryKey: ["pulses"], queryFn: () => api<Week[]>("/staff/pulses") });
  const data = useQuery({
    queryKey: ["pulse", week],
    queryFn: () => api<PulseData>(`/staff/pulses/latest${week ? `?week=${week}` : ""}`),
  });

  const selector =
    weeks.data && weeks.data.length > 0 ? (
      <>
        <label htmlFor="week-select" className="sr-only">
          Select week
        </label>
        <select
          id="week-select"
          value={week || weeks.data[0].week_start}
          onChange={(e) => setParams({ week: e.target.value })}
          className="rounded border border-outline-variant bg-surface px-gutter-sm py-gutter-xs pr-8 font-label text-label-md text-on-surface tabular-nums focus:border-primary focus:ring-1 focus:ring-primary"
        >
          {weeks.data.map((w) => (
            <option key={w.week_start} value={w.week_start}>
              {weekLabel(w.week_start)}
            </option>
          ))}
        </select>
      </>
    ) : null;

  return (
    <>
      <PageHeader title="Weekly Pulse" actions={selector} />
      {data.isLoading ? (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-gutter-md">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} rows={1} />
          ))}
        </div>
      ) : data.error ? (
        <ErrorState error={data.error} onRetry={() => data.refetch()} />
      ) : !data.data?.pulse ? (
        <EmptyState icon="analytics" title="No pulse yet for this week" hint="The weekly job summarises the Play Store reviews once the week is over, then stops here for approval." />
      ) : (
        <PulseBody d={data.data} onOpenTheme={setOpenTheme} />
      )}
      <ReviewsDrawer theme={openTheme} onClose={() => setOpenTheme(null)} />
    </>
  );
}

function PulseBody({ d, onOpenTheme }: { d: PulseData; onOpenTheme: (t: Theme) => void }) {
  const p = d.pulse!;
  const det = d.details!;
  const themes = d.themes ?? [];
  const [label, tone, icon] = PULSE_STATUS[p.status] ?? [p.status, "neutral", "info"];
  const pending = (d.approvals ?? []).filter((a) => a.status === "pending" || a.status === "failed").length;
  const ex = d.explainer;
  const chart = themes.map((t) => ({ name: t.name, count: t.review_count }));

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <p className="font-body text-body-md text-on-surface-variant">What Groww users said in Play Store reviews this week.</p>
          <div className="flex flex-wrap items-center gap-gutter-sm">
            <Badge tone={tone} icon={icon}>
              {label}
            </Badge>
            {det.fetch_failed && (
              <Badge tone="warning" icon="info">
                This week&apos;s review fetch failed – using reviews stored so far
              </Badge>
            )}
          </div>
        </div>
        {pending > 0 && (
          <Link to="/staff/approvals" className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded bg-primary text-on-primary font-label text-label-lg hover:opacity-90">
            <Icon name="task_alt" className="text-title-md" />
            Go to approvals ({pending})
          </Link>
        )}
      </div>

      {det.headline && (
        <Card className="p-gutter-lg">
          <p className="font-title text-title-md text-on-surface">{det.headline}</p>
        </Card>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-gutter-md">
        <Kpi label="Total reviews" value={det.total_reviews ?? "—"} unit="reviews" />
        <Kpi label="Categorised" value={det.with_topic ?? "—"} unit="with a clear topic" />
        <Kpi label="Themes" value={themes.length} unit={themes.length === 1 ? "theme" : "themes"} />
        <Kpi label="Summary length" value={`${p.word_count} / ${MAX_WORDS}`} unit="words" />
      </div>

      {themes.length < 3 && (
        <Banner tone="warning" icon="info">
          Only {themes.length} {themes.length === 1 ? "theme" : "themes"} this week – few reviews with a clear topic.
        </Banner>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
        <Card className="lg:col-span-7 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-on-surface">Themes this week</h2>
          <div style={{ height: Math.max(160, chart.length * 44) }} role="img" aria-label={chart.map((c) => `${c.name}: ${c.count} reviews`).join("; ")}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chart} layout="vertical" margin={{ top: 0, right: 40, bottom: 0, left: 0 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="name" width={190} tickLine={false} axisLine={false} tick={{ fontSize: 13, fill: "#0F172A" }} />
                <Tooltip cursor={{ fill: "#F1F5F9" }} formatter={(v) => [`${v} reviews`, "Reviews"]} />
                <Bar dataKey="count" fill="#0F766E" radius={[0, 6, 6, 0]} barSize={14}>
                  <LabelList dataKey="count" position="right" style={{ fontSize: 12, fill: "#475569" }} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-on-surface">Asked repeatedly in chat this week</h2>
          {det.repeated.length ? (
            <ul className="divide-y divide-outline-variant">
              {det.repeated.map((q) => (
                <li key={q.text} className="py-gutter-sm flex items-center justify-between gap-gutter-sm">
                  <span className="font-body text-body-sm text-on-surface">{q.text}</span>
                  <CountPill>{q.count}</CountPill>
                </li>
              ))}
            </ul>
          ) : (
            <p className="font-body text-body-sm text-on-surface-variant">No question was asked 5 or more times this week.</p>
          )}
        </Card>
      </div>

      <section className="flex flex-col gap-gutter-sm">
        <h2 className="font-title text-title-md text-on-surface">Top themes</h2>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-md items-stretch">
          {det.top_themes.map((t) => {
            const theme = themes.find((x) => x.name === t.name);
            return (
              <Card as="article" key={t.name} className="p-gutter-lg flex flex-col justify-between gap-gutter-md">
                <div className="flex flex-col gap-gutter-sm">
                  <div className="flex items-start justify-between gap-gutter-sm">
                    <h3 className="font-title text-title-md text-on-surface">{t.name}</h3>
                    <CountPill>{t.review_count}</CountPill>
                  </div>
                  <p className="font-body text-body-sm text-on-surface-variant">{t.insight}</p>
                  {t.quote && (
                    <blockquote className="bg-surface border-l-2 border-primary px-gutter-sm py-gutter-xs font-body text-body-sm text-on-surface break-words">
                      &ldquo;{t.quote}&rdquo;
                    </blockquote>
                  )}
                </div>
                {theme && (
                  <button type="button" onClick={() => onOpenTheme(theme)} className="inline-flex items-center gap-gutter-xs font-label text-label-md text-primary hover:underline self-start">
                    View {t.review_count} reviews
                    <Icon name="chevron_right" className="text-label-lg" />
                  </button>
                )}
              </Card>
            );
          })}
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
        <Card className="lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-sm">
          <h2 className="font-title text-title-md text-on-surface">Action ideas</h2>
          <ol className="list-decimal pl-gutter-md flex flex-col gap-gutter-sm font-body text-body-md text-on-surface">
            {det.actions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ol>
        </Card>

        <Card className="lg:col-span-7 p-gutter-lg flex flex-col gap-gutter-md">
          {ex ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <h2 className="font-title text-title-md text-on-surface">Explainer of the week: {ex.topic}</h2>
                <ExplainerBadge status={ex.status} />
              </div>
              <ul className="list-disc pl-gutter-md flex flex-col gap-gutter-xs font-body text-body-sm text-on-surface">
                {ex.bullets.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ul>
              <div className="flex flex-wrap gap-gutter-sm">
                {ex.links.map((l) => (
                  <SourceChip key={l} url={l} title={`${hostOf(l)}: ${linkTitle(l)}`} />
                ))}
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center text-center gap-gutter-sm py-gutter-md">
              <Icon name="description" className="text-headline-md text-on-surface-variant" />
              <p className="font-body text-body-md text-on-surface-variant">No clear product confusion with official sources this week, so no explainer.</p>
            </div>
          )}
        </Card>
      </div>

      <Card className="p-gutter-lg flex flex-col gap-gutter-sm">
        <div className="flex items-center justify-between gap-gutter-sm">
          <h2 className="font-title text-title-md text-on-surface">Full pulse text</h2>
          <span className="font-label text-label-sm text-on-surface-variant tabular-nums">
            {p.word_count} / {MAX_WORDS} words
          </span>
        </div>
        <pre className="font-body text-body-md text-on-surface whitespace-pre-wrap break-words max-w-prose">{p.body}</pre>
      </Card>
    </>
  );
}

export function ExplainerBadge({ status }: { status: string }) {
  const map: Record<string, [string, Tone, string]> = {
    approved: ["Used in chat", "success", "check_circle"],
    pending_approval: ["Pending approval", "warning", "schedule"],
    rejected: ["Rejected", "neutral", "block"],
    stale: ["Stale – source changed", "warning", "history"],
  };
  const [l, t, i] = map[status] ?? [status, "neutral", "info"];
  return (
    <Badge tone={t} icon={i}>
      {l}
    </Badge>
  );
}

/** A readable title from an official link's path, e.g. ".../how-to-cancel-my-sip" -> "How to cancel my sip". */
export function linkTitle(url: string): string {
  try {
    const last = new URL(url).pathname.split("/").filter(Boolean).pop() ?? "";
    const words = last.replace(/-\d+$/, "").replace(/-/g, " ");
    return words ? words.charAt(0).toUpperCase() + words.slice(1) : url;
  } catch {
    return url;
  }
}

function Kpi({ label, value, unit }: { label: string; value: number | string; unit: string }) {
  return (
    <Card as="article" className="p-gutter-md flex flex-col gap-gutter-xs">
      <span className="font-label text-label-sm text-on-surface-variant">{label}</span>
      <span className="font-headline text-headline-lg text-on-surface tabular-nums">{value}</span>
      <span className="font-body text-body-sm text-on-surface-variant">{unit}</span>
    </Card>
  );
}

function ReviewsDrawer({ theme, onClose }: { theme: Theme | null; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["theme-reviews", theme?.id],
    queryFn: () => api<ThemeReviews>(`/staff/themes/${theme!.id}/reviews`),
    enabled: !!theme,
  });
  return (
    <Drawer open={!!theme} title={theme ? `Theme reviews: ${theme.name}` : ""} onClose={onClose}>
      <p className="font-body text-body-sm text-on-surface-variant">Every review behind this theme, grouped by the clusters it was built from. Personal details were removed when the reviews were stored.</p>
      {q.isLoading && <Skeleton rows={4} />}
      {q.error && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data?.clusters.map((c) => (
        <div key={c.id} className="flex flex-col gap-gutter-xs">
          <span className="font-label text-label-sm text-primary">
            Cluster: {c.label ?? "Unnamed"} ({c.reviews.length} reviews)
          </span>
          {c.reviews.map((r) => (
            <div key={r.id} className="bg-surface border border-outline-variant rounded p-gutter-sm flex flex-col gap-gutter-xs">
              <div className="flex items-center justify-between font-label text-label-sm text-on-surface-variant tabular-nums">
                <span>{r.score ? `${r.score} ${r.score === 1 ? "star" : "stars"}` : "No rating"}</span>
                <span>{fmtDate(r.date)}</span>
              </div>
              <p className="font-body text-body-sm text-on-surface break-words">{r.text}</p>
            </div>
          ))}
        </div>
      ))}
    </Drawer>
  );
}
