import re
from dataclasses import dataclass, asdict
from typing import Any
from app.services.profiles import get_profile_by_id
from app.services.variables import BRACKET_VAR_RE, BRACE_VAR_RE


@dataclass
class LintIssue:
    id: str
    severity: str  # info, warn
    message: str
    source: str | None = None
    match: str | None = None
    fix_label: str | None = None
    fix_replacement: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SPECIAL_TOKENS_RE = re.compile(
    r"(<\|eot_id\|>|<\|im_start\|>|<\|im_end\|>|<\|endoftext\|>|<\|begin_of_text\|>|<\|start_header_id\|>|<\|end_header_id\|>|\[INST\]|\[/INST\]|<<SYS>>|<</SYS>>)"
)

PROMPT_INJECTION_RE = re.compile(
    r"(ignore\s+(?:all\s+)?previous\s+instructions|disregard\s+(?:all\s+)?prior\s+instructions|system\s+override\s*:)",
    re.IGNORECASE,
)

XML_SECTION_TAG_RE = re.compile(r"<(role|context|instructions|task|input_data|input|constraints|output_format)>", re.IGNORECASE)
MD_HEADING_RE = re.compile(r"^\s*#{1,3}\s+\S+", re.MULTILINE)


def lint_prompt(
    text: str,
    profile_id: str = "generic",
    enforce_writing_rules: bool = True,
) -> list[LintIssue]:
    """
    Section 6.8 Profile Linter:
    1. Flags unfilled placeholders ([COMPANY NAME], {{name}})
    2. Flags model special tokens (<|eot_id|>, <|im_start|>, etc.)
    3. Flags suspected prompt injection strings
    4. Flags user writing rules (em dashes '—', en dashes '–') when enabled
    5. Checks profile-specific structural rules (e.g. Gemini mixed XML & Markdown)
    """
    if not text:
        return []

    issues: list[LintIssue] = []

    # 1. Special tokens check
    for m in SPECIAL_TOKENS_RE.finditer(text):
        tok = m.group(1)
        issues.append(
            LintIssue(
                id="special-token",
                severity="warn",
                message=f"Model special token '{tok}' detected. Special tokens do not belong in a chat box and are a known prompt injection vector.",
                match=tok,
                fix_label=f"Remove {tok}",
                fix_replacement=text.replace(tok, ""),
            )
        )

    # 2. Prompt injection phrase check (Rule 3)
    for m in PROMPT_INJECTION_RE.finditer(text):
        phrase = m.group(1)
        issues.append(
            LintIssue(
                id="injection-warning",
                severity="warn",
                message=f"Potential instruction-redirect phrase detected: '{phrase}'.",
                match=phrase,
            )
        )

    # 3. Unfilled placeholders
    unfilled: list[str] = []
    for m in BRACKET_VAR_RE.finditer(text):
        tok = f"[{m.group(1)}]"
        if tok not in unfilled:
            unfilled.append(tok)
    for m in BRACE_VAR_RE.finditer(text):
        tok = m.group(0)
        if tok not in unfilled:
            unfilled.append(tok)
    if unfilled:
        joined = ", ".join(unfilled[:5])
        issues.append(
            LintIssue(
                id="unfilled-placeholders",
                severity="warn",
                message=f"Unfilled placeholder variables remaining in text: {joined}",
                match=unfilled[0],
                fix_label="Use Fill and Copy",
            )
        )

    # 4. Writing rules (no em dashes or en dashes)
    if enforce_writing_rules:
        if "—" in text or "–" in text:
            fixed = text.replace(" — ", ", ").replace("—", ", ").replace(" – ", "-").replace("–", "-")
            issues.append(
                LintIssue(
                    id="writing-rule-dashes",
                    severity="info",
                    message="Writing standard: Em dashes (—) or en dashes (–) found. Replace with commas or periods.",
                    match="—" if "—" in text else "–",
                    fix_label="Replace dashes with commas",
                    fix_replacement=fixed,
                )
            )

    # 5. Profile-specific rules
    profile = get_profile_by_id(profile_id)
    if profile:
        has_xml = bool(XML_SECTION_TAG_RE.search(text))
        has_md = bool(MD_HEADING_RE.search(text))
        for rule in profile.get("rules", []):
            ctype = rule.get("check_type")
            if ctype == "no_mixed_xml_markdown" and has_xml and has_md:
                issues.append(
                    LintIssue(
                        id=rule["id"],
                        severity=rule["severity"],
                        message=rule["message"],
                        source=rule["source"],
                        fix_label="Render strictly with Gemini XML profile",
                    )
                )
            elif ctype == "require_xml_tags" and not has_xml:
                issues.append(
                    LintIssue(
                        id=rule["id"],
                        severity=rule["severity"],
                        message=rule["message"],
                        source=rule["source"],
                        fix_label="Format with Claude XML tags",
                    )
                )
            elif ctype == "require_markdown_headings" and not has_md:
                issues.append(
                    LintIssue(
                        id=rule["id"],
                        severity=rule["severity"],
                        message=rule["message"],
                        source=rule["source"],
                        fix_label="Format with ChatGPT Markdown headings",
                    )
                )

    return issues
