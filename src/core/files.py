from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from arcbench_agent_runtime.jsonio import read_json, write_json_atomic


def normalize_windows_extended_prefix_text(value: str | Path | None) -> str:
    """Normalize separators and Windows extended prefixes for path comparisons."""
    text = str(value or "").strip().replace("\\", "/")
    if text.startswith("//?/UNC/"):
        return "//" + text[len("//?/UNC/"):]
    if text.startswith("//?/"):
        return text[len("//?/"):]
    return text


def load_requirements(requirement_path: str | os.PathLike[str]) -> dict[str, Any]:
    path = Path(requirement_path)
    with path.open("r", encoding="utf-8") as file:
        payload = yaml.safe_load(file) or {}
    if not isinstance(payload, dict):
        raise ValueError(f"Requirement file must contain a mapping: {path}")
    if isinstance(payload.get("root"), dict):
        payload = payload["root"]
    if "id" not in payload and isinstance(payload.get("requirement"), dict):
        payload = payload["requirement"]
    if not str(payload.get("id", "")).strip():
        raise ValueError(f"Requirement root node id is missing: {path}")
    normalize_requirement_descriptions(payload)
    from arcbench_agent_runtime.requirement_contracts import resolve_requirement_contracts
    return resolve_requirement_contracts(payload)


def normalize_requirement_descriptions(node: dict[str, Any]) -> None:
    """Accept structured descriptions ``{text, image: [{id, reference, page}]}``.

    ARC-Bench packages describe each node with a mapping instead of a string.
    Downstream stages expect a plain description whose screenshots appear as
    Markdown images; without this the mapping was stringified (Python repr) and
    no visual reference was ever analysed. Image ids are kept so scenario steps
    citing ``\\ref[image](IMG-...)`` can be resolved by the model.
    """
    description = node.get("description")
    if isinstance(description, dict):
        text = str(description.get("text") or "").strip()
        lines: list[str] = []
        for image in description.get("image") or []:
            if isinstance(image, str):
                image = {"reference": image}
            if not isinstance(image, dict):
                continue
            reference = str(image.get("reference") or image.get("path") or "").strip()
            if not reference:
                continue
            image_id = str(image.get("id") or "").strip()
            page = str(image.get("page") or "").strip()
            label = image_id or Path(reference).stem
            suffix = f" (page: {page})" if page else ""
            lines.append(f"- {label}{suffix}: ![{label}]({reference})")
        if lines:
            text += ("\n\n" if text else "") + "Visual references (layout/style only):\n" + "\n".join(lines)
        node["description"] = text
    for child in node.get("children") or []:
        if isinstance(child, dict):
            normalize_requirement_descriptions(child)


def read_json_file(path: str | os.PathLike[str]) -> dict[str, Any] | None:
    return read_json(Path(path))


def write_json_file(path: str | os.PathLike[str], payload: dict[str, Any]) -> None:
    write_json_atomic(Path(path), payload)
