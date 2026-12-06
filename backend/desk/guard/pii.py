"""PII guard: the first thing every piece of user text passes through.

Redacts PAN, Aadhaar, bank account numbers, card numbers, phone numbers, OTPs,
email addresses and UPI ids before text is logged, stored, embedded or sent to
any model (architecture.md section 6; edge-case.md section 1).

Design rules:
- Redaction only adds placeholders such as ``[PAN]``; it never keeps the value,
  and the result reports only *counts per type*, never what was found.
- When in doubt, redact. A false positive costs a slightly odd question; a
  false negative leaks PII.
- ``redact`` is idempotent: running it twice gives the same text.
- Fund facts must survive: amounts (Rs 100), percentages (0.73%), AMFI codes
  (6 digits), NAVs (231.60), dates and ISINs are not PII.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field


class Redacted(str):
    """Text that has passed :func:`redact`.

    The model, embedding and vector clients accept only this type, so raw user
    text cannot reach an outside service by accident. Create it only through
    :func:`redact`.
    """

    __slots__ = ()


@dataclass(frozen=True)
class RedactionResult:
    text: Redacted
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def found_any(self) -> bool:
        return bool(self.counts)


# --- patterns -----------------------------------------------------------------

_SEP = r"[ .\-]?"  # one optional separator between characters: "ABCDE 1234 F", "98765-43210"

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
# UPI ids look like e-mails without a top-level domain: name@okhdfcbank, 98765@ybl
_UPI = re.compile(r"(?<![\w@])[A-Za-z0-9._\-]{2,}@[A-Za-z][A-Za-z0-9]{1,}(?![\w.@])")

# PAN: 5 letters, 4 digits, 1 letter; separators allowed between every character.
_PAN = re.compile(
    rf"(?<![A-Za-z0-9])[A-Za-z](?:{_SEP}[A-Za-z]){{4}}{_SEP}\d(?:{_SEP}\d){{3}}{_SEP}[A-Za-z](?![A-Za-z0-9])"
)

# A run of digits with single optional separators, at least 4 digits long.
# A leading "+" (country code) is kept with the run.
_DIGIT_RUN = re.compile(r"(?<![\w.,])\+?\d(?:[ .\-]?\d){3,}(?![\w%])")

# Words that make a short number (4 to 8 digits) an OTP or PIN.
_OTP_CONTEXT = re.compile(
    r"\b(o\.?t\.?p|one[\s\-]*time[\s\-]*(?:password|pin|code)|verification[\s\-]*code|"
    r"security[\s\-]*code|passcode|m[\s\-]?pin|t[\s\-]?pin|upi[\s\-]*pin|pin)\b",
    re.IGNORECASE,
)
# Words that make a long number a bank account number (used only for the label).
_ACCOUNT_CONTEXT = re.compile(r"\b(a/?c|acc(?:ount)?|acct|bank)\b", re.IGNORECASE)

# Six or more digit words in a row: "nine eight seven six five four ..."
_DIGIT_WORD_RUN = re.compile(
    r"\b(?:(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)[\s,\-]+){5,}"
    r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b",
    re.IGNORECASE,
)

_PAN_CONTEXT = re.compile(r"\bpan\b", re.IGNORECASE)
# The 4th character of a real PAN is the holder type (P person, C company, ...).
_PAN_HOLDER_TYPES = set("PCHFATBLJG")
_PLACEHOLDER = re.compile(r"\[[A-Z_]+\]")

_CONTEXT_WINDOW = 40  # characters searched before and after a number for context words


def _ascii_digits(s: str) -> str:
    """Map any Unicode decimal digit (for example Devanagari) to ASCII 0-9."""
    out = []
    for ch in s:
        if ch.isdigit() and not ("0" <= ch <= "9"):
            try:
                out.append(str(unicodedata.decimal(ch)))
                continue
            except ValueError:
                pass
        out.append(ch)
    return "".join(out)


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for d in reversed(digits):
        n = int(d)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def _near(pattern: re.Pattern[str], text: str, start: int, end: int) -> bool:
    window = text[max(0, start - _CONTEXT_WINDOW) : end + _CONTEXT_WINDOW]
    # Ignore earlier placeholders such as "[OTP]", so redacting twice changes nothing.
    return bool(pattern.search(_PLACEHOLDER.sub(" ", window)))


def _classify_number(raw: str, text: str, start: int, end: int) -> str | None:
    """Return the placeholder label for a digit run, or None to keep it."""
    plus = raw.startswith("+")
    digits = re.sub(r"\D", "", raw)
    n = len(digits)

    if plus and 10 <= n <= 13:
        return "PHONE"
    if n == 12:
        # Aadhaar is 12 digits; a 12-digit number starting 91 then 6-9 is
        # usually a phone number with the country code. Both are redacted.
        if digits.startswith("91") and digits[2] in "6789" and not _near(_ACCOUNT_CONTEXT, text, start, end):
            return "PHONE"
        return "AADHAAR"
    if n == 10 and digits[0] in "6789":
        return "PHONE"
    if n == 11 and digits[0] == "0" and digits[1] in "6789":
        return "PHONE"
    if 13 <= n <= 19 and _luhn_ok(digits) and not _near(_ACCOUNT_CONTEXT, text, start, end):
        return "CARD"
    if 9 <= n <= 18:
        return "ACCOUNT_NUMBER"
    if n > 18:
        return "NUMBER"
    if 4 <= n <= 8 and _near(_OTP_CONTEXT, text, start, end):
        return "OTP"
    return None  # amounts, AMFI codes, years, dates and other short numbers stay


def redact(text: str) -> RedactionResult:
    """Redact PII from ``text``. Returns the redacted text and counts per type."""
    if isinstance(text, Redacted):
        return RedactionResult(text=text, counts={})

    counts: Counter[str] = Counter()
    s = _ascii_digits(unicodedata.normalize("NFKC", text))

    def sub(pattern: re.Pattern[str], label: str, value: str) -> str:
        def repl(m: re.Match[str]) -> str:
            counts[label] += 1
            return f"[{label}]"

        return pattern.sub(repl, value)

    s = sub(_EMAIL, "EMAIL", s)
    s = sub(_UPI, "UPI_ID", s)

    def pan_repl(m: re.Match[str]) -> str:
        raw = m.group(0)
        chars = re.sub(r"[ .\-]", "", raw)
        compact = chars == raw
        # Written as one token ("ABCDE1234F") it is always treated as a PAN. With
        # separators, ordinary words could match ("money 2000 a"), so require
        # upper case, a real holder-type 4th letter, or the word "PAN" nearby.
        if (
            compact
            or chars.isupper()
            or chars[3].upper() in _PAN_HOLDER_TYPES
            or _near(_PAN_CONTEXT, m.string, m.start(), m.end())
        ):
            counts["PAN"] += 1
            return "[PAN]"
        return raw

    s = _PAN.sub(pan_repl, s)

    def number_repl(m: re.Match[str]) -> str:
        label = _classify_number(m.group(0), m.string, m.start(), m.end())
        if label is None:
            return m.group(0)
        counts[label] += 1
        return f"[{label}]"

    s = _DIGIT_RUN.sub(number_repl, s)

    def word_repl(m: re.Match[str]) -> str:
        counts["NUMBER_IN_WORDS"] += 1
        return "[NUMBER_IN_WORDS]"

    s = _DIGIT_WORD_RUN.sub(word_repl, s)

    return RedactionResult(text=Redacted(s), counts=dict(counts))


def redact_text(text: str) -> Redacted:
    """Shortcut when only the redacted text is needed."""
    return redact(text).text
