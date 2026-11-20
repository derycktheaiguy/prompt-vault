from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (
    AgentMessage,
    AgentSession,
    Category,
    Chain,
    ChainStep,
    Prompt,
    PromptVersion,
    User,
)
from app.routes.prompts import _serialize_prompt, _sync_prompt_tags_and_vars
from app.security.deps import get_current_user, require_editor
from app.security.ratelimit import limit_agent_calls
from app.services.arena import record_arena_winner, run_arena_comparison
from app.services.clarity import build_prompt_from_structured_form, score_structured_form
from app.services.librarian import (
    auto_file_prompt,
    deterministic_text_embedding,
    evaluate_draft_clarity_interactive,
    improve_existing_prompt,
)
from app.services.linter import lint_prompt
from app.services.profiles import (
    estimate_tokens_and_cost,
    heuristic_split_into_sections,
    load_all_profiles_from_disk,
    render_prompt_for_profile,
)
from app.services.scrubber import scan_text


router = APIRouter(prefix="/api", tags=["agent_profiles_arena"])


class AutoFileApplyRequest(BaseModel):
    title: Optional[str] = None
    summary: Optional[str] = None
    category_name: Optional[str] = None
    category_id: Optional[str] = None
    tags: Optional[list[str]] = None
    works_best_on: Optional[str] = None


class QuickFormBuildRequest(BaseModel):
    task: str = Field(..., min_length=1, description="WHAT SHOULD THE AI DO? (required)")
    role: Optional[str] = ""
    audience: Optional[str] = ""
    context: Optional[str] = ""
    output_format: Optional[str] = "Let the model decide"
    tone: Optional[str] = "Neutral"
    length: Optional[str] = "Any"
    example: Optional[str] = ""
    rules: Optional[str] = ""
    platform: Optional[str] = "any"
    save_to_library: bool = False
    category_id: Optional[str] = None


class ClaritySessionStartRequest(BaseModel):
    draft: str = Field(..., min_length=1)
    prompt_id: Optional[str] = None


class ClaritySessionAnswerRequest(BaseModel):
    answers: list[str] = Field(..., min_length=1)
    force_proceed: bool = False


class ChainBuilderRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    prompt_ids: list[str] = Field(..., min_length=2)


class ProfileRenderRequest(BaseModel):
    body: str
    sections: Optional[dict[str, str]] = None
    profile_id: str = "generic"
    format: str = "plain"


class LintCheckRequest(BaseModel):
    text: str
    profile_id: str = "generic"
    enforce_writing_rules: bool = True


class ArenaRunRequest(BaseModel):
    prompt_id: str
    models: list[dict[str, str]]
    inputs: dict[str, str] = Field(default_factory=dict)


class ArenaVoteRequest(BaseModel):
    winner_result_id: Optional[str] = None
    ratings: dict[str, int] = Field(default_factory=dict)


# -------------------- Librarian Mode A: Auto-File --------------------

@router.post("/librarian/auto-file/{prompt_id}", dependencies=[Depends(limit_agent_calls)])
async def trigger_auto_file(
    prompt_id: str,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    suggestion = await auto_file_prompt(db, prompt.body, exclude_prompt_id=prompt.id)
    prompt.filing_suggestion = suggestion
    db.commit()
    return {"prompt_id": prompt.id, "suggestion": suggestion}


@router.post("/librarian/auto-file/{prompt_id}/accept")
def accept_auto_file_suggestion(
    prompt_id: str,
    payload: AutoFileApplyRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    sug = prompt.filing_suggestion or {}

    prompt.title = (payload.title or sug.get("title") or prompt.title).strip()
    prompt.summary = payload.summary if payload.summary is not None else sug.get("summary", prompt.summary)
    prompt.works_best_on = payload.works_best_on or sug.get("works_best_on", prompt.works_best_on)

    if payload.category_id:
        prompt.category_id = payload.category_id
    else:
        cat_name = payload.category_name or sug.get("category")
        if cat_name:
            cat = db.query(Category).filter(Category.name.ilike(cat_name.strip())).first()
            if cat:
                prompt.category_id = cat.id

    prompt.status = "active"
    tags = payload.tags if payload.tags is not None else sug.get("tags", [])
    _sync_prompt_tags_and_vars(db, prompt, tags, user.id)
    db.commit()
    db.refresh(prompt)
    return _serialize_prompt(db, prompt, user.id, include_details=True)


# -------------------- Librarian Mode B Tab 1: Quick Form Builder --------------------

@router.post("/librarian/build-form")
def build_from_quick_form(
    payload: QuickFormBuildRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Tab 1 of Prompt Builder: Matches the 8-field form from Pasted image.png
    ("WHAT SHOULD THE AI DO?", ROLE, AUDIENCE, CONTEXT, OUTPUT FORMAT, TONE, LENGTH, EXAMPLE, RULES).
    Generates structured 6-section prompt + shorter & detailed variations + Clarity estimate.
    """
    form_dict = payload.model_dump()
    built = build_prompt_from_structured_form(form_dict)

    if payload.save_to_library:
        emb = deterministic_text_embedding(built["body"])
        p = Prompt(
            owner_id=user.id,
            title=built["title"],
            body=built["body"],
            sections=built["sections"],
            summary=built["summary"],
            category_id=payload.category_id,
            status="active",
            source="Prompt Builder (Quick Form)",
            works_best_on=payload.platform or "any",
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
                body=p.body,
                sections=p.sections,
                change_note="Built via Quick Form Builder",
                created_by="agent",
            )
        )
        _sync_prompt_tags_and_vars(db, p, ["built-prompt"], user.id)
        db.commit()
        db.refresh(p)
        built["saved_prompt"] = _serialize_prompt(db, p, user.id, include_details=True)

    return built


@router.post("/librarian/score-form")
def preview_quick_form_score(
    payload: QuickFormBuildRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return score_structured_form(payload.model_dump())


# -------------------- Librarian Mode B Tab 2: Interactive Clarity Engine (95% Rule) --------------------

@router.post("/librarian/clarity/start", status_code=status.HTTP_201_CREATED)
def start_clarity_session(
    payload: ClaritySessionStartRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    eval_result = evaluate_draft_clarity_interactive(payload.draft, [], round_count=0)
    clarity = eval_result["clarity"]

    sess = AgentSession(
        owner_id=user.id,
        prompt_id=payload.prompt_id,
        mode="build",
        clarity_score=clarity["weighted_score"],
        clarity_breakdown=clarity["dimensions"],
        weakest_dimension=clarity["weakest_dimension"],
        round_count=0,
        status="ready" if clarity["is_ready"] else "active",
    )
    db.add(sess)
    db.flush()

    db.add(
        AgentMessage(
            owner_id=user.id,
            session_id=sess.id,
            role="user",
            content=payload.draft,
            clarity_breakdown=clarity["dimensions"],
        )
    )

    if clarity["is_ready"]:
        built = build_prompt_from_structured_form({"task": payload.draft, "context": payload.draft})
        sess.draft_result = built
        sess.status = "completed"
        assistant_msg = "Clarity estimate reached 95%+. Finished prompt generated."
    else:
        assistant_msg = (
            f"Clarity estimate is {clarity['weighted_score']}% "
            f"(weakest dimension: {clarity['weakest_dimension']}). "
            "Please answer the clarifying questions below so we reach the 95% threshold before writing the prompt."
        )

    db.add(
        AgentMessage(
            owner_id=user.id,
            session_id=sess.id,
            role="assistant",
            content=assistant_msg,
            clarity_breakdown=clarity["dimensions"],
            questions=eval_result["questions"],
        )
    )
    db.commit()
    db.refresh(sess)

    return {
        "session_id": sess.id,
        "status": sess.status,
        "round_count": sess.round_count,
        "clarity": clarity,
        "questions": eval_result["questions"],
        "can_force_proceed": eval_result["can_force_proceed"],
        "draft_result": sess.draft_result,
    }


@router.post("/librarian/clarity/{session_id}/answer")
def answer_clarity_session(
    session_id: str,
    payload: ClaritySessionAnswerRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sess = db.query(AgentSession).filter(AgentSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Clarity session not found")

    sess.round_count += 1
    joined_answer = "\n".join(a.strip() for a in payload.answers if a.strip())
    db.add(
        AgentMessage(
            owner_id=user.id,
            session_id=sess.id,
            role="user",
            content=joined_answer,
        )
    )
    db.flush()

    user_messages = [m.content for m in sess.messages if m.role == "user"]
    initial_draft = user_messages[0] if user_messages else ""
    answers_history = user_messages[1:] if len(user_messages) > 1 else []

    eval_result = evaluate_draft_clarity_interactive(
        draft_text=initial_draft,
        answers_history=answers_history,
        round_count=sess.round_count,
    )
    clarity = eval_result["clarity"]
    sess.clarity_score = clarity["weighted_score"]
    sess.clarity_breakdown = clarity["dimensions"]
    sess.weakest_dimension = clarity["weakest_dimension"]

    should_build = clarity["is_ready"] or (payload.force_proceed and sess.round_count >= 1)

    if should_build:
        combined_context = "\n".join(answers_history)
        built = build_prompt_from_structured_form(
            {
                "task": initial_draft,
                "context": combined_context,
                "rules": "Incorporate all user clarifications from the session.",
            }
        )
        if not clarity["is_ready"] and payload.force_proceed:
            assumptions_note = (
                "## Remaining Assumptions (Proceeded before 95% clarity)\n"
                f"- Weakest dimension at build time: {clarity['weakest_dimension']} ({clarity['min_dimension_score']}%)\n\n"
            )
            built["body"] = assumptions_note + built["body"]
        sess.draft_result = built
        sess.status = "completed"
        assistant_content = "Target clarity threshold achieved. Here is your finished structured prompt and variations."
        questions = []
    else:
        assistant_content = (
            f"Round {sess.round_count} complete. Clarity estimate is now {clarity['weighted_score']}% "
            f"(weakest: {clarity['weakest_dimension']}). Answer the remaining questions to reach 95%."
        )
        questions = eval_result["questions"]

    db.add(
        AgentMessage(
            owner_id=user.id,
            session_id=sess.id,
            role="assistant",
            content=assistant_content,
            clarity_breakdown=clarity["dimensions"],
            questions=questions,
        )
    )
    db.commit()
    db.refresh(sess)

    return {
        "session_id": sess.id,
        "status": sess.status,
        "round_count": sess.round_count,
        "clarity": clarity,
        "questions": questions,
        "can_force_proceed": sess.round_count >= 5,
        "draft_result": sess.draft_result,
    }


# -------------------- Librarian Mode C: Improve & Mode D: Chain Builder --------------------

@router.post("/librarian/improve/{prompt_id}")
def improve_prompt_endpoint(
    prompt_id: str,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    return improve_existing_prompt(prompt.body, prompt.sections)


@router.post("/librarian/build-chain", status_code=status.HTTP_201_CREATED)
def build_chain_from_prompts(
    payload: ChainBuilderRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Section 6.4 Mode D: Chain Builder.
    Connects 2 or more prompts with matching input/output handoff notes.
    """
    prompts: list[Prompt] = []
    for pid in payload.prompt_ids:
        p = db.query(Prompt).filter(Prompt.id == pid).first()
        if not p:
            raise HTTPException(status_code=404, detail=f"Prompt {pid} not found")
        prompts.append(p)

    chains_cat = db.query(Category).filter(Category.slug.like("prompt-systems%")).first()
    ch = Chain(
        owner_id=user.id,
        name=payload.name.strip(),
        description=payload.description or f"{len(prompts)}-step connected prompt system",
        category_id=chains_cat.id if chains_cat else None,
    )
    db.add(ch)
    db.flush()

    steps_out = []
    for idx, p in enumerate(prompts, start=1):
        next_p = prompts[idx] if idx < len(prompts) else None
        if next_p:
            next_vars = [v.label for v in next_p.variables]
            target_var = f"[{next_vars[0]}]" if next_vars else "[PREVIOUS_STEP_OUTPUT]"
            handoff = f"Pass the output from Step {idx} ('{p.title}') into {target_var} in Step {idx + 1} ('{next_p.title}')."
        else:
            handoff = "Final deliverable step: review output and copy to target destination."

        st = ChainStep(
            owner_id=user.id,
            chain_id=ch.id,
            prompt_id=p.id,
            step_number=idx,
            handoff_note=handoff,
        )
        db.add(st)
        steps_out.append({"step_number": idx, "prompt_id": p.id, "title": p.title, "handoff_note": handoff})

    db.commit()
    db.refresh(ch)
    return {
        "id": ch.id,
        "name": ch.name,
        "description": ch.description,
        "steps": steps_out,
    }


# -------------------- Frontier Model Profiles, Linter, Scrubber & Cost Preview --------------------

@router.get("/profiles")
def get_model_profiles(user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    return load_all_profiles_from_disk()


@router.post("/profiles/render")
def preview_profile_rendering(
    payload: ProfileRenderRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    secs = payload.sections if payload.sections else heuristic_split_into_sections(payload.body)
    rendered = render_prompt_for_profile(
        body=payload.body,
        sections=secs,
        profile_id=payload.profile_id,
        output_format=payload.format,
    )
    rendered["lint_issues"] = [i.to_dict() for i in lint_prompt(rendered["rendered_text"], payload.profile_id)]
    rendered["secret_findings"] = [f.to_dict() for f in scan_text(rendered["rendered_text"])]
    rendered["cost_preview"] = estimate_tokens_and_cost(rendered["rendered_text"])
    return rendered


@router.post("/linter/check")
def check_linter_and_scrubber(
    payload: LintCheckRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return {
        "lint_issues": [
            i.to_dict()
            for i in lint_prompt(
                payload.text,
                profile_id=payload.profile_id,
                enforce_writing_rules=payload.enforce_writing_rules,
            )
        ],
        "secret_findings": [f.to_dict() for f in scan_text(payload.text)],
        "cost_preview": estimate_tokens_and_cost(payload.text),
    }


# -------------------- Model Arena (Section 6.10) --------------------

@router.post("/arena/run", dependencies=[Depends(limit_agent_calls)])
async def run_arena(
    payload: ArenaRunRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompt = db.query(Prompt).filter(Prompt.id == payload.prompt_id).first()
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    try:
        arena_run = await run_arena_comparison(
            db=db,
            user_id=user.id,
            prompt=prompt,
            models=payload.models,
            inputs=payload.inputs,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return {
        "id": arena_run.id,
        "prompt_id": arena_run.prompt_id,
        "inputs": arena_run.inputs,
        "winner_model_id": arena_run.winner_model_id,
        "created_at": arena_run.created_at.isoformat(),
        "results": [
            {
                "id": r.id,
                "provider_id": r.provider_id,
                "model_id": r.model_id,
                "output": r.output,
                "latency_ms": r.latency_ms,
                "tokens_in": r.tokens_in,
                "tokens_out": r.tokens_out,
                "cost_estimate": r.cost_estimate,
                "winner": r.winner,
                "user_rating": r.user_rating,
            }
            for r in arena_run.results
        ],
    }


@router.post("/arena/{run_id}/vote")
def vote_arena_run(
    run_id: str,
    payload: ArenaVoteRequest,
    user: User = Depends(require_editor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        arena_run = record_arena_winner(
            db=db,
            run_id=run_id,
            winner_result_id=payload.winner_result_id,
            ratings=payload.ratings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {
        "id": arena_run.id,
        "winner_model_id": arena_run.winner_model_id,
        "results": [
            {
                "id": r.id,
                "model_id": r.model_id,
                "winner": r.winner,
                "user_rating": r.user_rating,
            }
            for r in arena_run.results
        ],
    }
