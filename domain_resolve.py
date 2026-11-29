"""Resolve a company name to its own domain, free, with precision over recall.

Why this is needed
------------------
The news pipeline only ever sees the *article's* URL -- theblock.co, techcrunch
and so on -- never the company's own site, and the extraction prompt correctly
forbids inventing one. So ``website`` arrives empty and Apollo, which matches on
domain, has nothing to look up. Every row of the 2026-11-29 run was skipped for
exactly that reason.

Why it is deliberately strict
-----------------------------
Clearbit's autocomplete endpoint is free and needs no key, but it is a fuzzy
*search*, not a lookup. Querying "Mamori" returns MAM®, Mamorio, M Amorim,
Mamor Import Export and Mamori Labs -- and not mamori.xyz, the company actually
meant. Accepting a near match would attach one company's headcount, department
breakdown and score to a different company's row, and that row is the basis of
an email to a named founder. A wrong fact that looks right is worse than a
missing one, so every rule here fails closed:

* only a normalised *exact* name match is accepted;
* descriptive words are never stripped -- "Mamori Labs" is not "Mamori", because
  we cannot know that it is;
* several exact matches are accepted only when they are plainly the same
  company under different TLDs (cosmicwire.com / cosmicwire.org), and rejected
  as ambiguous otherwise;
* and the caller checks the name Apollo returns for the domain before writing
  anything, so a bad resolution is still caught after the fact.

The cost of this is recall: companies whose legal name differs from their trading
name are missed. That is the intended trade. A missed row costs nothing; a row
carrying another company's facts costs credibility that cannot be recovered.
"""
from __future__ import annotations

import os
import re

import requests

CLEARBIT_AUTOCOMPLETE = "https://autocomplete.clearbit.com/v1/companies/suggest"
TIMEOUT = (4, 10)
DOMAIN_RESOLVE_ENABLED = os.getenv("DOMAIN_RESOLVE_ENABLED", "1").strip() not in {"0", "false", "no"}

# Only pure legal-form suffixes are stripped. Descriptive words -- labs, protocol,
# network, technologies, studio -- are load-bearing parts of a company's identity
# and stripping them is what turns "Mamori Labs" into a false match for "Mamori".
LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "lp", "llp", "ltd", "limited", "corp",
    "corporation", "co", "gmbh", "ag", "bv", "nv", "ab", "oy", "as", "sa",
    "sas", "srl", "spa", "plc", "pte", "pty", "kk", "oyj", "aps",
}

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalise_name(name: str) -> str:
    """Lowercase a company name, drop legal-form suffixes, and strip punctuation.

    "Cosmic Wire Inc." and "cosmic-wire" both become "cosmicwire".
    "Mamori Labs" becomes "mamorilabs", which deliberately does NOT equal "mamori".
    """
    text = (name or "").lower().strip()
    if not text:
        return ""
    # Split on whitespace and punctuation so suffixes are matched as whole words.
    words = [w for w in re.split(r"[^a-z0-9]+", text) if w]
    while words and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return "".join(words)


def _second_level_label(domain: str) -> str:
    """The registrable label of a domain: cosmicwire.com -> "cosmicwire"."""
    parts = (domain or "").lower().strip().split(".")
    return parts[0] if parts else ""


def names_match(a: str, b: str) -> bool:
    """True only when two company names normalise to exactly the same string."""
    left, right = normalise_name(a), normalise_name(b)
    return bool(left) and left == right


def resolve_domain(company: str) -> tuple[str, str]:
    """Resolve a company name to its domain. Returns ``(domain, reason)``.

    ``domain`` is "" whenever the result is anything less than certain; ``reason``
    then says why, for the log. Never raises: this is best-effort enrichment and a
    lookup failure must not stop a row being written.
    """
    name = (company or "").strip()
    if not name:
        return "", "no company name"
    if not DOMAIN_RESOLVE_ENABLED:
        return "", "domain resolution disabled"
    target = normalise_name(name)
    if not target:
        return "", "company name normalises to nothing"

    try:
        response = requests.get(
            CLEARBIT_AUTOCOMPLETE, params={"query": name}, timeout=TIMEOUT,
            headers={"Accept": "application/json"},
        )
    except Exception as exc:
        return "", f"lookup failed: {type(exc).__name__}"
    if response.status_code != 200:
        return "", f"lookup returned HTTP {response.status_code}"
    try:
        results = response.json()
    except ValueError:
        return "", "lookup returned non-JSON"
    if not isinstance(results, list) or not results:
        return "", "no candidates"

    exact = []
    for entry in results:
        if not isinstance(entry, dict):
            continue
        domain = str(entry.get("domain") or "").lower().strip()
        if domain and names_match(entry.get("name") or "", name):
            exact.append(domain)

    if not exact:
        shown = ", ".join(str(e.get("name")) for e in results[:3] if isinstance(e, dict))
        return "", f"no exact name match (closest: {shown})"

    # Several exact matches are fine only when they are the same company under
    # different TLDs. Different labels mean genuinely different companies share
    # the name, and we cannot tell which one raised the money.
    labels = {_second_level_label(d) for d in exact}
    if len(labels) > 1:
        return "", f"ambiguous: {len(labels)} different companies named {name!r}"
    return exact[0], ""
