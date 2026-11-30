"""The guard that keeps an unscored row out of the funding sheet.

Deliberately a module of its own with no imports beyond the standard library.
It used to live in tracker_common, which reads GROQ_API_KEY at import time, so
the test could not run in CI without handing a secret to a step that has no
business holding one. A validator that cannot run is not a validator.
"""
from __future__ import annotations

from typing import Any


# Columns I and J of the funding sheet, zero-indexed.
SCORE_COLUMN = 8
REASON_COLUMN = 9


def require_scores(stream: str, rows: list[list[Any]]) -> list[list[Any]]:
    """Refuse to post a funding row with no score, loudly.

    Dozens of rows reached the sheet with columns I and J empty, and because the
    Apps Script merge is last-non-empty-wins, a blank score has nothing to
    overwrite it: once a row lands blank it stays blank, and any later update
    refreshes its timestamp while leaving the gap. The rows then vanish from
    every sort, which is how a Bengaluru robotics company with five employees
    and no commercial team sat unranked for a week.

    The cause was an enrichment path that re-posted existing rows without
    scoring them. Rather than trust that every present and future writer
    remembers to score, this refuses the row at the door. A dropped row is
    visible in the log and recoverable on the next run; a silently blank one is
    neither.
    """
    if stream != "funding":
        return rows
    kept, dropped = [], []
    for row in rows:
        score = row[SCORE_COLUMN] if len(row) > SCORE_COLUMN else None
        reason = row[REASON_COLUMN] if len(row) > REASON_COLUMN else None
        if score in (None, "") or reason in (None, ""):
            dropped.append(row[1] if len(row) > 1 else "<no company>")
            continue
        kept.append(row)
    if dropped:
        print(f"[error] refusing {len(dropped)} unscored funding row(s); every writer must set "
              f"columns I and J: {', '.join(str(d) for d in dropped[:8])}"
              + (" ..." if len(dropped) > 8 else ""))
    return kept
