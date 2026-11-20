from typing import Any


CLARITY_WEIGHTS: dict[str, float] = {
    "Goal": 0.20,
    "Audience and user": 0.15,
    "Inputs": 0.15,
    "Output format": 0.15,
    "Constraints": 0.10,
    "Success criteria": 0.10,
    "Platform": 0.05,
    "Context": 0.10,
}


def compute_clarity_score(dimension_scores: dict[str, float | int]) -> dict[str, Any]:
    """
    Section 6.5 Clarity Engine (the 95% Rule):
    - Weighted score across the 8 rubric dimensions (0..100 each).
    - Must reach >= 95.0 weighted score AND no single dimension may be < 80
      before `is_ready` is True.
    """
    normalized: dict[str, float] = {}
    weighted_sum = 0.0

    for dim, weight in CLARITY_WEIGHTS.items():
        raw_val = float(dimension_scores.get(dim, 0.0) or 0.0)
        clamped = max(0.0, min(100.0, raw_val))
        normalized[dim] = round(clamped, 1)
        weighted_sum += clamped * weight

    weighted_score = round(weighted_sum, 1)
    weakest_dim = min(normalized.items(), key=lambda kv: kv[1])[0]
    min_dim_score = normalized[weakest_dim]
    is_ready = (weighted_score >= 95.0) and (min_dim_score >= 80.0)

    return {
        "weighted_score": weighted_score,
        "dimensions": normalized,
        "weakest_dimension": weakest_dim,
        "min_dimension_score": min_dim_score,
        "is_ready": is_ready,
        "label": "Clarity estimate",
    }


def score_structured_form(form_data: dict[str, Any]) -> dict[str, Any]:
    """
    Evaluates the 8-field Quick Form Builder (from Pasted image.png):
    - task ("WHAT SHOULD THE AI DO? (required)")
    - role ("ROLE (who it should act as)")
    - audience ("AUDIENCE (who reads the result)")
    - context ("CONTEXT (what it needs to know: facts, background, your draft)")
    - output_format ("OUTPUT FORMAT")
    - tone ("TONE")
    - length ("LENGTH")
    - example ("EXAMPLE (optional: a sample of what good looks like)")
    - rules ("RULES (one per line: must do / must avoid)")
    - platform (optional target platform)
    """
    task = str(form_data.get("task") or "").strip()
    role = str(form_data.get("role") or "").strip()
    audience = str(form_data.get("audience") or "").strip()
    context = str(form_data.get("context") or "").strip()
    output_format = str(form_data.get("output_format") or "Let the model decide").strip()
    tone = str(form_data.get("tone") or "Neutral").strip()
    length = str(form_data.get("length") or "Any").strip()
    example = str(form_data.get("example") or "").strip()
    rules = str(form_data.get("rules") or "").strip()
    platform = str(form_data.get("platform") or "any").strip()

    dim_scores: dict[str, float] = {
        "Goal": 96.0 if len(task) >= 20 else (80.0 if len(task) >= 8 else 30.0),
        "Audience and user": 95.0 if (audience and role) else (85.0 if (audience or role) else 55.0),
        "Inputs": 95.0 if (context or "[" in task or "{{" in task) else 82.0,
        "Output format": 96.0 if (output_format != "Let the model decide" or length != "Any") else 84.0,
        "Constraints": 96.0 if (rules or tone != "Neutral") else 82.0,
        "Success criteria": 95.0 if (example or rules) else 82.0,
        "Platform": 95.0 if platform else 85.0,
        "Context": 96.0 if len(context) >= 15 else (84.0 if role else 65.0),
    }
    return compute_clarity_score(dim_scores)


def build_prompt_from_structured_form(form_data: dict[str, Any]) -> dict[str, Any]:
    """
    Builds a production-grade structured prompt with all 6 canonical sections
    (Role, Context, Task, Inputs, Constraints, Output) plus 2 variations
    (Shorter, More Detailed) from the Quick Form Builder fields.
    Adheres to Section 7 Writing Standards (no em dashes or en dashes).
    """
    task = str(form_data.get("task") or "").strip()
    if not task:
        raise ValueError("'What should the AI do?' is required.")

    role = str(form_data.get("role") or "an expert specialist in this domain").strip()
    audience = str(form_data.get("audience") or "").strip()
    context = str(form_data.get("context") or "").strip()
    output_format = str(form_data.get("output_format") or "Let the model decide").strip()
    tone = str(form_data.get("tone") or "Neutral").strip()
    length = str(form_data.get("length") or "Any").strip()
    example = str(form_data.get("example") or "").strip()
    rules_raw = str(form_data.get("rules") or "").strip()

    role_section = f"Act as {role}."
    if audience:
        role_section += f" You are writing for {audience}."

    context_section = context if context else "Use the provided inputs and domain best practices."

    task_section = task

    inputs_section = "[INPUT_DATA]" if not ("[" in task or "{{" in task or context) else "Refer to the context and placeholders provided."

    constraint_lines: list[str] = [
        f"Tone: {tone}.",
        "Use active voice, varied sentence length, and plain language.",
        "Do not use em dashes or en dashes. Use periods and commas instead.",
    ]
    if length and length != "Any":
        constraint_lines.append(f"Target length: {length}.")
    if rules_raw:
        for line in rules_raw.splitlines():
            cleaned = line.strip().lstrip("-*•").strip()
            if cleaned:
                constraint_lines.append(cleaned if cleaned.endswith(".") else f"{cleaned}.")
    constraints_section = "\n".join(f"- {c}" for c in constraint_lines)

    output_lines: list[str] = []
    if output_format and output_format != "Let the model decide":
        output_lines.append(f"Format the response as: {output_format}.")
    else:
        output_lines.append("Provide a clear, well-structured response tailored to the task.")
    if example:
        output_lines.append(f"\nStyle / Output Example:\n{example}")
    output_section = "\n".join(output_lines)

    sections = {
        "Role": role_section,
        "Context": context_section,
        "Task": task_section,
        "Inputs": inputs_section,
        "Constraints": constraints_section,
        "Output": output_section,
    }

    body_blocks = [
        f"## Role\n{role_section}",
        f"## Context\n{context_section}",
        f"## Task\n{task_section}",
        f"## Inputs\n{inputs_section}",
        f"## Constraints\n{constraints_section}",
        f"## Output Format\n{output_section}",
    ]
    full_body = "\n\n".join(body_blocks)

    shorter_variation = (
        f"Act as {role}. {task}\n"
        + (f"Audience: {audience}.\n" if audience else "")
        + (f"Context: {context}\n" if context else "")
        + f"Tone: {tone}. "
        + (f"Length: {length}. " if length != "Any" else "")
        + (f"Format: {output_format}.\n" if output_format != "Let the model decide" else "\n")
        + (f"Rules:\n{constraints_section}" if rules_raw else "")
    ).strip()

    detailed_variation = (
        full_body
        + "\n\n## Verification Checklist\n"
        "- Verify every constraint above is satisfied before finalizing the output.\n"
        "- Confirm no facts, statistics, or citations were invented.\n"
        "- Confirm the tone and formatting match the target audience."
    )

    clarity = score_structured_form(form_data)
    title_words = task.split()[:7]
    suggested_title = " ".join(title_words).rstrip(".,;:")

    return {
        "title": suggested_title or "Structured Built Prompt",
        "summary": f"Prompt acting as {role} to {task[:100].lower()}",
        "body": full_body,
        "sections": sections,
        "variations": {
            "shorter": shorter_variation,
            "detailed": detailed_variation,
        },
        "clarity": clarity,
    }
