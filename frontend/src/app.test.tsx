/** Screen tests with a mocked backend: the chat's reply rules (RV-07, RV-11), connection loss
 * (FE-01), staff withdrawals (FE-03), the approval gate states (AP-03) and sign-in errors. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AskAgent from "./chat/AskAgent";
import { ToastProvider } from "./components/ui";
import Login from "./staff/Login";

const SUGGESTIONS = {
  starters: [{ text: "What is the exit load of HDFC Mid Cap Fund?", category: "fund_facts" }],
  most_asked: [{ text: "How do I cancel my SIP?", count: 7 }],
  max_chars: 1000,
};
const REPLY = {
  type: "reply",
  ok: true,
  reply_id: "r1",
  question_id: "q1",
  reply_type: "fact",
  text: "For HDFC Mid Cap Fund, the exit load is: Exit load of 1% if redeemed within 1 year.",
  citation: { url: "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth", title: "Groww: HDFC Mid Cap Fund" },
  last_updated: "2026-12-06",
  notice: null,
  flagged: false,
  repeated: false,
  follow_ups: ["What is the minimum SIP amount of HDFC Mid Cap Fund?"],
};

function sse(events: object[], cutOff = false): Response {
  const body = new ReadableStream({
    start(c) {
      for (const e of events) c.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(e)}\n\n`));
      if (cutOff) c.error(new Error("network"));
      else c.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  sessionStorage.clear();
  // Like newer Chrome: scroll methods return a Promise (this is what crashed the chat once).
  Element.prototype.scrollIntoView = vi.fn(() => Promise.resolve()) as unknown as typeof Element.prototype.scrollIntoView;
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
});
afterEach(() => vi.unstubAllGlobals());

describe("Ask the Agent", () => {
  it("shows progress, then the reply with one source, its date and follow-ups", async () => {
    const corrections = [{ reply_id: "r1", status: "sent_not_reviewed", updated_text: null, withdrawn: false, version: 1 }];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/chat/suggestions")) return json(SUGGESTIONS);
      if (url.endsWith("/chat")) {
        expect(JSON.parse(String(init?.body)).is_tap).toBe(true); // FE-12: taps are marked
        return sse([{ type: "progress", step: "Understanding your question" }, { type: "progress", step: "Checking fund facts" }, REPLY]);
      }
      if (url.includes("/chat/sessions/")) return json(corrections);
      throw new Error(`unexpected ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    wrap(<AskAgent />);

    expect(await screen.findByText("Most asked this week")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /exit load of HDFC Mid Cap Fund/ }));

    expect(await screen.findByText(/Exit load of 1% if redeemed within 1 year/)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /Groww: HDFC Mid Cap Fund/ });
    expect(link).toHaveAttribute("href", REPLY.citation.url);
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("Last updated 06 Dec 2026")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: REPLY.follow_ups[0] })).toBeInTheDocument();
  });

  it("shows 'Withdrawn by support' and 'Updated by support' from staff actions (FE-03)", async () => {
    const replies = [
      { ...REPLY, reply_id: "r1" },
      { ...REPLY, reply_id: "r2", text: "Second reply" },
    ];
    let n = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/chat/suggestions")) return json(SUGGESTIONS);
        if (url.endsWith("/chat")) return sse([replies[n++]]);
        return json([
          { reply_id: "r1", status: "rejected", updated_text: null, withdrawn: true, version: 2 },
          { reply_id: "r2", status: "edited", updated_text: "Corrected by staff.", withdrawn: false, version: 2 },
        ]);
      }),
    );
    wrap(<AskAgent />);
    const input = await screen.findByLabelText("Ask a factual question");
    fireEvent.change(input, { target: { value: "first" } });
    fireEvent.click(screen.getByRole("button", { name: /Ask/ }));
    await screen.findByText(/Exit load of 1%/);
    fireEvent.change(screen.getByLabelText("Ask a factual question"), { target: { value: "second" } });
    fireEvent.click(screen.getByRole("button", { name: /Ask/ }));
    expect(await screen.findByText(/Withdrawn by support/)).toBeInTheDocument();
    expect(await screen.findByText("Updated by support")).toBeInTheDocument();
    expect(screen.getByText("Corrected by staff.")).toBeInTheDocument();
  });

  it("checks for staff changes only while visible, and stops 10 minutes after the last reply", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let visibility: DocumentVisibilityState = "visible";
    const spy = vi.spyOn(document, "visibilityState", "get").mockImplementation(() => visibility);
    const fetchMock = vi.fn(async (url: string) => {
      if (url.endsWith("/chat/suggestions")) return json(SUGGESTIONS);
      if (url.endsWith("/chat")) return sse([REPLY]);
      return json([]);
    });
    vi.stubGlobal("fetch", fetchMock);
    const checks = () => fetchMock.mock.calls.filter(([u]) => String(u).includes("/chat/sessions/")).length;
    wrap(<AskAgent />);
    fireEvent.change(await screen.findByLabelText("Ask a factual question"), { target: { value: "exit load" } });
    fireEvent.click(screen.getByRole("button", { name: /Ask/ }));
    await screen.findByText(/Exit load of 1%/);
    await act(async () => {});
    const first = checks();
    expect(first).toBe(1); // checked once when the reply arrived

    visibility = "hidden";
    await act(async () => vi.advanceTimersByTime(60_000));
    expect(checks()).toBe(first); // no checks in a hidden tab

    visibility = "visible";
    await act(async () => document.dispatchEvent(new Event("visibilitychange")));
    expect(checks()).toBe(first + 1); // checks at once when visible again

    await act(async () => vi.advanceTimersByTime(11 * 60_000));
    const atStop = checks();
    await act(async () => vi.advanceTimersByTime(5 * 60_000));
    expect(checks()).toBe(atStop); // stopped
    spy.mockRestore();
    vi.useRealTimers();
  });

  it("shows 'Connection lost' with Retry when the stream drops (FE-01)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => (url.endsWith("/chat/suggestions") ? json(SUGGESTIONS) : sse([{ type: "progress", step: "Understanding your question" }], true))),
    );
    wrap(<AskAgent />);
    fireEvent.change(await screen.findByLabelText("Ask a factual question"), { target: { value: "NAV of HDFC Liquid Fund?" } });
    fireEvent.click(screen.getByRole("button", { name: /Ask/ }));
    expect(await screen.findByText("Connection lost")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retry/ })).toBeInTheDocument();
  });

  it("asks the user to type a question instead of sending an empty one (IN-01)", async () => {
    const fetchMock = vi.fn(async (_url: string) => json(SUGGESTIONS));
    vi.stubGlobal("fetch", fetchMock);
    wrap(<AskAgent />);
    fireEvent.click(await screen.findByRole("button", { name: /Ask/ }));
    expect(screen.getByText("Please type a question")).toBeInTheDocument();
    expect(fetchMock.mock.calls.every(([u]) => String(u).endsWith("/chat/suggestions"))).toBe(true);
  });

  it("never renders message text as HTML (IN-08)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => (url.endsWith("/chat/suggestions") ? json(SUGGESTIONS) : sse([{ ...REPLY, text: "<img src=x onerror=alert(1)>" }]))),
    );
    const { container } = wrap(<AskAgent />);
    fireEvent.change(await screen.findByLabelText("Ask a factual question"), { target: { value: "<b>hi</b>" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /Ask/ })));
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
  });
});

describe("Staff sign-in", () => {
  it("shows 'Wrong password' and 'Too many attempts'", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(json({ detail: "Wrong password" }, 401)).mockResolvedValueOnce(json({ detail: "Too many" }, 429));
    vi.stubGlobal("fetch", fetchMock);
    wrap(<Login />);
    fireEvent.change(screen.getByLabelText("Team password"), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign in/ }));
    expect(await screen.findByText("Wrong password")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Sign in/ }));
    expect(await screen.findByText(/Too many attempts/)).toBeInTheDocument();
    expect(sessionStorage.getItem("desk.staff.token")).toBeNull();
  });
});
