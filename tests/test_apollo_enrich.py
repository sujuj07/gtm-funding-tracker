"""Tests for the Apollo enrichment gate, budget and response parsing.

Every case here is either a way to waste a credit or a way to score a company
wrongly. Nothing in this file touches the network.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import apollo_enrich
from apollo_enrich import (
    ApolloBudget,
    _commercial_team_state,
    domain_from_website,
    enrich_clean,
    is_enrichment_candidate,
)
from scoring import score_row

PASSED, FAILED = [], []


def check(name, condition, detail=""):
    (PASSED if condition else FAILED).append(name)
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f" -- {detail}" if detail and not condition else ""))


def days_ago(n: int) -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=n)).isoformat()


def base_row(**over):
    row = {
        "company": "Example", "stage": "Seed", "amount_usd": 5_000_000,
        "event_date": days_ago(5), "event_type": "Funding round",
        "website": "https://example.com", "team_size": None, "founded_year": None,
    }
    row.update(over)
    return row


# --- domain extraction -------------------------------------------------------

check("domain strips scheme and www", domain_from_website("https://www.Mamori.xyz/") == "mamori.xyz")
check("domain handles bare host", domain_from_website("cosmicwire.com") == "cosmicwire.com")
check("domain strips path and port", domain_from_website("http://foo.io:8080/about") == "foo.io")
check("domain rejects placeholder N/A", domain_from_website("N/A") == "")
check("domain rejects Unknown", domain_from_website("Unknown") == "")
check("domain rejects empty", domain_from_website("") == "")
check("domain rejects dotless value", domain_from_website("localhost") == "")

# --- the absent-data trap ----------------------------------------------------
# Apollo returns all-zero departments for companies it has no LinkedIn record
# for. Reading that as "no sales team" would rank the least-known companies as
# the most attractive targets.

all_zero = {"sales": 0, "marketing": 0, "business_development": 0, "engineering": 0}
state, _ = _commercial_team_state(all_zero, 8)
check("all-zero departments read as unknown, not as a staffing gap", state == "unknown", state)

populated_gap = {"engineering": 5, "legal": 2, "information_technology": 2, "operations": 2,
                 "finance": 1, "business_development": 0, "sales": 0, "marketing": 0,
                 "arts_and_design": 1, "administrative": 1}
state, heads = _commercial_team_state(populated_gap, 18)
check("populated breakdown with no commercial heads is a real gap", state == "none" and heads == 0, state)

has_sales = dict(populated_gap, sales=3)
state, heads = _commercial_team_state(has_sales, 18)
check("existing sales staff reported as present", state == "present" and heads == 3, state)

thin_coverage = {"engineering": 3, "sales": 0, "marketing": 0}
state, _ = _commercial_team_state(thin_coverage, 200)
check("breakdown covering a sliver of a big company is unknown", state == "unknown", state)

state, _ = _commercial_team_state(None, 10)
check("missing departmental object is unknown", state == "unknown", state)

state, _ = _commercial_team_state({"sales": "x", "engineering": None}, 10)
check("unparseable departmental values are unknown", state == "unknown", state)

# A company with one commercial hire out of two known heads still counts as
# present: a positive count is self-evidencing even on thin coverage.
state, heads = _commercial_team_state({"sales": 1, "engineering": 1}, 12)
check("a single commercial head counts even on thin coverage", state == "present" and heads == 1, state)

# --- the enrichment gate -----------------------------------------------------

ok, why = is_enrichment_candidate(base_row())
check("fresh seed round with a domain is a candidate", ok, why)

ok, why = is_enrichment_candidate(base_row(event_date=days_ago(400)))
check("stale event is not worth a credit", not ok and "older" in why, why)

ok, why = is_enrichment_candidate(base_row(event_date=""))
check("undated event fails closed", not ok, why)

ok, why = is_enrichment_candidate(base_row(team_size=7))
check("headcount already stated by the source skips the spend", not ok and "stated" in why, why)

# A missing website no longer blocks the gate: the domain is resolved from the
# company name instead, under its own strict matching rules.
ok, why = is_enrichment_candidate(base_row(website="N/A"))
check("a missing website no longer blocks the gate", ok, why)

ok, why = is_enrichment_candidate(base_row(company=""))
check("a row with no company name cannot be resolved", not ok and "company name" in why, why)

ok, why = is_enrichment_candidate(base_row(stage="Series C"))
check("late stage is outside the prime window", not ok and "prime window" in why, why)

ok, why = is_enrichment_candidate(base_row(stage="Series A", amount_usd=250_000_000))
check("raise above the ceiling skips the spend", not ok and "ceiling" in why, why)

ok, why = is_enrichment_candidate(base_row(event_type="Acquisition"))
check("non-funding event skips the spend", not ok and "funding" in why, why)

ok, why = is_enrichment_candidate(base_row(stage="Bridge"))
check("bridge round is inside the prime window", ok, why)

# --- budget ------------------------------------------------------------------

class FakeBudget(ApolloBudget):
    def __init__(self, allowed):
        super().__init__()
        self.allowed = allowed

    def may_spend(self):
        if self.spent >= self.allowed:
            self.exhausted = True
            return False
        return True


original_key = apollo_enrich.APOLLO_API_KEY
original_enrich = apollo_enrich.enrich_domain
original_resolve = apollo_enrich.resolve_domain
try:
    apollo_enrich.APOLLO_API_KEY = "test-key"
    # Stub resolution; its own rules are covered in tests/test_domain_resolve.py.
    apollo_enrich.resolve_domain = lambda company: (
        {"Cosmic Wire": "cosmicwire.com", "Mamori": "mamorilabs.com"}.get(company, "example.com"), "")
    apollo_enrich.enrich_domain = lambda domain: {
        "team_size": 18, "founded_year": 2021, "commercial_team": "none",
        "commercial_heads": 0, "apollo_name": "Example Inc", "linkedin_url": "",
    }

    row = base_row()
    budget = FakeBudget(allowed=2)
    filled = enrich_clean(row, budget)
    check("enrichment fills headcount, founding year and commercial state",
          filled and row["team_size"] == 18 and row["founded_year"] == 2021
          and row["commercial_team"] == "none", str(row))
    check("a successful enrichment records one credit", budget.spent == 1, str(budget.spent))

    # A stated headcount must survive enrichment: first-party beats an estimate.
    stated = base_row(team_size=4)
    enrich_clean(stated, FakeBudget(allowed=2))
    check("stated headcount is never overwritten by Apollo's estimate", stated["team_size"] == 4, str(stated))

    # Exhausted budget must not call out or mutate.
    spent_out = base_row()
    exhausted = FakeBudget(allowed=0)
    filled = enrich_clean(spent_out, exhausted)
    check("exhausted budget blocks the call", not filled and spent_out["team_size"] is None)

    # The post-spend gate: Apollo knows who owns the domain. If that is not the
    # company the article was about, the resolution was wrong and nothing may be
    # written -- this is the failure the whole precision design exists to stop.
    apollo_enrich.enrich_domain = lambda domain: {
        "team_size": 400, "founded_year": 2009, "commercial_team": "present",
        "commercial_heads": 30, "apollo_name": "Mamori Labs", "linkedin_url": "",
    }
    wrong = base_row(company="Mamori", website="")
    budget = FakeBudget(allowed=2)
    filled = enrich_clean(wrong, budget)
    check("a domain owned by a different company is discarded",
          not filled and wrong["team_size"] is None and "commercial_team" not in wrong, str(wrong))
    check("the discarded attempt still records the credit it cost", budget.spent == 1, str(budget.spent))

    # A verified resolution writes the domain back, which is useful for outreach.
    apollo_enrich.enrich_domain = lambda domain: {
        "team_size": 18, "founded_year": 2021, "commercial_team": "none",
        "commercial_heads": 0, "apollo_name": "Cosmic Wire Inc", "linkedin_url": "",
    }
    resolved_row = base_row(company="Cosmic Wire", website="")
    enrich_clean(resolved_row, FakeBudget(allowed=2))
    check("a verified resolution is written back to the row",
          resolved_row["website"] == "https://cosmicwire.com" and resolved_row["team_size"] == 18,
          str(resolved_row))

    # A miss still costs a call slot but no fields.
    apollo_enrich.enrich_domain = lambda domain: None
    missed = base_row()
    budget = FakeBudget(allowed=2)
    filled = enrich_clean(missed, budget)
    check("an Apollo miss fills nothing", not filled and missed["team_size"] is None)
finally:
    apollo_enrich.APOLLO_API_KEY = original_key
    apollo_enrich.enrich_domain = original_enrich
    apollo_enrich.resolve_domain = original_resolve

# No key configured means the gate refuses before any network call.
apollo_enrich.APOLLO_API_KEY = ""
check("no API key stops the budget", ApolloBudget().may_spend() is False)
apollo_enrich.APOLLO_API_KEY = original_key

# --- the scoring payoff ------------------------------------------------------
# The point of the whole module: an enriched row must be able to reach tier A,
# which an unenriched row provably could not.

unenriched = score_row(stage="Seed", amount_usd=5_000_000, event_date=days_ago(5),
                       is_b2b=True, event_type="Funding round")
enriched = score_row(stage="Seed", amount_usd=5_000_000, event_date=days_ago(5),
                     is_b2b=True, event_type="Funding round",
                     team_size=8, founded_year=datetime.now(timezone.utc).year - 1,
                     commercial_team="none")
check("unenriched fresh seed round cannot reach tier A", unenriched[1] != "A", str(unenriched))
check("enriched thin-team company reaches tier A", enriched[1] == "A", str(enriched))
check("the commercial-team gap is named in the reason", "NO-COMMERCIAL-TEAM" in enriched[2], enriched[2])
check("team-size-unknown disappears once headcount is known", "team-size-unknown" not in enriched[2], enriched[2])
check("team-size-unknown is present without enrichment", "team-size-unknown" in unenriched[2], unenriched[2])

with_sales = score_row(stage="Seed", amount_usd=5_000_000, event_date=days_ago(5),
                       is_b2b=True, event_type="Funding round",
                       team_size=8, commercial_team="present")
check("an existing commercial team scores below one without",
      with_sales[0] < enriched[0], f"{with_sales[0]} vs {enriched[0]}")

unknown_state = score_row(stage="Seed", amount_usd=5_000_000, event_date=days_ago(5),
                          is_b2b=True, event_type="Funding round", team_size=8,
                          commercial_team="unknown")
check("unknown commercial state neither rewards nor punishes",
      "NO-COMMERCIAL-TEAM" not in unknown_state[2] and "HAS-COMMERCIAL" not in unknown_state[2],
      unknown_state[2])

print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
if FAILED:
    print("FAILED: " + ", ".join(FAILED))
    sys.exit(1)
