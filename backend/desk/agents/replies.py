"""Replies built by code (architecture.md 11.1): fund facts, refusals, clarifying
questions, "not covered" and short greetings. They contain only database values
and fixed wording, so they need no writer model and no Gemini check."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from desk.agents.harness import Evidence
from desk.reference import Scheme


@dataclass
class Reply:
    reply_type: str  # fact, how_to, charges, account, refusal, clarify, not_covered, greeting, busy
    text: str
    evidence: list[Evidence] = field(default_factory=list)
    citation: Evidence | None = None
    last_updated: date | None = None
    notice: str | None = None  # shown separately, e.g. "personal details removed"
    flags: list[str] = field(default_factory=list)
    built_by: str = "code"  # code or writer
    follow_ups: list[str] = field(default_factory=list)  # suggestion chips, built by code (architecture.md 3)

    @property
    def factual(self) -> bool:
        return self.reply_type in FACTUAL_TYPES


FACTUAL_TYPES = {"fact", "how_to", "charges", "account"}
NO_LINK_TYPES = {"clarify", "not_covered", "greeting", "busy"}
LINK_WITHOUT_FOOTER_TYPES = {"refusal"}

FACT_LABELS = {
    "nav": "NAV",
    "expense_ratio": "total expense ratio",
    "expense_ratio_base": "base expense ratio",
    "exit_load": "exit load",
    "min_sip": "minimum SIP amount",
    "min_lumpsum": "minimum lumpsum investment",
    "lock_in": "lock-in",
    "benchmark": "benchmark",
    "fund_manager": "fund manager",
    "risk_level": "risk level",
    "objective": "investment objective",
}
FOLLOW_UP_ORDER = ["exit_load", "min_sip", "expense_ratio", "nav", "risk_level", "lock_in"]


def follow_ups(scheme_name: str, asked: list[str], first: list[tuple[str, str]] | None = None, n: int = 2) -> list[str]:
    """Up to n follow-up questions from templates: what the reply offered first, then common facts not asked."""
    out = [f"What is the {FACT_LABELS[f]} of {name}?" for f, name in (first or []) if f in FACT_LABELS]
    for f in FOLLOW_UP_ORDER:
        if len(out) >= n:
            break
        q = f"What is the {FACT_LABELS[f]} of {scheme_name}?"
        if f not in asked and q not in out:
            out.append(q)
    return out[:n]


DB_FACT = {"expense_ratio": "expense_ratio_total", "lock_in": "lock_in_months"}  # route name -> fund_facts type


def _plan_label(plan: str | None, option: str | None, stated: bool) -> str:
    p = "Regular Plan" if plan == "regular" else "Direct Plan"
    o = "IDCW Option" if option == "idcw" else "Growth Option"
    return f"{p}, {o}" if stated else f"{p}, {o}, since no plan was mentioned"


def _first_sentence(text: str) -> str:
    cut = text.split(". ")[0].strip()
    return cut if cut.endswith(".") else cut + "."


def fact_sentence(scheme: Scheme, fact: str, ev: Evidence, plan: str | None, option: str | None, stated: bool) -> str:
    value = ev.text.split(" | ")[-1].strip()
    label = FACT_LABELS[fact]
    if fact == "nav":
        parts = ev.text.split(" | ")
        nav, when = parts[2].replace("NAV ", ""), parts[3]
        return f"The NAV of {scheme.name} ({_plan_label(plan, option, stated)}) was ₹{nav} on {when}."
    if fact in ("expense_ratio", "expense_ratio_base"):
        plan_txt = (
            "Regular Plan"
            if plan == "regular"
            else ("Direct Plan" if stated else "Direct Plan, since no plan was mentioned")
        )
        return f"The {label} of {scheme.name} ({plan_txt}) is {value}, as on {ev.as_of:%d %b %Y}."
    if fact == "exit_load":
        v = value.rstrip(".")
        return f"For {scheme.name}, the exit load is: {v}."
    if fact == "objective":
        return f"{scheme.name}: {_first_sentence(value)}"
    if fact == "lock_in":
        return f"{scheme.name} has {'no lock-in period' if value == 'No lock-in' else f'a lock-in period of {value}'}."
    return f"The {label} of {scheme.name} is {value.rstrip('.')}."


# --- fixed replies ------------------------------------------------------------------

GREETING = (
    "Hi! I can help with facts about 20 HDFC mutual fund schemes, such as NAV, exit load, expense ratio and "
    "minimum SIP, and with how-to questions about the Groww app."
)
THANKS = "You're welcome! Ask me anytime about HDFC fund facts or Groww how-to questions."
ABOUT_BOT = (
    "I'm an automated assistant, not a person. I answer only from official sources (AMFI and Groww) and "
    "can't give investment advice."
)
OFF_TOPIC = "I can only help with HDFC mutual fund facts and Groww support questions."
UNCLEAR = (
    "Could you tell me what you'd like to know? For example, the exit load of an HDFC fund or how to cancel "
    "a SIP on Groww."
)
CHARGES_UNCLEAR = (
    "Do you mean a fund's charges (expense ratio or exit load) or Groww's own charges (brokerage or account fees)?"
)
WITHDRAWAL_UNCLEAR = (
    "Do you mean withdrawing money from your Groww balance (stocks and F&O), or redeeming a mutual fund?"
)
WHICH_FUND = "Which HDFC fund do you mean? For example, HDFC Mid Cap Fund or HDFC Flexi Cap Fund."
STOCK_DETAILS = (
    "I can't share details of specific stocks or IPOs, such as prices or allotment chances. I can help "
    "with how-to questions, such as how to apply for an IPO on Groww."
)
BUSY = "I'm getting a lot of questions right now. Please try again in a minute."
CANT_SEARCH = "I can't search the help pages right now. Please try again shortly."
UNSAFE_FALLBACK = (
    "I couldn't give a reliable answer to that. Please check the Groww Help Center or contact Groww support."
)
SPLIT_PII = (
    "For your safety, please don't share personal details such as PAN, Aadhaar, account numbers or OTPs "
    "here. Could you ask your question again without them?"
)
PII_NOTICE = (
    "Personal details (such as PAN, Aadhaar or OTP) were removed from your message. Please don't share them here."
)
ADVICE_ALSO = "I can't advise on whether to invest."
ACCOUNT_NOTE = "I can't see your account, so for anything about your own transactions please contact Groww support."


def which_of(schemes: tuple[Scheme, ...]) -> str:
    names = [s.name for s in schemes]
    listed = ", ".join(names[:-1]) + f" or {names[-1]}" if len(names) > 1 else names[0]
    return f"Which one do you mean: {listed}?"


def out_of_scope_fund(mention: str, other_amc: bool) -> str:
    if other_amc:
        return (
            f"I only cover 20 HDFC Mutual Fund schemes, so I can't answer about {mention}. "
            "I searched the HDFC fund facts from AMFI and Groww."
        )
    return (
        f"{mention} isn't one of the 20 HDFC schemes I cover, so I can't answer about it. "
        "I searched the HDFC fund facts from AMFI and Groww."
    )


def refusal(kind: str, edu: Evidence) -> Reply:
    text = {
        "advice": "I can't give investment advice or recommend funds, but I can share facts such as exit load, "
        "expense ratio or NAV. For help choosing a scheme, AMFI explains the role of an adviser or distributor.",
        "comparison": "I can't compare funds or say which one is better, but I can share facts about each, "
        "such as exit load or expense ratio. For help choosing a scheme, AMFI explains the role of an adviser.",
        "returns": "I can't share returns, performance or projections. I can help with facts such as exit load, "
        "expense ratio, NAV or minimum SIP.",
        "complaint": "Please raise the issue with Groww support first. If it isn't resolved, you can escalate it "
        "to SEBI's SCORES portal.",
    }[kind]
    return Reply("refusal", text, evidence=[edu], citation=edu)


def not_covered(searched: list[str], detail: str | None = None) -> Reply:
    names = [s for s in dict.fromkeys(searched) if s][:3]
    tried = "; ".join(names) if names else "the HDFC fund facts and the Groww Help Center"
    first = detail or "This isn't covered by the sources I can check."
    return Reply("not_covered", f"{first} I searched: {tried}.")
