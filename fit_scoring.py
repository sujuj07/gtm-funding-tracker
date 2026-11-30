"""Score whether Sujal can credibly walk into a company, not just whether it needs him.

The existing scoring answers one question: did this company raise recently and
does it look thin on commercial staff? That is the *opportunity*. It says nothing
about whether the person sending the email has any standing to send it.

The gap showed up concretely. Cosine Robots -- Bengaluru, robotics, three
founders and two engineers, nobody in sales or marketing -- is the single best
target the tracker has surfaced, and it ranked below a Delaware shell company.
Not because the opportunity signals were wrong, but because nothing in the model
knew that a Bengaluru robotics company is worth more *to this person* than an
identically-staffed biotech in Boston.

Two axes, both derived from where the sender has actually done the work:

Sector credibility -- a weekly deep-tech robotics newsletter and a robotics BD
role make robotics a zone where the first sentence of a cold email can be
specific rather than flattering. Stablecoin and GPU-infrastructure GTM do the
same for crypto and AI compute. Biotech does not: there is no honest version of
"I was researching your field" there.

Geography -- stated priority is India first, remote second.

These weights encode a person's judgment about their own standing, not a fact
about the companies. They are meant to be edited as that changes.
"""
from __future__ import annotations

import re

# --- sector credibility ------------------------------------------------------
# Ordered: the first family that matches wins, so the strongest claim is checked
# first. A company can be "AI robotics" -- robotics is the better angle.

SECTOR_FAMILIES: list[tuple[str, int, tuple[str, ...]]] = [
    ("ROBOTICS", 8, (
        "robot", "robotic", "actuator", "humanoid", "manipulator", "mechatronic",
        "teleop", "tele-op", "physical ai", "embodied", "autonomous vehicle",
        "drone", "uav", "warehouse automation", "industrial automation",
    )),
    ("CRYPTO", 8, (
        "crypto", "blockchain", "web3", "defi", "stablecoin", "token",
        "on-chain", "onchain", "ethereum", "solana", "bitcoin", "dao",
        "nft", "rollup", "layer 2", "staking", "digital asset", "custody",
    )),
    ("AI-INFRA", 6, (
        "gpu", "inference", "compute infrastructure", "ai infrastructure",
        "data infrastructure", "model serving", "mlops", "vector database",
        "training cluster", "ai server", "on-premise ai", "enterprise data infrastructure",
    )),
    ("DEEPTECH", 4, (
        "semiconductor", "photonic", "fusion", "quantum", "satellite", "space",
        "optical", "sensor", "materials", "hardware", "nuclear", "earth observation",
    )),
    ("CLIMATE-DEFENCE", 3, (
        "climate", "carbon", "energy", "defence", "defense", "cybersecurity",
        "network security", "water", "biodiversity",
    )),
    ("B2B-SAAS", 3, (
        "saas", "developer tool", "api platform", "workflow", "b2b software",
        "fintech", "payments", "insurtech", "legal tech", "compliance",
        "business administration", "customer service",
    )),
]

# Sectors where there is no credible opening line. Scored zero rather than
# negative: they are not bad companies, they are simply not ones this sender can
# write to without padding.
NO_CLAIM = (
    "biotech", "medtech", "pharma", "clinical", "therapeutic", "diagnostic",
    "health care", "healthcare", "medical", "oncology", "tumour", "tumor",
    "consumer", "retail", "gaming", "adtech", "fashion", "food", "wellness",
    "golf", "social network",
)

# --- geography ---------------------------------------------------------------

INDIA = (
    "india", "bengaluru", "bangalore", "mumbai", "delhi", "gurgaon", "gurugram",
    "hyderabad", "pune", "chennai", "noida", "kolkata", "ahmedabad",
)
REMOTE = ("remote", "distributed", "remote-first", "fully remote")
NEAR = ("singapore", "uae", "dubai", "abu dhabi", "indonesia", "vietnam",
        "thailand", "malaysia", "saudi", "qatar")
WEST = (
    "united states", "usa", "us", "u.s.", "united kingdom", "uk", "england",
    "germany", "france", "netherlands", "switzerland", "sweden", "spain",
    "poland", "portugal", "ireland", "canada", "denmark", "norway", "finland",
    "italy", "belgium", "austria", "estonia", "israel",
)


def _haystack(*parts: str) -> str:
    return " ".join(p for p in parts if p).lower()


def _mentions(text: str, keywords: tuple[str, ...]) -> bool:
    """Whole-token match, so bare country codes like "US" are found and "us"
    inside "Belarus" is not. Multi-word keywords are matched as phrases."""
    for keyword in keywords:
        if re.search(r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])", text):
            return True
    return False


def sector_fit(sector: str, one_liner: str = "") -> tuple[int, str]:
    """Points and a label for how credibly this sender can approach the sector."""
    text = _haystack(sector, one_liner)
    if not text.strip():
        return 0, "SECTOR?"
    # The three strongest zones win outright: a crypto custody company in
    # healthcare is still a crypto company to this sender.
    # Sector keywords are stems matched as substrings: "robot" must catch
    # robotics, robots and robotic. Geography below uses whole-token matching
    # instead, so a bare "US" is found and the "us" in "Belarus" is not.
    for label, points, keywords in SECTOR_FAMILIES[:3]:
        if any(k in text for k in keywords):
            return points, f"{label}(+{points})"
    # Checked before the weaker families, because a medtech device full of
    # optics is medtech, not deeptech -- "optical" alone must not buy a claim
    # this sender cannot honestly make.
    if any(k in text for k in NO_CLAIM):
        return 0, "NO-SECTOR-CLAIM"
    for label, points, keywords in SECTOR_FAMILIES[3:]:
        if any(k in text for k in keywords):
            return points, f"{label}(+{points})"
    return 1, "SECTOR-OTHER"


def geo_fit(hq: str) -> tuple[int, str]:
    """Points and a label for location, against a stated India-first preference."""
    text = _haystack(hq)
    if not text.strip():
        return 0, "GEO?"
    if _mentions(text, INDIA):
        return 8, "INDIA(+8)"
    if _mentions(text, REMOTE):
        return 4, "REMOTE(+4)"
    if _mentions(text, NEAR):
        return 2, "NEAR-REGION(+2)"
    if _mentions(text, WEST):
        return 2, "WEST(+2)"
    return 0, "GEO-OTHER"


def fit_score(sector: str = "", one_liner: str = "", hq: str = "") -> tuple[int, list[str]]:
    """Combined fit score and its tags. Max 16: sector 8 + geography 8."""
    sector_points, sector_tag = sector_fit(sector, one_liner)
    geo_points, geo_tag = geo_fit(hq)
    return sector_points + geo_points, [sector_tag, geo_tag]


def fit_from_clean(clean: dict) -> tuple[int, list[str]]:
    """Fit score for a validated row, assembling HQ from its city and country."""
    hq = ", ".join(filter(None, [clean.get("hq_city") or "", clean.get("hq_country") or ""]))
    if not hq:
        hq = clean.get("hq") or ""
    return fit_score(clean.get("sector") or "", clean.get("one_liner") or "", hq)
