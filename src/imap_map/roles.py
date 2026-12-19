"""Classify folders by purpose, preferring server-provided special-use flags."""

from __future__ import annotations

from collections.abc import Iterable

from .models import Role

# RFC 6154 special-use attributes and the role names used in this tool's output.
SPECIAL_USE_FLAGS: dict[str, str] = {
    "\\all": "all",
    "\\archive": "archive",
    "\\drafts": "drafts",
    "\\flagged": "flagged",
    "\\important": "important",
    "\\junk": "junk",
    "\\sent": "sent",
    "\\trash": "trash",
}

# English-only hints, used solely when the server supplied no special-use
# attribute for a folder. These are guesses and are reported as "inferred".
ROLE_ALIASES: dict[str, frozenset[str]] = {
    "all": frozenset({"all", "all mail"}),
    "archive": frozenset({"archive", "archives"}),
    "drafts": frozenset({"draft", "drafts"}),
    "flagged": frozenset({"flagged", "starred"}),
    "important": frozenset({"important"}),
    "junk": frozenset({"bulk mail", "junk", "junk e-mail", "junk email", "spam"}),
    "sent": frozenset({"sent", "sent items", "sent mail", "sent messages", "sent-mail"}),
    "trash": frozenset({"bin", "deleted", "deleted items", "deleted messages", "trash"}),
}


def leaf_name(name: str, delimiter: str | None) -> str:
    """Return the last hierarchy component, without altering the stored name."""

    text = name.strip()
    if delimiter:
        while text.endswith(delimiter):
            text = text[: -len(delimiter)]
        text = text.rsplit(delimiter, 1)[-1]
    return " ".join(text.split()).casefold()


def derive_roles(name: str, attributes: Iterable[str], delimiter: str | None) -> list[Role]:
    """Derive roles from INBOX, special-use attributes, then name guesses.

    Name-based inference happens only when a folder has no attribute-provided
    role and is not INBOX, so a flag from the server always wins.
    """

    roles: list[Role] = []
    seen: set[str] = set()

    for attribute in attributes:
        if isinstance(attribute, bytes):
            attribute = attribute.decode("utf-8", "replace")
        role_name = SPECIAL_USE_FLAGS.get(attribute.casefold())
        if role_name and role_name not in seen:
            roles.append(Role(role_name, "attribute"))
            seen.add(role_name)

    if name.casefold() == "inbox" and "inbox" not in seen:
        roles.append(Role("inbox", "inbox"))
        seen.add("inbox")

    if not roles:
        leaf = leaf_name(name, delimiter)
        for role_name in sorted(ROLE_ALIASES):
            if leaf in ROLE_ALIASES[role_name] and role_name not in seen:
                roles.append(Role(role_name, "inferred"))
                seen.add(role_name)

    return sorted(roles, key=lambda role: (role.name, role.source))
