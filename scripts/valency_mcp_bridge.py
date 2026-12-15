#!/usr/bin/env python3
"""Call Valency MCP tools using CLI-stored OAuth tokens (Agents Window fallback).

Does not print tokens. Usage:
  uv run python scripts/valency_mcp_bridge.py list_sources
  uv run python scripts/valency_mcp_bridge.py semantic_search_papers \\
    --arg 'query=SEM frame averaging' --arg limit=8 --arg 'sources=["arxiv"]'
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

MCP_URL = "https://mcp.valency.io/"
PROTOCOL = "2025-11-25"

# Prefer this project's OAuth dump first. Never print tokens.
_AUTH_CANDIDATES = [
    Path.home()
    / ".cursor/projects/home-plastic-src-sem-defect-hunt-agent/mcp-auth.json",
    Path.home()
    / ".cursor/projects/home-plastic-src-robo-microscopy/mcp-auth.json",
    Path.home()
    / ".cursor/projects/home-plastic-Data-src-gaia-data-science/mcp-auth.json",
    Path.home() / ".cursor/projects/home-plastic-src-gaia-data-science/mcp-auth.json",
]


def _access_token() -> str:
    for path in _AUTH_CANDIDATES:
        if not path.is_file():
            continue
        data = json.loads(path.read_text())
        tokens = data.get("valency", {}).get("tokens")
        if isinstance(tokens, dict) and tokens.get("access_token"):
            return str(tokens["access_token"])
    raise SystemExit(
        "No Valency access_token found. Run: agent mcp login valency"
    )


def _post(payload: dict, *, access: str) -> object:
    req = urllib.request.Request(
        MCP_URL,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {access}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        raise SystemExit(f"HTTP {exc.code}: {body[:500]}") from exc

    if raw.startswith("event:") or raw.lstrip().startswith("data:"):
        chunks: list[str] = []
        for line in raw.splitlines():
            if line.startswith("data:"):
                chunks.append(line[5:].strip())
        if not chunks:
            return {"raw": raw[:500]}
        return json.loads(chunks[-1])
    if not raw.strip():
        return {}
    return json.loads(raw)


def call_tool(name: str, arguments: dict) -> object:
    access = _access_token()
    _post(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {
                    "name": "sem-defect-hunt-agent-valency-bridge",
                    "version": "1.0.0",
                },
            },
        },
        access=access,
    )
    _post(
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        access=access,
    )
    result = _post(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
        access=access,
    )
    if isinstance(result, dict) and "result" in result:
        content = result["result"].get("content") or []
        structured = result["result"].get("structuredContent")
        if structured is not None:
            return structured
        texts = [
            c.get("text")
            for c in content
            if isinstance(c, dict) and c.get("type") == "text"
        ]
        if len(texts) == 1:
            try:
                return json.loads(texts[0])
            except json.JSONDecodeError:
                return texts[0]
        return result["result"]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", help="Valency MCP tool name")
    parser.add_argument(
        "--arg",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Tool argument (repeatable). VALUE parsed as JSON if possible.",
    )
    args = parser.parse_args()
    arguments: dict = {}
    for item in args.arg:
        if "=" not in item:
            raise SystemExit(f"Bad --arg {item!r}; expected KEY=VALUE")
        key, raw = item.split("=", 1)
        if raw.startswith('"') and raw.endswith('"'):
            arguments[key] = json.loads(raw)
        elif raw[:1] in "{[":
            arguments[key] = json.loads(raw)
        elif raw in {"true", "false", "null"}:
            arguments[key] = json.loads(raw)
        else:
            try:
                if raw.isdigit() or (raw.startswith("-") and raw[1:].isdigit()):
                    arguments[key] = int(raw)
                else:
                    arguments[key] = raw
            except Exception:
                arguments[key] = raw
    out = call_tool(args.tool, arguments)
    json.dump(out, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
