/** Ask the Agent: the public chat (design/ask_the_agent_desktop, ask_the_agent_mobile).
 *
 * - Progress steps stream first; the reply text appears only after the reviewer passed it (RV-11).
 * - Each factual reply shows one source chip and its "last updated" date (RV-07).
 * - Staff edits and withdrawals show under the reply while the chat is open (FE-03).
 */
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Banner, Button, Card, Icon, SourceChip, cx } from "../components/ui";
import { api, ApiError, askChat, isStaffSignedIn, type Reply } from "../lib/api";
import { fmtDate } from "../lib/format";

type Suggestions = {
  starters: { text: string; category: string }[];
  most_asked: { text: string; count: number }[];
  max_chars: number;
};
type Correction = { reply_id: string; status: string; updated_text: string | null; withdrawn: boolean };
type Message =
  | { id: string; role: "user"; text: string; notice?: string | null }
  | {
      id: string;
      role: "bot";
      question: string;
      isTap: boolean;
      steps: string[];
      reply?: Reply;
      error?: { reason: string; message: string };
    };

const GROUPS: { key: string; label: string }[] = [
  { key: "fund_facts", label: "Fund facts" },
  { key: "how_to", label: "How-to on Groww" },
  { key: "charges", label: "Groww charges" },
];
const FACTUAL = new Set(["fact", "how_to", "charges", "account"]);
const POLL_EVERY_MS = 20_000;
const POLL_FOR_MS = 10 * 60_000; // stop checking for staff changes 10 minutes after the latest reply

/** A new chat session on every page load, so the agent only remembers what is on screen
 * (decided 9 Dec 2026). Follow-ups ("and its NAV?") work within the open conversation. */
function newSessionId(): string {
  return crypto.randomUUID().replace(/-/g, "");
}

export default function AskAgent() {
  const sid = useRef(newSessionId()).current;
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  const [faqOpen, setFaqOpen] = useState(true); // desktop side panel
  const [sheetOpen, setSheetOpen] = useState(false); // mobile bottom sheet
  // "Staff area" once this browser is signed in, so staff aren't asked to "sign in" again.
  const staff = useQuery({ queryKey: ["staff-signed-in"], queryFn: isStaffSignedIn, staleTime: 5 * 60_000, retry: false });
  // Back here after "Sign out" in the staff area: say so once, then clean the address.
  const [signedOut, setSignedOut] = useState(() => new URLSearchParams(window.location.search).has("signed_out"));
  useEffect(() => {
    if (signedOut) window.history.replaceState(null, "", window.location.pathname);
  }, [signedOut]);
  const [corrections, setCorrections] = useState<Record<string, Correction>>({});
  const bottom = useRef<HTMLDivElement>(null);

  const sugg = useQuery({
    queryKey: ["suggestions"],
    queryFn: () => api<Suggestions>("/chat/suggestions"),
    retry: (n, e) => !(e instanceof ApiError && e.status === 401) && n < 2,
  });
  useEffect(() => {
    if (sugg.error instanceof ApiError && sugg.error.status === 401) setNeedsSignIn(true); // AC-04
  }, [sugg.error]);
  const maxChars = sugg.data?.max_chars ?? 1000;

  const update = (id: string, fn: (m: Extract<Message, { role: "bot" }>) => Partial<Extract<Message, { role: "bot" }>>) =>
    setMessages((all) => all.map((m) => (m.id === id && m.role === "bot" ? { ...m, ...fn(m) } : m)));

  const run = useCallback(
    async (botId: string, userId: string, question: string, isTap: boolean) => {
      setBusy(true);
      try {
        await askChat({ session_id: sid, message: question, is_tap: isTap }, (ev) => {
          if (ev.type === "progress") update(botId, (m) => ({ steps: [...m.steps, ev.step] }));
          else if (ev.type === "reply") {
            const { type: _t, ...reply } = ev;
            update(botId, () => ({ reply }));
            if (reply.notice) setMessages((all) => all.map((m) => (m.id === userId && m.role === "user" ? { ...m, notice: reply.notice } : m)));
          } else update(botId, () => ({ error: { reason: ev.reason, message: ev.message } }));
        });
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) setNeedsSignIn(true);
        update(botId, () => ({ error: { reason: "connection", message: "Connection lost" } }));
      } finally {
        setBusy(false);
      }
    },
    [sid],
  );

  const send = (text: string, isTap = false) => {
    const question = text.trim();
    if (!question || question.length > maxChars || busy) return;
    const userId = crypto.randomUUID();
    const botId = crypto.randomUUID();
    setMessages((all) => [...all, { id: userId, role: "user", text: question }, { id: botId, role: "bot", question, isTap, steps: [] }]);
    setSheetOpen(false);
    void run(botId, userId, question, isTap);
  };

  // FE-01: retry sends the same text; the backend's repeat block returns the earlier reply
  // if it was saved, so no duplicate question is answered twice.
  const retry = (m: Extract<Message, { role: "bot" }>) => {
    update(m.id, () => ({ steps: [], error: undefined, reply: undefined }));
    const userId = messages[messages.findIndex((x) => x.id === m.id) - 1]?.id ?? "";
    void run(m.id, userId, m.question, m.isTap);
  };

  // FE-03: corrections and withdrawals while the chat is open. Checks every 20 seconds while
  // the tab is visible, at once when it becomes visible again, and stops 10 minutes after the
  // latest reply (with one last check), so an idle tab doesn't keep asking.
  const lastReplyAt = useRef(0);
  const replyCount = messages.filter((m) => m.role === "bot" && m.reply?.reply_id).length;
  useEffect(() => {
    if (!replyCount) return;
    lastReplyAt.current = Date.now();
    let stopped = false;
    const poll = async () => {
      try {
        const rows = await api<Correction[]>(`/chat/sessions/${sid}/replies`);
        setCorrections(Object.fromEntries(rows.map((r) => [r.reply_id, r])));
      } catch {
        /* a missed check is fine */
      }
    };
    const stop = () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
    const tick = () => {
      if (stopped) return;
      if (Date.now() - lastReplyAt.current > POLL_FOR_MS) {
        stop();
        void poll(); // last check
      } else if (document.visibilityState === "visible") void poll();
    };
    const onVisible = () => document.visibilityState === "visible" && tick();
    const timer = setInterval(tick, POLL_EVERY_MS);
    document.addEventListener("visibilitychange", onVisible);
    void poll();
    return stop;
  }, [replyCount, sid]);

  useEffect(() => {
    // Braces matter: newer browsers return a Promise from scrollIntoView, and React would
    // treat a returned value as the effect's cleanup function.
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  const empty = messages.length === 0;
  const faq = <FaqList data={sugg.data} loading={sugg.isLoading} onAsk={(q) => send(q, true)} />;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-20 bg-surface-container-lowest border-b border-outline-variant">
        <div className="max-w-6xl mx-auto px-gutter-md sm:px-gutter-lg py-gutter-md flex items-center justify-between gap-gutter-md">
          <div className="flex flex-col">
            <span className="font-headline text-headline-sm text-on-surface">Investment Support Desk</span>
            <span className="font-body text-body-sm text-on-surface-variant">for Groww investors</span>
          </div>
          <div className="flex items-center gap-gutter-md">
            <Button
              icon="help"
              // On a wide screen the first page already lists the FAQ below the question box, so the
              // button (which shows or hides the side panel during a chat) is hidden there.
              className={cx(empty && "lg:hidden")}
              onClick={() => (window.matchMedia("(min-width: 1024px)").matches ? setFaqOpen((v) => !v) : setSheetOpen(true))}
              aria-expanded={faqOpen}
            >
              FAQ
            </Button>
            <a href="/staff" className="inline-flex items-center gap-gutter-xs font-label text-label-md text-on-surface-variant hover:text-primary">
              <Icon name={staff.data ? "dashboard" : "lock"} className="text-label-lg" />
              <span className="hidden sm:inline">{staff.data ? "Staff area" : "Staff sign-in"}</span>
            </a>
          </div>
        </div>
        <div className="bg-surface-container-low border-t border-outline-variant">
          <div className="max-w-6xl mx-auto px-gutter-md sm:px-gutter-lg py-gutter-sm flex items-center gap-gutter-sm">
            <Icon name="verified_user" className="text-title-md text-primary shrink-0" />
            <p className="font-body text-body-sm text-on-surface-variant">
              Facts only, from official sources. Not investment advice. Please don&apos;t share your PAN, Aadhaar, account number or OTP.
            </p>
          </div>
        </div>
      </header>
      {signedOut && (
        <div className="max-w-6xl mx-auto w-full px-gutter-md sm:px-gutter-lg pt-gutter-md">
          <Banner tone="success" icon="logout" action={<Button variant="ghost" icon="close" onClick={() => setSignedOut(false)}>Close</Button>}>
            You&apos;re signed out of the staff area.
          </Banner>
        </div>
      )}

      <main className="flex-1 max-w-6xl w-full mx-auto px-gutter-md sm:px-gutter-lg py-gutter-lg sm:py-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        <section className={cx("flex flex-col gap-gutter-lg pb-28 lg:pb-0", faqOpen && !empty ? "lg:col-span-8" : "lg:col-span-12")}>
          {needsSignIn ? (
            <StaffOnlyGate />
          ) : empty ? (
            <>
              <Card className="p-gutter-lg sm:p-gutter-xl flex flex-col gap-gutter-md">
                <div className="flex items-start gap-gutter-sm">
                  <Icon name="chat_bubble_outline" className="text-headline-md text-primary" />
                  <h1 className="font-headline text-headline-md text-on-surface">
                    Ask about HDFC mutual fund facts, how to do things on Groww, or Groww charges
                  </h1>
                </div>
                <p className="font-body text-body-md text-on-surface-variant max-w-prose">
                  Every answer is facts-only (up to 3 sentences), cites one official source, and shows its last updated date.
                </p>
              </Card>
              <Composer maxChars={maxChars} busy={busy} onSend={send} placeholder="Ask about NAV, exit load, expense ratio, SIP steps, or Groww charges..." />
              {faq}
            </>
          ) : (
            <>
              <div className="flex flex-col gap-gutter-md" aria-live="polite">
                <AnimatePresence initial={false}>
                  {messages.map((m) => (
                    <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}>
                      {m.role === "user" ? (
                        <UserBubble text={m.text} notice={m.notice} />
                      ) : (
                        <BotMessage m={m} correction={m.reply?.reply_id ? corrections[m.reply.reply_id] : undefined} onAsk={(q) => send(q, true)} onRetry={() => retry(m)} />
                      )}
                    </motion.div>
                  ))}
                </AnimatePresence>
                <div ref={bottom} />
              </div>
              <div className="fixed bottom-0 inset-x-0 z-10 bg-surface-container-lowest border-t border-outline-variant p-gutter-sm lg:static lg:border-0 lg:bg-transparent lg:p-0">
                <Composer maxChars={maxChars} busy={busy} onSend={send} placeholder="Ask a follow-up question..." />
              </div>
            </>
          )}
        </section>

        {!empty && faqOpen && !needsSignIn && (
          <aside className="hidden lg:flex lg:col-span-4 sticky top-40">
            <div className="w-full">{faq}</div>
          </aside>
        )}
      </main>

      {/* Mobile FAQ bottom sheet */}
      <AnimatePresence>
        {sheetOpen && (
          <motion.div className="fixed inset-0 z-30 bg-on-surface/40 flex items-end lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setSheetOpen(false)}>
            <motion.div
              role="dialog"
              aria-label="Frequently asked questions"
              className="w-full max-h-[80vh] overflow-y-auto bg-surface rounded-t-lg p-gutter-md"
              initial={{ y: 40 }}
              animate={{ y: 0 }}
              exit={{ y: 40 }}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex justify-end pb-gutter-sm">
                <button type="button" aria-label="Close" onClick={() => setSheetOpen(false)} className="w-8 h-8 rounded border border-outline-variant flex items-center justify-center text-on-surface-variant">
                  <Icon name="close" className="text-title-md" />
                </button>
              </div>
              {faq}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function Composer({ maxChars, busy, onSend, placeholder }: { maxChars: number; busy: boolean; onSend: (t: string) => void; placeholder: string }) {
  const [text, setText] = useState("");
  const [emptyError, setEmptyError] = useState(false);
  const over = text.length > maxChars;
  const submit = () => {
    if (!text.trim()) return setEmptyError(true); // IN-01
    if (over || busy) return;
    onSend(text);
    setText("");
  };
  return (
    <Card className="p-gutter-md flex flex-col gap-gutter-sm">
      <div className="flex items-start gap-gutter-sm">
        <label htmlFor="chat-input" className="sr-only">
          Ask a factual question
        </label>
        <textarea
          id="chat-input"
          rows={2}
          value={text}
          placeholder={placeholder}
          onChange={(e) => {
            setText(e.target.value);
            setEmptyError(false);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          className={cx(
            "flex-1 rounded border bg-surface text-on-surface font-body text-body-md px-gutter-md py-gutter-sm focus:border-primary focus:ring-1 focus:ring-primary resize-none",
            over || emptyError ? "border-error" : "border-outline-variant",
          )}
        />
        <Button variant="primary" icon="send" onClick={submit} busy={busy} disabled={over}>
          Ask
        </Button>
      </div>
      <div className="flex items-center justify-between gap-gutter-sm">
        {emptyError && <span className="font-body text-body-sm text-error">Please type a question</span>}
        {over && <span className="font-body text-body-sm text-error">Please shorten your question to {maxChars} characters or fewer.</span>}
        <span className={cx("font-label text-label-sm tabular-nums ml-auto", over ? "text-error" : "text-on-surface-variant")}>
          {text.length} / {maxChars}
        </span>
      </div>
    </Card>
  );
}

function FaqList({ data, loading, onAsk }: { data?: Suggestions; loading: boolean; onAsk: (q: string) => void }) {
  const [tab, setTab] = useState("fund_facts");
  if (loading) return <Card className="p-gutter-lg h-48 animate-pulse">{null}</Card>;
  if (!data) return null;
  const groups = GROUPS.filter((g) => data.starters.some((s) => s.category === g.key));
  const current = groups.find((g) => g.key === tab) ?? groups[0];
  return (
    <div className="flex flex-col gap-gutter-md">
      {data.most_asked.length > 0 && (
        <div className="bg-primary-container border border-outline-variant rounded-md p-gutter-md flex flex-col gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <Icon name="trending_up" className="text-title-md text-on-primary-container" />
            <h2 className="font-title text-title-md text-on-primary-container">Most asked this week</h2>
          </div>
          <div className="flex flex-wrap gap-gutter-sm">
            {data.most_asked.map((q) => (
              <button
                key={q.text}
                type="button"
                onClick={() => onAsk(q.text)}
                className="inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-xs rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface hover:bg-surface-container-low text-left"
              >
                <span className="font-body text-body-sm">{q.text}</span>
                <span className="px-gutter-xs py-0.5 rounded-full bg-surface-container-low font-label text-label-sm text-on-surface-variant tabular-nums">asked {q.count} times</span>
              </button>
            ))}
          </div>
        </div>
      )}
      {groups.length > 0 && (
        <Card className="p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex flex-col gap-gutter-xs">
            <h2 className="font-headline text-headline-sm text-on-surface">Frequently asked questions</h2>
            <p className="font-body text-body-sm text-on-surface-variant">Tap a question to get the answer with its source.</p>
          </div>
          <div role="tablist" aria-label="FAQ groups" className="inline-flex flex-wrap items-center gap-gutter-xs p-gutter-xs rounded bg-surface-container-low border border-outline-variant self-start">
            {groups.map((g) => (
              <button
                key={g.key}
                type="button"
                role="tab"
                aria-selected={current?.key === g.key}
                onClick={() => setTab(g.key)}
                className={cx(
                  "px-gutter-md py-gutter-xs rounded-sm font-label text-label-md",
                  current?.key === g.key ? "bg-surface-container-lowest text-on-surface shadow-sm" : "text-on-surface-variant hover:text-on-surface",
                )}
              >
                {g.label}
              </button>
            ))}
          </div>
          <div className="flex flex-col gap-gutter-sm">
            {data.starters
              .filter((s) => s.category === current?.key)
              .map((s) => (
                <button
                  key={s.text}
                  type="button"
                  onClick={() => onAsk(s.text)}
                  className="bg-surface border border-outline-variant rounded-md px-gutter-md py-gutter-sm flex items-center justify-between gap-gutter-md hover:bg-surface-container-low text-left transition-colors duration-state-change"
                >
                  <span className="font-body text-body-md text-on-surface">{s.text}</span>
                  <Icon name="chevron_right" className="text-on-surface-variant text-title-md shrink-0" />
                </button>
              ))}
          </div>
        </Card>
      )}
    </div>
  );
}

function UserBubble({ text, notice }: { text: string; notice?: string | null }) {
  return (
    <div className="flex flex-col items-end gap-gutter-xs">
      <div className="bg-primary text-on-primary rounded-md px-gutter-md py-gutter-sm max-w-xl">
        <p className="font-body text-body-md whitespace-pre-wrap break-words">{text}</p>
      </div>
      {notice && (
        <div className="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded bg-warning-container text-on-warning-container">
          <Icon name="privacy_tip" className="text-label-sm" />
          <span className="font-label text-label-sm">{notice}</span>
        </div>
      )}
    </div>
  );
}

function Progress({ steps }: { steps: string[] }) {
  const shown = steps.length ? steps : ["Sending your question"];
  return (
    <Card as="article" className="p-gutter-md max-w-2xl">
      <ul className="flex flex-col gap-gutter-xs font-body text-body-sm" aria-label="Progress">
        {shown.map((s, i) => {
          const last = i === shown.length - 1;
          return (
            <li key={`${s}-${i}`} className={cx("flex items-center gap-gutter-xs", last ? "text-on-surface" : "text-primary")}>
              <Icon name={last ? "progress_activity" : "check_circle"} className={cx("text-label-lg", last && "animate-spin text-primary")} />
              <span>{s}</span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

const ERRORS: Record<string, { icon: string; tone: "error" | "warning" }> = {
  connection: { icon: "wifi_off", tone: "error" },
  rate_limited: { icon: "speed", tone: "warning" },
  too_long: { icon: "short_text", tone: "warning" },
  empty: { icon: "edit", tone: "warning" },
  unavailable: { icon: "cloud_off", tone: "error" },
};

function BotMessage({ m, correction, onAsk, onRetry }: { m: Extract<Message, { role: "bot" }>; correction?: Correction; onAsk: (q: string) => void; onRetry: () => void }) {
  if (m.error) {
    const e = ERRORS[m.error.reason] ?? ERRORS.unavailable;
    const retryable = m.error.reason === "connection" || m.error.reason === "unavailable";
    return (
      <div className="max-w-2xl">
        <Banner tone={e.tone} icon={e.icon} action={retryable && <Button icon="refresh" onClick={onRetry}>Retry</Button>}>
          {m.error.message}
        </Banner>
      </div>
    );
  }
  const r = m.reply;
  if (!r) return <Progress steps={m.steps} />;
  const type = r.reply_type ?? "";
  const withdrawn = correction?.withdrawn;

  if (type === "busy") {
    return (
      <div className="max-w-2xl">
        <Banner tone="warning" icon="hourglass_top" action={<Button icon="refresh" onClick={onRetry}>Try again</Button>}>
          {r.text}
        </Banner>
      </div>
    );
  }

  const muted = type === "refusal" || type === "not_covered";
  return (
    <article
      className={cx(
        "border border-outline-variant rounded-md p-gutter-md max-w-2xl flex flex-col gap-gutter-sm",
        muted ? "bg-surface-container-low" : "bg-surface-container-lowest shadow-sm",
        withdrawn && "opacity-75",
      )}
    >
      <div className="flex items-start gap-gutter-sm">
        {type === "refusal" && <Icon name="shield" className="text-title-md text-on-surface-variant shrink-0" />}
        <p className={cx("font-body text-body-md tabular-nums break-words", muted ? "text-on-surface-variant" : "text-on-surface", withdrawn && "line-through")}>
          {r.text}
        </p>
      </div>

      {r.citation && type === "refusal" && (
        <a
          href={r.citation.url}
          target="_blank"
          rel="noopener noreferrer"
          className="bg-surface-container-lowest border border-outline-variant rounded px-gutter-md py-gutter-sm flex items-center justify-between gap-gutter-sm hover:bg-surface transition-colors"
        >
          <span className="font-label text-label-md text-primary break-words">{r.citation.title}</span>
          <Icon name="open_in_new" className="text-label-lg text-on-surface-variant shrink-0" />
        </a>
      )}
      {r.citation && FACTUAL.has(type) && (
        <div className="flex flex-wrap items-center gap-gutter-sm">
          <SourceChip url={r.citation.url} title={r.citation.title} />
          {r.last_updated && <span className="font-label text-label-sm text-on-surface-variant tabular-nums">Last updated {fmtDate(r.last_updated)}</span>}
        </div>
      )}

      {correction?.updated_text && !withdrawn && (
        <div className="bg-success-container text-on-success-container rounded px-gutter-sm py-gutter-xs flex items-start gap-gutter-xs">
          <Icon name="edit_note" className="text-label-lg shrink-0" />
          <div className="flex flex-col">
            <span className="font-label text-label-sm">Updated by support</span>
            <span className="font-body text-body-sm">{correction.updated_text}</span>
          </div>
        </div>
      )}
      {withdrawn && (
        <Badge tone="error" icon="block" className="self-start">
          Withdrawn by support – please don&apos;t rely on this answer.
        </Badge>
      )}

      {!withdrawn && r.follow_ups?.length > 0 && (
        <div className="flex flex-wrap gap-gutter-sm pt-gutter-xs border-t border-outline-variant">
          {r.follow_ups.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => onAsk(q)}
              className="px-gutter-sm py-gutter-xs rounded-full bg-surface border border-outline-variant text-on-surface hover:bg-surface-container-low font-label text-label-sm text-left"
            >
              {q}
            </button>
          ))}
        </div>
      )}
    </article>
  );
}

function StaffOnlyGate() {
  return (
    <Card className="p-gutter-xl max-w-md mx-auto flex flex-col gap-gutter-md text-center items-center">
      <div className="w-12 h-12 rounded-full bg-primary-container text-on-primary-container flex items-center justify-center">
        <Icon name="lock" className="text-headline-md" />
      </div>
      <h2 className="font-headline text-headline-md text-on-surface">Sign in to use the chat</h2>
      <p className="font-body text-body-md text-on-surface-variant">Public access is currently paused. Staff can sign in to use the chat.</p>
      <Link to="/staff/login?next=/" className="w-full inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded bg-primary text-on-primary font-label text-label-lg hover:opacity-90">
        <Icon name="login" className="text-title-md" />
        Sign in
      </Link>
    </Card>
  );
}
