"""Minimal model-facing tools, translated to the existing validated records."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any


class ToolSequenceJSONError(ValueError):
    """Malformed JSON, eligible for syntax-only repair before tool validation."""


def tool_contract(schema: dict[str, Any]) -> dict[str, Any]:
    definitions = schema.get("$defs", {})

    def compact(value: Any) -> Any:
        if isinstance(value, list):
            return [compact(item) for item in value]
        if not isinstance(value, dict):
            return value
        if "$ref" in value:
            return compact(definitions[value["$ref"].rsplit("/", 1)[-1]])
        # Property names may themselves be schema metadata words (e.g. a
        # database column's default). Strip metadata only from schema objects.
        return {key: ({name: compact(spec) for name, spec in item.items()}
                      if key == "properties" else compact(item))
                for key, item in value.items()
                if key not in {"title", "description", "default", "$defs"}}

    props = schema.get("properties", {})
    tools: dict[str, Any] = {}

    def add(name: str, parameters: dict[str, Any], required: list[str]) -> None:
        tools[name] = {"parameters": {key: compact(value) for key, value in parameters.items()},
                       "required": required}

    string = {"type": "string"}
    design = "files" in props
    layer = {"enum": ["frontend", "API", "FUNC", "DB", "shared"]}
    if "actions" in props:
        add("read_file", {"path": string}, ["path"])
    if "changes" in props:
        add("edit_file", {"path": string, "old_text": string, "new_text": string, **({"layer": layer} if design else {})},
            ["path", "old_text", "new_text"])
        add("add_file", {"path": string, "content": string, **({"layer": layer} if design else {})},
            ["path", "content", "layer"] if design else ["path", "content"])
        add("delete_file", {"path": string}, ["path"])
    if "tests" in props:
        test = compact(props["tests"]["items"])
        add("register_test", test["properties"], test["required"])
    if "identity_usage" in props:
        usage = compact(definitions["IdentityUsage"])
        add("declare_identity_usage", usage["properties"], usage["required"])
    for field, name, parameter in (("read_shared", "read_shared", "name"),
                                   ("read_shared_groups", "read_shared_group", "id")):
        if field in props and not design:
            add(name, {parameter: string}, [parameter])
    if "shared_need" in props and not design:
        add("request_shared", {"name": string, "need": string}, ["name", "need"])
    if "capability" in props:
        cap = compact(definitions["Capability"])
        add("register_shared", cap["properties"], cap["required"])
    if "database_gap" in props:
        add("report_database_gap", {"need": string}, ["need"])
    if "corrections" in props:
        correction = compact(props["corrections"]["items"])
        add("correct_seed", correction["properties"], correction["required"])
    for field, name in (("entities", "define_entity"), ("facts", "record_persistence_fact"),
                        ("bindings", "bind_entity"), ("tables", "define_table"), ("seeds", "seed_rows")):
        if field in props:
            item = compact(props[field]["items"])
            add(name, item["properties"], item["required"])
    for field, name in (("replace_tables", "replace_table"), ("replace_seed_tables", "replace_seed_rows")):
        if field in props:
            add(name, {"name": string}, ["name"])
    return {"tools": tools}


def tool_return_examples(contract: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Derive placeholder call shapes from the same contract used for validation."""
    def placeholder(spec: dict[str, Any], field: str) -> Any:
        if "enum" in spec:
            return spec["enum"][0]
        if "const" in spec:
            return spec["const"]
        if "anyOf" in spec:
            choice = next((item for item in spec["anyOf"] if item.get("type") != "null"), spec["anyOf"][0])
            return placeholder(choice, field)
        kind = spec.get("type")
        if kind == "object":
            properties = spec.get("properties", {})
            if properties:
                return {key: placeholder(properties[key], key) for key in spec.get("required", [])}
            extra = spec.get("additionalProperties")
            return {"<actual key>": placeholder(extra, "value")} if isinstance(extra, dict) else {}
        if kind == "array":
            return [placeholder(spec.get("items", {}), field)]
        if kind == "boolean":
            return False
        if kind in {"integer", "number"}:
            return 0
        if kind == "null":
            return None
        return f"<actual {field}>"

    examples = {}
    for name, spec in contract.get("tools", {}).items():
        fields = list(spec["required"])
        # Registration must point to real created/reused files, even though the
        # record schema allows omission of the file collections.
        if name == "register_shared":
            fields += [key for key in ("files", "reuse_files") if key in spec["parameters"]]
        examples[name] = [{"tool": name, **{
            key: placeholder(spec["parameters"][key], key) for key in dict.fromkeys(fields)
        }}]
    return examples


_FENCE = re.compile(r"^```(?:json)?\s*\n(.*)\n```$", re.S)


def _strip_reasoning_wrapper(text: str) -> str:
    """Drop leaked chain-of-thought (`...</think>`) and one Markdown fence.

    Some reasoning models occasionally emit their thinking before the answer;
    the tool calls that follow are untouched, so this saves a protocol repair.
    """
    if not isinstance(text, str):
        return text
    stripped = text.rsplit("</think>", 1)[-1].strip()
    fence = _FENCE.match(stripped)
    return fence.group(1).strip() if fence else stripped


_DSML = r"(?:[｜|]\s*DSML\s*[｜|]\s*)?"
_DSML_INVOKE = re.compile(rf'<{_DSML}invoke\s+name="([^"]+)"\s*>(.*?)</{_DSML}invoke\s*>', re.S)
_DSML_PARAM = re.compile(rf'<{_DSML}parameter\s+name="([^"]+)"([^>]*)>(.*?)</{_DSML}parameter\s*>', re.S)


def _native_calls(text: str) -> list[dict[str, Any]] | None:
    """Read DeepSeek's native tool markup (DSML), which some models emit instead of the JSON array.

    Returns None unless the whole block is well formed, so truncated output is still rejected.
    """
    body = text.rsplit("</think>", 1)[-1].strip()
    marker = re.search(r"<[｜|]\s*DSML\s*[｜|]\s*(?:calls|tool_calls|function_calls|invoke)\b", body)
    if marker and not body.startswith(("[", "{")):
        body = body[marker.start():]  # prose before native markup
    if not re.match(rf"<{_DSML}(?:calls|tool_calls|function_calls|invoke)\b", body):
        return _json_stream(body)
    invokes = _DSML_INVOKE.findall(body)
    outside = _DSML_INVOKE.sub("", body)
    if not invokes or re.search(rf"<{_DSML}invoke", outside):
        return _json_stream(body)
    calls = []
    for name, content in invokes:
        call: dict[str, Any] = {"tool": name}
        if _DSML_PARAM.sub("", content).strip():
            return None
        for key, attributes, value in _DSML_PARAM.findall(content):
            if 'string="false"' in attributes:
                try:
                    value = json.loads(value)
                except json.JSONDecodeError:
                    return None
            call[key] = value
        calls.append(call)
    return calls


_STRAY_TAGS = re.compile(rf"^(?:\s*<{_DSML}(?:calls|tool_calls|function_calls)\s*>)+|"
                         rf"(?:\s*</{_DSML}(?:parameter|invoke|calls|tool_calls|function_calls)\s*>)+\s*$")


def _json_stream(text: str) -> list[Any] | None:
    """Read JSON calls surrounded by stray protocol tags, or several arrays/objects in a row."""
    body = _STRAY_TAGS.sub("", text).strip()
    decoder, calls, position = json.JSONDecoder(), [], 0
    while position < len(body):
        try:
            value, position = decoder.raw_decode(body, position)
        except json.JSONDecodeError:
            return None
        if not isinstance(value, (list, dict)):
            return None
        calls.extend(value if isinstance(value, list) else [value])
        while position < len(body) and body[position] in " \t\r\n,":
            position += 1
    return calls or None


def _normalize_calls(sequence: Any) -> Any:
    """Accept equivalent call envelopes: {name, arguments|parameters|input}, OpenAI style and one bare call."""
    if isinstance(sequence, dict):
        wrapper = next((sequence[key] for key in ("tool_calls", "calls", "tools")
                        if len(sequence) == 1 and isinstance(sequence.get(key), list)), None)
        sequence = wrapper if wrapper is not None else [sequence]
    if not isinstance(sequence, list):
        return sequence
    calls = []
    for call in sequence:
        if isinstance(call, dict) and isinstance(call.get("function"), dict):
            call = call["function"]
        if isinstance(call, dict):
            label = next((key for key in ("tool", "name", "tool_name") if isinstance(call.get(key), str)), None)
            envelope = next((key for key in ("arguments", "parameters", "params", "input") if key in call), None)
            if label and envelope and not set(call) - {label, envelope, "id", "type"}:
                params = call[envelope]
                if isinstance(params, str):
                    try:
                        params = json.loads(params)
                    except json.JSONDecodeError:
                        pass
                if isinstance(params, dict) and "tool" not in params:
                    call = {"tool": call[label], **params}
        calls.append(call)
    return calls


def parse_tool_sequence(text: str, schema: dict[str, Any]) -> dict[str, Any]:
    """Reject prose/wrappers and unknown parameters before internal validation."""
    try:
        try:
            sequence = json.loads(text)
        except json.JSONDecodeError:
            sequence = _native_calls(text)
            if sequence is None:
                cleaned = _strip_reasoning_wrapper(text)
                if cleaned == text:
                    raise
                sequence = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        start, end = max(0, exc.pos - 120), min(len(text), exc.pos + 120)
        snippet = json.dumps(text[start:end], ensure_ascii=False)
        raise ToolSequenceJSONError(
            f"Invalid tool-call JSON at line {exc.lineno}, column {exc.colno} "
            f"(character {exc.pos}): {exc.msg}. "
            f"Nearby text (JSON-escaped, starts at character {start}): {snippet}. "
            "Return only a valid JSON array of tool calls, without Markdown or prose."
        ) from exc
    except TypeError as exc:
        raise ValueError("Tool-call response must be JSON text") from exc
    sequence = _normalize_calls(sequence)
    if not isinstance(sequence, list):
        raise ValueError("Expected a tool-call array, not an object")
    tools = tool_contract(schema)["tools"]
    props = schema.get("properties", {})
    result: dict[str, Any] = {field: [] for field in ("entities", "facts", "bindings", "tables", "seeds") if field in props}
    if any(not isinstance(call, dict) or not isinstance(call.get("tool"), str) for call in sequence):
        raise ValueError("Every call must be an object with a string tool name")
    names = [call["tool"] for call in sequence]
    reads = {"read_file", "read_shared", "read_shared_group"}
    if any(name in reads for name in names) and any(name not in reads for name in names):
        raise ValueError("Return reading calls alone, without writes or registrations")
    if "request_shared" in names and len(sequence) != 1:
        raise ValueError("request_shared must be returned alone")
    if "report_database_gap" in names and len(sequence) != 1:
        raise ValueError("report_database_gap must be returned alone")
    for call in sequence:
        if not isinstance(call, dict) or call.get("tool") not in tools:
            raise ValueError("Unknown or unavailable tool")
        name = call["tool"]
        spec = tools[name]
        params = {key: value for key, value in call.items() if key != "tool"}
        unknown = sorted(set(params) - spec["parameters"].keys())
        missing = sorted(set(spec["required"]) - params.keys())
        if unknown or missing:
            example = tool_return_examples({"tools": {name: spec}})[name]
            raise ValueError(
                f"Invalid parameters for {name}: unknown={unknown}, missing={missing}; "
                f"allowed={list(spec['parameters'])}. Parameters belong directly beside tool, "
                "without a parameters/arguments wrapper. Placeholder return example "
                "(replace placeholders with actual values): " + json.dumps(example, ensure_ascii=False)
            )
        params = deepcopy(params)
        if name in {"read_file", "add_file", "edit_file", "delete_file"}:
            layer = params.pop("layer", None)
            if layer is not None:
                if layer not in {"frontend", "API", "FUNC", "DB", "shared"}:
                    raise ValueError(f"Invalid file layer: {layer}")
                result.setdefault("files", {}).setdefault(layer, []).append(params["path"])
            if name == "delete_file":
                params["reason"] = "Model requested removal of an obsolete in-scope file"
            result.setdefault("actions", []).append({"tool": name, **params})
        elif name == "register_test":
            result.setdefault("tests", []).append(params)
        elif name == "declare_identity_usage":
            if "identity_usage" in result:
                raise ValueError("Declare identity usage exactly once")
            result["identity_usage"] = params
        elif name in {"read_shared", "read_shared_group"}:
            field, parameter = ("read_shared", "name") if name == "read_shared" else ("read_shared_groups", "id")
            result.setdefault(field, []).append(params[parameter])
        elif name in {"request_shared", "register_shared", "report_database_gap"}:
            field = {"request_shared": "shared_need", "register_shared": "capability",
                     "report_database_gap": "database_gap"}[name]
            if field in result:
                raise ValueError(f"Only one {name} call is allowed")
            result[field] = ({"name": params["name"], "reason": params["need"]} if name == "request_shared"
                             else params if name == "register_shared" else params["need"])
        elif name == "correct_seed":
            result.setdefault("corrections", []).append(params)
        elif name in {"define_entity", "record_persistence_fact", "bind_entity", "define_table", "seed_rows"}:
            result[{"define_entity": "entities", "record_persistence_fact": "facts",
                    "bind_entity": "bindings", "define_table": "tables", "seed_rows": "seeds"}[name]].append(params)
        else:
            field = "replace_tables" if name == "replace_table" else "replace_seed_tables"
            result.setdefault(field, []).append(params["name"])
    return result
