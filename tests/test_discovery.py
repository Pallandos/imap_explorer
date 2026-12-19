from __future__ import annotations

from datetime import UTC, datetime

from imapclient import IMAPClient
from imapclient.exceptions import IMAPClientAbortError, IMAPClientError

from imap_map.discovery import STATUS_ITEMS, discover
from imap_map.models import Role

SERVER = {
    "host": "imap.example.test",
    "port": 993,
    "security": "ssl",
    "username": "person@example.test",
}
NOW = datetime(2026, 12, 19, 10, 30, 0, tzinfo=UTC)


def gmail_like_folders():
    return [
        ((b"\\HasNoChildren",), b"/", "INBOX"),
        ((), b"/", "INBOX/Receipts"),
        ((b"\\Noselect", b"\\HasChildren"), b"/", "[Gmail]"),
        ((b"\\All", b"\\HasNoChildren"), b"/", "[Gmail]/All Mail"),
        ((b"\\Sent",), b"/", "[Gmail]/Sent Mail"),
        ((), b"/", "[Gmail]/Drafts"),
        ((), b"/", "Archive"),
        ((), b"/", "Café"),
        ((), b"/", "Spam"),
        ((b"\\Trash",), b"/", "Trash"),
        ((b"\\NonExistent",), b"/", "Gone"),
    ]


def gmail_like_subscriptions():
    return [
        ((), b"/", "inbox"),
        ((), b"/", "[Gmail]/All Mail"),
        ((), b"/", "OnlySubscribed"),
    ]


def test_discovers_folders_roles_subscriptions_status_and_metadata(make_client, namespace_factory):
    client = make_client(
        folders=gmail_like_folders(),
        subscriptions=gmail_like_subscriptions(),
        namespace=namespace_factory(personal=(("", "/"),)),
        statuses={
            "INBOX": {
                b"MESSAGES": 42,
                b"UNSEEN": 3,
                b"UIDVALIDITY": 17,
                b"UIDNEXT": 101,
                b"RECENT": 0,
            },
            "Archive": {"messages": "7", "unseen": b"0", "uidvalidity": 2, "uidnext": 9},
            "Café": {},
        },
        status_errors={"[Gmail]/Drafts": IMAPClientError("mailbox is busy")},
    )
    sleeps: list[float] = []

    result = discover(
        client,
        server=SERVER,
        delay=0.25,
        sleep=sleeps.append,
        now=lambda: NOW,
    )

    assert result.generated_at == "2026-12-19T10:30:00Z"
    assert result.server == SERVER
    assert result.capabilities == ["IMAP4rev1", "NAMESPACE", "SPECIAL-USE"]
    assert result.delimiter == "/"
    assert result.namespaces is not None
    assert result.namespaces["personal"][0].prefix == ""
    assert result.namespaces["personal"][0].delimiter == "/"
    assert [folder.name for folder in result.folders] == sorted(
        [entry[2] for entry in gmail_like_folders()] + ["OnlySubscribed"],
        key=lambda name: (name.casefold(), name),
    )

    by_name = {folder.name: folder for folder in result.folders}
    assert len(by_name) == 12
    assert "inbox" not in by_name  # an LSUB case variant must not add a second INBOX

    inbox = by_name["INBOX"]
    assert inbox.selectable is True
    assert inbox.subscribed is True
    assert inbox.roles == [Role("inbox", "inbox")]
    assert inbox.status == {"messages": 42, "unseen": 3, "uidvalidity": 17, "uidnext": 101}
    assert inbox.status_error is None

    container = by_name["[Gmail]"]
    assert container.selectable is False
    assert container.status is None
    assert container.status_error is None
    assert container.roles == []

    all_mail = by_name["[Gmail]/All Mail"]
    assert all_mail.roles == [Role("all", "attribute")]
    assert all_mail.subscribed is True
    assert all_mail.status == {}

    assert by_name["[Gmail]/Sent Mail"].roles == [Role("sent", "attribute")]
    assert by_name["[Gmail]/Sent Mail"].subscribed is False

    drafts = by_name["[Gmail]/Drafts"]
    assert drafts.roles == [Role("drafts", "inferred")]
    assert drafts.status is None
    assert drafts.status_error == "IMAPClientError: mailbox is busy"

    assert by_name["Archive"].roles == [Role("archive", "inferred")]
    assert by_name["Archive"].status == {"messages": 7, "unseen": 0, "uidvalidity": 2, "uidnext": 9}
    assert by_name["Spam"].roles == [Role("junk", "inferred")]
    assert by_name["Trash"].roles == [Role("trash", "attribute")]
    assert by_name["Café"].roles == []
    assert by_name["Café"].status == {}

    subscribed_only = by_name["OnlySubscribed"]
    assert subscribed_only.subscribed is True
    assert subscribed_only.selectable is True

    gone = by_name["Gone"]
    assert gone.selectable is False
    assert gone.status is None

    # INBOX, Receipts, All Mail, Sent Mail, Drafts, Archive, Café, Spam, Trash,
    # OnlySubscribed. Containers and non-existent folders are never queried.
    assert len(client.status_calls) == 10
    assert {what for _name, what in client.status_calls} == {STATUS_ITEMS}
    assert all(name not in {"[Gmail]", "Gone"} for name, _what in client.status_calls)
    assert sleeps == [0.25] * 9
    assert result.warnings == [
        "Status lookup failed for 1 folder(s); see status_error on those folders."
    ]


def test_missing_optional_commands_do_not_prevent_a_map(make_client):
    client = make_client(
        folders=[
            ((b"\\HasNoChildren",), b".", "INBOX"),
            ((), b".", "INBOX.Sent"),
            ((), b".", "INBOX.Archive"),
            ((b"\\Noselect",), b".", "Shared"),
        ],
        capabilities=("IMAP4rev1", "NAMESPACE"),
        namespace_error=IMAPClientError("NAMESPACE failed"),
        lsub_error=IMAPClientError("LSUB failed"),
    )

    result = discover(client, server=SERVER, include_status=False, now=lambda: NOW)

    assert result.namespaces is None
    assert result.delimiter == "."
    by_name = {folder.name: folder for folder in result.folders}
    assert by_name["INBOX.Sent"].roles == [Role("sent", "inferred")]
    assert by_name["INBOX.Archive"].roles == [Role("archive", "inferred")]
    assert by_name["Shared"].selectable is False
    assert all(folder.status is None for folder in result.folders)
    assert all(folder.status_error is None for folder in result.folders)
    assert client.status_calls == []
    assert len(result.warnings) == 2
    assert any("NAMESPACE" in warning for warning in result.warnings)
    assert any("subscribed" in warning for warning in result.warnings)


def test_namespace_command_is_not_called_when_not_advertised(make_client):
    client = make_client(
        folders=[((), None, "INBOX"), ((), None, "Sent")],
        capabilities=("IMAP4rev1",),
        namespace_error=AssertionError("namespace() must not be called"),
    )

    result = discover(client, server=SERVER, include_status=False, now=lambda: NOW)

    assert result.namespaces is None
    assert result.delimiter is None
    assert result.folders[0].delimiter is None
    assert result.folders[1].roles == [Role("sent", "inferred")]
    assert result.warnings == []


def test_empty_star_listing_falls_back_to_percent(make_client):
    client = make_client(
        folders=[],
        fallback_listing=[((), b"/", "INBOX"), ((), b"/", "Archive")],
        capabilities=("IMAP4rev1",),
    )

    result = discover(client, server=SERVER, include_status=False, now=lambda: NOW)

    assert client.list_calls == [("", "*"), ("", "%")]
    assert [folder.name for folder in result.folders] == ["Archive", "INBOX"]
    assert result.delimiter == "/"


class _ImapStub:
    def __init__(self, listing):
        self.listing = listing
        self.commands = []

    def _simple_command(self, *args):
        self.commands.append(args)
        return "OK", [b"unused"]

    def _untagged_response(self, typ, data, name):
        assert name == "LIST"
        return typ, self.listing


def test_non_selectable_containers_do_not_get_inferred_roles(make_client):
    client = make_client(
        folders=[
            ((b"\\Noselect", b"\\HasChildren"), b"/", "Sent"),
            ((), b"/", "Sent/2024"),
            ((b"\\Noselect",), b"/", "Trash"),
            ((b"\\Noselect", b"\\All"), b"/", "Everything"),
        ],
        capabilities=("IMAP4rev1",),
    )

    result = discover(client, server=SERVER, include_status=False, now=lambda: NOW)

    by_name = {folder.name: folder for folder in result.folders}
    assert by_name["Sent"].selectable is False
    assert by_name["Sent"].roles == []
    assert by_name["Trash"].roles == []
    assert by_name["Sent/2024"].roles == []
    # Server-provided attributes are still reported.
    assert by_name["Everything"].roles == [Role("all", "attribute")]


def test_connection_error_stops_remaining_status_lookups(make_client):
    client = make_client(
        folders=[
            ((b"\\HasNoChildren",), b"/", "Archive"),
            ((b"\\HasNoChildren",), b"/", "INBOX"),
            ((b"\\HasNoChildren",), b"/", "Sent"),
        ],
        capabilities=("IMAP4rev1",),
        status_errors={"Archive": IMAPClientAbortError("connection lost")},
    )

    result = discover(client, server=SERVER, now=lambda: NOW)

    by_name = {folder.name: folder for folder in result.folders}
    assert [name for name, _what in client.status_calls] == ["Archive"]
    assert by_name["Archive"].status_error == "IMAPClientAbortError: connection lost"
    assert by_name["INBOX"].status is None
    assert by_name["INBOX"].status_error is None
    assert by_name["Sent"].status is None
    assert len(result.warnings) == 2
    assert "connection-level error" in result.warnings[1]


def test_list_extended_special_use_flags_are_requested_and_merged(make_client):
    class ExtendedClient(type(make_client())):
        folder_encode = True

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._imap = _ImapStub(
                [
                    b'(\\Sent) "/" "Sent Items"',
                    b'(\\Junk) "/" "Bulk"',
                ]
            )

        def _checkok(self, command, typ, data):
            assert command == "LIST"
            assert typ == "OK"

        def _proc_folder_list(self, folder_data):
            return IMAPClient._proc_folder_list(self, folder_data)

    client = ExtendedClient(
        folders=[
            ((b"\\HasNoChildren",), b"/", "INBOX"),
            ((b"\\HasNoChildren",), b"/", "Sent Items"),
            ((b"\\HasNoChildren",), b"/", "Bulk"),
        ],
        subscriptions=[((), b"/", "INBOX")],
        capabilities=("IMAP4rev1", "SPECIAL-USE", "LIST-EXTENDED"),
    )

    result = discover(client, server=SERVER, include_status=False, now=lambda: NOW)

    assert client._imap.commands == [
        ("LIST", '""', '"*"', "RETURN", "(SPECIAL-USE)"),
    ]
    by_name = {folder.name: folder for folder in result.folders}
    assert by_name["Sent Items"].roles == [Role("sent", "attribute")]
    assert by_name["Bulk"].roles == [Role("junk", "attribute")]
    assert result.warnings == []


def test_failed_special_use_request_is_a_warning_not_a_failure(make_client):
    class FailingExtendedClient(type(make_client())):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._imap = _ImapStub([])

        def _checkok(self, command, typ, data):
            raise IMAPClientError("LIST-EXTENDED rejected")

        def _proc_folder_list(self, folder_data):
            return []

    client = FailingExtendedClient(
        folders=[((), b"/", "Sent"), ((), b"/", "INBOX")],
        capabilities=("IMAP4rev1", "SPECIAL-USE", "LIST-EXTENDED"),
    )

    result = discover(client, server=SERVER, include_status=False, now=lambda: NOW)

    by_name = {folder.name: folder for folder in result.folders}
    assert by_name["Sent"].roles == [Role("sent", "inferred")]
    assert len(result.warnings) == 1
    assert "SPECIAL-USE" in result.warnings[0]
