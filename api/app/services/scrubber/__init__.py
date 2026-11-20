import math
import re
from dataclasses import dataclass, asdict
from typing import Any


@dataclass
class SecretFinding:
    id: str
    category: str  # api_key, high_entropy_token, email, phone, street_address
    label: str
    match: str
    masked: str
    start: int
    end: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "api_key",
        "OpenAI / Generic sk- Key",
        re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{16,}\b"),
    ),
    (
        "api_key",
        "Anthropic API Key",
        re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b"),
    ),
    (
        "api_key",
        "Google AI / GCP Key",
        re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ),
    (
        "api_key",
        "GitHub Token",
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b"),
    ),
    (
        "api_key",
        "AWS Access Key ID",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    ),
    (
        "api_key",
        "NVIDIA NIM Key",
        re.compile(r"\bnvapi-[A-Za-z0-9_-]{20,}\b"),
    ),
    (
        "api_key",
        "Prompt Vault PAT",
        re.compile(r"\bpv_pat_[A-Za-z0-9_-]{20,}\b"),
    ),
    (
        "email",
        "Email Address",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "phone",
        "Phone Number",
        re.compile(r"(?<!\w)(?:\+1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}(?!\w)"),
    ),
    (
        "street_address",
        "Street Address",
        re.compile(
            r"\b\d{1,5}\s+[A-Z][a-zA-Z0-9\s.]{2,30}\s+"
            r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Parkway|Pkwy)\b\.?",
            re.IGNORECASE,
        ),
    ),
]

HIGH_ENTROPY_TOKEN_RE = re.compile(r"\b[A-Za-z0-9+/=_-]{32,128}\b")


def shannon_entropy(data: str) -> float:
    if not data:
        return 0.0
    freq: dict[str, int] = {}
    for ch in data:
        freq[ch] = freq.get(ch, 0) + 1
    length = len(data)
    return -sum((count / length) * math.log2(count / length) for count in freq.values())


def _mask_string(val: str, category: str) -> str:
    if category == "email":
        parts = val.split("@")
        if len(parts) == 2:
            user = parts[0]
            masked_user = user[0] + "***" if len(user) > 1 else "***"
            return f"{masked_user}@{parts[1]}"
    if len(val) <= 8:
        return "[REDACTED]"
    return f"{val[:3]}...{val[-4:]}"


def scan_text(text: str) -> list[SecretFinding]:
    """
    Scans text locally for API keys, high-entropy tokens, email addresses,
    phone numbers, and street addresses. Never calls an external LLM.
    """
    if not text:
        return []

    findings: list[SecretFinding] = []
    occupied_spans: list[tuple[int, int]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in occupied_spans)

    idx = 1
    for category, label, pattern in PATTERNS:
        for match in pattern.finditer(text):
            s, e = match.span()
            if overlaps(s, e):
                continue
            val = match.group(0)
            occupied_spans.append((s, e))
            findings.append(
                SecretFinding(
                    id=f"finding-{idx}",
                    category=category,
                    label=label,
                    match=val,
                    masked=_mask_string(val, category),
                    start=s,
                    end=e,
                )
            )
            idx += 1

    # Check high-entropy tokens that weren't caught by known prefixes
    for match in HIGH_ENTROPY_TOKEN_RE.finditer(text):
        s, e = match.span()
        if overlaps(s, e):
            continue
        val = match.group(0)
        # Require mix of upper, lower, and digits to avoid flagging normal long identifiers or URLs
        has_upper = any(c.isupper() for c in val)
        has_lower = any(c.islower() for c in val)
        has_digit = any(c.isdigit() for c in val)
        if has_upper and has_lower and has_digit and shannon_entropy(val) >= 4.25:
            occupied_spans.append((s, e))
            findings.append(
                SecretFinding(
                    id=f"finding-{idx}",
                    category="high_entropy_token",
                    label="High-Entropy Secret Token",
                    match=val,
                    masked=_mask_string(val, "high_entropy_token"),
                    start=s,
                    end=e,
                )
            )
            idx += 1

    findings.sort(key=lambda f: f.start)
    return findings


def apply_scrubber_decisions(
    text: str,
    decisions: dict[str, str],
    findings: list[SecretFinding] | None = None,
) -> str:
    """
    Applies user decisions per finding ID or globally.
    decisions maps finding.id (or "default") -> "mask" | "remove" | "keep"
    """
    if not text:
        return text
    if findings is None:
        findings = scan_text(text)
    if not findings:
        return text

    # Apply from end to start so character offsets stay valid
    result = text
    for f in sorted(findings, key=lambda x: x.start, reverse=True):
        action = decisions.get(f.id, decisions.get("default", "mask"))
        if action == "keep":
            continue
        elif action == "remove":
            replacement = f"[REMOVED_{f.category.upper()}]"
        else:
            replacement = f.masked
        result = result[: f.start] + replacement + result[f.end :]
    return result
