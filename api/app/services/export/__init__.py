import csv
import io
import json
import zipfile
from typing import Any
from sqlalchemy.orm import Session
from app.models import Category, Chain, ChainStep, Favorite, Prompt, PromptTag, Tag, VariablePreset
from app.services.profiles import render_prompt_for_profile
from app.services.scrubber import apply_scrubber_decisions, scan_text


def select_prompts_for_export(
    db: Session,
    user_id: str,
    selection: dict[str, Any],
) -> list[Prompt]:
    """
    Resolves the Export Picker selection criteria:
    - mode: 'all' | 'categories' | 'tags' | 'favorites' | 'chain' | 'ids'
    - ids: list of prompt IDs, category IDs, tag IDs, or chain_id
    """
    mode = selection.get("mode", "all")
    query = db.query(Prompt).filter(Prompt.status != "trash")

    if mode == "ids":
        prompt_ids = selection.get("prompt_ids", [])
        if not prompt_ids:
            return []
        return query.filter(Prompt.id.in_(prompt_ids)).order_by(Prompt.title.asc()).all()

    if mode == "categories":
        cat_ids = selection.get("category_ids", [])
        return query.filter(Prompt.category_id.in_(cat_ids)).order_by(Prompt.title.asc()).all()

    if mode == "tags":
        tag_ids = selection.get("tag_ids", [])
        pt_rows = db.query(PromptTag.prompt_id).filter(PromptTag.tag_id.in_(tag_ids)).all()
        p_ids = [r[0] for r in pt_rows]
        return query.filter(Prompt.id.in_(p_ids)).order_by(Prompt.title.asc()).all()

    if mode == "favorites":
        fav_rows = (
            db.query(Favorite)
            .filter(Favorite.user_id == user_id)
            .order_by(Favorite.sort_order.asc())
            .all()
        )
        p_ids = [f.prompt_id for f in fav_rows]
        prompts_by_id = {p.id: p for p in query.filter(Prompt.id.in_(p_ids)).all()}
        return [prompts_by_id[pid] for pid in p_ids if pid in prompts_by_id]

    if mode == "chain":
        chain_id = selection.get("chain_id")
        steps = (
            db.query(ChainStep)
            .filter(ChainStep.chain_id == chain_id)
            .order_by(ChainStep.step_number.asc())
            .all()
        )
        prompts_by_id = {p.id: p for p in query.filter(Prompt.id.in_([s.prompt_id for s in steps])).all()}
        return [prompts_by_id[s.prompt_id] for s in steps if s.prompt_id in prompts_by_id]

    return query.order_by(Prompt.title.asc()).all()


def generate_export_payload(
    db: Session,
    user_id: str,
    selection: dict[str, Any],
    export_format: str,
    options: dict[str, Any],
) -> tuple[bytes, str, str]:
    """
    Section 6.3a Export Picker:
    Formats:
    - 'json': full fidelity and re-importable into any Prompt Vault install
    - 'markdown_zip': one .md file per prompt, with folders matching categories
    - 'markdown_single': all selected prompts in order, each in its own code block, separated by divider lines
    - 'csv': title, category, tags, and body, for spreadsheets
    Safety:
    - Never exports API keys or provider settings.
    - Runs the Secret Scrubber on every prompt body before export.
    Returns (file_bytes, content_type, filename).
    """
    prompts = select_prompts_for_export(db, user_id, selection)
    categories = {c.id: c.name for c in db.query(Category).all()}
    tags_by_id = {t.id: t.name for t in db.query(Tag).all()}

    include_versions = bool(options.get("include_versions", True))
    include_variables = bool(options.get("include_variables", True))
    include_presets = bool(options.get("include_presets", False))
    include_ratings = bool(options.get("include_ratings", True))
    target_profile = str(options.get("profile_id", "generic") or "generic")
    scrubber_action = str(options.get("scrubber_action", "mask") or "mask")

    serialized_prompts: list[dict[str, Any]] = []
    for p in prompts:
        pt_rows = db.query(PromptTag).filter(PromptTag.prompt_id == p.id).all()
        p_tags = [tags_by_id[pt.tag_id] for pt in pt_rows if pt.tag_id in tags_by_id]
        cat_name = categories.get(p.category_id, "Uncategorized")

        rendered = render_prompt_for_profile(
            body=p.body,
            sections=p.sections,
            profile_id=target_profile,
        )
        raw_text = rendered["rendered_text"]
        findings = scan_text(raw_text)
        scrubbed_body = apply_scrubber_decisions(
            raw_text,
            decisions={"default": scrubber_action},
            findings=findings,
        )

        scrubbed_sections = p.sections
        if isinstance(p.sections, dict):
            scrubbed_sections = {
                k: apply_scrubber_decisions(str(v), {"default": scrubber_action})
                for k, v in p.sections.items()
            }

        item: dict[str, Any] = {
            "id": p.id,
            "title": p.title,
            "summary": p.summary,
            "category": cat_name,
            "tags": p_tags,
            "body": scrubbed_body,
            "sections": scrubbed_sections,
            "status": p.status,
            "works_best_on": p.works_best_on,
            "source": p.source,
            "source_url": p.source_url,
            "rendered_for_profile": target_profile,
        }
        if include_ratings:
            item["rating"] = p.rating
            item["is_pinned"] = p.is_pinned
        if include_variables:
            item["variables"] = [
                {
                    "name": v.name,
                    "label": v.label,
                    "default_value": v.default_value,
                    "type": v.type,
                    "required": v.required,
                }
                for v in p.variables
            ]
        if include_versions:
            item["versions"] = [
                {
                    "version_number": ver.version_number,
                    "body": apply_scrubber_decisions(ver.body, {"default": scrubber_action}),
                    "change_note": ver.change_note,
                    "created_by": ver.created_by,
                }
                for ver in p.versions
            ]
        serialized_prompts.append(item)

    if export_format == "json":
        payload: dict[str, Any] = {
            "schema_version": "1.0",
            "app": "Prompt Vault",
            "profile_rendered": target_profile,
            "prompt_count": len(serialized_prompts),
            "prompts": serialized_prompts,
        }
        if include_presets:
            presets = db.query(VariablePreset).all()
            payload["variable_presets"] = [
                {"name": pr.name, "description": pr.description, "values": pr.values}
                for pr in presets
            ]
        if selection.get("mode") == "chain" and selection.get("chain_id"):
            ch = db.query(Chain).filter(Chain.id == selection["chain_id"]).first()
            if ch:
                payload["chain"] = {
                    "name": ch.name,
                    "description": ch.description,
                    "steps": [
                        {
                            "step_number": st.step_number,
                            "prompt_id": st.prompt_id,
                            "handoff_note": st.handoff_note,
                        }
                        for st in ch.steps
                    ],
                }
        return (
            json.dumps(payload, indent=2).encode("utf-8"),
            "application/json",
            "prompt-vault-export.json",
        )

    if export_format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["title", "category", "tags", "works_best_on", "rating", "summary", "body"])
        for item in serialized_prompts:
            writer.writerow([
                item["title"],
                item["category"],
                ", ".join(item["tags"]),
                item["works_best_on"],
                item.get("rating", 0),
                item.get("summary") or "",
                item["body"],
            ])
        return (
            buf.getvalue().encode("utf-8"),
            "text/csv",
            "prompt-vault-export.csv",
        )

    if export_format == "markdown_single":
        blocks: list[str] = ["# Prompt Vault Export\n"]
        for item in serialized_prompts:
            tags_str = ", ".join(item["tags"]) if item["tags"] else "none"
            block = (
                f"## {item['title']}\n"
                f"**Category:** {item['category']} | **Tags:** {tags_str} | **Profile:** {target_profile}\n\n"
                f"```markdown\n{item['body']}\n```"
            )
            blocks.append(block)
        joined = "\n\n---\n\n".join(blocks)
        return (
            joined.encode("utf-8"),
            "text/markdown",
            "prompt-vault-export.md",
        )

    if export_format == "markdown_zip":
        mem_zip = io.BytesIO()
        with zipfile.ZipFile(mem_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, item in enumerate(serialized_prompts, start=1):
                safe_cat = "".join(c if c.isalnum() or c in " -_" else "_" for c in item["category"]).strip() or "General"
                safe_title = "".join(c if c.isalnum() or c in " -_" else "_" for c in item["title"]).strip() or f"prompt_{idx}"
                tags_str = ", ".join(item["tags"])
                md_content = (
                    f"---\n"
                    f"title: \"{item['title']}\"\n"
                    f"category: \"{item['category']}\"\n"
                    f"tags: [{tags_str}]\n"
                    f"works_best_on: \"{item['works_best_on']}\"\n"
                    f"---\n\n"
                    f"{item['body']}\n"
                )
                zf.writestr(f"{safe_cat}/{safe_title}.md", md_content)
        return (
            mem_zip.getvalue(),
            "application/zip",
            "prompt-vault-export.zip",
        )

    raise ValueError(f"Unsupported export format: {export_format}")
