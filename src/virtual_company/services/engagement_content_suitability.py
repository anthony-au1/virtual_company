"""Recognize complete technical placeholder messages in Contact Discovery."""

import re

_BROWSER_CHALLENGE = re.compile(
    r"checking\s+your\s+browser\s+before\s+accessing\s+"
    r"(?:[a-z0-9-]+\.)*[a-z0-9-]+\s*[.!…]*\s*"
    r"click\s+here\s+if\s+you\s+are\s+not\s+automatically\s+"
    r"redirected\s+after\s+\d{1,3}\s+seconds?\s*[.!…]*",
    re.IGNORECASE,
)
_CAPTCHA_ONLY = re.compile(
    r"verify\s+(?:that\s+)?you\s+are\s+human\s*[.!]?\s*"
    r"complete\s+the\s+captcha\s+to\s+continue\s*[.!]?",
    re.IGNORECASE,
)


def technical_placeholder_reason(content: str) -> str | None:
    """Match only complete, narrowly recognized placeholder bodies."""
    normalized = " ".join(content.split())
    if _BROWSER_CHALLENGE.fullmatch(normalized):
        return "browser_challenge_placeholder"
    if _CAPTCHA_ONLY.fullmatch(normalized):
        return "captcha_only_placeholder"
    return None
