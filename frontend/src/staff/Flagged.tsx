/** Flagged Facts (design/flagged_facts): when Groww and AMFI disagree, a label isn't official, or a
 * page can't be read, the fact isn't given to investors until staff decide (DF-08, DF-08b, DF-12). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, Dialog, EmptyState, ErrorState, Skeleton, useToast, cx, type Tone } from "../components/ui";
import { api, errorText } from "../lib/api";
import { factLabel, fmtDate, fmtDateTime } from "../lib/format";
import { PageHeader } from "./Layout";

type Flag = {
  id: number;
  scheme: string;
  fact: string;
  problem: string;
  for_date: string | null;
  values: { source: string; value: string | null }[];
  served_value: string | null;
  served_status: string | null;
  source_url: string | null;
  checked_at: string;
  resolution: string | null;
  resolved_at: string | null;
};

const PROBLEM: Record<string, [string, Tone, string]> = {
  unofficial_label: ["Unofficial label", "warning", "label_off"],
  mismatch: ["Groww and AMFI disagree", "error", "compare_arrows"],
  unreadable: ["Page unreadable or field missing", "warning", "broken_image"],
};
const SOURCE: Record<string, string> = { groww: "Groww", amfi: "AMFI", official: "Official" };
const OFFICIAL = /^https:\/\/([a-z0-9-]+\.)*(amfiindia\.com|groww\.in)\//i;

export default function Flagged() {
  const open = useQuery({ queryKey: ["flagged", "open"], queryFn: () => api<Flag[]>("/staff/flagged-facts") });
  const done = useQuery({ queryKey: ["flagged", "resolved"], queryFn: () => api<Flag[]>("/staff/flagged-facts?resolved=true") });
  return (
    <>
      <PageHeader title="Flagged Facts" />
      <p className="font-body text-body-md text-on-surface-variant">
        When Groww and AMFI disagree, a label isn&apos;t official, or a page can&apos;t be read, the fact is not shown to investors until staff decide.
      </p>
      {open.isLoading ? (
        <Skeleton rows={3} />
      ) : open.error ? (
        <ErrorState error={open.error} onRetry={() => open.refetch()} />
      ) : !open.data?.length ? (
        <EmptyState icon="verified" title="No flagged facts – all sources agree" />
      ) : (
        <div className="flex flex-col gap-gutter-md">
          {open.data.map((f) => (
            <FlagCard key={f.id} f={f} />
          ))}
        </div>
      )}
      {!!done.data?.length && (
        <section className="flex flex-col gap-gutter-sm">
          <h2 className="font-title text-title-md text-on-surface">Resolved</h2>
          {done.data.map((f) => (
            <Card key={f.id} as="article" className="p-gutter-md flex flex-wrap items-center justify-between gap-gutter-sm">
              <span className="font-label text-label-md text-on-surface">
                {f.scheme} · {factLabel(f.fact)}
              </span>
              <span className="font-body text-body-sm text-on-surface-variant break-words">{f.resolution}</span>
              <span className="font-label text-label-sm text-on-surface-variant tabular-nums">{fmtDateTime(f.resolved_at)}</span>
            </Card>
          ))}
        </section>
      )}
    </>
  );
}

function FlagCard({ f }: { f: Flag }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState<"confirm" | "hide" | null>(null);
  const [correcting, setCorrecting] = useState(false);
  const [value, setValue] = useState("");
  const [url, setUrl] = useState("");
  const [urlError, setUrlError] = useState<string | null>(null);
  const act = useMutation({
    mutationFn: (body: { action: string; value?: string; source_url?: string }) => api(`/staff/flagged-facts/${f.id}/resolve`, { method: "POST", json: body }),
    onSuccess: () => {
      toast("Decision saved");
      setCorrecting(false);
      void qc.invalidateQueries({ queryKey: ["flagged"] });
      void qc.invalidateQueries({ queryKey: ["staff-status"] });
      void qc.invalidateQueries({ queryKey: ["sources"] });
    },
    onError: (e) => toast(errorText(e), "error"),
  });
  const [label, tone, icon] = PROBLEM[f.problem] ?? [f.problem, "warning", "flag"];

  const submitCorrection = () => {
    if (!OFFICIAL.test(url.trim())) return setUrlError("Link must be an amfiindia.com or groww.in page");
    setUrlError(null);
    act.mutate({ action: "correct", value: value.trim(), source_url: url.trim() });
  };

  return (
    <Card as="article" className="p-gutter-lg flex flex-col gap-gutter-md">
      <div className="flex flex-wrap items-start justify-between gap-gutter-sm">
        <h2 className="font-title text-title-md text-on-surface">
          {f.scheme} · {factLabel(f.fact)}
        </h2>
        <Badge tone={tone} icon={icon}>
          {label}
        </Badge>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
        {f.values.map((v, i) => (
          <div key={i} className="bg-surface border border-outline-variant rounded p-gutter-md flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-on-surface-variant">{SOURCE[v.source] ?? v.source} says</span>
            <span className="font-title text-title-md text-on-surface break-words tabular-nums">{v.value ?? "—"}</span>
          </div>
        ))}
      </div>
      <p className="font-body text-body-sm text-on-surface-variant">
        {f.for_date && <>Compared for {fmtDate(f.for_date)} · </>}Last checked {fmtDateTime(f.checked_at)}
        {f.served_status && <> · Investors currently get {f.served_status === "live" ? "this value" : "“not covered”"}</>}
      </p>

      {correcting && (
        <div className="bg-surface border border-outline-variant rounded p-gutter-md flex flex-col gap-gutter-sm">
          <label className="flex flex-col gap-gutter-xs font-label text-label-md">
            Correct value
            <input value={value} onChange={(e) => setValue(e.target.value)} className="rounded border border-outline-variant bg-surface-container-lowest px-gutter-sm py-gutter-xs font-body text-body-md focus:border-primary focus:ring-1 focus:ring-primary" />
          </label>
          <label className="flex flex-col gap-gutter-xs font-label text-label-md">
            Official link (required)
            <input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://www.amfiindia.com/… or https://groww.in/…"
              aria-invalid={!!urlError}
              className={cx(
                "rounded border bg-surface-container-lowest px-gutter-sm py-gutter-xs font-body text-body-md focus:border-primary focus:ring-1 focus:ring-primary",
                urlError ? "border-error" : "border-outline-variant",
              )}
            />
            {urlError && <span className="font-body text-body-sm text-error">{urlError}</span>}
          </label>
          <div className="flex justify-end gap-gutter-sm">
            <Button onClick={() => setCorrecting(false)}>Cancel</Button>
            <Button variant="primary" icon="save" busy={act.isPending} disabled={!value.trim() || !url.trim()} onClick={submitCorrection}>
              Save correction
            </Button>
          </div>
        </div>
      )}

      {!correcting && (
        <div className="flex flex-wrap gap-gutter-sm border-t border-outline-variant pt-gutter-md">
          <Button variant="primary" icon="check" disabled={act.isPending || !f.served_value} onClick={() => setConfirm("confirm")}>
            Confirm
          </Button>
          <Button icon="visibility_off" disabled={act.isPending || !f.served_value} onClick={() => setConfirm("hide")}>
            Hide
          </Button>
          <Button icon="edit" disabled={act.isPending} onClick={() => setCorrecting(true)}>
            Correct
          </Button>
        </div>
      )}

      <Dialog
        open={!!confirm}
        title={confirm === "confirm" ? "Serve this value to investors?" : "Hide this fact?"}
        onClose={() => setConfirm(null)}
        footer={
          <>
            <Button onClick={() => setConfirm(null)}>Cancel</Button>
            <Button
              variant="primary"
              onClick={() => {
                act.mutate({ action: confirm! });
                setConfirm(null);
              }}
            >
              {confirm === "confirm" ? "Confirm" : "Hide"}
            </Button>
          </>
        }
      >
        {confirm === "confirm" ? (
          <>
            Investors will get &ldquo;{f.served_value}&rdquo; with its source link. The decision holds while the source shows the same value.
          </>
        ) : (
          <>Investors asking for this fact get &ldquo;not covered&rdquo;. The decision holds while the source shows the same value.</>
        )}
      </Dialog>
    </Card>
  );
}
