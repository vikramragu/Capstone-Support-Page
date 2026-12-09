/** Approvals (design/approvals): nothing reaches Google Docs or Gmail, and no explainer is used
 * by the chat, until staff approve that one action (problem-statement.md 6; AP-01 to AP-08). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Badge, Banner, Button, Card, Dialog, EmptyState, ErrorState, Icon, Skeleton, SourceChip, Tabs, useToast, type Tone } from "../components/ui";
import { api, errorText } from "../lib/api";
import { fmtDateTime, hostOf, weekLabel } from "../lib/format";
import { PageHeader } from "./Layout";
import { linkTitle } from "./Pulse";

type Block = { type: string; text: string };
type Approval = {
  id: number;
  action: "docs_append" | "gmail_draft" | "explainer_publish";
  where: string;
  what: Record<string, unknown>;
  status: string;
  pulse_id: number | null;
  week_start: string | null;
  requested_at: string;
  result: Record<string, unknown> | null;
};

const ACTION: Record<Approval["action"], { title: string; icon: string; effect: string }> = {
  docs_append: {
    title: "Append to Google Doc",
    icon: "description",
    effect: "The pulse and explainer below are appended to the end of the Weekly Pulse Google Doc. This can't be undone from here.",
  },
  gmail_draft: {
    title: "Create Gmail draft – not sent",
    icon: "drafts",
    effect: "A draft email with this subject and body is created in the team Gmail. Nothing is sent; sending is switched off.",
  },
  explainer_publish: {
    title: "Publish explainer to chat",
    icon: "campaign",
    effect: "The chat starts reusing this explainer as a trusted source for matching questions, within a few minutes.",
  },
};
const STATUS: Record<string, [string, Tone, string]> = {
  pending: ["Pending", "warning", "schedule"],
  approved: ["Running", "primary", "progress_activity"],
  executed: ["Done", "success", "check_circle"],
  rejected: ["Rejected", "neutral", "block"],
  failed: ["Failed", "error", "error"],
};

export default function Approvals() {
  const [view, setView] = useState<"open" | "all">("open");
  const q = useQuery({ queryKey: ["approvals", view], queryFn: () => api<Approval[]>(`/staff/approvals?status=${view}`) });
  const weeks = groupByWeek(q.data ?? []);

  return (
    <>
      <PageHeader title="Approvals" />
      <Banner tone="primary" icon="verified_user">
        Nothing is written to Google Docs or Gmail until you approve that specific action. Approving one never approves another.
      </Banner>
      <Tabs label="Which approvals" value={view} onChange={setView} options={[{ value: "open", label: "Waiting" }, { value: "all", label: "All, with history" }]} />
      {q.isLoading ? (
        <Skeleton rows={4} />
      ) : q.error ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : weeks.length === 0 ? (
        <EmptyState icon="task_alt" title="Nothing waiting for approval" hint="The weekly job creates three approvals for each new pulse: the Google Doc, the Gmail draft and the explainer." />
      ) : (
        weeks.map(([week, items]) => (
          <section key={week} className="flex flex-col gap-gutter-md">
            <h2 className="font-title text-title-md text-on-surface">{week === "none" ? "Other" : weekLabel(week)}</h2>
            <div className="grid grid-cols-1 xl:grid-cols-3 gap-gutter-md items-start">
              {items.map((a) => (
                <ApprovalCard key={a.id} a={a} />
              ))}
            </div>
          </section>
        ))
      )}
    </>
  );
}

function groupByWeek(list: Approval[]): [string, Approval[]][] {
  const order: Record<string, number> = { docs_append: 0, gmail_draft: 1, explainer_publish: 2 };
  const map = new Map<string, Approval[]>();
  for (const a of list) {
    const k = a.week_start ?? "none";
    map.set(k, [...(map.get(k) ?? []), a]);
  }
  return [...map.entries()]
    .sort((x, y) => y[0].localeCompare(x[0]))
    .map(([k, v]) => [k, v.sort((a, b) => order[a.action] - order[b.action])]);
}

function ApprovalCard({ a }: { a: Approval }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState<"approve" | "reject" | "retry" | null>(null);
  const act = useMutation({
    mutationFn: (kind: "approve" | "reject" | "retry") => api<{ status: string; result?: { error?: string } }>(`/staff/approvals/${a.id}/${kind}`, { method: "POST" }),
    onSuccess: (out, kind) => {
      if (out.status === "failed") toast(`Failed: ${out.result?.error ?? "unknown error"}`, "error");
      else toast(kind === "reject" ? "Rejected – nothing was written" : `${ACTION[a.action].title}: done`);
    },
    onError: (e) => toast(errorText(e), "error"),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["approvals"] });
      void qc.invalidateQueries({ queryKey: ["staff-status"] });
      void qc.invalidateQueries({ queryKey: ["pulse"] });
    },
  });
  const meta = ACTION[a.action];
  const [label, tone, icon] = act.isPending ? STATUS.approved : (STATUS[a.status] ?? [a.status, "neutral", "info"]);
  const error = (a.result?.error as string | undefined) ?? null;
  const googleSignIn = error && /token|auth|grant|credential|401|403|sign-?in|unauthor/i.test(error);
  const notSet = a.where.includes("not set");

  return (
    <Card as="article" className="p-gutter-lg flex flex-col gap-gutter-md">
      <div className="flex items-start justify-between gap-gutter-sm">
        <div className="flex items-center gap-gutter-sm">
          <span className="w-9 h-9 rounded bg-primary-container text-on-primary-container flex items-center justify-center shrink-0">
            <Icon name={meta.icon} className="text-title-md" />
          </span>
          <h3 className="font-title text-title-md text-on-surface">{meta.title}</h3>
        </div>
        <Badge tone={tone} icon={icon} className={act.isPending ? "[&_.material-symbols-outlined]:animate-spin" : undefined}>
          {label}
        </Badge>
      </div>

      <dl className="flex flex-col gap-gutter-sm">
        <div>
          <dt className="font-label text-label-sm text-on-surface-variant">Where</dt>
          <dd className="font-body text-body-sm text-on-surface break-all">{whereLabel(a)}</dd>
        </div>
        <div>
          <dt className="font-label text-label-sm text-on-surface-variant pb-gutter-xs">What</dt>
          <dd className="bg-surface border border-outline-variant rounded p-gutter-sm max-h-72 overflow-y-auto">{preview(a)}</dd>
        </div>
      </dl>

      {a.status === "executed" && (
        <div className="flex flex-wrap items-center gap-gutter-sm font-body text-body-sm text-on-surface-variant">
          {typeof a.result?.url === "string" && (
            <a href={a.result.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-gutter-xs text-primary font-label text-label-md hover:underline">
              <Icon name="open_in_new" className="text-label-lg" /> Open doc
            </a>
          )}
          {a.action === "gmail_draft" && <span>Draft created in Gmail (not sent).</span>}
          {a.action === "explainer_publish" && <span>Used by the chat.</span>}
          <span className="text-label-sm">Approved content can&apos;t be edited.</span>
        </div>
      )}
      {a.status === "failed" && (
        <Banner tone="error" icon="error">
          <span className="flex flex-col gap-gutter-xs">
            <span className="break-words">{error}</span>
            {googleSignIn && <span>Reconnect Google: sign in to Google again in the MCP server, then retry.</span>}
          </span>
        </Banner>
      )}
      {notSet && a.status === "pending" && (
        <Banner tone="warning" icon="info">
          The target isn&apos;t set yet. Set it in the backend settings; Retry fills it in if this fails.
        </Banner>
      )}

      <div className="flex flex-wrap gap-gutter-sm border-t border-outline-variant pt-gutter-md">
        {a.status === "pending" && (
          <>
            <Button variant="primary" icon="check" busy={act.isPending} onClick={() => setConfirm("approve")}>
              Approve
            </Button>
            <Button variant="danger" icon="block" disabled={act.isPending} onClick={() => setConfirm("reject")}>
              Reject
            </Button>
          </>
        )}
        {a.status === "failed" && (
          <Button variant="primary" icon="refresh" busy={act.isPending} onClick={() => setConfirm("retry")}>
            Retry
          </Button>
        )}
        <span className="ml-auto self-center font-label text-label-sm text-on-surface-variant tabular-nums">Requested {fmtDateTime(a.requested_at)}</span>
      </div>

      <Dialog
        open={!!confirm}
        title={confirm === "reject" ? `Reject: ${meta.title}?` : confirm === "retry" ? `Retry: ${meta.title}?` : `Approve: ${meta.title}?`}
        onClose={() => setConfirm(null)}
        footer={
          <>
            <Button onClick={() => setConfirm(null)}>Cancel</Button>
            <Button
              variant={confirm === "reject" ? "danger" : "primary"}
              icon={confirm === "reject" ? "block" : "check"}
              onClick={() => {
                const kind = confirm!;
                setConfirm(null);
                act.mutate(kind);
              }}
            >
              {confirm === "reject" ? "Reject" : confirm === "retry" ? "Retry" : "Approve"}
            </Button>
          </>
        }
      >
        {confirm === "reject" ? (
          "Nothing is written. Only this action is rejected; the other approvals for this week stay as they are."
        ) : (
          <>
            {meta.effect}
            {confirm === "retry" && a.action === "docs_append" && " Check the doc first: if the earlier attempt timed out, it may already be there."}
            {" Only this action runs."}
          </>
        )}
      </Dialog>
    </Card>
  );
}

function whereLabel(a: Approval): ReactNode {
  if (a.action === "docs_append") return a.where.includes("not set") ? a.where : `Weekly Pulse Google Doc (${a.where.slice(0, 10)}…)`;
  if (a.action === "gmail_draft") return a.where;
  return a.where;
}

function preview(a: Approval): ReactNode {
  const w = a.what;
  if (a.action === "docs_append") {
    const blocks = (w.blocks as Block[] | undefined) ?? [];
    return (
      <div className="flex flex-col gap-gutter-xs font-body text-body-sm text-on-surface">
        {blocks.map((b, i) =>
          b.type.startsWith("heading") ? (
            <p key={i} className="font-title text-label-lg pt-gutter-xs">
              {b.text}
            </p>
          ) : b.type === "bullet" || b.type === "numbered" ? (
            <p key={i} className="pl-gutter-md">
              • {b.text}
            </p>
          ) : (
            <p key={i} className="break-words">
              {b.text}
            </p>
          ),
        )}
      </div>
    );
  }
  if (a.action === "gmail_draft") {
    return (
      <div className="flex flex-col gap-gutter-xs">
        <p className="font-label text-label-md text-on-surface">Subject: {String(w.subject ?? "")}</p>
        <pre className="font-body text-body-sm text-on-surface whitespace-pre-wrap break-words">{String(w.body ?? "")}</pre>
      </div>
    );
  }
  const bullets = (w.bullets as string[] | undefined) ?? [];
  const links = (w.links as string[] | undefined) ?? [];
  return (
    <div className="flex flex-col gap-gutter-sm">
      <p className="font-title text-label-lg text-on-surface">{String(w.title ?? "")}</p>
      {typeof w.question === "string" && <p className="font-body text-body-sm text-on-surface-variant">For the question: {w.question}</p>}
      <ul className="list-disc pl-gutter-md font-body text-body-sm text-on-surface flex flex-col gap-gutter-xs">
        {bullets.map((b) => (
          <li key={b}>{b}</li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-gutter-xs">
        {links.map((l) => (
          <SourceChip key={l} url={l} title={`${hostOf(l)}: ${linkTitle(l)}`} />
        ))}
      </div>
    </div>
  );
}
