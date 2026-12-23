/** Team (phase 8): who may use the staff area, and their role. Cloudflare Access checks that a
 * person owns their email (one-time PIN); this list decides whether they get in and what they
 * may do. Only admins change it; the owner is always an admin. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Banner, Button, Card, Dialog, EmptyState, ErrorState, Icon, Skeleton, useToast, type Tone } from "../components/ui";
import { api, CLOUDFLARE_STAFF, errorText } from "../lib/api";
import { fmtDate } from "../lib/format";
import { PageHeader, useMe } from "./Layout";

type Role = "viewer" | "approver" | "admin";
type Member = { email: string; role: Role; added_by: string; added_at: string };
type TeamData = { owner: string | null; members: Member[]; can_manage: boolean; cloudflare_sync?: boolean };

/** What happened on Cloudflare's "Allowed staff" list after an add or remove. */
function cloudflareNote(result: string | undefined, added: boolean): [string, "success" | "error"] {
  const done = added ? "Added to the team" : "Removed from the team";
  if (result === "added") return [`${done}, and to Cloudflare's sign-in list`, "success"];
  if (result === "removed") return [`${done}, and from Cloudflare's sign-in list`, "success"];
  if (result?.startsWith("failed"))
    return [`${done}, but Cloudflare's sign-in list wasn't updated: ${added ? "add" : "remove"} the email there by hand`, "error"];
  if (result === "skipped") return [`${done}. Also ${added ? "add" : "remove"} the email on Cloudflare's Allowed staff policy`, "success"];
  return [done, "success"];
}

const ROLES: { value: Role; label: string; hint: string; tone: Tone }[] = [
  { value: "viewer", label: "Viewer", hint: "Can look at everything, but not change anything", tone: "neutral" },
  { value: "approver", label: "Approver", hint: "Can also approve, edit and reject replies and weekly actions", tone: "primary" },
  { value: "admin", label: "Admin", hint: "Can also manage this team", tone: "success" },
];
const roleOf = (r: Role) => ROLES.find((x) => x.value === r) ?? ROLES[0];

const selectClass =
  "rounded border border-outline-variant bg-surface px-gutter-sm py-gutter-xs font-body text-body-md focus:border-primary focus:ring-1 focus:ring-primary";

export default function Team() {
  const qc = useQueryClient();
  const toast = useToast();
  const me = useMe();
  const q = useQuery({ queryKey: ["team"], queryFn: () => api<TeamData>("/staff/team") });
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Member | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["team"] });

  const change = useMutation({
    mutationFn: ({ email, role }: { email: string; role: Role }) =>
      api(`/staff/team/${encodeURIComponent(email)}`, { method: "PATCH", json: { role } }),
    onSuccess: () => (toast("Role changed"), refresh()),
    onError: (e) => toast(errorText(e), "error"),
  });
  const remove = useMutation({
    mutationFn: (email: string) => api<{ cloudflare?: string }>(`/staff/team/${encodeURIComponent(email)}`, { method: "DELETE" }),
    onSuccess: (out) => (toast(...cloudflareNote(out?.cloudflare, false)), setRemoving(null), refresh()),
    onError: (e) => toast(errorText(e), "error"),
  });

  const data = q.data;
  const manage = !!data?.can_manage;

  return (
    <>
      <PageHeader
        title="Team"
        actions={manage && <Button variant="primary" icon="person_add" onClick={() => setAdding(true)}>Add person</Button>}
      />
      <p className="font-body text-body-md text-on-surface-variant">
        Who can use the staff area. People sign in with their own email and a one-time code; only emails on this list get in, with the role shown here.
      </p>
      {!CLOUDFLARE_STAFF && (
        <Banner tone="warning" icon="info">
          Staff sign in with the shared password right now, so everyone is treated as an admin. This list applies when email sign-in (Cloudflare Access) is on.
        </Banner>
      )}

      <Card className="p-gutter-md flex flex-wrap gap-gutter-md">
        {ROLES.map((r) => (
          <div key={r.value} className="flex items-start gap-gutter-xs min-w-[220px] flex-1">
            <Badge tone={r.tone}>{r.label}</Badge>
            <span className="font-body text-body-sm text-on-surface-variant">{r.hint}</span>
          </div>
        ))}
      </Card>

      {q.isLoading ? (
        <Skeleton rows={4} />
      ) : q.error ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <div className="flex flex-col gap-gutter-sm">
          {data?.owner && (
            <Card as="article" className="p-gutter-md flex flex-wrap items-center gap-gutter-sm">
              <Icon name="verified_user" className="text-title-md text-primary" />
              <span className="flex-1 min-w-[200px] font-body text-body-md text-on-surface">
                {data.owner}
                {me.data?.email === data.owner && <span className="text-on-surface-variant"> (you)</span>}
              </span>
              <Badge tone="success">Admin</Badge>
              <span className="font-body text-body-sm text-on-surface-variant">Owner, always an admin</span>
            </Card>
          )}
          {data?.members.length === 0 ? (
            <EmptyState
              icon="group"
              title="Nobody else on the team yet"
              hint="Add a person with their email. They can then sign in with a one-time code sent to that email."
              action={manage && <Button variant="primary" icon="person_add" onClick={() => setAdding(true)}>Add person</Button>}
            />
          ) : (
            data?.members.map((m) => (
              <Card as="article" key={m.email} className="p-gutter-md flex flex-wrap items-center gap-gutter-sm">
                <Icon name="person" className="text-title-md text-on-surface-variant" />
                <div className="flex-1 min-w-[200px] flex flex-col">
                  <span className="font-body text-body-md text-on-surface">
                    {m.email}
                    {me.data?.email === m.email && <span className="text-on-surface-variant"> (you)</span>}
                  </span>
                  <span className="font-body text-body-sm text-on-surface-variant">
                    Added by {m.added_by} on {fmtDate(m.added_at)}
                  </span>
                </div>
                {manage ? (
                  <select
                    aria-label={`Role of ${m.email}`}
                    value={m.role}
                    disabled={change.isPending}
                    onChange={(e) => change.mutate({ email: m.email, role: e.target.value as Role })}
                    className={selectClass}
                  >
                    {ROLES.map((r) => (
                      <option key={r.value} value={r.value}>
                        {r.label}
                      </option>
                    ))}
                  </select>
                ) : (
                  <Badge tone={roleOf(m.role).tone}>{roleOf(m.role).label}</Badge>
                )}
                {manage && me.data?.email !== m.email && (
                  <Button variant="ghost" icon="person_remove" onClick={() => setRemoving(m)}>
                    Remove
                  </Button>
                )}
              </Card>
            ))
          )}
        </div>
      )}

      <AddPerson open={adding} onClose={() => setAdding(false)} onAdded={refresh} />
      <Dialog
        open={!!removing}
        title={`Remove ${removing?.email ?? ""}?`}
        onClose={() => setRemoving(null)}
        footer={
          <>
            <Button onClick={() => setRemoving(null)}>Cancel</Button>
            <Button variant="primary" icon="person_remove" busy={remove.isPending} onClick={() => removing && remove.mutate(removing.email)}>
              Remove
            </Button>
          </>
        }
      >
        <p className="font-body text-body-md">They lose access to the staff area on their next page load. Their past approvals and edits keep their name.</p>
      </Dialog>
    </>
  );
}

function AddPerson({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: () => void }) {
  const toast = useToast();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const valid = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim());
  const add = useMutation({
    mutationFn: () => api<{ cloudflare?: string }>("/staff/team", { method: "POST", json: { email: email.trim(), role } }),
    onSuccess: (out) => {
      toast(...cloudflareNote(out?.cloudflare, true));
      setEmail("");
      setRole("viewer");
      onAdded();
      onClose();
    },
    onError: (e) => toast(errorText(e), "error"),
  });
  return (
    <Dialog
      open={open}
      title="Add a person"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" icon="person_add" busy={add.isPending} disabled={!valid} onClick={() => add.mutate()}>
            Add
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-gutter-md">
        <label className="flex flex-col gap-gutter-xs font-label text-label-md text-on-surface">
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.com" className={selectClass} />
        </label>
        <label className="flex flex-col gap-gutter-xs font-label text-label-md text-on-surface">
          Role
          <select value={role} onChange={(e) => setRole(e.target.value as Role)} className={selectClass}>
            {ROLES.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}: {r.hint.toLowerCase()}
              </option>
            ))}
          </select>
        </label>
        <p className="font-body text-body-sm">Any email works (Gmail, Yahoo, Outlook, a work address). They sign in with a one-time code sent to it.</p>
      </div>
    </Dialog>
  );
}
