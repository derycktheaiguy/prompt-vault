import re
from typing import Any


# Matches [BRACKETED FIELDS] (uppercase/spaces/underscores/hyphens, 2..64 chars, avoiding markdown links [text](url))
BRACKET_VAR_RE = re.compile(r"\[([A-Z][A-Z0-9 _/-]{1,62})\](?!\()")
# Matches {{double_braces}}
BRACE_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_ -]{1,64})\s*\}\}")


def normalize_variable_name(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]+", "_", raw.strip()).strip("_").lower()


def extract_variables(text: str, sections: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """
    Extracts all unique variables from [BRACKETED FIELDS] and {{double_braces}}
    across both body text and structured sections.
    """
    combined = text or ""
    if sections:
        for val in sections.values():
            if isinstance(val, str):
                combined += "\n" + val

    seen: dict[str, dict[str, Any]] = {}

    for match in BRACKET_VAR_RE.finditer(combined):
        raw_token = match.group(1).strip()
        norm = normalize_variable_name(raw_token)
        if not norm or norm in seen:
            continue
        seen[norm] = {
            "name": norm,
            "label": raw_token,
            "raw_token": f"[{raw_token}]",
            "syntax_style": "bracket",
            "default_value": "",
            "type": "textarea" if any(w in norm for w in ("text", "notes", "context", "transcript", "data", "body")) else "text",
            "required": True,
        }

    for match in BRACE_VAR_RE.finditer(combined):
        raw_token = match.group(1).strip()
        norm = normalize_variable_name(raw_token)
        if not norm or norm in seen:
            continue
        seen[norm] = {
            "name": norm,
            "label": raw_token,
            "raw_token": "{{" + raw_token + "}}",
            "syntax_style": "brace",
            "default_value": "",
            "type": "textarea" if any(w in norm for w in ("text", "notes", "context", "transcript", "data", "body")) else "text",
            "required": True,
        }

    return list(seen.values())


def fill_variables(text: str, values: dict[str, str]) -> str:
    """
    Replaces both [BRACKETED FIELDS] and {{double_braces}} with provided values.
    Matches either by exact label, raw_token, or normalized variable name.
    """
    if not text or not values:
        return text

    norm_lookup: dict[str, str] = {}
    for k, v in values.items():
        if v is not None and str(v) != "":
            norm_lookup[normalize_variable_name(k)] = str(v)
            norm_lookup[k.strip()] = str(v)

    def replace_bracket(m: re.Match[str]) -> str:
        raw = m.group(1).strip()
        norm = normalize_variable_name(raw)
        if raw in norm_lookup:
            return norm_lookup[raw]
        if norm in norm_lookup:
            return norm_lookup[norm]
        return m.group(0)

    def replace_brace(m: re.Match[str]) -> str:
        raw = m.group(1).strip()
        norm = normalize_variable_name(raw)
        if raw in norm_lookup:
            return norm_lookup[raw]
        if norm in norm_lookup:
            return norm_lookup[norm]
        return m.group(0)

    out = BRACKET_VAR_RE.sub(replace_bracket, text)
    out = BRACE_VAR_RE.sub(replace_brace, out)
    return out
