/** The staff area shell (design/weekly_pulse and the other staff screens): sidebar with badges,
 * top bar with the page title and week selector, and the provider-limit banner (PV-02). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Dialog, Icon, cx } from "../components/ui";
import { api, ApiError, CLOUDFLARE_STAFF, onSessionExpired, session } from "../lib/api";
import { PasswordForm } from "./Login";

export type StaffStatus = {
  badges: { approvals: number; flagged_facts: number };
  provider_limited: boolean;
  jobs: { job: string; label: string; status: string | null; last_run: string | null; problem: string | null }[];
};

const NAV = [
  { to: "/staff", label: "Weekly Pulse", icon: "analytics", end: true },
  { to: "/staff/queue", label: "Review Queue", icon: "rate_review" },
  { to: "/staff/approvals", label: "Approvals", icon: "task_alt", badge: "approvals" as const },
  { to: "/staff/sources", label: "Sources", icon: "database" },
  { to: "/staff/explainers", label: "Explainers", icon: "description" },
  { to: "/staff/flagged", label: "Flagged Facts", icon: "flag", badge: "flagged_facts" as const },
  { to: "/staff/faq", label: "FAQ", icon: "quiz" },
  { to: "/staff/gaps", label: "Gap Log", icon: "playlist_remove" },
  { to: "/staff/evaluation", label: "Evaluation", icon: "fact_check" },
  { to: "/staff/team", label: "Team", icon: "group" },
];

/** Pages set the top bar's title, and render optional controls (e.g. the week selector)
 * into the top bar through a portal. */
type HeaderSlot = { setTitle: (t: string) => void; actionsEl: HTMLElement | null };
const HeaderContext = createContext<HeaderSlot>({ setTitle: () => {}, actionsEl: null });
export function PageHeader({ title, actions }: { title: string; actions?: ReactNode }) {
  const { setTitle, actionsEl } = useContext(HeaderContext);
  useEffect(() => {
    setTitle(title);
  }, [setTitle, title]);
  return actions && actionsEl ? createPortal(actions, actionsEl) : null;
}

export function useStaffStatus() {
  return useQuery({ queryKey: ["staff-status"], queryFn: () => api<StaffStatus>("/staff/status"), refetchInterval: 60000 });
}

/** Who is signed in (Cloudflare Access email, or "staff" with the shared password). */
export function useMe() {
  return useQuery({
    queryKey: ["staff-me"],
    queryFn: () => api<{ email: string; role: string; can_approve: boolean; is_admin: boolean; mode: string }>("/staff/me"),
    staleTime: 5 * 60_000,
  });
}

export default function StaffLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [title, setTitle] = useState("");
  const [actionsEl, setActionsEl] = useState<HTMLElement | null>(null);
  const [expired, setExpired] = useState(false);
  const status = useStaffStatus();
  const me = useMe();

  useEffect(() => onSessionExpired(() => setExpired(true)), []);
  useEffect(() => {
    if (title) document.title = `${title} · Investment Support Desk`;
  }, [title]);

  if (!CLOUDFLARE_STAFF && !session.get() && !expired) return <Navigate to={`/staff/login?next=${encodeURIComponent(location.pathname)}`} replace />;

  const signOut = () => {
    session.clear();
    qc.clear();
    if (CLOUDFLARE_STAFF) {
      // Ends the Cloudflare Access session, then Cloudflare sends the browser back to the chat
      // (returnTo must be on this site), which shows a "signed out" note.
      const back = `${window.location.origin}/?signed_out=1`;
      window.location.assign(`/cdn-cgi/access/logout?returnTo=${encodeURIComponent(back)}`);
    }
    else navigate("/staff/login", { replace: true });
  };
  const badges = status.data?.badges;

  if (CLOUDFLARE_STAFF && me.error instanceof ApiError && me.error.status === 403) {
    // Signed in with a real email, but not on the Team page.
    return (
      <div className="min-h-screen flex items-center justify-center p-gutter-md">
        <div className="max-w-md flex flex-col items-center gap-gutter-md text-center">
          <Icon name="no_accounts" className="text-headline-md text-on-surface-variant" />
          <h1 className="font-headline text-headline-md text-on-surface">No access to the staff area</h1>
          <p className="font-body text-body-md text-on-surface-variant">{me.error.message}</p>
          <div className="flex gap-gutter-sm">
            <a href="/" className="px-gutter-md py-gutter-sm rounded border border-outline-variant font-label text-label-lg text-on-surface">
              Open Ask the Agent
            </a>
            <button type="button" onClick={signOut} className="px-gutter-md py-gutter-sm rounded bg-primary text-on-primary font-label text-label-lg">
              Sign in with another email
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <HeaderContext.Provider value={{ setTitle, actionsEl }}>
      <div className="min-h-screen flex flex-col lg:flex-row">
        <aside className="hidden lg:flex lg:w-64 shrink-0 bg-surface-container-lowest border-r border-outline-variant flex-col min-h-screen sticky top-0 h-screen">
          <div className="px-gutter-lg py-gutter-md border-b border-outline-variant flex flex-col">
            <span className="font-headline text-title-md text-on-surface">Investment Support Desk</span>
            <span className="font-body text-label-sm text-on-surface-variant">for Groww investors</span>
          </div>
          <nav aria-label="Staff navigation" className="flex-1 p-gutter-sm flex flex-col gap-gutter-xs overflow-y-auto">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.end}
                className={({ isActive }) =>
                  cx(
                    "flex items-center justify-between gap-gutter-sm px-gutter-sm py-gutter-sm rounded font-label text-label-md",
                    isActive ? "bg-primary-container text-on-primary-container" : "text-on-surface-variant hover:bg-surface-container-low hover:text-on-surface",
                  )
                }
              >
                <span className="flex items-center gap-gutter-sm">
                  <Icon name={n.icon} className="text-title-md" />
                  <span>{n.label}</span>
                </span>
                {n.badge && !!badges?.[n.badge] && (
                  <span className="inline-flex items-center justify-center min-w-[20px] h-5 px-gutter-xs rounded-full bg-warning-container text-on-warning-container font-label text-label-sm tabular-nums">
                    {badges[n.badge]}
                  </span>
                )}
              </NavLink>
            ))}
          </nav>
          <a href="/" className="m-gutter-sm px-gutter-sm py-gutter-sm rounded flex items-center gap-gutter-sm font-label text-label-md text-on-surface-variant hover:bg-surface-container-low">
            <Icon name="chat" className="text-title-md" /> Open Ask the Agent
          </a>
        </aside>

        <div className="flex-1 flex flex-col min-w-0">
          <div className="lg:hidden bg-surface-container-lowest border-b border-outline-variant px-gutter-md py-gutter-sm flex items-center gap-gutter-sm overflow-x-auto">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.end}
                className={({ isActive }) =>
                  cx("px-gutter-sm py-gutter-xs rounded font-label text-label-sm shrink-0", isActive ? "bg-primary-container text-on-primary-container" : "text-on-surface-variant")
                }
              >
                {n.label}
                {n.badge && !!badges?.[n.badge] && ` (${badges[n.badge]})`}
              </NavLink>
            ))}
          </div>

          <header className="bg-surface-container-lowest border-b border-outline-variant px-gutter-lg py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
            <h1 className="font-headline text-headline-md text-on-surface">{title}</h1>
            <div className="flex flex-wrap items-center gap-gutter-md">
              <div ref={setActionsEl} className="flex flex-wrap items-center gap-gutter-md" />
              {CLOUDFLARE_STAFF && me.data && (
                <span className="inline-flex items-center gap-gutter-xs font-label text-label-md text-on-surface-variant" title={me.data.can_approve ? "Can approve and edit" : "Can view only"}>
                  <Icon name="account_circle" className="text-title-md" />
                  {me.data.email}
                  <span className="text-label-sm">· {me.data.role}</span>
                </span>
              )}
              <button
                type="button"
                onClick={signOut}
                className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded border border-outline-variant bg-surface-container-lowest text-on-surface-variant hover:text-on-surface font-label text-label-md"
              >
                <Icon name="logout" className="text-label-lg" />
                <span>Sign out</span>
              </button>
            </div>
          </header>

          {status.data?.provider_limited && (
            <div className="bg-warning-container border-b border-outline-variant px-gutter-lg py-gutter-sm flex items-center gap-gutter-sm text-on-warning-container">
              <Icon name="warning" className="text-title-md shrink-0" />
              <span className="font-label text-label-md">AI provider limit reached in the last hour – some chat replies were "busy". They resume automatically.</span>
            </div>
          )}

          <main className="flex-1 p-gutter-md sm:p-gutter-lg pb-24 max-w-6xl w-full mx-auto flex flex-col gap-gutter-lg">
            <Outlet />
          </main>
        </div>
      </div>

      {/* AC-02: sign in again without leaving the page, so unsaved edits stay */}
      <Dialog open={expired} title="Session expired – sign in again" onClose={() => {}}>
        <p className="pb-gutter-md">Your edits on this page are kept.</p>
        <PasswordForm
          onDone={() => {
            setExpired(false);
            void qc.invalidateQueries();
          }}
        />
      </Dialog>
    </HeaderContext.Provider>
  );
}
