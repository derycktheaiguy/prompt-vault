import csv
import io
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (
    Category,
    Chain,
    ChainStep,
    Favorite,
    Prompt,
    PromptTag,
    PromptVersion,
    Tag,
    UsageEvent,
    User,
    Variable,
    VariablePreset,
)
from app.security.deps import get_current_user, log_audit, require_editor
from app.security.ratelimit import limit_agent_calls
from app.services.export import generate_export_payload
from app.services.librarian import (
    auto_file_prompt,
    cosine_similarity,
    deterministic_text_embedding,
    find_duplicates,
)
from app.services.linter import lint_prompt
from app.services.profiles import (
    estimate_tokens_and_cost,
    heuristic_split_into_sections,
    render_prompt_for_profile,
)
from app.services.scrubber import apply_scrubber_decisions, scan_text
from app.services.variables import extract_variables, fill_variables


router = APIRouter(prefix="/api", tags=["prompts"])


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    parent_id: Optional[str] = None
    sort_order: int = 0
    icon: str = "folder"
    color: str = "#d97706"


class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    parent_id: Optional[str] = None
    sort_order: Optional[int] = None
    icon: Optional[str] = None
    color: Optional[str] = None


class PromptCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    body: str = Field(..., min_length=1)
    sections: Optional[dict[str, str]] = None
    summary: Optional[str] = None
    category_id: Optional[str] = None
    status: str = Field("active", pattern="^(inbox|active|archived|trash)$")
    source: Optional[str] = None
    source_url: Optional[str] = None
    works_best_on: str = "any"
    rating: int = Field(0, ge=0, le=5)
    is_pinned: bool = False
    tags: list[str] = Field(default_factory=list)
    change_note: Optional[str] = "Initial creation"


class PromptUpdate(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    sections: Optional[dict[str, str]] = None
    summary: Optional[str] = None
    category_id: Optional[str] = None
    status: Optional[str] = None
    source: Optional[str] = None
    source_url: Optional[str] = None
    works_best_on: Optional[str] = None
    rating: Optional[int] = Field(None, ge=0, le=5)
    is_pinned: Optional[bool] = None
    tags: Optional[list[str]] = None
    change_note: Optional[str] = "Updated prompt"


class CopyRequest(BaseModel):
    profile_id: str = "generic"  # generic, claude, chatgpt, gemini
    format: str = "plain"  # plain, markdown
    variable_values: dict[str, str] = Field(default_factory=dict)
    scrubber_decisions: dict[str, str] = Field(default_factory=dict)


class FavoriteSetRequest(BaseModel):
    shortcut_slot: Optional[int] = Field(None, ge=1, le=9)
    sort_order: Optional[int] = None


class PresetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: Optional[str] = None
    values: dict[str, str]


class ChainStepSpec(BaseModel):
    prompt_id: str
    step_number: int
    handoff_note: Optional[str] = None


class ChainCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    category_id: Optional[str] = None
    steps: list[ChainStepSpec]


class QuickCaptureRequest(BaseModel):
    text: str = Field(..., min_length=1)
    title: Optional[str] = None
    source: Optional[str] = "Quick Capture"
    source_url: Optional[str] = None
    run_auto_file: bool = True


class BulkImportRequest(BaseModel):
    filename: str
    content: str
    category_mapping: dict[str, str] = Field(default_factory=dict)
    scrubber_action: str = "mask"  # mask, remove, keep


class ExportRequest(BaseModel):
    selection: dict[str, Any] = Field(default_factory=lambda: {"mode": "all"})
    format: str = Field("json", pattern="^(json|markdown_zip|markdown_single|csv)$")
    options: dict[str, Any] = Field(default_factory=dict)


def _sync_prompt_tags_and_vars(db: Session, prompt: Prompt, tag_names: list[str] | None, owner_id: str) -> None:
    if tag_names is not None:
        db.query(PromptTag).filter(PromptTag.prompt_id == prompt.id).delete()
        for raw_t in tag_names:
            t_clean = raw_t.strip().lower()
            if not t_clean:
                continue
            tag = db.query(Tag).filter(Tag.name == t_clean).first()
            if not tag:
                tag = Tag(owner_id=owner_id, name=t_clean, color="#0d9488")
                db.add(tag)
                db.flush()
            db.add(PromptTag(owner_id=owner_id, prompt_id=prompt.id, tag_id=tag.id))

    # Refresh detected variables
    db.query(Variable).filter(Variable.prompt_id == prompt.id).delete()
    for v in extract_variables(prompt.body, prompt.sections):
        db.add(
            Variable(
                owner_id=owner_id,
                prompt_id=prompt.id,
                name=v["name"],
                label=v["label"],
                default_value=v["default_value"],
                type=v["type"],
                required=v["required"],
                syntax_style=v["syntax_style"],
            )
        )


def _serialize_prompt(
    db: Session,
    prompt: Prompt,
    user_id: str,
    categories_map: dict[str, str] | None = None,
    include_details: bool = False,
) -> dict[str, Any]:
    if categories_map is None:
        categories_map = {c.id: c.name for c in db.query(Category).all()}
    pt_rows = db.query(PromptTag).filter(PromptTag.prompt_id == prompt.id).all()
    tag_ids = [pt.tag_id for pt in pt_rows]
    tags = [t.name for t in db.query(Tag).filter(Tag.id.in_(tag_ids)).all()] if tag_ids else []
    fav = db.query(Favorite).filter(Favorite.user_id == user_id, Favorite.prompt_id == prompt.id).first()

    data: dict[str, Any] = {
        "id": prompt.id,
        "title": prompt.title,
        "body": prompt.body,
        "sections": prompt.sections,
        "summary": prompt.summary,
        "category_id": prompt.category_id,
        "category_name": categories_map.get(prompt.category_id, "Uncategorized") if prompt.category_id else "Uncategorized",
        "status": prompt.status,
        "source": prompt.source,
        "source_url": prompt.source_url,
        "works_best_on": prompt.works_best_on,
        "works_best_tested_at": prompt.works_best_tested_at.isoformat() if prompt.works_best_tested_at else None,
        "rating": prompt.rating,
        "is_pinned": prompt.is_pinned,
        "is_favorite": fav is not None,
        "shortcut_slot": fav.shortcut_slot if fav else None,
        "copy_count": prompt.copy_count,
        "last_copied_at": prompt.last_copied_at.isoformat() if prompt.last_copied_at else None,
        "tags": tags,
        "variables": [
            {
                "id": v.id,
                "name": v.name,
                "label": v.label,
                "default_value": v.default_value,
                "type": v.type,
                "required": v.required,
                "syntax_style": v.syntax_style,
            }
            for v in prompt.variables
        ],
        "filing_suggestion": prompt.filing_suggestion,
        "created_at": prompt.created_at.isoformat(),
        "updated_at": prompt.updated_at.isoformat(),
    }
    if include_details:
        data["versions"] = [
            {
                "id": ver.id,
                "version_number": ver.version_number,
                "body": ver.body,
                "sections": ver.sections,
                "change_note": ver.change_note,
                "created_by": ver.created_by,
                "created_at": ver.created_at.isoformat(),
            }
            for ver in sorted(prompt.versions, key=lambda x: x.version_number, reverse=True)
        ]
        data["cost_preview"] = estimate_tokens_and_cost(prompt.body)
    return data


# -------------------- Categories & Tags --------------------

@router.get("/categories")
def list_categories(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    cats = db.query(Category).order_by(Category.sort_order.asc(), Category.name.asc()).all()
    counts: dict[str, int] = {}
    for p in db.query(Prompt.category_id, Prompt.status).filter(Prompt.status != "trash").all():
        if p.category_id:
            counts[p.category_id] = counts.get(p.category_id, 0) + 1
    return [
        {
            "id": c.id,
            "name": c.name,
            "slug": c.slug,
            "parent_id": c.parent_id,
            "sort_order": c.sort_order,
            "icon": c.icon,
            "color": c.color,
            "is_system": c.is_system,
            "prompt_count": counts.get(c.id, 0),
        }
        for c in cats
    ]


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    base_slug = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-") or "category"
    slug = base_slug
    counter = 1
    while db.query(Category).filter(Category.slug == slug).first():
        slug = f"{base_slug}-{counter}"
        counter += 1
    cat = Category(
        owner_id=user.id,
        name=payload.name.strip(),
        slug=slug,
        parent_id=payload.parent_id,
        sort_order=payload.sort_order,
        icon=payload.icon,
        color=payload.color,
    )
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return {
        "id": cat.id,
        "name": cat.name,
        "slug": cat.slug,
        "parent_id": cat.parent_id,
        "sort_order": cat.sort_order,
        "icon": cat.icon,
        "color": cat.color,
    }


@router.patch("/categories/{category_id}")
def update_category(
    category_id: str,
    payload: CategoryUpdate,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cat = db.query(Category).filter(Category.id == category_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")
    if payload.name is not None:
        cat.name = payload.name.strip()
    if payload.parent_id is not None:
        cat.parent_id = payload.parent_id if payload.parent_id != "" else None
    if payload.sort_order is not None:
        cat.sort_order = payload.sort_order
    if payload.icon is not None:
        cat.icon = payload.icon
    if payload.color is not None:
        cat.color = payload.color
    db.commit()
    db.refresh(cat)
    return {
        "id": cat.id,
        "name": cat.name,
        "slug": cat.slug,
        "parent_id": cat.parent_id,
        "sort_order": cat.sort_order,
        "icon": cat.icon,
        "color": cat.color,
    }


@router.get("/tags")
def list_tags(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    tags = db.query(Tag).order_by(Tag.name.asc()).all()
    return [{"id": t.id, "name": t.name, "color": t.color} for t in tags]


# -------------------- Prompts CRUD, Search & Versioning --------------------

@router.get("/prompts")
def list_prompts(
    q: Optional[str] = None,
    semantic: bool = False,
    category_id: Optional[str] = None,
    tag: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    works_best_on: Optional[str] = None,
    min_rating: Optional[int] = None,
    favorites_only: bool = False,
    view: Optional[str] = None,  # most_used, recent, trash, inbox
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(Prompt)

    if view == "trash" or status_filter == "trash":
        # Purge trash older than 30 days
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        for old_p in db.query(Prompt).filter(Prompt.status == "trash", Prompt.deleted_at < cutoff).all():
            db.delete(old_p)
        db.commit()
        query = query.filter(Prompt.status == "trash")
    elif view == "inbox" or status_filter == "inbox":
        query = query.filter(Prompt.status == "inbox")
    elif status_filter:
        query = query.filter(Prompt.status == status_filter)
    else:
        query = query.filter(Prompt.status != "trash")

    if category_id:
        query = query.filter(Prompt.category_id == category_id)
    if works_best_on:
        query = query.filter(Prompt.works_best_on == works_best_on)
    if min_rating is not None:
        query = query.filter(Prompt.rating >= min_rating)
    if tag:
        t_obj = db.query(Tag).filter(Tag.name == tag.lower()).first()
        if not t_obj:
            return []
        p_ids = [r[0] for r in db.query(PromptTag.prompt_id).filter(PromptTag.tag_id == t_obj.id).all()]
        query = query.filter(Prompt.id.in_(p_ids))
    if favorites_only:
        f_ids = [r[0] for r in db.query(Favorite.prompt_id).filter(Favorite.user_id == user.id).all()]
        query = query.filter(Prompt.id.in_(f_ids))

    if q and not semantic:
        pattern = f"%{q.strip()}%"
        # Search across title, body, summary, and tag names
        matching_tag_ids = [t.id for t in db.query(Tag).filter(Tag.name.ilike(pattern)).all()]
        tagged_prompt_ids = (
            [r[0] for r in db.query(PromptTag.prompt_id).filter(PromptTag.tag_id.in_(matching_tag_ids)).all()]
            if matching_tag_ids
            else []
        )
        conditions = [
            Prompt.title.ilike(pattern),
            Prompt.body.ilike(pattern),
            Prompt.summary.ilike(pattern),
        ]
        if tagged_prompt_ids:
            conditions.append(Prompt.id.in_(tagged_prompt_ids))
        query = query.filter(or_(*conditions))

    if view == "most_used":
        prompts = query.order_by(Prompt.copy_count.desc(), Prompt.updated_at.desc()).all()
    elif view == "recent":
        prompts = query.order_by(Prompt.last_copied_at.desc().nullslast(), Prompt.updated_at.desc()).all()
    else:
        prompts = query.order_by(Prompt.is_pinned.desc(), Prompt.updated_at.desc()).all()

    if q and semantic:
        q_vec = deterministic_text_embedding(q)
        scored = []
        for p in prompts:
            p_vec = p.embedding or deterministic_text_embedding(p.body)
            sim = cosine_similarity(q_vec, p_vec)
            if sim > 0.05 or q.lower() in p.title.lower() or q.lower() in p.body.lower():
                scored.append((sim, p))
        scored.sort(key=lambda x: x[0], reverse=True)
        prompts = [p for _, p in scored]

    categories_map = {c.id: c.name for c in db.query(Category).all()}
    return [_serialize_prompt(db, p, user.id, categories_map) for p in prompts]


@router.post("/prompts", status_code=status.HTTP_201_CREATED)
def create_prompt(
    payload: PromptCreate,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    secs = payload.sections if payload.sections else heuristic_split_into_sections(payload.body)
    emb = deterministic_text_embedding(payload.body)

    category_id = payload.category_id
    if payload.status == "inbox" and not category_id:
        inbox_cat = db.query(Category).filter(Category.slug == "inbox").first()
        if inbox_cat:
            category_id = inbox_cat.id

    prompt = Prompt(
        owner_id=user.id,
        title=payload.title.strip(),
        body=payload.body,
        sections=secs,
        summary=payload.summary,
        category_id=category_id,
        status=payload.status,
        source=payload.source,
        source_url=payload.source_url,
        works_best_on=payload.works_best_on,
        rating=payload.rating,
        is_pinned=payload.is_pinned,
        embedding=emb,
        embedding_dim=len(emb),
        embedding_model="local-ngram-64",
    )
    db.add(prompt)
    db.flush()

    db.add(
        PromptVersion(
            owner_id=user.id,
            prompt_id=prompt.id,
            version_number=1,
            body=prompt.body,
            sections=secs,
            change_note=payload.change_note or "Initial creation",
            created_by="user",
        )
    )
    _sync_prompt_tags_and_vars(db, prompt, payload.tags, user.id)
    db.commit()
    db.refresh(prompt)
    return _serialize_prompt(db, prompt, user.id, include_details=True)


@router.get("/prompts/{prompt_id}")
def get_prompt(
    prompt_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    db.add(UsageEvent(owner_id=user.id, prompt_id=prompt.id, event_type="view"))
    db.commit()
    return _serialize_prompt(db, prompt, user.id, include_details=True)


@router.patch("/prompts/{prompt_id}")
def update_prompt(
    prompt_id: str,
    payload: PromptUpdate,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")

    body_changed = False
    if payload.title is not None:
        prompt.title = payload.title.strip()
    if payload.body is not None and payload.body != prompt.body:
        prompt.body = payload.body
        prompt.embedding = deterministic_text_embedding(payload.body)
        prompt.embedding_dim = len(prompt.embedding)
        body_changed = True
    if payload.sections is not None:
        prompt.sections = payload.sections
        body_changed = True
    elif body_changed:
        prompt.sections = heuristic_split_into_sections(prompt.body)
    if payload.summary is not None:
        prompt.summary = payload.summary
    if payload.category_id is not None:
        prompt.category_id = payload.category_id if payload.category_id != "" else None
    if payload.status is not None:
        prompt.status = payload.status
        if payload.status == "trash":
            prompt.deleted_at = datetime.now(timezone.utc)
        else:
            prompt.deleted_at = None
    if payload.source is not None:
        prompt.source = payload.source
    if payload.source_url is not None:
        prompt.source_url = payload.source_url
    if payload.works_best_on is not None:
        prompt.works_best_on = payload.works_best_on
    if payload.rating is not None:
        prompt.rating = payload.rating
    if payload.is_pinned is not None:
        prompt.is_pinned = payload.is_pinned

    if body_changed:
        latest_ver = max((v.version_number for v in prompt.versions), default=0)
        db.add(
            PromptVersion(
                owner_id=user.id,
                prompt_id=prompt.id,
                version_number=latest_ver + 1,
                body=prompt.body,
                sections=prompt.sections,
                change_note=payload.change_note or "Edited prompt",
                created_by="user",
            )
        )

    _sync_prompt_tags_and_vars(db, prompt, payload.tags, user.id)
    db.add(UsageEvent(owner_id=user.id, prompt_id=prompt.id, event_type="edit"))
    db.commit()
    db.refresh(prompt)
    return _serialize_prompt(db, prompt, user.id, include_details=True)


@router.delete("/prompts/{prompt_id}")
def delete_prompt(
    prompt_id: str,
    permanent: bool = False,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    if permanent or prompt.status == "trash":
        title = prompt.title
        db.delete(prompt)
        db.commit()
        log_audit(db, actor=user.email, action="prompt_deleted_permanently", target=title, owner_id=user.id)
        return {"ok": True, "deleted": "permanent"}
    prompt.status = "trash"
    prompt.deleted_at = datetime.now(timezone.utc)
    db.commit()
    log_audit(db, actor=user.email, action="prompt_trashed", target=prompt.title, owner_id=user.id)
    return {"ok": True, "deleted": "trash"}


@router.post("/prompts/{prompt_id}/restore-version/{version_number}")
def restore_prompt_version(
    prompt_id: str,
    version_number: int,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    ver = (
        db.query(PromptVersion)
        .filter(PromptVersion.prompt_id == prompt.id, PromptVersion.version_number == version_number)
        .first()
    )
    if not ver:
        raise HTTPException(status_code=404, detail="Version not found")

    prompt.body = ver.body
    prompt.sections = ver.sections or heuristic_split_into_sections(ver.body)
    latest_ver = max((v.version_number for v in prompt.versions), default=0)
    db.add(
        PromptVersion(
            owner_id=user.id,
            prompt_id=prompt.id,
            version_number=latest_ver + 1,
            body=prompt.body,
            sections=prompt.sections,
            change_note=f"Restored from version #{version_number}",
            created_by="user",
        )
    )
    _sync_prompt_tags_and_vars(db, prompt, None, user.id)
    db.commit()
    db.refresh(prompt)
    return _serialize_prompt(db, prompt, user.id, include_details=True)


@router.post("/prompts/{prompt_id}/split-sections")
def split_prompt_into_sections(
    prompt_id: str,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    sections = heuristic_split_into_sections(prompt.body)
    return {"prompt_id": prompt.id, "proposed_sections": sections}


# -------------------- Copy, Fill & Copy, Linter & Scrubber --------------------

@router.post("/prompts/{prompt_id}/copy")
def copy_prompt(
    prompt_id: str,
    payload: CopyRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Section 6.2 Copy Button:
    1. Renders prompt for target model profile (Generic, Claude, ChatGPT, Gemini).
    2. Fills any placeholder variables if provided (`variable_values`).
    3. Runs Profile Linter (6.8) and Secret Scrubber (6.9).
    4. Remembers `last_copy_profile` on the user record.
    5. Increments `copy_count` and logs `usage_events`.
    """
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")

    rendered = render_prompt_for_profile(
        body=prompt.body,
        sections=prompt.sections,
        profile_id=payload.profile_id,
        output_format=payload.format,
    )
    text = rendered["rendered_text"]

    is_filled = bool(payload.variable_values)
    if is_filled:
        text = fill_variables(text, payload.variable_values)

    lint_issues = [i.to_dict() for i in lint_prompt(text, profile_id=payload.profile_id)]
    secret_findings = [f.to_dict() for f in scan_text(text)]

    if payload.scrubber_decisions:
        text = apply_scrubber_decisions(text, payload.scrubber_decisions)

    prompt.copy_count = (prompt.copy_count or 0) + 1
    prompt.last_copied_at = datetime.now(timezone.utc)
    if payload.profile_id in {"generic", "claude", "chatgpt", "gemini"}:
        user.last_copy_profile = payload.profile_id

    db.add(
        UsageEvent(
            owner_id=user.id,
            prompt_id=prompt.id,
            event_type="copy_filled" if is_filled else "copy",
            platform_note=payload.profile_id,
        )
    )
    db.commit()

    return {
        "prompt_id": prompt.id,
        "title": prompt.title,
        "text": text,
        "profile_id": rendered["profile_id"],
        "vendor": rendered["vendor"],
        "settings_notes": rendered.get("settings_notes", []),
        "needs_review": rendered.get("needs_review", False),
        "lint_issues": lint_issues,
        "secret_findings": secret_findings,
        "copy_count": prompt.copy_count,
    }


# -------------------- Favorites (Section 6.7) --------------------

@router.get("/favorites")
def list_favorites(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    favs = (
        db.query(Favorite)
        .filter(Favorite.user_id == user.id)
        .order_by(Favorite.shortcut_slot.asc().nullslast(), Favorite.sort_order.asc())
        .all()
    )
    fav_prompt_ids = {f.prompt_id for f in favs}
    categories_map = {c.id: c.name for c in db.query(Category).all()}

    items: list[dict[str, Any]] = []
    for f in favs:
        p = db.query(Prompt).filter(Prompt.id == f.prompt_id, Prompt.status != "trash").first()
        if p:
            ser = _serialize_prompt(db, p, user.id, categories_map)
            ser["shortcut_slot"] = f.shortcut_slot
            ser["favorite_sort_order"] = f.sort_order
            items.append(ser)

    # Suggested favorites: copied often in last 14 days and not yet starred
    two_weeks_ago = datetime.now(timezone.utc) - timedelta(days=14)
    suggested_prompts = (
        db.query(Prompt)
        .filter(
            Prompt.status == "active",
            Prompt.copy_count >= 2,
            Prompt.last_copied_at >= two_weeks_ago,
        )
        .order_by(Prompt.copy_count.desc())
        .limit(8)
        .all()
    )
    suggestions = [
        _serialize_prompt(db, sp, user.id, categories_map)
        for sp in suggested_prompts
        if sp.id not in fav_prompt_ids
    ][:4]

    return {
        "favorites": items,
        "suggested_favorites": suggestions,
    }


@router.post("/favorites/{prompt_id}")
def add_or_update_favorite(
    prompt_id: str,
    payload: FavoriteSetRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")

    if payload.shortcut_slot is not None:
        # Clear any existing favorite occupying that slot for this user
        conflict = (
            db.query(Favorite)
            .filter(
                Favorite.user_id == user.id,
                Favorite.shortcut_slot == payload.shortcut_slot,
                Favorite.prompt_id != prompt_id,
            )
            .first()
        )
        if conflict:
            conflict.shortcut_slot = None

    fav = db.query(Favorite).filter(Favorite.user_id == user.id, Favorite.prompt_id == prompt_id).first()
    if not fav:
        count = db.query(Favorite).filter(Favorite.user_id == user.id).count()
        fav = Favorite(
            owner_id=user.id,
            user_id=user.id,
            prompt_id=prompt_id,
            sort_order=payload.sort_order if payload.sort_order is not None else count,
            shortcut_slot=payload.shortcut_slot,
        )
        db.add(fav)
    else:
        if payload.shortcut_slot is not None:
            fav.shortcut_slot = payload.shortcut_slot
        if payload.sort_order is not None:
            fav.sort_order = payload.sort_order

    db.commit()
    db.refresh(fav)
    return {
        "prompt_id": prompt_id,
        "is_favorite": True,
        "shortcut_slot": fav.shortcut_slot,
        "sort_order": fav.sort_order,
    }


@router.delete("/favorites/{prompt_id}")
def remove_favorite(
    prompt_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    fav = db.query(Favorite).filter(Favorite.user_id == user.id, Favorite.prompt_id == prompt_id).first()
    if fav:
        db.delete(fav)
        db.commit()
    return {"prompt_id": prompt_id, "is_favorite": False}


# -------------------- Variable Presets --------------------

@router.get("/presets")
def list_presets(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    presets = db.query(VariablePreset).order_by(VariablePreset.name.asc()).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "description": p.description,
            "values": p.values,
        }
        for p in presets
    ]


@router.post("/presets", status_code=status.HTTP_201_CREATED)
def create_preset(
    payload: PresetCreate,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    pr = VariablePreset(
        owner_id=user.id,
        name=payload.name.strip(),
        description=payload.description,
        values=payload.values,
    )
    db.add(pr)
    db.commit()
    db.refresh(pr)
    return {"id": pr.id, "name": pr.name, "description": pr.description, "values": pr.values}


@router.delete("/presets/{preset_id}")
def delete_preset(
    preset_id: str,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    pr = db.query(VariablePreset).filter(VariablePreset.id == preset_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Preset not found")
    db.delete(pr)
    db.commit()
    return {"ok": True}


# -------------------- Chains (Lego Brick Systems) --------------------

@router.get("/chains")
def list_chains(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    chains = db.query(Chain).order_by(Chain.created_at.asc()).all()
    categories_map = {c.id: c.name for c in db.query(Category).all()}
    result: list[dict[str, Any]] = []
    for ch in chains:
        steps_out = []
        for st in ch.steps:
            p = db.query(Prompt).filter(Prompt.id == st.prompt_id).first()
            if p:
                steps_out.append(
                    {
                        "id": st.id,
                        "step_number": st.step_number,
                        "handoff_note": st.handoff_note,
                        "prompt": _serialize_prompt(db, p, user.id, categories_map),
                    }
                )
        result.append(
            {
                "id": ch.id,
                "name": ch.name,
                "description": ch.description,
                "category_id": ch.category_id,
                "step_count": len(steps_out),
                "steps": steps_out,
            }
        )
    return result


@router.post("/chains", status_code=status.HTTP_201_CREATED)
def create_chain(
    payload: ChainCreate,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if len(payload.steps) < 2:
        raise HTTPException(status_code=400, detail="A chain needs at least 2 steps.")
    prompt_ids = [st.prompt_id for st in payload.steps]
    if len(set(prompt_ids)) != len(prompt_ids):
        raise HTTPException(status_code=400, detail="A chain cannot repeat the same prompt.")
    existing = db.query(Prompt.id).filter(Prompt.id.in_(prompt_ids)).all()
    if len(existing) != len(set(prompt_ids)):
        raise HTTPException(status_code=400, detail="Every chain step must reference an existing prompt.")

    ch = Chain(
        owner_id=user.id,
        name=payload.name.strip(),
        description=payload.description,
        category_id=payload.category_id,
    )
    db.add(ch)
    db.flush()
    for st in sorted(payload.steps, key=lambda s: s.step_number):
        db.add(
            ChainStep(
                owner_id=user.id,
                chain_id=ch.id,
                prompt_id=st.prompt_id,
                step_number=st.step_number,
                handoff_note=st.handoff_note,
            )
        )
    db.commit()
    db.refresh(ch)
    return {"id": ch.id, "name": ch.name, "description": ch.description}


@router.post("/chains/{chain_id}/copy")
def copy_chain(
    chain_id: str,
    payload: CopyRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Copies every step of a chain in order, separated by divider lines."""
    ch = db.query(Chain).filter(Chain.id == chain_id).first()
    if not ch:
        raise HTTPException(status_code=404, detail="Chain not found")

    step_blocks: list[str] = []
    all_lint: list[dict[str, Any]] = []
    all_secrets: list[dict[str, Any]] = []

    for st in sorted(ch.steps, key=lambda x: x.step_number):
        p = db.query(Prompt).filter(Prompt.id == st.prompt_id).first()
        if not p:
            continue
        rendered = render_prompt_for_profile(p.body, p.sections, payload.profile_id, payload.format)
        txt = rendered["rendered_text"]
        if payload.variable_values:
            txt = fill_variables(txt, payload.variable_values)
        all_lint.extend(i.to_dict() for i in lint_prompt(txt, payload.profile_id))
        all_secrets.extend(f.to_dict() for f in scan_text(txt))

        header = f"### Step {st.step_number}: {p.title}"
        handoff = f"\n\n> Handoff to next step: {st.handoff_note}" if st.handoff_note else ""
        step_blocks.append(f"{header}\n\n{txt}{handoff}")
        p.copy_count = (p.copy_count or 0) + 1
        p.last_copied_at = datetime.now(timezone.utc)

    db.commit()
    combined = "\n\n---\n\n".join(step_blocks)
    return {
        "chain_id": ch.id,
        "name": ch.name,
        "text": combined,
        "profile_id": payload.profile_id,
        "step_count": len(step_blocks),
        "lint_issues": all_lint,
        "secret_findings": all_secrets,
    }


# -------------------- Inbox Quick-Capture, Bulk Import & Export Picker --------------------

@router.post("/inbox/capture", status_code=status.HTTP_201_CREATED, dependencies=[Depends(limit_agent_calls)])
async def quick_capture_inbox(
    payload: QuickCaptureRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inbox_cat = db.query(Category).filter(Category.slug == "inbox").first()
    suggestion = await auto_file_prompt(db, payload.text) if payload.run_auto_file else None
    title = (
        payload.title.strip()
        if payload.title
        else (suggestion["title"] if suggestion else payload.text.splitlines()[0][:60])
    )
    secs = heuristic_split_into_sections(payload.text)
    emb = deterministic_text_embedding(payload.text)

    p = Prompt(
        owner_id=user.id,
        title=title or "Inbox Capture",
        body=payload.text,
        sections=secs,
        summary=suggestion["summary"] if suggestion else None,
        category_id=inbox_cat.id if inbox_cat else None,
        status="inbox",
        source=payload.source,
        source_url=payload.source_url,
        works_best_on=suggestion["works_best_on"] if suggestion else "any",
        embedding=emb,
        embedding_dim=len(emb),
        embedding_model="local-ngram-64",
        filing_suggestion=suggestion,
    )
    db.add(p)
    db.flush()
    db.add(
        PromptVersion(
            owner_id=user.id,
            prompt_id=p.id,
            version_number=1,
            body=p.body,
            sections=secs,
            change_note="Captured to Inbox",
            created_by="user",
        )
    )
    _sync_prompt_tags_and_vars(db, p, suggestion["tags"] if suggestion else [], user.id)
    db.commit()
    db.refresh(p)
    return _serialize_prompt(db, p, user.id, include_details=True)


@router.post("/import")
def bulk_import_prompts(
    payload: BulkImportRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Section 6.3 Bulk Import:
    Supports .md, .txt, .json, and .csv.
    Detects multiple prompts in one file by headings or divider lines (`---`),
    runs the Secret Scrubber, maps categories, and flags duplicates (>= 0.92 similarity).
    """
    fname = payload.filename.lower()
    raw_items: list[dict[str, Any]] = []

    if fname.endswith(".json"):
        parsed = json.loads(payload.content)
        if isinstance(parsed, dict) and "prompts" in parsed:
            raw_items = parsed["prompts"]
        elif isinstance(parsed, list):
            raw_items = parsed
    elif fname.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(payload.content))
        for row in reader:
            raw_items.append(
                {
                    "title": row.get("title") or "Imported CSV Prompt",
                    "body": row.get("body") or "",
                    "category": row.get("category") or "Inbox",
                    "tags": [t.strip() for t in (row.get("tags") or "").split(",") if t.strip()],
                    "summary": row.get("summary"),
                    "works_best_on": row.get("works_best_on") or "any",
                }
            )
    else:
        # Markdown or text: split by horizontal dividers `\n---\n` or top-level `# ` headings
        chunks = [c.strip() for c in re.split(r"\n-{3,}\n", payload.content) if c.strip()]
        if len(chunks) == 1 and len( re.findall(r"^#\s+.+$", payload.content, re.MULTILINE) ) > 1:
            chunks = [c.strip() for c in re.split(r"(?=^#\s+)", payload.content, flags=re.MULTILINE) if c.strip()]
        for idx, ch in enumerate(chunks, start=1):
            lines = ch.splitlines()
            first = lines[0].lstrip("# ").strip() if lines else f"Imported Prompt {idx}"
            body = "\n".join(lines[1:]).strip() if (len(lines) > 1 and lines[0].startswith("#")) else ch
            # Unwrap single outer ```markdown code block if exported as markdown_single
            m_code = re.search(r"```(?:markdown)?\n(.*?)\n```", body, re.DOTALL)
            if m_code:
                body = m_code.group(1).strip()
            raw_items.append({"title": first[:120], "body": body, "category": "Inbox", "tags": []})

    categories = {c.name.lower(): c for c in db.query(Category).all()}
    inbox_cat = categories.get("inbox")

    imported: list[dict[str, Any]] = []
    duplicates_flagged: list[dict[str, Any]] = []

    for item in raw_items:
        body_raw = str(item.get("body") or "").strip()
        if not body_raw:
            continue
        findings = scan_text(body_raw)
        body_clean = apply_scrubber_decisions(body_raw, {"default": payload.scrubber_action}, findings)
        dups = find_duplicates(db, body_clean)

        incoming_cat_name = str(item.get("category") or "Inbox")
        mapped_cat_name = payload.category_mapping.get(incoming_cat_name, incoming_cat_name)
        cat_obj = categories.get(mapped_cat_name.lower(), inbox_cat)

        secs = item.get("sections") if isinstance(item.get("sections"), dict) else heuristic_split_into_sections(body_clean)
        emb = deterministic_text_embedding(body_clean)

        p = Prompt(
            owner_id=user.id,
            title=str(item.get("title") or "Imported Prompt")[:255],
            body=body_clean,
            sections=secs,
            summary=item.get("summary"),
            category_id=cat_obj.id if cat_obj else None,
            status="active" if (cat_obj and cat_obj.slug != "inbox") else "inbox",
            source=f"Imported from {payload.filename}",
            works_best_on=str(item.get("works_best_on") or "any"),
            rating=int(item.get("rating") or 0),
            embedding=emb,
            embedding_dim=len(emb),
            embedding_model="local-ngram-64",
        )
        db.add(p)
        db.flush()
        db.add(
            PromptVersion(
                owner_id=user.id,
                prompt_id=p.id,
                version_number=1,
                body=body_clean,
                sections=secs,
                change_note=f"Imported from {payload.filename}",
                created_by="user",
            )
        )
        _sync_prompt_tags_and_vars(db, p, item.get("tags") or [], user.id)
        if dups:
            duplicates_flagged.append(
                {
                    "imported_prompt_id": p.id,
                    "imported_title": p.title,
                    "matches": dups,
                }
            )
        imported.append({"id": p.id, "title": p.title, "secrets_scrubbed": len(findings)})

    db.commit()
    log_audit(
        db,
        actor=user.email,
        action="bulk_import",
        target=payload.filename,
        details={"imported_count": len(imported), "duplicates_flagged": len(duplicates_flagged)},
        owner_id=user.id,
    )
    return {
        "imported_count": len(imported),
        "imported": imported,
        "duplicates_flagged": duplicates_flagged,
    }


@router.post("/export")
def export_prompts(
    payload: ExportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    file_bytes, content_type, filename = generate_export_payload(
        db=db,
        user_id=user.id,
        selection=payload.selection,
        export_format=payload.format,
        options=payload.options,
    )
    log_audit(
        db,
        actor=user.email,
        action="export_library",
        target=filename,
        details={"format": payload.format, "selection": payload.selection},
        owner_id=user.id,
    )
    return Response(
        content=file_bytes,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
