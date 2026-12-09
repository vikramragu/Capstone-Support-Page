/** The smaller staff screens, in the same style: Explainers, FAQ, Gap Log and Evaluation. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, Dialog, EmptyState, ErrorState, Icon, Skeleton, SourceChip, Tabs, useToast, cx } from "../components/ui";
import { api, errorText } from "../lib/api";
import { fmtDate, fmtDateTime, hostOf, weekLabel } from "../lib/format";
import { PageHeader } from "./Layout";
import { ExplainerBadge, linkTitle } from "./Pulse";

// --- Explainers ---------------------------------------------------------------------------

type Explainer = { id: number; week_start: string; title: string; bullets: string[]; links: string[]; status: string; approved_at: string | null; in_search: boolean };

export function Explainers() {
  const [status, setStatus] = useState("approved");
  const q = useQuery({ queryKey: ["explainers", status], queryFn: () => api<Explainer[]>(`/staff/explainers?status=${status}`) });
  return (
    <>
      <PageHeader title="Explainers" />
      <p className="font-body text-body-md text-on-surface-variant">
        Canonical explainers from the weekly loop. Approved ones are reused by the chat for matching questions, with their official links.
      </p>
      <Tabs
        label="Explainer status"
        value={status}
        onChange={setStatus}
        options={[
          { value: "approved", label: "Used in chat" },
          { value: "pending_approval", label: "Pending" },
          { value: "stale", label: "Stale" },
          { value: "rejected", label: "Rejected" },
          { value: "all", label: "All" },
        ]}
      />
      {q.isLoading ? (
        <Skeleton rows={4} />
      ) : q.error ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.length ? (
        <EmptyState icon="description" title={status === "approved" ? "No explainers are in use yet" : "No explainers here"} hint="Each week's explainer appears after the weekly job, and is used by the chat once approved." />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-md">
          {q.data.map((e) => (
            <Card as="article" key={e.id} className="p-gutter-lg flex flex-col gap-gutter-md">
              <div className="flex flex-wrap items-start justify-between gap-gutter-sm">
                <div className="flex flex-col">
                  <h2 className="font-title text-title-md text-on-surface">{e.title}</h2>
                  <span className="font-label text-label-sm text-on-surface-variant">{weekLabel(e.week_start)}</span>
                </div>
                <div className="flex flex-wrap gap-gutter-xs">
                  <ExplainerBadge status={e.status} />
                  {e.status === "approved" && (
                    <Badge tone={e.in_search ? "success" : "warning"} icon={e.in_search ? "travel_explore" : "schedule"}>
                      {e.in_search ? "In search" : "Being indexed"}
                    </Badge>
                  )}
                </div>
              </div>
              <ul className="list-disc pl-gutter-md flex flex-col gap-gutter-xs font-body text-body-sm text-on-surface">
                {e.bullets.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ul>
              <div className="flex flex-wrap gap-gutter-sm">
                {e.links.map((l) => (
                  <SourceChip key={l} url={l} title={`${hostOf(l)}: ${linkTitle(l)}`} />
                ))}
              </div>
              {e.approved_at && <span className="font-label text-label-sm text-on-surface-variant">Approved {fmtDate(e.approved_at)}</span>}
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

// --- FAQ (suggested questions) ----------------------------------------------------------

type Suggestion = { id: number; text: string; category: string; sort_order: number; active: boolean };
const CATEGORIES = [
  { value: "fund_facts", label: "Fund facts" },
  { value: "how_to", label: "How-to on Groww" },
  { value: "charges", label: "Groww charges" },
];

export function Faq() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["suggestions-staff"], queryFn: () => api<Suggestion[]>("/staff/suggestions") });
  const [adding, setAdding] = useState(false);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["suggestions-staff"] });
    void qc.invalidateQueries({ queryKey: ["suggestions"] });
  };
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<Suggestion> }) => api(`/staff/suggestions/${id}`, { method: "PATCH", json: body }),
    onSuccess: () => {
      toast("Saved");
      refresh();
    },
    onError: (e) => toast(errorText(e), "error"),
  });
  const reorder = useMutation({
    mutationFn: (ids: number[]) => api("/staff/suggestions/order", { method: "POST", json: { ids } }),
    onSuccess: refresh,
    onError: (e) => toast(errorText(e), "error"),
  });
  const list = q.data ?? [];
  const move = (id: number, dir: -1 | 1) => {
    const ids = list.map((s) => s.id);
    const i = ids.indexOf(id);
    const j = i + dir;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    reorder.mutate(ids);
  };

  return (
    <>
      <PageHeader title="FAQ" actions={<Button variant="primary" icon="add" onClick={() => setAdding(true)}>Add question</Button>} />
      <p className="font-body text-body-md text-on-surface-variant">
        The frequently asked questions on Ask the Agent. Tapping one sends it through the normal checks, so each answer keeps its source and date. Hidden questions are not shown. Never add advice or comparison questions.
      </p>
      {q.isLoading ? (
        <Skeleton rows={6} />
      ) : q.error ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : list.length === 0 ? (
        <EmptyState icon="quiz" title="No FAQ questions yet" action={<Button variant="primary" icon="add" onClick={() => setAdding(true)}>Add question</Button>} />
      ) : (
        CATEGORIES.map((c) => {
          const items = list.filter((s) => s.category === c.value);
          if (!items.length) return null;
          return (
            <section key={c.value} className="flex flex-col gap-gutter-sm">
              <h2 className="font-title text-title-md text-on-surface">{c.label}</h2>
              {items.map((s) => (
                <SuggestionRow
                  key={s.id}
                  s={s}
                  first={list[0].id === s.id}
                  last={list[list.length - 1].id === s.id}
                  onMove={(d) => move(s.id, d)}
                  onSave={(body) => patch.mutate({ id: s.id, body })}
                  busy={patch.isPending || reorder.isPending}
                />
              ))}
            </section>
          );
        })
      )}
      <AddSuggestion open={adding} onClose={() => setAdding(false)} onAdded={refresh} />
    </>
  );
}

function SuggestionRow({ s, first, last, onMove, onSave, busy }: { s: Suggestion; first: boolean; last: boolean; onMove: (d: -1 | 1) => void; onSave: (b: Partial<Suggestion>) => void; busy: boolean }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(s.text);
  return (
    <Card as="article" className={cx("p-gutter-md flex flex-wrap items-center gap-gutter-sm", !s.active && "opacity-60")}>
      <div className="flex flex-col">
        <button type="button" aria-label="Move up" disabled={first || busy} onClick={() => onMove(-1)} className="text-on-surface-variant hover:text-on-surface disabled:opacity-30">
          <Icon name="keyboard_arrow_up" className="text-title-md" />
        </button>
        <button type="button" aria-label="Move down" disabled={last || busy} onClick={() => onMove(1)} className="text-on-surface-variant hover:text-on-surface disabled:opacity-30">
          <Icon name="keyboard_arrow_down" className="text-title-md" />
        </button>
      </div>
      {editing ? (
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label="Question text"
          className="flex-1 min-w-[200px] rounded border border-outline-variant bg-surface px-gutter-sm py-gutter-xs font-body text-body-md focus:border-primary focus:ring-1 focus:ring-primary"
        />
      ) : (
        <p className="flex-1 min-w-[200px] font-body text-body-md text-on-surface">{s.text}</p>
      )}
      {!s.active && <Badge>Hidden</Badge>}
      <div className="flex gap-gutter-xs">
        {editing ? (
          <>
            <Button onClick={() => (setEditing(false), setText(s.text))}>Cancel</Button>
            <Button variant="primary" icon="save" disabled={busy || text.trim().length < 5} onClick={() => (onSave({ text: text.trim() }), setEditing(false))}>
              Save
            </Button>
          </>
        ) : (
          <>
            <Button variant="ghost" icon="edit" onClick={() => setEditing(true)}>
              Edit
            </Button>
            <Button variant="ghost" icon={s.active ? "visibility_off" : "visibility"} disabled={busy} onClick={() => onSave({ active: !s.active })}>
              {s.active ? "Hide" : "Show"}
            </Button>
          </>
        )}
      </div>
    </Card>
  );
}

function AddSuggestion({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: () => void }) {
  const toast = useToast();
  const [text, setText] = useState("");
  const [category, setCategory] = useState("how_to");
  const add = useMutation({
    mutationFn: () => api("/staff/suggestions", { method: "POST", json: { text: text.trim(), category } }),
    onSuccess: () => {
      toast("Question added");
      setText("");
      onAdded();
      onClose();
    },
    onError: (e) => toast(errorText(e), "error"),
  });
  return (
    <Dialog
      open={open}
      title="Add an FAQ question"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" icon="add" busy={add.isPending} disabled={text.trim().length < 5} onClick={() => add.mutate()}>
            Add
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-gutter-md">
        <label className="flex flex-col gap-gutter-xs font-label text-label-md text-on-surface">
          Question
          <input value={text} onChange={(e) => setText(e.target.value)} maxLength={200} className="rounded border border-outline-variant bg-surface px-gutter-sm py-gutter-xs font-body text-body-md focus:border-primary focus:ring-1 focus:ring-primary" />
        </label>
        <label className="flex flex-col gap-gutter-xs font-label text-label-md text-on-surface">
          Group
          <select value={category} onChange={(e) => setCategory(e.target.value)} className="rounded border border-outline-variant bg-surface px-gutter-sm py-gutter-xs font-body text-body-md focus:border-primary focus:ring-1 focus:ring-primary">
            {CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        <p className="font-body text-body-sm">Ask it in the chat first to check that it gets a cited answer.</p>
      </div>
    </Dialog>
  );
}

// --- Gap log ------------------------------------------------------------------------------

type Gap = { id: number; question: string; searched: string[]; reviewed: boolean; action: string | null; created_at: string };

export function Gaps() {
  const [reviewed, setReviewed] = useState<"open" | "done">("open");
  const q = useQuery({ queryKey: ["gaps", reviewed], queryFn: () => api<Gap[]>(`/staff/gaps?reviewed=${reviewed === "done"}`) });
  const [marking, setMarking] = useState<Gap | null>(null);
  return (
    <>
      <PageHeader title="Gap Log" />
      <p className="font-body text-body-md text-on-surface-variant">
        Support questions that got &ldquo;not covered&rdquo;. Review them each week: they show which official help pages to add next.
      </p>
      <Tabs label="Gap status" value={reviewed} onChange={setReviewed} options={[{ value: "open", label: "To review" }, { value: "done", label: "Reviewed" }]} />
      {q.isLoading ? (
        <Skeleton rows={4} />
      ) : q.error ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.length ? (
        <EmptyState icon="task_alt" title={reviewed === "open" ? "No gaps to review" : "Nothing reviewed yet"} hint="Questions appear here when the chat can't answer them from its sources." />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-left font-body text-body-sm">
            <thead className="bg-surface-container-low border-b border-outline-variant">
              <tr>
                {["Question", "Searched", "Date", reviewed === "open" ? "" : "Note"].map((h) => (
                  <th key={h} scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-on-surface-variant">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant">
              {q.data.map((g) => (
                <tr key={g.id} className="align-top">
                  <td className="px-gutter-md py-gutter-sm text-on-surface break-words max-w-md">{g.question}</td>
                  <td className="px-gutter-md py-gutter-sm">
                    <div className="flex flex-wrap gap-gutter-xs">
                      {g.searched.map((s) => (
                        <Badge key={s}>{s}</Badge>
                      ))}
                    </div>
                  </td>
                  <td className="px-gutter-md py-gutter-sm whitespace-nowrap tabular-nums text-on-surface-variant">{fmtDateTime(g.created_at)}</td>
                  <td className="px-gutter-md py-gutter-sm">
                    {g.reviewed ? (
                      <span className="text-on-surface-variant">{g.action}</span>
                    ) : (
                      <Button icon="check" onClick={() => setMarking(g)}>
                        Mark reviewed
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <MarkReviewed gap={marking} onClose={() => setMarking(null)} />
    </>
  );
}

function MarkReviewed({ gap, onClose }: { gap: Gap | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: () => api(`/staff/gaps/${gap!.id}/review`, { method: "POST", json: { action: note.trim() } }),
    onSuccess: () => {
      toast("Marked reviewed");
      setNote("");
      void qc.invalidateQueries({ queryKey: ["gaps"] });
      onClose();
    },
    onError: (e) => toast(errorText(e), "error"),
  });
  return (
    <Dialog
      open={!!gap}
      title="Mark reviewed"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" icon="check" busy={save.isPending} disabled={!note.trim()} onClick={() => save.mutate()}>
            Save
          </Button>
        </>
      }
    >
      <label className="flex flex-col gap-gutter-xs font-label text-label-md text-on-surface">
        What will be done?
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Add the help page on pledging shares" maxLength={300} className="rounded border border-outline-variant bg-surface px-gutter-sm py-gutter-xs font-body text-body-md focus:border-primary focus:ring-1 focus:ring-primary" />
      </label>
    </Dialog>
  );
}

// --- Evaluation (phase 6) -------------------------------------------------------------------

export function Evaluation() {
  const agents = ["Orchestrator", "Agentic RAG", "Customer Response Agent", "Reviewer Agent", "Weekly Pulse Agent"];
  return (
    <>
      <PageHeader title="Evaluation" />
      <EmptyState
        icon="fact_check"
        title="Evaluation reports arrive in phase 6"
        hint={`Each agent will get its own report here: ${agents.join(", ")}, with accuracy, retrieval, citation, token and latency metrics over time.`}
      />
      <p className="font-body text-body-sm text-on-surface-variant text-center">
        Until then, the phase exit checks (jobs.check_phase3, jobs.check_phase4) run the real system end to end.
      </p>
    </>
  );
}
