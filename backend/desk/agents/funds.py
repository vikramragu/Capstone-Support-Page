"""resolve_fund: map what a visitor typed to one of the 20 schemes (FN-01 to FN-03)."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from desk.reference import SCHEMES, Scheme

# Informal names people type, beyond the official and former names in desk.reference.
_INFORMAL: dict[int, tuple[str, ...]] = {
    119060: ("elss", "tax saver", "taxsaver", "tax saving"),
    119063: ("nifty 50", "nifty fifty", "nifty index"),
    119065: ("sensex", "sensex index"),
    118968: ("baf", "balanced advantage"),
    119062: ("aggressive hybrid", "hybrid equity"),
    119131: ("multi asset",),
    129052: ("arbitrage",),
    119091: ("liquid",),
    119110: ("overnight",),
    119016: ("short term debt", "short term"),
    128629: ("banking and psu", "banking psu", "psu debt"),
    119066: ("children", "childrens", "children gift", "child"),
    118955: ("flexi cap", "flexicap", "equity fund"),
    130498: ("large and mid", "large mid", "large & mid"),
}

# Words that name another fund house: such a mention is out of scope (RT-07).
OTHER_AMCS = (
    "sbi",
    "icici",
    "axis",
    "nippon",
    "kotak",
    "aditya",
    "birla",
    "uti",
    "mirae",
    "parag",
    "parikh",
    "ppfas",
    "quant",
    "dsp",
    "tata",
    "franklin",
    "motilal",
    "edelweiss",
    "invesco",
    "canara",
    "bandhan",
    "idfc",
    "sundaram",
    "hsbc",
    "groww mutual",
    "zerodha",
    "navi",
    "whiteoak",
    "baroda",
    "lic",
    "union",
    "mahindra",
    "360 one",
    "pgim",
)

_DROP = {
    "hdfc",
    "fund",
    "funds",
    "mf",
    "mutual",
    "direct",
    "regular",
    "plan",
    "growth",
    "option",
    "idcw",
    "scheme",
    "the",
    "ka",
    "ki",
    "ke",
}


def _core(text: str) -> str:
    t = text.lower().replace("&", " and ").replace("'", "").replace("’", "")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return " ".join(w for w in t.split() if w not in _DROP)


def _compact(text: str) -> str:
    return _core(text).replace(" ", "")


@dataclass(frozen=True)
class FundMatch:
    status: str  # "found", "ambiguous", "other_amc", "not_in_scope"
    schemes: tuple[Scheme, ...] = ()
    mention: str = ""


def _keys(s: Scheme) -> set[str]:
    names = [s.name, s.amfi_name, *s.aliases, *_INFORMAL.get(s.scheme_code, ())]
    return {_compact(n) for n in names if _compact(n)}


_KEYS = {s.scheme_code: _keys(s) for s in SCHEMES}
_BY_CODE = {s.scheme_code: s for s in SCHEMES}


def resolve_fund(mention: str) -> FundMatch:
    low = mention.lower()
    if any(re.search(rf"\b{re.escape(a)}\b", low) for a in OTHER_AMCS) and "hdfc" not in low:
        return FundMatch("other_amc", mention=mention)
    key = _compact(mention)
    if not key:
        return FundMatch("not_in_scope", mention=mention)
    exact = [c for c, keys in _KEYS.items() if key in keys]
    if len(exact) == 1:
        return FundMatch("found", (_BY_CODE[exact[0]],), mention)
    # "index fund" -> Nifty 50 and Sensex; "mid cap" must not also match "large and mid cap"
    contains = [c for c, keys in _KEYS.items() if any(k.startswith(key) or k.endswith(key) for k in keys)]
    if exact:
        contains = exact
    if len(contains) == 1:
        return FundMatch("found", (_BY_CODE[contains[0]],), mention)
    if len(contains) > 1:
        # Prefer a scheme whose own name core equals the mention (e.g. "mid cap" -> Mid Cap Fund)
        own = [c for c in contains if _compact(_BY_CODE[c].name) == key]
        if len(own) == 1:
            return FundMatch("found", (_BY_CODE[own[0]],), mention)
        return FundMatch("ambiguous", tuple(_BY_CODE[c] for c in contains), mention)
    # Typos: closest key by similarity
    best, best_code = 0.0, None
    for c, keys in _KEYS.items():
        for k in keys:
            r = difflib.SequenceMatcher(None, key, k).ratio()
            if r > best:
                best, best_code = r, c
    if best_code is not None and best >= 0.8:
        return FundMatch("found", (_BY_CODE[best_code],), mention)
    return FundMatch("not_in_scope", mention=mention)
