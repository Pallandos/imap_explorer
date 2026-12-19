"""Render an account map as a terminal-friendly tree."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class _TreeNode:
    label: str
    folder: dict[str, Any] | None = None
    children: dict[tuple[str, str], _TreeNode] = field(default_factory=dict)


def safe_text(value: Any) -> str:
    """Escape control and format characters so server data cannot move the cursor."""

    text = value if isinstance(value, str) else str(value)
    parts: list[str] = []
    named = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}
    for character in text:
        if character in named:
            parts.append(named[character])
        elif (
            ord(character) < 32
            or ord(character) == 127
            or unicodedata.category(character) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        ):
            codepoint = ord(character)
            if codepoint <= 0xFFFF:
                parts.append(f"\\u{codepoint:04x}")
            else:
                parts.append(f"\\U{codepoint:08x}")
        else:
            parts.append(character)
    return "".join(parts)


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return singular if count == 1 else (plural or f"{singular}s")


def _segments(name: str, delimiter: str | None) -> list[str]:
    if not delimiter:
        return [name]
    parts = [part for part in name.split(delimiter) if part]
    return parts or [name]


def _insert(root: _TreeNode, folder: dict[str, Any]) -> None:
    name = str(folder.get("name", ""))
    segments = _segments(name, folder.get("delimiter"))
    node = root

    for index, segment in enumerate(segments):
        terminal = index == len(segments) - 1
        key = (segment, "")
        child = node.children.get(key)
        if child is None:
            child = _TreeNode(segment)
            node.children[key] = child

        if terminal:
            if child.folder is None:
                child.folder = folder
            else:
                # Two distinct mailbox names can collapse to the same display
                # path (for example a trailing delimiter). Show both rather
                # than dropping one.
                unique = name
                suffix = 2
                collision_key = (segment, unique)
                while collision_key in node.children:
                    collision_key = (segment, f"{unique}\0{suffix}")
                    suffix += 1
                node.children[collision_key] = _TreeNode(segment, folder=folder)
            return

        node = child


def _sort_key(item: tuple[tuple[str, str], _TreeNode]) -> tuple[int, str, str, str]:
    (segment, unique), _node = item
    return (0 if segment.casefold() == "inbox" else 1, segment.casefold(), segment, unique)


def _status_text(status: dict[str, Any]) -> str:
    parts: list[str] = []
    messages = status.get("messages")
    if isinstance(messages, int):
        parts.append(f"{messages:,} {_plural(messages, 'message')}")
    unseen = status.get("unseen")
    if isinstance(unseen, int):
        parts.append(f"{unseen:,} unseen")
    return ", ".join(parts)


def _folder_detail(folder: dict[str, Any]) -> str:
    groups: list[str] = []

    role_tokens: list[str] = []
    for role in folder.get("roles") or []:
        if not isinstance(role, dict):
            continue
        role_name = role.get("name")
        if not isinstance(role_name, str) or not role_name:
            continue
        token = safe_text(role_name) + ("?" if role.get("source") == "inferred" else "")
        role_tokens.append(f"[{token}]")
    if role_tokens:
        groups.append(" ".join(role_tokens))

    if folder.get("subscribed"):
        groups.append("[subscribed]")

    if not folder.get("selectable", True):
        attributes = {str(item).casefold() for item in (folder.get("attributes") or [])}
        if "\\nonexistent" in attributes:
            groups.append("(non-existent)")
        elif "\\noselect" in attributes:
            groups.append("(container)")
        else:
            groups.append("(non-selectable)")
    else:
        status_error = folder.get("status_error")
        status = folder.get("status")
        if isinstance(status_error, str) and status_error:
            groups.append(f"status error: {safe_text(status_error)}")
        elif isinstance(status, dict):
            text = _status_text(status)
            if text:
                groups.append(text)
            elif not status:
                groups.append("status unavailable")

    return "  " + "  ".join(groups) if groups else ""


def _render_node(node: _TreeNode, prefix: str, is_last: bool, lines: list[str]) -> None:
    connector = "└── " if is_last else "├── "
    lines.append(f"{prefix}{connector}{safe_text(node.label)}{_folder_detail(node.folder or {})}")
    child_prefix = prefix + ("    " if is_last else "│   ")
    children = sorted(node.children.items(), key=_sort_key)
    for index, (_key, child) in enumerate(children):
        _render_node(child, child_prefix, index == len(children) - 1, lines)


def render_map(mapping: dict[str, Any]) -> str:
    """Return a human-readable tree for a map document."""

    folders = [folder for folder in (mapping.get("folders") or []) if isinstance(folder, dict)]
    server = mapping.get("server") if isinstance(mapping.get("server"), dict) else {}
    host = safe_text(server.get("host") or "unknown host")

    lines = [f"IMAP map: {host}"]

    meta: list[str] = []
    generated_at = mapping.get("generated_at")
    if isinstance(generated_at, str) and generated_at:
        meta.append(f"generated {safe_text(generated_at)}")
    delimiter = mapping.get("delimiter")
    if isinstance(delimiter, str) and delimiter:
        meta.append(f"delimiter {safe_text(delimiter)!r}")
    else:
        meta.append("no hierarchy delimiter")
    lines.append(" | ".join(meta))

    selectable = sum(1 for folder in folders if folder.get("selectable", True))
    non_selectable = len(folders) - selectable
    folder_word = _plural(len(folders), "folder")
    lines.append(
        f"{len(folders)} {folder_word} ({selectable} selectable, {non_selectable} non-selectable)"
    )
    lines.append("")

    if not folders:
        lines.append("(no folders returned)")
    else:
        root = _TreeNode("")
        for folder in folders:
            _insert(root, folder)
        roots = sorted(root.children.items(), key=_sort_key)
        for index, (_key, node) in enumerate(roots):
            _render_node(node, "", index == len(roots) - 1, lines)

    warnings = [warning for warning in (mapping.get("warnings") or []) if warning]
    if warnings:
        lines.append("")
        lines.append("Warnings:")
        lines.extend(f"- {safe_text(warning)}" for warning in warnings)

    return "\n".join(lines) + "\n"
