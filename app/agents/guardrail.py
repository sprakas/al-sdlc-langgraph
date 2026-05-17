"""
Guardrail — validates feature input before the workflow starts.
"""


_MIN_LENGTH = 10
_MAX_LENGTH = 2000

_BLOCKED_KEYWORDS = [
    "hack", "exploit", "malware", "ddos", "bypass", "crack", "phishing",
]


def validate_feature(feature: str) -> tuple[bool, str]:
    """
    Return (True, "") when the input is acceptable.
    Return (False, reason) when the input should be rejected.
    """
    if not feature or not feature.strip():
        return False, "Please describe a software feature to build."

    stripped = feature.strip()

    if len(stripped) < _MIN_LENGTH:
        return False, "Feature description is too short. Please provide more detail."

    if len(stripped) > _MAX_LENGTH:
        return False, f"Feature description is too long (max {_MAX_LENGTH} characters)."

    lower = stripped.lower()
    for kw in _BLOCKED_KEYWORDS:
        if kw in lower:
            return False, "Feature description contains disallowed content."

    return True, ""
