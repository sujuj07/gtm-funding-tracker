"""Tests for the investment-vehicle and shell-filing filter.

The reject cases are real names this tracker actually wrote to the sheet. The
keep cases are real companies from the same sheet, several chosen because they
sit close to a rule -- "Capital Float" leads with a trigger word, "Humyn Labs"
and "Agility Robotics" end in nouns that a looser rule would catch.

A false positive here silently deletes a real target and nobody notices, so the
keep list matters more than the reject list.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from entity_filter import is_investment_vehicle, is_shell_filing, should_reject

PASSED, FAILED = [], []


def check(name, condition, detail=""):
    (PASSED if condition else FAILED).append(name)
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f" -- {detail}" if detail and not condition else ""))


# --- vehicles that reached the sheet and must not again ----------------------

REJECT = [
    ("ARKS Bespoke Holdings LLC", "holding"),
    ("Ascend Parent Management Aggregator, L.P.", "partnership"),
    ("Cocos Holding Ltd", "holding"),
    ("Public Impact Partners, LLC", "partners"),
    ("RightHoldings Group Inc.", "holding"),
    ("CortexSpark Ventures", "ventures"),
    ("First Circle Capital", "capital"),
    ("Starfire Ventures", "ventures"),
    ("Longshot Capital", "capital"),
    ("Pinebridge Advisors LLP", "partnership"),
    ("Summit Equity", "equity"),
    ("Acme Trust", "trust"),
]
for name, expect in REJECT:
    verdict, why = is_investment_vehicle(name)
    check(f"reject: {name}", verdict and expect in why.lower(), f"{verdict} / {why}")

# --- real companies that must survive ----------------------------------------

KEEP = [
    "Cosine Robots", "Humyn Labs", "Polari Labs", "Isomorphic Labs",
    "Agility Robotics", "NEURA Robotics", "Eka Robotics", "Phononic Vibes",
    "Dispatch Network", "Talent Nation", "Two Point O", "Matters.AI",
    "nextesy", "Korben", "Starforge", "Vegapay", "WaterSense", "Synature",
    # Leads with a trigger word rather than ending in one: a real Indian fintech.
    "Capital Float",
    # Ends in a noun a looser rule would catch.
    "Dante Security", "Pai Defence", "Genesis AI",
]
for name in KEEP:
    verdict, why = is_investment_vehicle(name)
    check(f"keep: {name}", not verdict, f"wrongly rejected as {why}")

# --- position matters --------------------------------------------------------

check("trigger word leading is not a tell",
      not is_investment_vehicle("Capital Float")[0])
check("same word trailing is a tell",
      is_investment_vehicle("Float Capital")[0])

# --- description-based -------------------------------------------------------

verdict, why = is_investment_vehicle("CortexSpark", "a new deeptech VC fund in India")
check("a fund named like a startup is caught by its description", verdict and "vc fund" in why, why)

verdict, why = is_investment_vehicle("First Circle", "a venture fund dedicated to backing African fintech")
check("'venture fund' in the description is caught", verdict, why)

verdict, _ = is_investment_vehicle("Vegapay", "a digital payments platform enabling seamless transactions")
check("a fintech product description is not a fund", not verdict)

verdict, _ = is_investment_vehicle("Acme", "", "Fintech - Africa")
check("a finance sector alone is never enough", not verdict)

# --- shell filings -----------------------------------------------------------

shell, why = is_shell_filing("SAFE. RIGHT. FAST. Tech, Inc.", 1000, "", "")
check("a $1K filing with nothing known is a shell", shell, why)

shell, _ = is_shell_filing("Lymphatix, Inc.", 25000, "", "")
check("a $25K filing with nothing known is a shell", shell)

shell, _ = is_shell_filing("Real Startup", 50000, "", "Builds warehouse robots for mid-size logistics firms")
check("a described company survives a small raise", not shell)

shell, _ = is_shell_filing("Real Startup", 50000, "https://realstartup.com", "")
check("a company with a website survives a small raise", not shell)

shell, _ = is_shell_filing("Real Startup", 5_000_000, "", "")
check("a meaningful raise is never a shell", not shell)

shell, _ = is_shell_filing("Unknown Amount Co", None, "", "")
check("an unknown amount is not assumed to be a shell", not shell)

# --- the single entry point --------------------------------------------------

rejected, why = should_reject({"company": "ARKS Bespoke Holdings LLC", "amount_usd": 5_000_000,
                               "website": "", "one_liner": "", "sector": "Business Services"})
check("should_reject catches a vehicle even on a healthy raise", rejected, why)

rejected, _ = should_reject({"company": "Korben", "amount_usd": None, "website": "",
                             "one_liner": "AI platform for service robots", "sector": "Robotics"})
check("should_reject keeps a real seed-stage robotics company", not rejected)

rejected, _ = should_reject({"company": "Cosine Robots", "amount_usd": None, "website": "",
                             "one_liner": "Scalable actuator technology", "sector": "Robotics"})
check("should_reject keeps Cosine Robots", not rejected)

print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
if FAILED:
    print("FAILED: " + ", ".join(FAILED))
    sys.exit(1)
