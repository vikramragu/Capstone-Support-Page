/** Sources (design/sources): where every fund fact comes from, with its date and status,
 * plus a data freshness strip from the job runs. */
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState, type ReactNode } from "react";
import { Badge, Card, EmptyState, ErrorState, Icon, Skeleton, Tabs, type Tone } from "../components/ui";
import { api } from "../lib/api";
import { factLabel, fmtDate, fmtDateTime, hostOf } from "../lib/format";
import { PageHeader, useStaffStatus } from "./Layout";

type Fact = { id: number; scheme_code: number; scheme: string; fact: string; value: string; as_of: string | null; source: string; source_url: string; last_checked: string; status: string };
type Nav = { scheme_code: number; scheme: string; plan: string; option: string; nav: string; nav_date: string; source_url: string; last_checked: string; status: string };
type Charge = { id: number; segment: string; charge: string; value: string; condition: string | null; source_url: string; last_checked: string };
type Data = {
  fund_facts: Fact[];
  nav: Nav[];
  platform_charges: Charge[];
  help_pages: { kind: string; count: number; last_checked: string }[];
  excluded_pages: { url: string; reason: string }[];
};
type TabKey = "facts" | "nav" | "charges" | "help";

const FACT_STATUS: Record<string, [string, Tone]> = { live: ["Live", "success"], flagged: ["Flagged", "warning"], stale: ["Stale – not refreshed for 14 days", "warning"] };
const JOB_STATUS: Record<string, [string, Tone, string]> = {
  ok: ["OK", "success", "check_circle"],
  partial: ["Partial", "warning", "error"],
  failed: ["Failed", "error", "cancel"],
  running: ["Running", "primary", "progress_activity"],
};

export default function Sources() {
  const q = useQuery({ queryKey: ["sources"], queryFn: () => api<Data>("/staff/sources") });
  const status = useStaffStatus();
  const [tab, setTab] = useState<TabKey>("facts");
  const [search, setSearch] = useState("");
  const [fund, setFund] = useState("");

  const funds = useMemo(() => [...new Map((q.data?.fund_facts ?? []).map((f) => [f.scheme_code, f.scheme])).entries()].sort((a, b) => a[1].localeCompare(b[1])), [q.data]);
  const match = (...parts: string[]) => !search || parts.join(" ").toLowerCase().includes(search.toLowerCase());
  const facts = (q.data?.fund_facts ?? []).filter((f) => (!fund || String(f.scheme_code) === fund) && match(f.scheme, factLabel(f.fact), f.value));
  const navs = (q.data?.nav ?? []).filter((n) => (!fund || String(n.scheme_code) === fund) && match(n.scheme, n.plan, n.option));
  const charges = (q.data?.platform_charges ?? []).filter((c) => match(c.segment, c.charge, c.value, c.condition ?? ""));

  return (
    <>
      <PageHeader title="Sources" />
      <p className="font-body text-body-md text-on-surface-variant">Where every fund fact comes from. Only live facts are given to investors.</p>

      <section aria-label="Data freshness" className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-gutter-sm">
        {(status.data?.jobs ?? []).map((j) => {
          const [l, t, i] = j.status ? (JOB_STATUS[j.status] ?? [j.status, "neutral", "info"]) : ["Never run", "neutral" as Tone, "remove"];
          return (
            <Card key={j.job} as="article" className="p-gutter-sm flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm text-on-surface">{j.label}</span>
              <Badge tone={t} icon={i} className="self-start">
                {l}
              </Badge>
              <span className="font-label text-label-sm text-on-surface-variant tabular-nums">{j.last_run ? fmtDateTime(j.last_run) : "—"}</span>
              {j.problem && (
                <span className="font-body text-label-sm text-on-surface-variant line-clamp-2" title={j.problem}>
                  {j.problem}
                </span>
              )}
            </Card>
          );
        })}
      </section>

      <div className="flex flex-wrap items-center gap-gutter-sm">
        <Tabs
          label="Source type"
          value={tab}
          onChange={setTab}
          options={[
            { value: "facts", label: "Fund facts", count: q.data?.fund_facts.length },
            { value: "nav", label: "NAV", count: q.data?.nav.length },
            { value: "charges", label: "Groww charges", count: q.data?.platform_charges.length },
            { value: "help", label: "Help pages" },
          ]}
        />
        {tab !== "help" && (
          <div className="flex flex-wrap items-center gap-gutter-sm ml-auto">
            <label className="relative">
              <span className="sr-only">Search</span>
              <Icon name="search" className="absolute left-2 top-1/2 -translate-y-1/2 text-on-surface-variant text-title-md" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search"
                className="rounded border border-outline-variant bg-surface pl-8 pr-gutter-sm py-gutter-xs font-body text-body-sm focus:border-primary focus:ring-1 focus:ring-primary"
              />
            </label>
            {tab !== "charges" && (
              <select
                aria-label="Fund"
                value={fund}
                onChange={(e) => setFund(e.target.value)}
                className="rounded border border-outline-variant bg-surface px-gutter-sm py-gutter-xs pr-8 font-label text-label-md focus:border-primary focus:ring-1 focus:ring-primary"
              >
                <option value="">All 20 funds</option>
                {funds.map(([code, name]) => (
                  <option key={code} value={code}>
                    {name}
                  </option>
                ))}
              </select>
            )}
          </div>
        )}
      </div>

      {q.isLoading ? (
        <Skeleton rows={6} />
      ) : q.error ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : tab === "facts" ? (
        <Table
          empty={facts.length === 0}
          head={["Fund", "Fact", "Value", "As of", "Source", "Last checked", "Status"]}
          rows={facts.map((f) => [
            <span className="font-label text-label-md block min-w-[160px]">{f.scheme}</span>,
            <span className="block min-w-[110px]">{factLabel(f.fact)}</span>,
            <span className="break-words">{f.value}</span>,
            <Nowrap>{fmtDate(f.as_of)}</Nowrap>,
            <SourceCell source={f.source} url={f.source_url} />,
            <Nowrap>{fmtDateTime(f.last_checked)}</Nowrap>,
            <StatusBadge s={f.status} />,
          ])}
        />
      ) : tab === "nav" ? (
        <Table
          empty={navs.length === 0}
          head={["Fund", "Plan", "Option", "NAV", "NAV date", "Source", "Status"]}
          rows={navs.map((n) => [
            <span className="font-label text-label-md block min-w-[160px]">{n.scheme}</span>,
            cap(n.plan),
            cap(n.option),
            <span className="tabular-nums">₹{Number(n.nav).toLocaleString("en-IN", { maximumFractionDigits: 4 })}</span>,
            <Nowrap>{fmtDate(n.nav_date)}</Nowrap>,
            <SourceCell source="amfi" url={n.source_url} />,
            <StatusBadge s={n.status} />,
          ])}
        />
      ) : tab === "charges" ? (
        <Table
          empty={charges.length === 0}
          head={["Segment", "Charge", "Value", "Condition", "Source", "Last checked"]}
          rows={charges.map((c) => [cap(c.segment.replace(/_/g, " ")), c.charge, c.value, c.condition ?? "—", <SourceCell source="groww" url={c.source_url} />, <Nowrap>{fmtDateTime(c.last_checked)}</Nowrap>])}
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-md">
          <Card className="p-gutter-lg flex flex-col gap-gutter-sm">
            <h2 className="font-title text-title-md">Groww help and pricing pages</h2>
            {q.data!.help_pages.map((h) => (
              <p key={h.kind} className="font-body text-body-md">
                <span className="font-headline text-headline-sm tabular-nums">{h.count}</span> {h.kind === "pricing" ? "pricing pages" : "help pages"}
                <span className="text-on-surface-variant text-body-sm"> · last checked {fmtDateTime(h.last_checked)}</span>
              </p>
            ))}
            <p className="font-body text-body-sm text-on-surface-variant">Searched by meaning for how-to and charges questions. The set grows from the gap log.</p>
          </Card>
          <Card className="p-gutter-lg flex flex-col gap-gutter-sm">
            <h2 className="font-title text-title-md">Excluded pages</h2>
            {q.data!.excluded_pages.length === 0 ? (
              <p className="font-body text-body-sm text-on-surface-variant">No pages are excluded.</p>
            ) : (
              <ul className="divide-y divide-outline-variant">
                {q.data!.excluded_pages.map((e) => (
                  <li key={e.url} className="py-gutter-sm flex flex-col gap-gutter-xs">
                    <a href={e.url} target="_blank" rel="noopener noreferrer" className="font-label text-label-md text-primary break-all hover:underline">
                      {e.url.replace(/^https?:\/\/(www\.)?/, "")}
                    </a>
                    <span className="font-body text-body-sm text-on-surface-variant">{e.reason}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

const Nowrap = ({ children }: { children: ReactNode }) => <span className="whitespace-nowrap">{children}</span>;

function StatusBadge({ s }: { s: string }) {
  const [l, t] = FACT_STATUS[s] ?? [cap(s), "neutral"];
  return <Badge tone={t}>{l}</Badge>;
}

function SourceCell({ source, url }: { source: string; url: string }) {
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-gutter-xs hover:underline whitespace-nowrap" title={url}>
      <Badge tone={source === "amfi" ? "primary" : "neutral"}>{source === "amfi" ? "AMFI" : "Groww"}</Badge>
      <span className="text-on-surface-variant text-label-sm">{hostOf(url)}</span>
      <Icon name="open_in_new" className="text-label-md text-on-surface-variant" />
    </a>
  );
}

export function Table({ head, rows, empty }: { head: string[]; rows: ReactNode[][]; empty: boolean }) {
  if (empty) return <EmptyState icon="search_off" title="No matching rows" hint="Try another search or fund." />;
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-left font-body text-body-sm">
        <thead className="bg-surface-container-low border-b border-outline-variant">
          <tr>
            {head.map((h) => (
              <th key={h} scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-on-surface-variant whitespace-nowrap">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-outline-variant">
          {rows.map((r, i) => (
            <tr key={i} className="hover:bg-surface align-top">
              {r.map((c, j) => (
                <td key={j} className="px-gutter-md py-gutter-sm text-on-surface tabular-nums">
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
