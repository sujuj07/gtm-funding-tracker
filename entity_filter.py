"""Reject investment vehicles before they reach the sheet.

Form D gave the tracker real volume, but most of that volume is not a company
anyone can be hired by. A single run added ARKS Bespoke Holdings LLC, Ascend
Parent Management Aggregator L.P., Public Impact Partners LLC and RightHoldings
Group Inc., and the first of those scored tier B -- above every real startup in
the sheet that day -- on NEW-CO + NAMED-CONTACTS + FRESH.

An SPV has no product, no team and nobody to write to. A venture fund announcing
its own close is an investor, not an employer. Both score well on signals built
for operating companies: they are newly incorporated, they list named signatories
on the filing, and the filing is fresh.

The rules below are deliberately conservative. A false negative costs one junk
row; a false positive silently deletes a real target, which is worse and harder
to notice. So a match needs a structural tell -- a fund-shaped trailing word, a
holding company, a partnership legal form, or an explicit statement in the
description -- not merely a finance-adjacent name.
"""
from __future__ import annotations

import re

# Legal-form suffixes stripped before looking at the trailing word, so
# "Public Impact Partners, LLC" is judged on "Partners".
LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation",
    "co", "gmbh", "ag", "bv", "nv", "plc", "sa", "sas", "srl", "spa", "pte",
    "pty", "de",  # the "/DE" Delaware marker EDGAR appends
}

# Partnership forms. Operating startups are almost never LPs or LLPs; funds and
# SPVs almost always are.
PARTNERSHIP_FORMS = {"lp", "llp", "lllp"}

# Words that, when they END a company name, mark it as an investment vehicle.
# Position matters: "First Circle Capital" is a fund, "Capital Float" is a
# fintech. Only the trailing position is treated as a tell.
TRAILING_VEHICLE_WORDS = {
    "capital", "ventures", "venture", "partners", "fund", "funds",
    "advisors", "advisers", "associates", "holdings", "holding",
    "management", "aggregator", "trust", "equity", "investments",
    "investors", "bancorp", "spv",
}

# Explicit statements in the one-liner. These catch funds whose names give
# nothing away.
VEHICLE_DESCRIPTION = re.compile(
    r"\b("
    r"venture (capital )?fund|vc fund|investment (firm|vehicle|fund|company)|"
    r"private equity|asset manager|asset management|hedge fund|family office|"
    r"fund (dedicated to|that backs|backing)|special purpose (vehicle|acquisition)|"
    r"holding company|blank[- ]check"
    r")\b",
    re.IGNORECASE,
)

_WORD = re.compile(r"[a-z0-9&.]+")


def _words(name: str) -> list[str]:
    return _WORD.findall((name or "").lower().replace(",", " "))


def is_investment_vehicle(company: str, one_liner: str = "", sector: str = "") -> tuple[bool, str]:
    """True when this 'company' is a fund, SPV or holding entity. Returns (verdict, reason).

    Judged on the name's structure and on what the description actually claims,
    never on sector alone -- a fintech is not a fund.
    """
    name = (company or "").strip()
    if not name:
        return False, ""

    words = _words(name)
    if not words:
        return False, ""

    # A partnership legal form anywhere in the name.
    bare = [w.replace(".", "") for w in words]
    if any(w in PARTNERSHIP_FORMS for w in bare):
        return True, "partnership legal form (LP/LLP)"

    # "Holding" inside any word: RightHoldings, Cocos Holding, ARKS Holdings.
    if any("holding" in w for w in bare):
        return True, "holding company"

    # Trailing fund-shaped word, after stripping legal suffixes.
    trailing = list(bare)
    while trailing and trailing[-1] in LEGAL_SUFFIXES:
        trailing.pop()
    if trailing and trailing[-1] in TRAILING_VEHICLE_WORDS:
        return True, f"name ends in {trailing[-1]!r}"

    # The description says what it is.
    text = f"{one_liner or ''} {sector or ''}"
    match = VEHICLE_DESCRIPTION.search(text)
    if match:
        return True, f"described as {match.group(0).lower()!r}"

    return False, ""


# A raise this small cannot fund a commercial hire, which is the entire premise
# of the tracker. Applied only to rows with no website and no description --
# i.e. bare Form D filings, not real companies whose extraction was thin.
MIN_MEANINGFUL_RAISE_USD = 250_000


def is_shell_filing(company: str, amount_usd, website: str = "", one_liner: str = "") -> tuple[bool, str]:
    """True for a bare micro-raise filing with nothing else known about it.

    A $1,000 Form D from a company with no website and no description is a
    friends-and-family formality. It cannot be researched, cannot be pitched, and
    was reaching tier C on NEW-CO alone.
    """
    if website and website.strip().lower() not in {"", "n/a", "unknown"}:
        return False, ""
    if one_liner and one_liner.strip():
        return False, ""
    try:
        amount = float(amount_usd) if amount_usd not in (None, "") else None
    except (TypeError, ValueError):
        amount = None
    if amount is None or amount >= MIN_MEANINGFUL_RAISE_USD:
        return False, ""
    return True, f"${amount:,.0f} raise with no website or description"


def should_reject(clean: dict) -> tuple[bool, str]:
    """Single entry point used by the pipelines before a row is written."""
    company = clean.get("company") or ""
    one_liner = clean.get("one_liner") or ""
    sector = clean.get("sector") or ""

    vehicle, why = is_investment_vehicle(company, one_liner, sector)
    if vehicle:
        return True, why
    shell, why = is_shell_filing(company, clean.get("amount_usd"), clean.get("website") or "", one_liner)
    if shell:
        return True, why
    return False, ""
