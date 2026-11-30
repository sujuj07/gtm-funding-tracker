"""The guard that makes a blank score impossible to post.

Dozens of rows reached the sheet with columns I and J empty. Because the Apps
Script merge is last-non-empty-wins, a blank has nothing to overwrite it: the
row stays blank forever and disappears from every sort. Cosine Robots sat
unranked for a week that way.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from row_guard import require_scores as _require_scores

PASSED, FAILED = [], []


def check(name, condition, detail=""):
    (PASSED if condition else FAILED).append(name)
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f" -- {detail}" if detail and not condition else ""))


def row(company, score, reason, width=30):
    r = [""] * width
    r[1], r[8], r[9] = company, score, reason
    return r


scored = row("Cosine Robots", 22, "[B] FIT 16/16")
blank_score = row("Baidu", "", "")
blank_reason = row("elbic", 12, "")
zero_scored = row("MegaETH", 0, "[D] NOT-A-FUNDING-EVENT")

kept = _require_scores("funding", [scored, blank_score, blank_reason, zero_scored])
check("a scored row passes", scored in kept)
check("a row with no score is refused", blank_score not in kept)
check("a row with a score but no reason is refused", blank_reason not in kept)
check("a legitimately zero score passes", zero_scored in kept,
      "0 is a real score -- NOT-A-FUNDING-EVENT must still reach the sheet")
check("only the unscored rows are dropped", len(kept) == 2, str(len(kept)))

# A short row must not raise: some writers build fewer columns.
short = ["2026-11-30", "Truncated Co"]
kept = _require_scores("funding", [short])
check("a row too short to hold a score is refused, not crashed on", kept == [])

# Other streams are untouched: the crypto sheet has a different shape.
crypto = [row("Some Token", "", "")]
check("non-funding streams are left alone", _require_scores("crypto", crypto) == crypto)

check("an empty batch is fine", _require_scores("funding", []) == [])

print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
if FAILED:
    print("FAILED: " + ", ".join(FAILED))
    sys.exit(1)
