"""Tests for name-to-domain resolution.

Every case here is a way to attach one company's facts to another company's row.
That row becomes an email to a named founder, so the bar is precision, not
coverage: each test asserts either a confident correct match or a refusal.
No network access.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import domain_resolve
from domain_resolve import names_match, normalise_name, resolve_domain

PASSED, FAILED = [], []


def check(name, condition, detail=""):
    (PASSED if condition else FAILED).append(name)
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f" -- {detail}" if detail and not condition else ""))


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def with_results(payload, status=200):
    """Patch the HTTP call to return a fixed Clearbit-shaped payload."""
    domain_resolve.requests.get = lambda *a, **k: FakeResponse(payload, status)


original_get = domain_resolve.requests.get

# --- normalisation -----------------------------------------------------------

check("legal suffix stripped", normalise_name("Cosmic Wire Inc.") == "cosmicwire")
check("punctuation and case ignored", normalise_name("ACME, Ltd.") == "acme")
check("multiple legal suffixes stripped", normalise_name("Foo Holdings Pte Ltd") == "fooholdings")
check("empty name normalises to empty", normalise_name("") == "")

# Descriptive words are load-bearing and must NOT be stripped. This is the exact
# distinction that keeps "Mamori Labs" from matching "Mamori".
check("'Labs' is not treated as a legal suffix", normalise_name("Mamori Labs") == "mamorilabs")
check("'Protocol' is not stripped", normalise_name("Foo Protocol") == "fooprotocol")
check("'Technologies' is not stripped", normalise_name("Bar Technologies") == "bartechnologies")
check("'Network' is not stripped", normalise_name("Baz Network") == "baznetwork")

check("Mamori Labs does not match Mamori", not names_match("Mamori Labs", "Mamori"))
check("Cosmic Wire Inc matches Cosmic Wire", names_match("Cosmic Wire Inc", "Cosmic Wire"))
check("empty never matches", not names_match("", ""))

# --- resolution --------------------------------------------------------------

try:
    # The real Mamori response. None of these is mamori.xyz, so all must be refused.
    with_results([
        {"name": "MAM®", "domain": "mamoriginals.com"},
        {"name": "Mamorio", "domain": "mamorio.jp"},
        {"name": "M Amorim", "domain": "mamorim.com.br"},
        {"name": "Mamor Import Export", "domain": "mamor-import-export.com"},
        {"name": "Mamori Labs", "domain": "mamorilabs.com"},
    ])
    domain, why = resolve_domain("Mamori")
    check("fuzzy near-misses are all refused", domain == "" and "no exact name match" in why, f"{domain} / {why}")

    # The real Cosmic Wire response: two exact matches differing only by TLD.
    with_results([
        {"name": "Cosmic Wire", "domain": "cosmicwire.com"},
        {"name": "Cosmic Wireless", "domain": "wirelesscosmic.com"},
        {"name": "Cosmic Wire", "domain": "cosmicwire.org"},
    ])
    domain, why = resolve_domain("Cosmic Wire")
    check("same company across TLDs resolves to the first", domain == "cosmicwire.com", f"{domain} / {why}")

    # Two genuinely different companies sharing a name must be refused.
    with_results([
        {"name": "Nova", "domain": "nova.com"},
        {"name": "Nova", "domain": "novahq.io"},
    ])
    domain, why = resolve_domain("Nova")
    check("different companies sharing a name are ambiguous", domain == "" and "ambiguous" in why, f"{domain} / {why}")

    with_results([{"name": "Cosmic Wire Inc", "domain": "cosmicwire.com"}])
    domain, why = resolve_domain("Cosmic Wire")
    check("legal suffix difference still matches", domain == "cosmicwire.com", f"{domain} / {why}")

    with_results([])
    domain, why = resolve_domain("Nonexistent Co")
    check("no candidates returns empty", domain == "" and "no candidates" in why, why)

    with_results(None, status=200)
    domain, why = resolve_domain("Whatever")
    check("non-JSON response is refused", domain == "" and "non-JSON" in why, why)

    with_results([], status=503)
    domain, why = resolve_domain("Whatever")
    check("HTTP error is refused", domain == "" and "503" in why, why)

    def boom(*a, **k):
        raise TimeoutError("timed out")

    domain_resolve.requests.get = boom
    domain, why = resolve_domain("Whatever")
    check("network failure is refused, not raised", domain == "" and "lookup failed" in why, why)

    domain, why = resolve_domain("")
    check("empty company name is refused", domain == "" and "no company name" in why, why)

    # An entry missing a domain must not produce a match.
    with_results([{"name": "Cosmic Wire", "domain": ""}])
    domain, why = resolve_domain("Cosmic Wire")
    check("candidate without a domain is refused", domain == "", f"{domain} / {why}")

    # A malformed entry must not crash the resolver.
    with_results(["not-a-dict", {"name": "Cosmic Wire", "domain": "cosmicwire.com"}])
    domain, why = resolve_domain("Cosmic Wire")
    check("malformed entries are skipped", domain == "cosmicwire.com", f"{domain} / {why}")

    # Kill switch.
    domain_resolve.DOMAIN_RESOLVE_ENABLED = False
    with_results([{"name": "Cosmic Wire", "domain": "cosmicwire.com"}])
    domain, why = resolve_domain("Cosmic Wire")
    check("resolution can be switched off", domain == "" and "disabled" in why, why)
    domain_resolve.DOMAIN_RESOLVE_ENABLED = True
finally:
    domain_resolve.requests.get = original_get

print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
if FAILED:
    print("FAILED: " + ", ".join(FAILED))
    sys.exit(1)
