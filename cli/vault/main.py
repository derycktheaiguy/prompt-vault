import argparse
import curses
import json
import os
import shutil
import ssl
import subprocess
import sys
from pathlib import Path
from typing import Any
import httpx

try:
    import keyring
except ImportError:
    keyring = None  # type: ignore


CONFIG_PATH = Path.home() / ".config" / "prompt-vault" / "config.json"
SERVICE_NAME = "prompt-vault-cli"


def load_cli_config() -> dict[str, str]:
    url = os.getenv("VAULT_URL", "")
    token = os.getenv("VAULT_TOKEN", "")
    cfg: dict[str, str] = {}
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    resolved_url = (url or cfg.get("url") or "https://localhost:8443").rstrip("/")
    resolved_token = token
    if not resolved_token and keyring is not None:
        try:
            resolved_token = keyring.get_password(SERVICE_NAME, resolved_url) or ""
        except Exception:
            resolved_token = ""
    if not resolved_token:
        resolved_token = cfg.get("token", "")
    ca_cert = os.getenv("VAULT_CA_CERT", "") or cfg.get("ca_cert", "")
    return {"url": resolved_url, "token": resolved_token, "ca_cert": ca_cert}


def tls_verify_setting(ca_cert: str) -> ssl.SSLContext:
    """
    HTTPS certificates are always verified. A self-hosted vault uses Caddy's local
    certificate authority, so point the CLI at its root certificate with
    `vault config --ca-cert caddy-root.crt` or VAULT_CA_CERT. Otherwise the
    system trust store is used. Verification is never turned off: without it,
    anyone on the network could impersonate the vault and capture the token.
    """
    context = ssl.create_default_context()
    if ca_cert:
        path = Path(ca_cert).expanduser()
        if not path.is_file():
            sys.exit(f"CA certificate not found: {path}. Fix it with `vault config --ca-cert <path>`.")
        context.load_verify_locations(cafile=str(path))
    return context


def save_cli_config(url: str, token: str, ca_cert: str | None = None) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    stored_in_keychain = False
    if keyring is not None:
        try:
            keyring.set_password(SERVICE_NAME, url.rstrip("/"), token)
            stored_in_keychain = True
        except Exception:
            stored_in_keychain = False
    payload = {"url": url.rstrip("/")}
    if ca_cert:
        payload["ca_cert"] = str(Path(ca_cert).expanduser().resolve())
    if not stored_in_keychain:
        payload["token"] = token
    CONFIG_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.chmod(CONFIG_PATH, 0o600)


def copy_to_system_clipboard(text: str) -> tuple[bool, str]:
    """
    Section 6.13 Clipboard Support:
    On Linux detects `wl-copy` (Wayland) or `xclip` (X11) automatically,
    with a clear message if neither is installed. Also supports macOS `pbcopy`.
    """
    if shutil.which("wl-copy"):
        proc = subprocess.run(["wl-copy"], input=text.encode("utf-8"), check=False)
        return proc.returncode == 0, "Copied to clipboard via wl-copy."
    if shutil.which("xclip"):
        proc = subprocess.run(
            ["xclip", "-selection", "clipboard"],
            input=text.encode("utf-8"),
            check=False,
        )
        return proc.returncode == 0, "Copied to clipboard via xclip."
    if shutil.which("pbcopy"):
        proc = subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=False)
        return proc.returncode == 0, "Copied to clipboard via pbcopy."
    return (
        False,
        "Clipboard tool not found. On Linux please install 'wl-copy' (wl-clipboard) or 'xclip'.",
    )


def api_request(method: str, path: str, json_body: Any = None, params: dict[str, Any] | None = None) -> Any:
    cfg = load_cli_config()
    headers = {"Accept": "application/json"}
    if cfg["token"]:
        headers["Authorization"] = f"Bearer {cfg['token']}"
    url = f"{cfg['url']}{path}"
    try:
        with httpx.Client(verify=tls_verify_setting(cfg["ca_cert"]), timeout=20.0) as client:
            resp = client.request(method, url, headers=headers, json=json_body, params=params)
    except httpx.ConnectError as exc:
        if "CERTIFICATE_VERIFY_FAILED" in str(exc):
            sys.exit(
                f"Could not verify the HTTPS certificate of {cfg['url']}.\n"
                "Export the vault's local certificate authority and point the CLI at it:\n"
                "  docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt\n"
                "  vault config --url <url> --token <token> --ca-cert ./caddy-root.crt"
            )
        sys.exit(f"Could not connect to {cfg['url']}: {exc}")
    if resp.status_code in (401, 403):
        try:
            detail = resp.json().get("detail", resp.text)
        except ValueError:
            detail = resp.text
        sys.exit(f"Request refused ({resp.status_code}): {detail}")
    resp.raise_for_status()
    if resp.headers.get("content-type", "").startswith("application/json"):
        return resp.json()
    return resp.text


def cmd_search(args: argparse.Namespace) -> None:
    prompts = api_request("GET", "/api/prompts", params={"q": args.query})
    if not prompts:
        print("No matching prompts found.")
        return
    for p in prompts:
        fav = "★ " if p.get("is_favorite") else "  "
        print(f"{fav}{p['title']} [{p['category_name']}] (id: {p['id'][:8]})")


def _find_prompt_by_name_or_id(query: str) -> dict[str, Any]:
    prompts = api_request("GET", "/api/prompts", params={"q": query})
    if not prompts:
        sys.exit(f"No prompt matching '{query}' found.")
    for p in prompts:
        if p["title"].lower() == query.lower() or p["id"].startswith(query):
            return p
    return prompts[0]


def cmd_copy(args: argparse.Namespace) -> None:
    p = _find_prompt_by_name_or_id(args.name)
    res = api_request(
        "POST",
        f"/api/prompts/{p['id']}/copy",
        json_body={"profile_id": args.profile, "format": "plain", "variable_values": {}},
    )
    ok, msg = copy_to_system_clipboard(res["text"])
    print(f"Prompt: {res['title']} (Profile: {res['vendor']})")
    print(msg)
    if not ok:
        print("\n--- PROMPT TEXT ---\n" + res["text"])


def cmd_fill(args: argparse.Namespace) -> None:
    p = _find_prompt_by_name_or_id(args.name)
    values: dict[str, str] = {}
    for v in p.get("variables", []):
        val = input(f"Enter value for [{v['label']}]: ").strip()
        if val:
            values[v["label"]] = val
    res = api_request(
        "POST",
        f"/api/prompts/{p['id']}/copy",
        json_body={"profile_id": args.profile, "format": "plain", "variable_values": values},
    )
    ok, msg = copy_to_system_clipboard(res["text"])
    print(msg)
    if not ok:
        print("\n--- FILLED PROMPT ---\n" + res["text"])


def cmd_add(args: argparse.Namespace) -> None:
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    else:
        text = sys.stdin.read()
    if not text.strip():
        sys.exit("No prompt content provided.")
    res = api_request(
        "POST",
        "/api/inbox/capture",
        json_body={"text": text, "title": args.title, "source": "vault-cli"},
    )
    print(f"Captured to Inbox: {res['title']} (id: {res['id']})")


def cmd_fav(args: argparse.Namespace) -> None:
    data = api_request("GET", "/api/favorites")
    favs = data.get("favorites", [])
    if not favs:
        print("No favorites yet.")
        return
    for f in favs:
        slot = f"Alt+{f['shortcut_slot']}" if f.get("shortcut_slot") else "   "
        print(f"[{slot}] ★ {f['title']} ({f['category_name']})")


def cmd_export(args: argparse.Namespace) -> None:
    raw = api_request(
        "POST",
        "/api/export",
        json_body={
            "selection": {"mode": "all"},
            "format": args.format,
            "options": {"profile_id": args.profile},
        },
    )
    out_str = json.dumps(raw, indent=2) if isinstance(raw, dict) else str(raw)
    if args.output:
        Path(args.output).write_text(out_str, encoding="utf-8")
        print(f"Exported to {args.output}")
    else:
        print(out_str)


def cmd_tui(args: argparse.Namespace) -> None:
    prompts = api_request("GET", "/api/prompts")

    def _curses_main(stdscr: Any) -> None:
        curses.curs_set(0)
        idx = 0
        status_msg = "Up/Down: Navigate | Enter/c: Copy | q: Quit"
        while True:
            stdscr.clear()
            h, w = stdscr.getmaxyx()
            stdscr.addstr(0, 0, "Prompt Vault Terminal Browser (TUI)"[: w - 1], curses.A_BOLD)
            stdscr.addstr(1, 0, "-" * min(w - 1, 72))
            for i, p in enumerate(prompts[: max(1, h - 5)]):
                prefix = "> " if i == idx else "  "
                star = "* " if p.get("is_favorite") else "  "
                line = f"{prefix}{star}{p['title']} [{p['category_name']}]"
                attr = curses.A_REVERSE if i == idx else curses.A_NORMAL
                stdscr.addstr(i + 2, 0, line[: w - 1], attr)
            stdscr.addstr(h - 1, 0, status_msg[: w - 1], curses.A_DIM)
            stdscr.refresh()
            ch = stdscr.getch()
            if ch in (ord("q"), 27):
                break
            elif ch == curses.KEY_UP and idx > 0:
                idx -= 1
            elif ch == curses.KEY_DOWN and idx < len(prompts) - 1:
                idx += 1
            elif ch in (ord("c"), 10, 13) and prompts:
                sel = prompts[idx]
                res = api_request(
                    "POST",
                    f"/api/prompts/{sel['id']}/copy",
                    json_body={"profile_id": "generic", "format": "plain"},
                )
                _, msg = copy_to_system_clipboard(res["text"])
                status_msg = f"Copied '{sel['title']}': {msg}"

    curses.wrapper(_curses_main)


def main() -> None:
    parser = argparse.ArgumentParser(prog="vault", description="Prompt Vault CLI & TUI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_login = sub.add_parser("config", help="Save Vault server URL and Personal Access Token")
    p_login.add_argument("--url", required=True)
    p_login.add_argument("--token", required=True)
    p_login.add_argument(
        "--ca-cert",
        help="Root certificate to trust for HTTPS, e.g. the vault's caddy-root.crt",
    )

    p_search = sub.add_parser("search", help="Search prompts in the Vault")
    p_search.add_argument("query", nargs="?", default="")

    p_copy = sub.add_parser("copy", help="Copy a prompt by title or ID")
    p_copy.add_argument("name")
    p_copy.add_argument("--for", dest="profile", default="generic", choices=["generic", "claude", "chatgpt", "gemini"])

    p_fill = sub.add_parser("fill", help="Interactively fill variables and copy a prompt")
    p_fill.add_argument("name")
    p_fill.add_argument("--for", dest="profile", default="generic", choices=["generic", "claude", "chatgpt", "gemini"])

    p_add = sub.add_parser("add", help="Add a prompt from a file or stdin to Inbox")
    p_add.add_argument("--file", "-f")
    p_add.add_argument("--title", "-t")

    sub.add_parser("fav", help="List Favorites and shortcut slots")

    p_export = sub.add_parser("export", help="Export prompts")
    p_export.add_argument("--format", default="json", choices=["json", "markdown_single", "csv"])
    p_export.add_argument("--for", dest="profile", default="generic")
    p_export.add_argument("--output", "-o")

    sub.add_parser("tui", help="Open full-screen terminal browser")

    args = parser.parse_args()
    if args.command == "config":
        if args.ca_cert and not Path(args.ca_cert).expanduser().is_file():
            sys.exit(f"CA certificate not found: {args.ca_cert}")
        save_cli_config(args.url, args.token, args.ca_cert)
        print("Saved Vault configuration.")
    elif args.command == "search":
        cmd_search(args)
    elif args.command == "copy":
        cmd_copy(args)
    elif args.command == "fill":
        cmd_fill(args)
    elif args.command == "add":
        cmd_add(args)
    elif args.command == "fav":
        cmd_fav(args)
    elif args.command == "export":
        cmd_export(args)
    elif args.command == "tui":
        cmd_tui(args)


if __name__ == "__main__":
    main()
