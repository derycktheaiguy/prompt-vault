import asyncio
from datetime import datetime, timezone
from typing import Any
from sqlalchemy.orm import Session
from app.models import ArenaResult, ArenaRun, LLMCall, Prompt, Provider
from app.services.policy import is_provider_allowed
from app.services.providers import build_adapter, check_daily_spend_cap
from app.services.variables import fill_variables


async def run_arena_comparison(
    db: Session,
    user_id: str,
    prompt: Prompt,
    models: list[dict[str, str]],
    inputs: dict[str, str],
) -> ArenaRun:
    """
    Section 6.10 Model Arena:
    Runs one prompt across 2 or 3 models in parallel.
    Respects Local Only Mode, active provider policy, and daily spending caps.
    """
    if len(models) < 1 or len(models) > 3:
        raise ValueError("Model Arena requires between 1 and 3 models.")

    filled_body = fill_variables(prompt.body, inputs or {})

    # Pre-validate all requested providers against policy and daily cap
    validated_targets: list[tuple[Provider, str]] = []
    for item in models:
        prov_id = item.get("provider_id", "")
        model_id = item.get("model_id", "")
        prov = db.query(Provider).filter(Provider.id == prov_id).first()
        if not prov:
            raise ValueError(f"Provider '{prov_id}' not found.")
        allowed, reason = is_provider_allowed(db, prov, log_blocked=True, actor=user_id)
        if not allowed:
            raise PermissionError(reason)
        under_cap, spent = check_daily_spend_cap(db, prov)
        if not under_cap:
            raise PermissionError(f"Provider '{prov.name}' exceeded daily spend cap (${spent:.2f}).")
        validated_targets.append((prov, model_id))

    arena_run = ArenaRun(
        owner_id=user_id,
        prompt_id=prompt.id,
        models=models,
        inputs=inputs or {},
    )
    db.add(arena_run)
    db.commit()
    db.refresh(arena_run)

    async def _invoke_one(prov: Provider, model_id: str) -> dict[str, Any]:
        adapter = build_adapter(prov)
        try:
            resp = await adapter.chat(
                model=model_id,
                messages=[{"role": "user", "content": filled_body}],
                temperature=0.3,
            )
            return {
                "provider_id": prov.id,
                "model_id": model_id,
                "output": resp.content,
                "latency_ms": resp.latency_ms,
                "tokens_in": resp.tokens_in,
                "tokens_out": resp.tokens_out,
                "cost_estimate": resp.cost_estimate,
                "status": "success",
            }
        except Exception as exc:
            return {
                "provider_id": prov.id,
                "model_id": model_id,
                "output": f"[Error calling {prov.name} / {model_id}: {exc}]",
                "latency_ms": 0,
                "tokens_in": 0,
                "tokens_out": 0,
                "cost_estimate": 0.0,
                "status": "error",
            }

    outcomes = await asyncio.gather(*(_invoke_one(p, m) for p, m in validated_targets))

    for out in outcomes:
        res = ArenaResult(
            owner_id=user_id,
            run_id=arena_run.id,
            provider_id=out["provider_id"],
            model_id=out["model_id"],
            output=out["output"],
            latency_ms=out["latency_ms"],
            tokens_in=out["tokens_in"],
            tokens_out=out["tokens_out"],
            cost_estimate=out["cost_estimate"],
        )
        db.add(res)
        db.add(
            LLMCall(
                owner_id=user_id,
                provider_id=out["provider_id"],
                model_id=out["model_id"],
                task="arena",
                tokens_in=out["tokens_in"],
                tokens_out=out["tokens_out"],
                latency_ms=out["latency_ms"],
                cost_estimate=out["cost_estimate"],
                status=out["status"],
            )
        )

    db.commit()
    db.refresh(arena_run)
    return arena_run


def record_arena_winner(
    db: Session,
    run_id: str,
    winner_result_id: str | None = None,
    ratings: dict[str, int] | None = None,
) -> ArenaRun:
    """
    Records the user's chosen winner and 1..5 ratings per result, and updates
    the prompt's `works_best_on` and `works_best_tested_at` from real test runs.
    """
    arena_run = db.query(ArenaRun).filter(ArenaRun.id == run_id).first()
    if not arena_run:
        raise ValueError("Arena run not found")

    winner_model: str | None = None
    for res in arena_run.results:
        if ratings and res.id in ratings:
            res.user_rating = max(1, min(5, int(ratings[res.id])))
        if winner_result_id and res.id == winner_result_id:
            res.winner = True
            winner_model = res.model_id
        elif winner_result_id:
            res.winner = False

    if winner_model:
        arena_run.winner_model_id = winner_model
        prompt = db.query(Prompt).filter(Prompt.id == arena_run.prompt_id).first()
        if prompt:
            lower_m = winner_model.lower()
            if "claude" in lower_m:
                prompt.works_best_on = "claude"
            elif any(k in lower_m for k in ("gpt", "o1", "o3", "o4")):
                prompt.works_best_on = "chatgpt"
            elif "gemini" in lower_m:
                prompt.works_best_on = "gemini"
            else:
                prompt.works_best_on = winner_model
            prompt.works_best_tested_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(arena_run)
    return arena_run
