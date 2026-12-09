/** Review Queue (design/review_queue): every reply after it was sent; flagged first.
 * Each action changes only that reply, and only if nobody changed it meanwhile (RQ-01). */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, Dialog, Drawer, EmptyState, ErrorState, Icon, Skeleton, SourceChip, Tabs, useToast, cx, type Tone } from "../components/ui";
import { api, ApiError, errorText } from "../lib/api";
import { fmtDate, fmtDateTime } from "../lib/format";
import { PageHeader } from "./Layout";

type Item = {
  reply_id: string;
  question: string;
  reply_type: string;
  text: string;
  edited_text: string | null;
  citation_url: string | null;
  last_updated: string | null;
  flags: string[];
  routing_note: Record<string, unknown>;
  status: string;
  version: number;
  created_at: string;
  is_eval: boolean;
  trusted: string | null;
};
type Page = { total: number; page: number; items: Item[] };
type Filter = "all" | "flagged" | "sent_not_reviewed" | "approved" | "edited" | "rejected";

const PAGE_SIZE = 20;
const TYPE_LABEL: Record<string, string> = {
  fact: "Fact",
  how_to: "How-to",
  charges: "Charges",
  account: "Account help",
  clarify: "Clarifying",
  refusal: "Refusal",
  not_covered: "Not covered",
  greeting: "Greeting",
  busy: "Busy",
};
const STATUS: Record<string, [string, Tone]> = {
  sent_not_reviewed: ["Not reviewed", "neutral"],
  approved: ["Approved", "success"],
  edited: ["Edited", "success"],
  rejected: ["Rejected", "error"],
};

export default function Queue() {
  const [filter, setFilter] = useState<Filter>("all");
  const [page, setPage] = useState(1);
  const [showEval, setShowEval] = useState(false);
  const [editing, setEditing] = useState<Item | null>(null);

  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
  if (filter === "flagged") params.set("flagged_only", "true");
  else if (filter !== "all") params.set("status", filter);
  if (showEval) params.set("include_eval", "true");
  const q = useQuery({ queryKey: ["queue", params.toString()], queryFn: () => api<Page>(`/staff/queue?${params}`), placeholderData: keepPreviousData });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / PAGE_SIZE)) : 1;

  return (
    <>
      <PageHeader title="Review Queue" />
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <Tabs
          label="Filter replies"
          value={filter}
          onChange={(v) => {
            setFilter(v);
            setPage(1);
          }}
          options={[
            { value: "all", label: "All" },
            { value: "flagged", label: "Flagged" },
            { value: "sent_not_reviewed", label: "Not reviewed" },
            { value: "approved", label: "Approved" },
            { value: "edited", label: "Edited" },
            { value: "rejected", label: "Rejected" },
          ]}
        />
        <label className="inline-flex items-center gap-gutter-sm font-label text-label-md text-on-surface-variant">
          <input type="checkbox" checked={showEval} onChange={(e) => setShowEval(e.target.checked)} className="rounded border-outline text-primary focus:ring-primary" />
          Show test traffic
        </label>
      </div>
      <p className="font-body text-body-sm text-on-surface-variant -mt-gutter-sm">
        Replies were already sent to the visitor. Approved and edited factual replies become trusted answers that are reused; rejected ones are withdrawn from an open chat and kept as test cases.
      </p>

      {q.isLoading ? (
        <Skeleton rows={4} />
      ) : q.error ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState icon="inbox" title="No replies to review" hint="Replies appear here as soon as the chat sends them." />
      ) : (
        <div className="flex flex-col gap-gutter-md">
          {q.data.items.map((it) => (
            <ReplyCard key={it.reply_id} it={it} onEdit={() => setEditing(it)} />
          ))}
          <div className="flex items-center justify-between gap-gutter-md">
            <span className="font-label text-label-md text-on-surface-variant tabular-nums">
              {q.data.total} {q.data.total === 1 ? "reply" : "replies"} · page {page} of {pages}
            </span>
            <div className="flex gap-gutter-sm">
              <Button icon="chevron_left" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                Previous
              </Button>
              <Button disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                Next <Icon name="chevron_right" className="text-title-md" />
              </Button>
            </div>
          </div>
        </div>
      )}
      <EditPanel item={editing} onClose={() => setEditing(null)} />
    </>
  );
}

function useReplyAction() {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: ({ it, action, text }: { it: Item; action: "approve" | "reject" | "edit"; text?: string }) =>
      api(`/staff/replies/${it.reply_id}/${action}`, { method: "POST", json: { version: it.version, ...(text ? { text } : {}) } }),
    onSuccess: (_d, v) => {
      toast(v.action === "approve" ? "Reply approved" : v.action === "reject" ? "Reply rejected" : "Edit saved");
      void qc.invalidateQueries({ queryKey: ["queue"] });
    },
    onError: (e) => {
      toast(e instanceof ApiError && e.status === 409 ? "This reply changed since you opened it. Reload." : errorText(e), "error");
      if (e instanceof ApiError && e.status === 409) void qc.invalidateQueries({ queryKey: ["queue"] });
    },
  });
}

function ReplyCard({ it, onEdit }: { it: Item; onEdit: () => void }) {
  const act = useReplyAction();
  const [confirmReject, setConfirmReject] = useState(false);
  const [label, tone] = STATUS[it.status] ?? [it.status, "neutral"];
  const busy = act.isPending;
  return (
    <Card as="article" className="p-gutter-lg flex flex-col gap-gutter-md">
      <div className="flex flex-wrap items-center gap-gutter-sm">
        <Badge tone="primary">{TYPE_LABEL[it.reply_type] ?? it.reply_type}</Badge>
        <Badge tone={tone}>{label}</Badge>
        {it.trusted === "active" && (
          <Badge tone="success" icon="verified">
            Trusted answer
          </Badge>
        )}
        {it.trusted === "stale" && (
          <Badge tone="warning" icon="history">
            Stale – source changed, re-approve
          </Badge>
        )}
        {it.is_eval && <Badge icon="science">Test traffic</Badge>}
        {it.flags.map((f) => (
          <Badge key={f} tone="warning" icon="flag">
            Flagged: {f.replace(/_/g, " ")}
          </Badge>
        ))}
        <span className="ml-auto font-label text-label-sm text-on-surface-variant tabular-nums">{fmtDateTime(it.created_at)}</span>
      </div>

      <div className="flex flex-col gap-gutter-xs">
        <span className="font-label text-label-sm text-on-surface-variant">Question</span>
        <p className="font-body text-body-md text-on-surface break-words">{it.question}</p>
      </div>
      <div className="flex flex-col gap-gutter-xs">
        <span className="font-label text-label-sm text-on-surface-variant">Reply sent</span>
        <p className={cx("font-body text-body-md break-words", it.edited_text ? "text-on-surface-variant line-through" : "text-on-surface")}>{it.text}</p>
        {it.edited_text && (
          <div className="bg-success-container text-on-success-container rounded px-gutter-sm py-gutter-xs">
            <span className="font-label text-label-sm">Edited by support: </span>
            <span className="font-body text-body-sm">{it.edited_text}</span>
          </div>
        )}
      </div>
      {it.citation_url && (
        <div className="flex flex-wrap items-center gap-gutter-sm">
          <SourceChip url={it.citation_url} title={sourceTitle(it.citation_url)} />
          {it.last_updated && <span className="font-label text-label-sm text-on-surface-variant">Last updated {fmtDate(it.last_updated)}</span>}
        </div>
      )}

      <details className="group">
        <summary className="cursor-pointer font-label text-label-md text-on-surface-variant hover:text-on-surface inline-flex items-center gap-gutter-xs">
          <Icon name="chevron_right" className="text-label-lg group-open:rotate-90 transition-transform" />
          Routing note
        </summary>
        <pre className="mt-gutter-sm bg-surface-container-low border border-outline-variant rounded p-gutter-sm font-mono text-mono-sm text-on-surface overflow-x-auto whitespace-pre-wrap break-words">
          {JSON.stringify(it.routing_note, null, 2)}
        </pre>
      </details>

      <div className="flex flex-wrap gap-gutter-sm border-t border-outline-variant pt-gutter-md">
        <Button variant="primary" icon="check" busy={busy && act.variables?.action === "approve"} disabled={busy || it.status === "approved"} onClick={() => act.mutate({ it, action: "approve" })}>
          Approve
        </Button>
        <Button icon="edit" disabled={busy} onClick={onEdit}>
          Edit
        </Button>
        <Button variant="danger" icon="block" disabled={busy || it.status === "rejected"} onClick={() => setConfirmReject(true)}>
          Reject
        </Button>
      </div>

      <Dialog
        open={confirmReject}
        title="Reject this reply?"
        onClose={() => setConfirmReject(false)}
        footer={
          <>
            <Button onClick={() => setConfirmReject(false)}>Cancel</Button>
            <Button
              variant="danger"
              icon="block"
              onClick={() => {
                setConfirmReject(false);
                act.mutate({ it, action: "reject" });
              }}
            >
              Reject
            </Button>
          </>
        }
      >
        If the visitor&apos;s chat is still open, they see &ldquo;Withdrawn by support&rdquo;. It stops being reused, and it is kept as a test case. Only this reply changes.
      </Dialog>
    </Card>
  );
}

const PII_HINT = /\b[A-Z]{5}\d{4}[A-Z]\b|\b\d{4}\s?\d{4}\s?\d{4}\b|\b\d{9,18}\b|[\w.+-]+@[\w-]+\.[\w.]+|\b[6-9]\d{9}\b/i;

function sentences(text: string): number {
  return text
    .split(/(?<=[.!?])\s+(?=[A-Z0-9₹"'(])/)
    .map((s) => s.trim())
    .filter(Boolean).length;
}

function EditPanel({ item, onClose }: { item: Item | null; onClose: () => void }) {
  const act = useReplyAction();
  const [text, setText] = useState("");
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  if (item && loadedFor !== item.reply_id) {
    setLoadedFor(item.reply_id);
    setText(item.edited_text ?? item.text);
  }
  const checks = [
    { ok: sentences(text) <= 3, label: "≤ 3 sentences" },
    { ok: !PII_HINT.test(text), label: "No personal data (checked again on save)" },
    { ok: !/https?:\/\/|www\./i.test(text), label: "No links in text (the citation is kept separately)" },
  ];
  const save = () =>
    item &&
    act.mutate(
      { it: item, action: "edit", text: text.trim() },
      {
        onSuccess: () => {
          setLoadedFor(null);
          onClose();
        },
      },
    );
  return (
    <Drawer
      open={!!item}
      title="Edit reply"
      onClose={() => {
        setLoadedFor(null);
        onClose();
      }}
    >
      {item && (
        <>
          <div className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-on-surface-variant">Question</span>
            <p className="font-body text-body-sm text-on-surface break-words">{item.question}</p>
          </div>
          <label htmlFor="edit-text" className="font-label text-label-md text-on-surface">
            Corrected reply
          </label>
          <textarea
            id="edit-text"
            rows={6}
            value={text}
            onChange={(e) => setText(e.target.value)}
            className="w-full rounded border border-outline-variant bg-surface font-body text-body-md text-on-surface px-gutter-md py-gutter-sm focus:border-primary focus:ring-1 focus:ring-primary"
          />
          <ul className="flex flex-col gap-gutter-xs">
            {checks.map((c) => (
              <li key={c.label} className={cx("flex items-center gap-gutter-xs font-body text-body-sm", c.ok ? "text-success" : "text-error")}>
                <Icon name={c.ok ? "check_circle" : "cancel"} className="text-label-lg" />
                {c.label}
              </li>
            ))}
          </ul>
          <p className="font-body text-body-sm text-on-surface-variant">
            If the visitor&apos;s chat is still open, they see this under the reply as &ldquo;Updated by support&rdquo;.
          </p>
          <div className="flex justify-end gap-gutter-sm">
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="primary" icon="save" busy={act.isPending} disabled={!text.trim() || checks.some((c) => !c.ok)} onClick={save}>
              Save
            </Button>
          </div>
        </>
      )}
    </Drawer>
  );
}

/** "groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth" -> "Groww: Hdfc mid cap fund direct growth". */
function sourceTitle(url: string): string {
  try {
    const u = new URL(url);
    const site = u.hostname.includes("amfiindia") ? "AMFI" : u.hostname.includes("groww") ? "Groww" : u.hostname.replace(/^www\./, "");
    const last = u.pathname.split("/").filter(Boolean).pop();
    if (!last) return site;
    const words = last.replace(/-(direct|regular)-(growth|idcw)$/, "").replace(/-\d+$/, "").replace(/-/g, " ");
    return `${site}: ${words.replace(/\bhdfc\b/i, "HDFC").replace(/^./, (c) => c.toUpperCase())}`;
  } catch {
    return url;
  }
}
