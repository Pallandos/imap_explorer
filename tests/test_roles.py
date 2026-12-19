from __future__ import annotations

from imap_map.models import Role
from imap_map.roles import derive_roles, leaf_name


def test_standard_special_use_flags_are_case_insensitive_and_deduplicated():
    roles = derive_roles(
        "Whatever",
        [b"\\Sent", "\\sent", "\\HasNoChildren", "\\Archive"],
        "/",
    )
    assert roles == [Role("archive", "attribute"), Role("sent", "attribute")]


def test_inbox_is_recognized_case_insensitively_and_never_inferred():
    assert derive_roles("InBoX", ["\\HasNoChildren"], ".") == [Role("inbox", "inbox")]
    assert derive_roles("INBOX", ["\\Sent"], "/") == [
        Role("inbox", "inbox"),
        Role("sent", "attribute"),
    ]
    assert derive_roles("Archive/Inbox", [], "/") == []


def test_english_name_hints_are_marked_inferred():
    assert derive_roles("Sent Items", [], "/") == [Role("sent", "inferred")]
    assert derive_roles("INBOX.Sent", [], ".") == [Role("sent", "inferred")]
    assert derive_roles("Archive/", [], "/") == [Role("archive", "inferred")]
    assert derive_roles("Bulk Mail", [], "/") == [Role("junk", "inferred")]
    assert derive_roles("Starred", [], "/") == [Role("flagged", "inferred")]
    assert derive_roles("Deleted Items", [], None) == [Role("trash", "inferred")]


def test_unknown_or_localized_names_are_not_guessed():
    assert derive_roles("Entwürfe", [], "/") == []
    assert derive_roles("Éléments envoyés", [], "/") == []
    assert derive_roles("My Sent Folder", [], "/") == []


def test_server_attributes_suppress_name_inference():
    assert derive_roles("Trash", ["\\Archive"], "/") == [Role("archive", "attribute")]


def test_names_are_split_only_on_the_reported_delimiter():
    assert leaf_name("Sent/Archive", ".") == "sent/archive"
    assert derive_roles("Sent/Archive", [], ".") == []
    assert derive_roles("Sent/Archive", [], "/") == [Role("archive", "inferred")]
