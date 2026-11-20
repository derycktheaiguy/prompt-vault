"""
Prompt Vault Read-Only MCP Server (Phase 8 - Section 11).
Exposes the Prompt Vault library over the Model Context Protocol (JSON-RPC 2.0 over stdio)
so Claude Code, Codex, and other MCP clients can:
- list_categories
- list_favorites
- search_prompts
- get_prompt (rendered for any frontier model profile: generic, claude, chatgpt, gemini)
Strictly read-only: no mutation or deletion tools are exposed.
"""

import json
import os
import sys
from pathlib import Path
from typing import Any

# Allow importing the API models and services directly when run locally or inside container
API_ROOT = Path(__file__).resolve().parents[1] / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.database import SessionLocal  # noqa: E402
from app.models import Category, Favorite, Prompt  # noqa: E402
from app.services.profiles import render_prompt_for_profile  # noqa: E402
from app.services.variables import fill_variables  # noqa: E402


MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_categories",
        "description": "List all prompt categories in Prompt Vault with their prompt counts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_favorites",
        "description": "List all starred Favorite prompts and their keyboard shortcut slots.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "search_prompts",
        "description": "Search active prompts by keyword across title, summary, and body.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keyword"},
                "category": {"type": "string", "description": "Optional category name filter"},
            },
        },
    },
    {
        "name": "get_prompt",
        "description": "Retrieve a prompt by title or ID, rendered for a target model profile (generic, claude, chatgpt, gemini) with optional placeholder values filled in.",
        "inputSchema": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"type": "string", "description": "Prompt title or UUID"},
                "profile_id": {
                    "type": "string",
                    "enum": ["generic", "claude", "chatgpt", "gemini"],
                    "default": "generic",
                },
                "variables": {
                    "type": "object",
                    "description": "Optional key-value map to fill [BRACKETED] or {{brace}} placeholders",
                },
            },
        },
    },
]


def execute_mcp_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    args = arguments or {}
    db = SessionLocal()
    try:
        if name == "list_categories":
            cats = db.query(Category).order_by(Category.sort_order.asc()).all()
            out = [
                {
                    "id": c.id,
                    "name": c.name,
                    "slug": c.slug,
                    "prompt_count": db.query(Prompt)
                    .filter(Prompt.category_id == c.id, Prompt.status != "trash")
                    .count(),
                }
                for c in cats
            ]
            return {"categories": out}

        if name == "list_favorites":
            favs = db.query(Favorite).order_by(Favorite.shortcut_slot.asc().nullslast(), Favorite.sort_order.asc()).all()
            items = []
            for f in favs:
                p = db.query(Prompt).filter(Prompt.id == f.prompt_id, Prompt.status != "trash").first()
                if p:
                    items.append(
                        {
                            "id": p.id,
                            "title": p.title,
                            "summary": p.summary,
                            "shortcut_slot": f.shortcut_slot,
                            "works_best_on": p.works_best_on,
                        }
                    )
            return {"favorites": items}

        if name == "search_prompts":
            q = str(args.get("query") or "").strip()
            cat_filter = str(args.get("category") or "").strip()
            query = db.query(Prompt).filter(Prompt.status != "trash")
            if cat_filter:
                c = db.query(Category).filter(Category.name.ilike(f"%{cat_filter}%")).first()
                if c:
                    query = query.filter(Prompt.category_id == c.id)
            if q:
                pat = f"%{q}%"
                query = query.filter((Prompt.title.ilike(pat)) | (Prompt.body.ilike(pat)) | (Prompt.summary.ilike(pat)))
            rows = query.order_by(Prompt.is_pinned.desc(), Prompt.copy_count.desc()).limit(25).all()
            return {
                "prompts": [
                    {
                        "id": p.id,
                        "title": p.title,
                        "summary": p.summary,
                        "works_best_on": p.works_best_on,
                    }
                    for p in rows
                ]
            }

        if name == "get_prompt":
            target = str(args.get("name") or "").strip()
            profile_id = str(args.get("profile_id") or "generic").lower()
            var_values = args.get("variables") or {}

            p = (
                db.query(Prompt)
                .filter(
                    Prompt.status != "trash",
                    (Prompt.id == target) | (Prompt.title.ilike(f"%{target}%")),
                )
                .first()
            )
            if not p:
                raise ValueError(f"Prompt '{target}' not found")

            rendered = render_prompt_for_profile(p.body, p.sections, profile_id=profile_id)
            text = rendered["rendered_text"]
            if isinstance(var_values, dict) and var_values:
                text = fill_variables(text, {str(k): str(v) for k, v in var_values.items()})

            return {
                "id": p.id,
                "title": p.title,
                "profile_id": rendered["profile_id"],
                "vendor": rendered["vendor"],
                "rendered_prompt": text,
                "variables": [v.label for v in p.variables],
            }

        raise ValueError(f"Unknown MCP tool: {name}")
    finally:
        db.close()


def handle_jsonrpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "prompt-vault-mcp", "version": "1.0.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": MCP_TOOLS},
        }
    if method == "tools/call":
        params = msg.get("params") or {}
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            res = execute_mcp_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(res, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = handle_jsonrpc_message(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp) + "\n")
                sys.stdout.flush()
        except Exception as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
