"""Apollo organization enrichment: headcount, founding year, commercial-team gap.

Why this exists
---------------
``team_size`` and ``founded_year`` are only populated when the source article
states them, which is rare. Every row from the 2026-11-28 run carried
``team-size-unknown``, so ``SMALL-TEAM`` never fired and no row could reach
tier A. The scoring was sorting on stage and raise size alone -- things the
headline already tells you.

Apollo's organization enrichment fills that gap for 1 credit per company. It
also returns something better than headcount: a per-department head count. A
company with 18 people, 5 of them engineers and *zero* in sales, marketing or
business development, is the exact profile this tracker exists to find. That
is a direct observation of the thing the whole thesis infers.

Spending discipline
-------------------
Credits are the scarce resource (a few hundred per cycle, not thousands), so
enrichment is gated hard and checked against the account balance before every
single spend:

* only rows that are already plausible targets (tier B/C) are considered;
* only *fresh* events, because headcount today says nothing about whether a
  company is hiring off a round it closed two years ago;
* only rows with a real domain and no headcount already stated by the source;
* never below ``APOLLO_RESERVE_CREDITS`` remaining on the account;
* never more than ``APOLLO_MAX_ENRICH_PER_RUN`` in one run.

The balance check uses Apollo's documented ``credit_usage_stats`` endpoint,
which costs 0 credits. That is the real safety gate: this pipeline runs on
ephemeral GitHub runners with no persisted ledger, so a local counter would
reset every hour and cap nothing. Asking the account how many credits are
actually left is the only check that survives a fresh runner.

Absent data is never read as a zero
-----------------------------------
Apollo returns an all-zero ``departmental_head_count`` for companies it has no
LinkedIn record for. Read naively, every such company looks like it has no
sales team -- the strongest buy signal here -- purely because Apollo knows
nothing about it. ``commercial_team_state`` therefore returns ``"unknown"``
unless the breakdown is populated enough to be worth believing. See
``_commercial_team_state``.
"""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlsplit

import requests

from domain_resolve import names_match, resolve_domain
from scoring import AMOUNT_CEILING, SCORABLE_EVENT_TYPES, STAGE_POINTS, is_fresh_event

APOLLO_API_KEY = os.getenv("APOLLO_API_KEY", "").strip()
APOLLO_BASE = "https://api.apollo.io/api/v1"

# Leave this many credits on the account untouched, for manual lookups.
APOLLO_RESERVE_CREDITS = int(os.getenv("APOLLO_RESERVE_CREDITS", "40"))
# Hard ceiling per run, so a burst of fresh funding news cannot drain a cycle.
APOLLO_MAX_ENRICH_PER_RUN = int(os.getenv("APOLLO_MAX_ENRICH_PER_RUN", "6"))
# Only enrich events this recent. Headcount is a claim about now; pairing it
# with a two-year-old round tells you nothing about hiring off that round.
APOLLO_ENRICH_MAX_AGE_DAYS = int(os.getenv("APOLLO_ENRICH_MAX_AGE_DAYS", "60"))

COMMERCIAL_DEPARTMENTS = ("sales", "marketing", "business_development")

# A breakdown is only trusted when it accounts for a real share of the company.
# Apollo reports partial department data for thinly-covered organisations, and a
# partial breakdown showing no salespeople is not evidence that there are none.
MIN_DEPT_HEADS_TO_TRUST = 3
MIN_DEPT_COVERAGE_RATIO = 0.5


class ApolloBudget:
    """Tracks what this run may still spend, and asks the account before each spend.

    One instance per run. ``exhausted`` latches on the first refusal so a long
    run does not re-query the balance endpoint once it is already done.
    """

    def __init__(self, *, max_per_run: int | None = None, reserve: int | None = None) -> None:
        self.max_per_run = APOLLO_MAX_ENRICH_PER_RUN if max_per_run is None else max_per_run
        self.reserve = APOLLO_RESERVE_CREDITS if reserve is None else reserve
        self.spent = 0
        self.exhausted = False
        self.reason = ""

    def _stop(self, reason: str) -> bool:
        self.exhausted = True
        self.reason = reason
        print(f"  [apollo] enrichment stopped for this run: {reason}")
        return False

    def may_spend(self) -> bool:
        if not APOLLO_API_KEY:
            return self._stop("APOLLO_API_KEY is not configured")
        if self.exhausted:
            return False
        if self.spent >= self.max_per_run:
            return self._stop(f"per-run cap reached ({self.spent}/{self.max_per_run})")
        remaining = remaining_lead_credits()
        if remaining is None:
            return self._stop("could not read the account credit balance")
        if remaining - 1 < self.reserve:
            return self._stop(f"account balance {remaining} would fall below the {self.reserve}-credit reserve")
        return True

    def record_spend(self) -> None:
        self.spent += 1


def _post(path: str, payload: dict[str, Any] | None = None, *, timeout: tuple[int, int] = (4, 20)) -> dict[str, Any] | None:
    """POST to Apollo, returning the parsed body or None on any failure.

    Failures are logged rather than raised. Enrichment is an enhancement: a row
    without headcount is still a usable row, so an Apollo outage must degrade the
    score, never abort the run that was going to write it.
    """
    if not APOLLO_API_KEY:
        return None
    try:
        response = requests.post(
            f"{APOLLO_BASE}/{path.lstrip('/')}",
            headers={
                "x-api-key": APOLLO_API_KEY,
                "Content-Type": "application/json",
                "accept": "application/json",
            },
            json=payload or {},
            timeout=timeout,
        )
    except Exception as exc:
        print(f"  [apollo] {path} request failed: {type(exc).__name__}: {exc}")
        return None
    if response.status_code == 401:
        print("  [apollo] 401 unauthorised; the API key is missing, wrong, or lacks this endpoint's scope")
        return None
    if response.status_code == 403:
        print(f"  [apollo] 403 forbidden on {path}; this plan may not expose the endpoint")
        return None
    if response.status_code == 429:
        print(f"  [apollo] 429 rate limited on {path}")
        return None
    if response.status_code >= 400:
        print(f"  [apollo] HTTP {response.status_code} on {path}: {response.text[:200]!r}")
        return None
    try:
        body = response.json()
    except ValueError:
        print(f"  [apollo] {path} returned non-JSON: {response.text[:200]!r}")
        return None
    return body if isinstance(body, dict) else None


def remaining_lead_credits() -> int | None:
    """Lead credits left in the current cycle, or None if it cannot be determined.

    Documented at 0 credits, so this gate is free to consult before every spend.
    """
    body = _post("usage_stats/credit_usage_stats")
    if not body:
        return None
    stats = body.get("credit_usage_stats")
    if not isinstance(stats, dict):
        return None
    lead = stats.get("lead_credit")
    if not isinstance(lead, dict):
        return None
    try:
        return int(lead.get("left_over"))
    except (TypeError, ValueError):
        return None


def domain_from_website(website: str) -> str:
    """Reduce a stored website value to a bare domain Apollo can match on.

    Returns "" for anything that is not a usable host, including the "N/A" and
    "Unknown" placeholders the extraction sometimes produces.
    """
    text = (website or "").strip().lower()
    if not text or text in {"n/a", "na", "none", "unknown", "-"}:
        return ""
    if "://" not in text:
        text = f"http://{text}"
    host = urlsplit(text).netloc.split("@")[-1].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    # A bare label with no dot is not a domain; neither is a trailing dot.
    host = host.strip(".")
    if "." not in host or " " in host:
        return ""
    return host


def _commercial_team_state(dept: Any, employees: int | None) -> tuple[str, int]:
    """Classify whether a company already has anyone doing revenue work.

    Returns ``(state, commercial_heads)`` where state is one of:

    ``"none"``     the breakdown is well populated and shows nobody in sales,
                   marketing or business development -- the signal worth acting on;
    ``"present"``  at least one commercial hire already exists;
    ``"unknown"``  Apollo has too little department data to support either claim.

    The ``unknown`` case matters more than it looks. Apollo returns every
    department as 0 for companies it holds no LinkedIn record for. Treating that
    as "no sales team" would score the companies Apollo knows *least* about as
    the most attractive targets, which is exactly backwards.
    """
    if not isinstance(dept, dict):
        return "unknown", 0
    try:
        counts = {str(k): int(v or 0) for k, v in dept.items()}
    except (TypeError, ValueError):
        return "unknown", 0
    total = sum(counts.values())
    commercial = sum(counts.get(name, 0) for name in COMMERCIAL_DEPARTMENTS)
    if commercial > 0:
        return "present", commercial
    if total < MIN_DEPT_HEADS_TO_TRUST:
        return "unknown", 0
    if employees and total < employees * MIN_DEPT_COVERAGE_RATIO:
        # Breakdown covers too little of the company to call the gap real.
        return "unknown", 0
    return "none", 0


def enrich_domain(domain: str) -> dict[str, Any] | None:
    """Enrich one domain. Costs 1 credit when Apollo finds a match, 0 when not.

    Callers must clear the spend with an :class:`ApolloBudget` first; this
    function does not gate itself.
    """
    if not domain:
        return None
    body = _post("organizations/enrich", {"domain": domain})
    if not body:
        return None
    org = body.get("organization")
    if not isinstance(org, dict):
        return None

    employees = org.get("estimated_num_employees")
    try:
        employees = int(employees) if employees is not None else None
    except (TypeError, ValueError):
        employees = None
    if employees is not None and employees <= 0:
        employees = None

    founded = org.get("founded_year")
    try:
        founded = int(founded) if founded is not None else None
    except (TypeError, ValueError):
        founded = None
    if founded is not None and not (1800 < founded <= 2100):
        founded = None

    state, commercial_heads = _commercial_team_state(org.get("departmental_head_count"), employees)
    return {
        "team_size": employees,
        "founded_year": founded,
        "commercial_team": state,
        "commercial_heads": commercial_heads,
        "apollo_name": org.get("name") or "",
        "linkedin_url": org.get("linkedin_url") or "",
    }


def is_enrichment_candidate(clean: dict, fallback_date: str = "") -> tuple[bool, str]:
    """Decide whether one validated row is worth a credit. Returns ``(ok, reason)``.

    Deliberately gated on *stage and freshness* rather than on the provisional
    score. Score is the wrong gate here: an unenriched row carries neither
    ``SMALL-TEAM`` nor ``NO-COMMERCIAL-TEAM``, which are worth 11 points between
    them, so the rows with the most to gain from enrichment are exactly the ones
    a score gate would discard. Stage and freshness are known before any spend
    and are what the thesis actually rests on.
    """
    event_type = clean.get("event_type") or ""
    if event_type and event_type not in SCORABLE_EVENT_TYPES:
        return False, "not a funding event"
    if clean.get("team_size") is not None:
        # The article stated headcount. First-party beats a third-party estimate,
        # and there is nothing left to buy.
        return False, "headcount already stated by the source"
    if not clean.get("company"):
        return False, "no company name"
    if not is_fresh_event(clean.get("event_date") or fallback_date, APOLLO_ENRICH_MAX_AGE_DAYS):
        return False, f"event older than {APOLLO_ENRICH_MAX_AGE_DAYS} days"
    if STAGE_POINTS.get(clean.get("stage") or "", 1) < 4:
        return False, f"stage {clean.get('stage') or 'Unknown'!r} is outside the prime window"
    amount = clean.get("amount_usd")
    if amount and amount > AMOUNT_CEILING:
        return False, "raise is above the ceiling for a thin-team target"
    return True, ""


def enrich_clean(clean: dict, budget: ApolloBudget) -> bool:
    """Fill ``team_size``, ``founded_year`` and ``commercial_team`` on a clean row.

    Returns True when a credit was spent and at least one field was filled.
    Mutates ``clean`` in place. Values already supplied by the source article are
    never overwritten -- a stated headcount is first-party and beats an estimate.
    """
    company = clean.get("company") or ""

    # The news path rarely carries a company website, so fall back to resolving
    # one from the name. resolve_domain is deliberately strict and returns ""
    # whenever the match is anything short of certain.
    domain = domain_from_website(clean.get("website", ""))
    resolved = False
    if not domain:
        domain, why = resolve_domain(company)
        if not domain:
            print(f"  [apollo] {company}: no verified domain -- {why}")
            return False
        resolved = True

    if not budget.may_spend():
        return False

    found = enrich_domain(domain)
    budget.record_spend()
    if not found:
        print(f"  [apollo] no match for {domain} (0 credits)")
        return False

    # Second gate, after the spend: Apollo knows who actually owns this domain.
    # If that is not the company the article was about, the resolution was wrong
    # and nothing it returned may be written -- a wrong headcount on a row is the
    # one failure this whole path exists to prevent.
    apollo_name = found.get("apollo_name") or ""
    if apollo_name and not names_match(apollo_name, company):
        print(f"  [apollo] DISCARDED: {domain} belongs to {apollo_name!r}, not {company!r} "
              f"(1 credit spent, nothing written)")
        return False

    if resolved:
        # Verified by both gates, so it is safe to keep -- and a real website in
        # the sheet is useful in its own right for outreach.
        clean["website"] = f"https://{domain}"

    filled = []
    if clean.get("team_size") is None and found["team_size"] is not None:
        clean["team_size"] = found["team_size"]
        filled.append(f"team={found['team_size']}")
    if clean.get("founded_year") is None and found["founded_year"] is not None:
        clean["founded_year"] = found["founded_year"]
        filled.append(f"founded={found['founded_year']}")
    if found["commercial_team"] != "unknown":
        clean["commercial_team"] = found["commercial_team"]
        filled.append(f"commercial={found['commercial_team']}")

    print(f"  [apollo] {domain}: {', '.join(filled) if filled else 'matched, no new fields'} (1 credit)")
    return bool(filled)
