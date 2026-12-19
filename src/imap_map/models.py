"""Data model for an account map and its JSON representation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class Role:
    """A purpose a folder appears to serve.

    ``source`` is one of:
    - ``attribute``: the server advertised a standard special-use flag
    - ``inbox``: the folder is INBOX (matched case-insensitively)
    - ``inferred``: guessed from a common English folder name
    """

    name: str
    source: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "source": self.source}


@dataclass(frozen=True, slots=True)
class NamespaceEntry:
    prefix: str
    delimiter: str | None

    def to_dict(self) -> dict[str, str | None]:
        return {"prefix": self.prefix, "delimiter": self.delimiter}


@dataclass(slots=True)
class FolderInfo:
    name: str
    delimiter: str | None
    attributes: list[str] = field(default_factory=list)
    selectable: bool = True
    subscribed: bool = False
    roles: list[Role] = field(default_factory=list)
    status: dict[str, int] | None = None
    status_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "delimiter": self.delimiter,
            "attributes": list(self.attributes),
            "selectable": self.selectable,
            "subscribed": self.subscribed,
            "roles": [role.to_dict() for role in self.roles],
            "status": dict(self.status) if self.status is not None else None,
            "status_error": self.status_error,
        }


@dataclass(slots=True)
class AccountMap:
    generated_at: str
    server: dict[str, Any]
    capabilities: list[str]
    namespaces: dict[str, list[NamespaceEntry]] | None
    delimiter: str | None
    folders: list[FolderInfo]
    warnings: list[str] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at": self.generated_at,
            "server": dict(self.server),
            "capabilities": list(self.capabilities),
            "namespaces": (
                {
                    kind: [entry.to_dict() for entry in entries]
                    for kind, entries in self.namespaces.items()
                }
                if self.namespaces is not None
                else None
            ),
            "delimiter": self.delimiter,
            "folders": [folder.to_dict() for folder in self.folders],
            "warnings": list(self.warnings),
        }
