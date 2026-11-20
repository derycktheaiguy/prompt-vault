import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
import jsonschema
import yaml
from sqlalchemy.orm import Session
from app.config import settings
from app.models import ModelProfileCache


SECTION_ORDER = ["Role", "Context", "Task", "Inputs", "Constraints", "Output"]


def get_profiles_dir() -> Path:
    return Path(settings.model_profiles_dir)


def load_profile_schema() -> dict[str, Any]:
    schema_path = get_profiles_dir() / "schema.json"
    return json.loads(schema_path.read_text(encoding="utf-8"))


def validate_profile_dict(data: dict[str, Any], schema: dict[str, Any] | None = None) -> None:
    if schema is None:
        schema = load_profile_schema()
    jsonschema.validate(instance=data, schema=schema)
    if not data.get("sources"):
        raise ValueError("Model profile must cite at least one official source")


def is_profile_stale(last_verified_str: str, max_days: int = 90) -> bool:
    try:
        verified_date = datetime.strptime(last_verified_str, "%Y-%m-%d").date()
        delta = (date.today() - verified_date).days
        return delta > max_days
    except Exception:
        return True


def load_all_profiles_from_disk() -> list[dict[str, Any]]:
    profiles_dir = get_profiles_dir()
    if not profiles_dir.exists():
        return []
    schema = load_profile_schema()
    profiles: list[dict[str, Any]] = []
    for yaml_path in sorted(profiles_dir.glob("*.yaml")):
        raw_bytes = yaml_path.read_bytes()
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
        content = yaml.safe_load(raw_bytes.decode("utf-8"))
        validate_profile_dict(content, schema)
        content["file_hash"] = file_hash
        content["needs_review"] = is_profile_stale(content["last_verified"])
        profiles.append(content)
    return profiles


def sync_profiles_to_db(db: Session) -> list[dict[str, Any]]:
    profiles = load_all_profiles_from_disk()
    for p in profiles:
        existing = db.query(ModelProfileCache).filter(ModelProfileCache.profile_id == p["id"]).first()
        if existing:
            existing.vendor = p["vendor"]
            existing.version = p["version"]
            existing.last_verified = p["last_verified"]
            existing.file_hash = p["file_hash"]
            existing.content = p
        else:
            db.add(
                ModelProfileCache(
                    profile_id=p["id"],
                    vendor=p["vendor"],
                    version=p["version"],
                    last_verified=p["last_verified"],
                    file_hash=p["file_hash"],
                    content=p,
                )
            )
    db.commit()
    return profiles


def get_profile_by_id(profile_id: str) -> dict[str, Any] | None:
    if not profile_id or profile_id.lower() == "generic":
        return None
    for p in load_all_profiles_from_disk():
        if p["id"].lower() == profile_id.lower():
            return p
    return None


def heuristic_split_into_sections(body: str) -> dict[str, str]:
    """
    Deterministically parses an unstructured prompt into the 6 canonical sections
    (Role, Context, Task, Inputs, Constraints, Output) using headings, XML tags, or
    keyword paragraphs so it works offline without an LLM call, or prepares a baseline
    before Librarian review.
    """
    sections: dict[str, str] = {k: "" for k in SECTION_ORDER}
    if not body or not body.strip():
        return sections

    # Check if XML tags already exist
    xml_map = {
        "Role": ["role", "persona", "system"],
        "Context": ["context", "background"],
        "Task": ["task", "instructions", "objective", "goal"],
        "Inputs": ["inputs", "input_data", "input", "data"],
        "Constraints": ["constraints", "rules", "guidelines"],
        "Output": ["output", "output_format", "format"],
    }
    found_xml = False
    import re
    for sec_key, tags in xml_map.items():
        for t in tags:
            m = re.search(rf"<{t}>(.*?)</{t}>", body, re.DOTALL | re.IGNORECASE)
            if m:
                sections[sec_key] = m.group(1).strip()
                found_xml = True
                break
    if found_xml:
        return sections

    # Check Markdown headings
    heading_map = {
        "role": "Role",
        "persona": "Role",
        "context": "Context",
        "background": "Context",
        "task": "Task",
        "instructions": "Task",
        "objective": "Task",
        "goal": "Task",
        "input": "Inputs",
        "inputs": "Inputs",
        "data": "Inputs",
        "constraint": "Constraints",
        "constraints": "Constraints",
        "rules": "Constraints",
        "output": "Output",
        "output format": "Output",
        "format": "Output",
    }

    current_section = "Task"
    buffers: dict[str, list[str]] = {k: [] for k in SECTION_ORDER}
    matched_any_heading = False

    for line in body.splitlines():
        m = re.match(r"^\s*#{1,4}\s+(.+?)\s*$", line)
        if m:
            h_name = m.group(1).strip().lower().rstrip(":")
            mapped = None
            for k, v in heading_map.items():
                if k in h_name:
                    mapped = v
                    break
            if mapped:
                current_section = mapped
                matched_any_heading = True
                continue
        buffers[current_section].append(line)

    if matched_any_heading:
        return {k: "\n".join(v).strip() for k, v in buffers.items()}

    # Paragraph heuristic fallback
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body.strip()) if p.strip()]
    for p in paragraphs:
        lower = p.lower()
        if lower.startswith(("you are ", "act as ", "role:")) and not sections["Role"]:
            sections["Role"] = p
        elif lower.startswith(("context:", "background:")) and not sections["Context"]:
            sections["Context"] = p
        elif lower.startswith(("constraints:", "rules:", "do not ", "must ")) and not sections["Constraints"]:
            sections["Constraints"] = p
        elif lower.startswith(("output format:", "output:", "return ", "format:")) and not sections["Output"]:
            sections["Output"] = p
        elif lower.startswith(("input:", "inputs:", "here is the ")) and not sections["Inputs"]:
            sections["Inputs"] = p
        else:
            sections["Task"] = (sections["Task"] + "\n\n" + p).strip() if sections["Task"] else p

    return sections


def render_prompt_for_profile(
    body: str,
    sections: dict[str, Any] | None,
    profile_id: str = "generic",
    output_format: str = "plain",
) -> dict[str, Any]:
    """
    Renders a prompt for a target profile ('generic', 'claude', 'chatgpt', 'gemini').
    Uses template rendering over `sections` (instant, deterministic, works offline).
    Returns dict with `rendered_text`, `profile_id`, `settings_notes`, `needs_review`.
    """
    if not profile_id or profile_id.lower() == "generic":
        rendered = body
        if not rendered and sections:
            blocks = []
            for k in SECTION_ORDER:
                val = (sections.get(k) or "").strip()
                if val:
                    blocks.append(f"## {k}\n{val}")
            rendered = "\n\n".join(blocks)
        return {
            "rendered_text": rendered,
            "profile_id": "generic",
            "vendor": "Generic",
            "settings_notes": [],
            "needs_review": False,
        }

    profile = get_profile_by_id(profile_id)
    if not profile:
        raise ValueError(f"Unknown model profile: {profile_id}")

    effective_sections = sections if (sections and any(str(v).strip() for v in sections.values())) else heuristic_split_into_sections(body)
    sec_specs = profile["structure"]["sections"]
    blocks: list[str] = []

    for sec_name in SECTION_ORDER:
        content = (effective_sections.get(sec_name) or "").strip()
        if not content:
            continue
        spec = sec_specs.get(sec_name, {"format": "markdown", "tag_or_heading": f"## {sec_name}"})
        fmt = spec["format"]
        tag_or_heading = spec["tag_or_heading"]

        if fmt == "xml":
            blocks.append(f"<{tag_or_heading}>\n{content}\n</{tag_or_heading}>")
        else:
            heading = tag_or_heading if tag_or_heading.startswith("#") else f"# {tag_or_heading}"
            blocks.append(f"{heading}\n{content}")

    rendered_text = "\n\n".join(blocks) if blocks else body
    if output_format == "markdown":
        rendered_text = f"```markdown\n{rendered_text}\n```"

    return {
        "rendered_text": rendered_text,
        "profile_id": profile["id"],
        "vendor": profile["vendor"],
        "last_verified": profile["last_verified"],
        "needs_review": profile["needs_review"],
        "settings_notes": profile.get("settings_notes", []),
        "community_tips": profile.get("community_tips", []),
    }


def estimate_tokens_and_cost(text: str) -> list[dict[str, Any]]:
    """
    Section 6.11: Token and Cost Preview across all loaded frontier model profiles.
    Calculates token estimate (~4 chars / word-piece heuristic labeled 'Estimate')
    and computes cost from each profile's `pricing` block with `last_verified` date.
    Never hardcodes prices.
    """
    char_count = len(text or "")
    # Accurate BPE approximation: max(1, round(chars / 3.8))
    tokens_in = max(1, round(char_count / 3.8)) if char_count > 0 else 0
    estimated_tokens_out = 500  # Baseline preview output estimate

    estimates: list[dict[str, Any]] = []
    for profile in load_all_profiles_from_disk():
        pricing = profile.get("pricing")
        if not pricing:
            continue
        last_verified = pricing.get("last_verified", profile["last_verified"])
        for m in pricing.get("models", []):
            in_price = float(m["input_per_1m_usd"])
            out_price = float(m["output_per_1m_usd"])
            input_cost = (tokens_in / 1_000_000.0) * in_price
            output_cost = (estimated_tokens_out / 1_000_000.0) * out_price
            estimates.append(
                {
                    "profile_id": profile["id"],
                    "vendor": profile["vendor"],
                    "model": m["model"],
                    "tokens_in": tokens_in,
                    "token_count_method": "Estimate",
                    "estimated_tokens_out": estimated_tokens_out,
                    "input_cost_usd": round(input_cost, 6),
                    "estimated_total_cost_usd": round(input_cost + output_cost, 6),
                    "input_per_1m_usd": in_price,
                    "output_per_1m_usd": out_price,
                    "last_verified": last_verified,
                    "needs_review": is_profile_stale(last_verified),
                }
            )
    return estimates
