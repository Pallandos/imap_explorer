"""Read-only IMAP account discovery."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from imapclient import IMAPClient
from imapclient.exceptions import IMAPClientAbortError, IMAPClientError
from imapclient.imap_utf7 import decode as decode_utf7

from .models import AccountMap, FolderInfo, NamespaceEntry
from .roles import derive_roles

NAMESPACE_KINDS = ("personal", "other", "shared")
STATUS_ITEMS = ("MESSAGES", "UNSEEN", "UIDVALIDITY", "UIDNEXT")
STATUS_FIELDS = {
    "MESSAGES": "messages",
    "UNSEEN": "unseen",
    "UIDVALIDITY": "uidvalidity",
    "UIDNEXT": "uidnext",
}
NON_SELECTABLE_FLAGS = {"\\noselect", "\\nonexistent"}


@dataclass(slots=True)
class _RawFolder:
    name: str
    delimiter: str | None
    attributes: list[str] = field(default_factory=list)


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _folder_name(value: Any) -> str:
    if isinstance(value, bytes):
        return decode_utf7(value)
    return str(value)


def _delimiter(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        text = value.decode("ascii", "replace")
    else:
        text = str(value)
    return text or None


def _merge_attributes(existing: list[str], incoming: list[str]) -> list[str]:
    seen = {item.casefold() for item in existing}
    for item in incoming:
        key = item.casefold()
        if key not in seen:
            existing.append(item)
            seen.add(key)
    return existing


def _merge_listing(
    raw: dict[str, _RawFolder],
    listing: Any,
    *,
    merge_attributes: bool = True,
) -> None:
    """Add LIST/LSUB entries to ``raw`` without ever reconstructing folder names."""

    for flags, delimiter, name in listing or ():
        folder_name = _folder_name(name)
        if not folder_name:
            continue
        folder_delimiter = _delimiter(delimiter)
        attributes = [flag for flag in (_text(item).strip() for item in (flags or ())) if flag]

        existing = raw.get(folder_name)
        if existing is None:
            raw[folder_name] = _RawFolder(folder_name, folder_delimiter, attributes)
            continue

        if existing.delimiter is None and folder_delimiter is not None:
            existing.delimiter = folder_delimiter
        if merge_attributes:
            _merge_attributes(existing.attributes, attributes)


def _normalise_capabilities(capabilities: Any) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for item in capabilities or ():
        text = _text(item).strip()
        key = text.upper()
        if text and key not in seen:
            result.append(text)
            seen.add(key)
    return result


def _normalise_namespace(namespace: Any) -> dict[str, list[NamespaceEntry]]:
    result: dict[str, list[NamespaceEntry]] = {}
    for kind in NAMESPACE_KINDS:
        entries = getattr(namespace, kind, None)
        if entries is None and isinstance(namespace, dict):
            entries = namespace.get(kind)
        converted: list[NamespaceEntry] = []
        for prefix, delimiter in entries or ():
            converted.append(
                NamespaceEntry(
                    prefix=_folder_name(prefix) if prefix is not None else "",
                    delimiter=_delimiter(delimiter),
                )
            )
        result[kind] = converted
    return result


def _try_special_use_listing(client: IMAPClient) -> Any | None:
    """Ask for explicit SPECIAL-USE flags when the server supports LIST-EXTENDED.

    IMAPClient 3.x does not expose LIST-EXTENDED return options publicly, so
    this uses its guarded protocol hooks. Callers treat any failure as
    non-fatal because the plain LIST response is already available.
    """

    imap = getattr(client, "_imap", None)
    simple_command = getattr(imap, "_simple_command", None)
    untagged_response = getattr(imap, "_untagged_response", None)
    checkok = getattr(client, "_checkok", None)
    process_list = getattr(client, "_proc_folder_list", None)
    if not all(callable(fn) for fn in (simple_command, untagged_response, process_list)):
        return None

    typ, data = simple_command("LIST", '""', '"*"', "RETURN", "(SPECIAL-USE)")
    if callable(checkok):
        checkok("LIST", typ, data)
    elif typ != "OK":
        raise IMAPClientError(f"LIST-EXTENDED failed: {_text(data)}")
    _typ, untagged = untagged_response(typ, data, "LIST")
    return process_list(untagged)


def _describe_error(exc: BaseException) -> str:
    text = str(exc).strip()
    # Some IMAPClient exceptions are aliases of imaplib classes with unhelpful
    # names such as "error" or "abort".
    names = {
        "error": "IMAPClientError",
        "abort": "IMAPClientAbortError",
        "readonly": "IMAPClientReadOnlyError",
    }
    name = names.get(type(exc).__name__, type(exc).__name__)
    message = f"{name}: {text}" if text else name
    return message[:500]


def _is_subscribed(name: str, subscribed_names: set[str]) -> bool:
    if name in subscribed_names:
        return True
    if name.casefold() == "inbox":
        return any(candidate.casefold() == "inbox" for candidate in subscribed_names)
    return False


def _is_selectable(attributes: list[str]) -> bool:
    return not any(attribute.casefold() in NON_SELECTABLE_FLAGS for attribute in attributes)


def _normalise_status(response: Any) -> dict[str, int]:
    values: dict[str, int] = {}
    for key, value in dict(response or {}).items():
        name = _text(key).strip().upper()
        output_name = STATUS_FIELDS.get(name)
        if output_name is None:
            continue
        try:
            values[output_name] = int(value)
        except (TypeError, ValueError):
            continue
    return {name: values[name] for name in STATUS_FIELDS.values() if name in values}


def _choose_delimiter(
    namespaces: dict[str, list[NamespaceEntry]] | None,
    folders: list[_RawFolder],
) -> str | None:
    """Pick the account's main hierarchy delimiter from observed LIST entries."""

    counts: dict[str, int] = {}
    for folder in folders:
        if folder.delimiter is not None:
            counts[folder.delimiter] = counts.get(folder.delimiter, 0) + 1
    if not counts:
        return None

    highest = max(counts.values())
    leaders = [delimiter for delimiter, count in counts.items() if count == highest]
    personal = {
        entry.delimiter
        for entry in (namespaces or {}).get("personal", [])
        if entry.delimiter is not None
    }
    for delimiter in leaders:
        if delimiter in personal:
            return delimiter
    return leaders[0]


def _utc_timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def discover(
    client: IMAPClient,
    *,
    server: dict[str, Any],
    include_status: bool = True,
    delay: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] | None = None,
) -> AccountMap:
    """Map the authenticated account using read-only IMAP commands only."""

    warnings: list[str] = []

    capabilities = _normalise_capabilities(client.capabilities())
    capability_names = {capability.upper() for capability in capabilities}

    namespaces: dict[str, list[NamespaceEntry]] | None = None
    if "NAMESPACE" in capability_names:
        try:
            namespaces = _normalise_namespace(client.namespace())
        except Exception as exc:  # optional command: keep mapping from LIST
            warnings.append(f"Could not read NAMESPACE: {_describe_error(exc)}")

    raw: dict[str, _RawFolder] = {}
    listing = list(client.list_folders("", "*"))
    if not listing:
        # A few servers handle '%' more reliably than '*'. Try once before
        # concluding the account is empty.
        listing = list(client.list_folders("", "%"))
    _merge_listing(raw, listing)

    if {"LIST-EXTENDED", "SPECIAL-USE"} <= capability_names:
        try:
            special_use_listing = _try_special_use_listing(client)
        except Exception as exc:  # plain LIST already succeeded
            warnings.append(f"Could not request SPECIAL-USE flags: {_describe_error(exc)}")
        else:
            if special_use_listing is not None:
                _merge_listing(raw, special_use_listing)

    subscribed_names: set[str] = set()
    try:
        subscription_listing = list(client.list_sub_folders("", "*"))
    except Exception as exc:  # subscriptions are useful metadata, not essential
        warnings.append(f"Could not list subscribed folders: {_describe_error(exc)}")
    else:
        # LSUB can occasionally mention a subscribed folder that LIST omitted.
        # Include it, but let LIST remain authoritative for flags and delimiter.
        has_inbox = any(name.casefold() == "inbox" for name in raw)
        missing_subscriptions = []
        for flags, delimiter, name in subscription_listing:
            folder_name = _folder_name(name)
            if not folder_name:
                continue
            subscribed_names.add(folder_name)
            if folder_name in raw:
                continue
            if has_inbox and folder_name.casefold() == "inbox":
                continue  # do not add a second INBOX because of a case difference
            missing_subscriptions.append((flags, delimiter, folder_name))

        _merge_listing(raw, missing_subscriptions, merge_attributes=False)

    raw_folders = sorted(raw.values(), key=lambda folder: (folder.name.casefold(), folder.name))
    delimiter = _choose_delimiter(namespaces, raw_folders)

    folders: list[FolderInfo] = []
    for entry in raw_folders:
        selectable = _is_selectable(entry.attributes)
        roles = derive_roles(entry.name, entry.attributes, entry.delimiter)
        if not selectable:
            # A container cannot be the Sent or Archive mailbox itself; keep
            # server-provided attributes but drop name-based guesses.
            roles = [role for role in roles if role.source != "inferred"]
        folders.append(
            FolderInfo(
                name=entry.name,
                delimiter=entry.delimiter,
                attributes=list(entry.attributes),
                selectable=selectable,
                subscribed=_is_subscribed(entry.name, subscribed_names),
                roles=roles,
            )
        )

    if include_status:
        status_failures = 0
        attempted = 0
        connection_error = False
        for folder in folders:
            if not folder.selectable:
                continue
            if attempted and delay > 0:
                sleep(delay)
            attempted += 1
            try:
                response = client.folder_status(folder.name, list(STATUS_ITEMS))
                folder.status = _normalise_status(response)
            except Exception as exc:
                folder.status_error = _describe_error(exc)
                status_failures += 1
                if isinstance(exc, (OSError, EOFError, IMAPClientAbortError)):
                    # The connection is gone; don't wait for a timeout on every
                    # remaining folder just to collect counts.
                    connection_error = True
                    break
        if status_failures:
            warnings.append(
                f"Status lookup failed for {status_failures} folder(s); "
                "see status_error on those folders."
            )
        if connection_error:
            warnings.append(
                "Status collection stopped after a connection-level error; "
                "remaining folders were not checked."
            )

    moment = now() if now is not None else datetime.now(UTC)
    return AccountMap(
        generated_at=_utc_timestamp(moment),
        server=dict(server),
        capabilities=capabilities,
        namespaces=namespaces,
        delimiter=delimiter,
        folders=folders,
        warnings=warnings,
    )
