"""PII guard tests (edge-case.md section 1; the brief's compliance check 7.3).

All identifiers below are made up for testing.
"""

import pytest

from desk.guard import Redacted, redact, redact_text

# --- must be redacted ------------------------------------------------------------

SENSITIVE = [
    # PAN: compact, spaced, lower case, inside Hinglish, labelled
    ("My PAN is ABCPE1234F", "PAN", "ABCPE1234F"),
    ("pan: abcpe1234f please check", "PAN", "abcpe1234f"),
    ("PAN ABCPE 1234 F", "PAN", "1234"),
    ("mera pan card A B C P E 1 2 3 4 F hai", "PAN", "1 2 3 4"),
    ("ABCDE1234F", "PAN", "ABCDE1234F"),  # common fake test PAN
    # Aadhaar: plain, spaced, hyphenated, Devanagari digits
    ("aadhaar 234567890123", "AADHAAR", "234567890123"),
    ("Aadhaar no 2345 6789 0123", "AADHAAR", "6789"),
    ("my uid is 2345-6789-0123", "AADHAAR", "6789"),
    ("आधार २३४५ ६७८९ ०१२३ है", "AADHAAR", "६७८९"),
    # Phone: plain, +91, 0 prefix, spaced, 91 prefix
    ("call me on 9876543210", "PHONE", "9876543210"),
    ("my number +91 98765 43210", "PHONE", "98765"),
    ("phone 09876543210", "PHONE", "09876543210"),
    ("9 8 7 6 5 4 3 2 1 0 is my mobile", "PHONE", "9 8 7 6"),
    ("whatsapp 919876543210", "PHONE", "919876543210"),
    # Bank account numbers (9 to 18 digits)
    ("a/c no 50100123456789", "ACCOUNT_NUMBER", "50100123456789"),
    ("account number 1234 5678 9012 34", "ACCOUNT_NUMBER", "5678"),
    ("acct 123456789", "ACCOUNT_NUMBER", "123456789"),
    # Card numbers (Luhn-valid)
    ("card 4111 1111 1111 1111 declined", "CARD", "4111"),
    # OTP and PINs with context, in English and Hinglish
    ("my OTP is 482913", "OTP", "482913"),
    ("otp 4829 aaya hai", "OTP", "4829"),
    ("one time password: 99 12 34", "OTP", "99 12 34"),
    ("UPI PIN 1234 kaam nahi kar raha", "OTP", "1234"),
    ("verification code 77665544", "OTP", "77665544"),
    # E-mail and UPI ids
    ("mail me at ravi.kumar@example.com", "EMAIL", "ravi.kumar@example.com"),
    ("pay to ravi.k@okhdfcbank", "UPI_ID", "ravi.k@okhdfcbank"),
    ("9876543210@ybl se payment", "UPI_ID", "9876543210@ybl"),
    # Digits spelled out
    ("my number is nine eight seven six five four three two one zero", "NUMBER_IN_WORDS", "nine eight"),
    # Very long numbers
    ("ref 12345678901234567890123", "NUMBER", "12345678901234567890123"),
]


@pytest.mark.parametrize(("text", "label", "secret"), SENSITIVE)
def test_sensitive_values_are_redacted(text, label, secret):
    result = redact(text)
    assert secret not in result.text
    assert f"[{label}]" in result.text
    assert result.counts.get(label, 0) >= 1


def test_repeated_and_mixed_pii_all_redacted():
    text = (
        "PAN ABCPE1234F, again PAN ABCPE1234F. Aadhaar 2345 6789 0123. OTP 482913. a/c 50100123456789. phone 9876543210"
    )
    result = redact(text)
    for secret in ["ABCPE1234F", "2345 6789 0123", "482913", "50100123456789", "9876543210"]:
        assert secret not in result.text
    assert result.counts == {
        "PAN": 2,
        "AADHAAR": 1,
        "OTP": 1,
        "ACCOUNT_NUMBER": 1,
        "PHONE": 1,
    }


def test_counts_never_contain_values():
    result = redact("My PAN is ABCPE1234F and OTP 482913")
    flat = repr(result.counts)
    assert "ABCPE1234F" not in flat and "482913" not in flat


def test_redaction_is_idempotent():
    for text, _, _ in SENSITIVE:
        once = redact_text(text)
        assert redact_text(str(once)) == once


def test_returns_redacted_type():
    assert isinstance(redact_text("hello"), Redacted)
    assert not isinstance("hello", Redacted)


# --- must NOT be redacted (fund facts, help answers) ---------------------------

SAFE = [
    "What is the exit load of HDFC Mid Cap Fund?",
    "Minimum SIP is ₹100 and lumpsum ₹100",
    "Expense ratio 0.73% (base 0.59%) as on 01-Dec-2026",
    "NAV ₹231.60 as on 04 Dec 2026",
    "NAV 5655.7336 for HDFC Liquid Fund",
    "AMFI code 119018 for HDFC Large Cap Fund Direct Growth",
    "ISIN INF179K01XQ0",
    "Exit load of 1% if redeemed within 1 year",
    "Exit load of 0.25% if redeemed within 15 days",
    "Fund size ₹1,00,687.07 Cr",
    "ELSS has a lock-in of 3 years; SIP of 500 every month",
    "Withdrawals under 1 lakh between 9:30 AM and 4:00 PM",
    "I invested money 2000 a month for 12 months",
    "Brokerage ₹20 or 0.1% per executed order, minimum ₹5",
    "Year 2026, financial year 2026-2027",
    "follow @GrowwOfficial for updates",
]


@pytest.mark.parametrize("text", SAFE)
def test_fund_facts_and_normal_text_untouched(text):
    result = redact(text)
    assert result.text == text
    assert result.counts == {}
