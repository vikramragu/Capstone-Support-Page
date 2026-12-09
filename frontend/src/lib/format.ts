/** Dates as DD MMM YYYY (design system: "01 Dec 2026"), in India time. */
const DATE = new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "Asia/Kolkata" });
const TIME = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "Asia/Kolkata",
});

function parse(value: string): Date {
  // A bare date ("2026-12-01") is a calendar date, not midnight UTC.
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T12:00:00+05:30`) : new Date(value);
}

export function fmtDate(value: string | null | undefined): string {
  if (!value) return "—";
  const d = parse(value);
  return Number.isNaN(d.getTime()) ? value : DATE.format(d);
}

export function fmtDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const d = parse(value);
  return Number.isNaN(d.getTime()) ? value : TIME.format(d);
}

export const weekLabel = (weekStart: string) => `Week of ${fmtDate(weekStart)}`;

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/** Human labels for the fact names stored in fund_facts. */
export const FACT_LABELS: Record<string, string> = {
  expense_ratio_total: "Expense ratio (total)",
  expense_ratio_base: "Expense ratio (base)",
  exit_load: "Exit load",
  min_sip: "Minimum SIP",
  min_lumpsum: "Minimum lumpsum",
  lock_in_months: "Lock-in",
  benchmark: "Benchmark",
  fund_manager: "Fund manager",
  risk_level: "Risk level",
  objective: "Objective",
  nav: "NAV",
  expense_ratio: "Expense ratio",
};
export const factLabel = (f: string) => FACT_LABELS[f] ?? f.replace(/_/g, " ");
