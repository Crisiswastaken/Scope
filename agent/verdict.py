"""Keyword-based feasibility verdict parser."""


def parse_verdict(text: str) -> str:
    """Parse agent response text to determine feasibility verdict.

    Returns one of: "feasible", "risky", "blocked", "neutral"
    """
    text_lower = text.lower()

    blocked_signals = [
        "cannot", "violates", "not possible", "break", "conflict",
        "impossible", "won't work",
    ]
    risky_signals = [
        "risky", "careful", "blast radius", "dangerous", "difficult",
        "complex", "major change",
    ]
    feasible_signals = [
        "straightforward", "easy to add", "fits", "simple", "good fit",
        "can do",
    ]

    if any(s in text_lower for s in blocked_signals):
        return "blocked"
    if any(s in text_lower for s in risky_signals):
        return "risky"
    if any(s in text_lower for s in feasible_signals):
        return "feasible"
    return "neutral"