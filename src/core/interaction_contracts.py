"""Derive explicit interaction contracts from prose requirements.

ARC already treats ``interactions`` (role + exact accessible name) on a node as an
authoritative public contract for DESIGN, test generation and TDD. Requirement
packages written only in prose (e.g. ARC-Bench) never supply them, so control
semantics were left to whatever the model inferred - often from screenshots,
which show appearance but not role (a "Take a note" launcher drawn as an input).

This stage reads each top-level requirement group once, extracts only the
public controls/regions the prose and Given/When/Then steps explicitly name, and
attaches them to the leaf nodes that lack interactions. It never invents
features, and nodes with author-supplied interactions are left untouched.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any, Awaitable, Callable

from core.files import read_json_file, write_json_file

LogCallback = Callable[..., Awaitable[None] | None]
PROMPT_VERSION = "interaction-contracts-v2"
ROLES = {
    "button", "link", "menuitem", "menuitemcheckbox", "menuitemradio", "tab", "checkbox", "radio", "switch",
    "textbox", "searchbox", "combobox", "listbox", "option", "spinbutton", "slider",
    "heading", "region", "group", "navigation", "dialog", "alertdialog", "status", "alert",
    "list", "listitem", "row", "table", "article", "form", "banner", "main", "complementary", "img",
}

SYSTEM_PROMPT = """You convert prose software requirements into explicit public interaction contracts.
For each requirement node supplied, list the user-facing controls and named regions that its description
and its Given/When/Then steps EXPLICITLY name and that a user or an accessibility-based acceptance test
must find. Return JSON only: {"nodes":[{"req_id":"...","interactions":[{"id":"...","role":"...",
"accessible_name":"...","within":"...","states":["..."],"evidence":"..."}]}]}.

Rules:
- accessible_name is the exact wording used in the requirement (keep case and punctuation, no quotes).
  Use {title} for a per-item dynamic name such as a record title, never an example value.
  Wording that describes WHICH item to use rather than quoting its label (a relative date, "the first
  result", "the selected seat") is not a name: use a placeholder for the real value, e.g. {full date}
  for a calendar day, {record title} for a row.
- role is a WAI-ARIA role. Something the user is told to use, click, press, choose, open, select or
  activate is an action: button (or link when it navigates to a destination/page, menuitem when chosen
  from an opened menu, tab when it is a tab). A screenshot showing an action as an input does not make it
  a textbox. Named text inputs are textbox (searchbox for search); named on/off options are checkbox or
  switch; headings/sections are heading or region; notifications/messages are status (alert for errors).
- within names the containing region/dialog/menu/notification when the text places the control inside one
  (e.g. an Undo action "within" a "Note deleted" notification -> within: "Note deleted"); else "".
  A page, screen or route is NOT a container: never write "homepage" or "login page" as within. Entries
  available across the application (global navigation, header, account menu) belong to the banner or
  navigation the text names, else "", even when a scenario happens to use them from one page.
- states lists required observable states using ARIA terms only when the text requires them
  (expanded, collapsed, selected, current, pressed, checked, disabled).
- evidence quotes the short phrase that justifies the entry.
- Only include what the text states. Do not invent features, generic layout, data rows or test IDs.
  Prefer 3-15 entries per node. Use [] for a node that names no public controls.
- id: short kebab-case unique within the node.
"""


def _text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("text") or "")
    return str(value or "")


def _leaves(node: dict[str, Any]) -> list[dict[str, Any]]:
    children = [child for child in node.get("children") or [] if isinstance(child, dict)]
    if not children:
        return [node]
    return [leaf for child in children for leaf in _leaves(child)]


def _node_brief(node: dict[str, Any]) -> dict[str, Any]:
    scenarios = []
    for scenario in node.get("scenarios") or []:
        if not isinstance(scenario, dict):
            continue
        steps = []
        for step in scenario.get("steps") or []:
            if isinstance(step, dict):
                steps.append({key: step[key] for key in ("Given", "When", "Then", "keyword", "content") if key in step})
        scenarios.append({"name": scenario.get("name", ""), "steps": steps})
    description = re.sub(r"\n\nVisual references \(layout/style only\):.*\Z", "", _text(node.get("description")), flags=re.S)
    return {"req_id": node.get("id"), "name": node.get("name", ""), "description": description, "scenarios": scenarios}


_PAGE_SCOPE = re.compile(r"^(?:the\s+)?(?:[\w-]+\s+){0,3}(?:home\s?page|page|screen|site|website|application|app)$", re.I)
_RELATIVE_NAME = re.compile(r"\b(?:\d+|one|two|three|four|five|six|seven|ten)\s+(?:days?|weeks?|months?)\s+"
                            r"(?:from|after|before|ago|later)\b", re.I)


def _sanitize(items: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        name = str(item.get("accessible_name") or "").strip().strip('"\'')
        # A relative description ("two days from today") is test data, not a label.
        if role not in ROLES or not name or _RELATIVE_NAME.search(name):
            continue
        base = re.sub(r"[^a-z0-9]+", "-", str(item.get("id") or f"{role}-{name}").lower()).strip("-") or role
        ident, suffix = base, 2
        while ident in seen:
            ident, suffix = f"{base}-{suffix}", suffix + 1
        seen.add(ident)
        entry: dict[str, Any] = {"id": ident, "role": role, "accessible_name": name, "source": "derived-from-prose"}
        within = str(item.get("within") or "").strip()
        if within and not _PAGE_SCOPE.match(within):  # a page is not an ARIA container
            entry["within"] = within
        states = [str(s).strip().lower() for s in item.get("states") or [] if str(s).strip()]
        if states:
            entry["states"] = states
        evidence = str(item.get("evidence") or "").strip()
        if evidence:
            entry["evidence"] = evidence[:200]
        result.append(entry)
    return result[:30]


def _parse(content: str) -> dict[str, Any]:
    text = content.strip()
    text = re.sub(r"^<think>.*?</think>", "", text, flags=re.S).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in response")
    payload = json.loads(text[start:end + 1])
    if not isinstance(payload, dict) or not isinstance(payload.get("nodes"), list):
        raise ValueError("response must be {\"nodes\": [...]} ")
    return payload


async def _derive_group(model: Any, group: list[dict[str, Any]], workspace: str) -> dict[str, list[dict[str, Any]]]:
    from agents.model.native_openai import generate_text
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"nodes": [_node_brief(node) for node in group]}, ensure_ascii=False)},
    ]
    stage = "INTERACTION_CONTRACTS_" + "_".join(str(node.get("id")) for node in group[:1])
    last_error: Exception | None = None
    for attempt in range(2):
        content = await generate_text(model, messages, stage=stage + (f"_RETRY{attempt}" if attempt else ""),
                                      workspace_root=workspace)
        try:
            payload = _parse(content)
            ids = {str(node.get("id")) for node in group}
            return {str(item.get("req_id")): _sanitize(item.get("interactions"))
                    for item in payload["nodes"] if isinstance(item, dict) and str(item.get("req_id")) in ids}
        except (ValueError, json.JSONDecodeError) as exc:
            last_error = exc
            messages = [*messages, {"role": "assistant", "content": content[:4000]},
                        {"role": "user", "content": f"Invalid response ({exc}). Return only the JSON object."}]
    raise ValueError(f"interaction contract extraction failed: {last_error}")


async def attach_interaction_contracts(requirement_tree: dict[str, Any], *, workspace_path: str,
                                       revision: str, log_cb: LogCallback | None = None) -> int:
    """Attach derived interactions in place; returns the number of nodes updated.

    Disabled with ARC_DERIVE_INTERACTIONS=0. Results are cached per requirement revision
    in .arc/interaction_contracts.json so resumed runs do not repeat model calls.
    """
    if os.environ.get("ARC_DERIVE_INTERACTIONS", "1").strip().lower() in {"0", "false", "no"}:
        return 0

    async def log(message: str, status: str | None = None) -> None:
        if log_cb is None:
            return
        result = log_cb("InteractionContracts", message, status, None)
        if hasattr(result, "__await__"):
            await result

    cache_path = Path(workspace_path) / ".arc" / "interaction_contracts.json"
    cache = read_json_file(cache_path) or {}
    derived: dict[str, list[dict[str, Any]]] = {}
    if cache.get("revision") == revision and cache.get("prompt_version") == PROMPT_VERSION:
        derived = cache.get("nodes") or {}
    else:
        groups = []
        for child in requirement_tree.get("children") or [requirement_tree]:
            if not isinstance(child, dict):
                continue
            leaves = [leaf for leaf in _leaves(child) if leaf.get("interactions") is None]
            for offset in range(0, len(leaves), 8):  # bound output size per call
                groups.append(leaves[offset:offset + 8])
        if not groups:
            return 0
        from agents.model.factory import create_arc_chat_model
        model = create_arc_chat_model(os.environ.get("MODEL", "openai:gpt-5.4"))
        await log(f"Deriving interaction contracts for {sum(map(len, groups))} leaf node(s) in {len(groups)} call(s).")
        limit = asyncio.Semaphore(max(1, int(os.environ.get("ARC_INTERACTION_CONCURRENCY", "4") or 4)))

        async def run(group: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
            async with limit:
                try:
                    return await _derive_group(model, group, workspace_path)
                except Exception as exc:  # contracts are an aid; never block compilation
                    await log(f"Interaction extraction skipped for {[n.get('id') for n in group]}: {exc}", "warning")
                    return {}

        for result in await asyncio.gather(*(run(group) for group in groups)):
            derived.update(result)
        write_json_file(cache_path, {"revision": revision, "prompt_version": PROMPT_VERSION, "nodes": derived})

    updated = 0

    def walk(node: dict[str, Any]) -> None:
        nonlocal updated
        items = derived.get(str(node.get("id")))
        if items and node.get("interactions") is None and not node.get("children"):
            node["interactions"] = items
            updated += 1
        for child in node.get("children") or []:
            if isinstance(child, dict):
                walk(child)

    walk(requirement_tree)
    await log(f"Attached derived interaction contracts to {updated} leaf node(s).")
    return updated
