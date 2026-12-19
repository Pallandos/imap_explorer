"""Smoke test against a tiny in-process IMAP server, using the real IMAPClient."""

from __future__ import annotations

import re
import socket
import threading
from datetime import UTC, datetime

from imapclient import IMAPClient

from imap_map.discovery import discover
from imap_map.models import Role

CAPABILITIES = "IMAP4rev1 NAMESPACE SPECIAL-USE LIST-EXTENDED"

# Wire (modified UTF-7) names as an IMAP server would send them.
PLAIN_LIST = [
    '(\\HasNoChildren) "/" "INBOX"',
    '(\\Noselect \\HasChildren) "/" "[Gmail]"',
    '(\\HasNoChildren) "/" "[Gmail]/All Mail"',
    '(\\HasNoChildren) "/" "Sent"',
    '(\\HasNoChildren) "/" "Bulk Mail"',
    '(\\HasNoChildren) "/" "Caf&AOk-"',
]

EXTENDED_LIST = [
    '(\\HasNoChildren \\All) "/" "[Gmail]/All Mail"',
    '(\\HasNoChildren \\Sent) "/" "Sent"',
    '(\\HasNoChildren \\Junk) "/" "Bulk Mail"',
]

LSUB = [
    '() "/" "INBOX"',
    '() "/" "[Gmail]/All Mail"',
]

STATUS = {
    "INBOX": (5, 2, 7, 10),
    "[Gmail]/All Mail": (123, 4, 11, 500),
    "Sent": (9, 0, 2, 12),
    "Bulk Mail": (3, 1, 4, 20),
    "Caf&AOk-": (0, 0, 1, 1),
}


class MiniImapServer:
    """One-connection IMAP responder that speaks enough for an account scan."""

    def __init__(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(1)
        self.port = self._sock.getsockname()[1]
        self.commands: list[str] = []
        self.errors: list[BaseException] = []
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def __enter__(self) -> MiniImapServer:
        return self

    def __exit__(self, *_exc_info) -> None:
        self._sock.close()
        self._thread.join(timeout=3)
        if self._thread.is_alive():
            self.errors.append(AssertionError("server thread did not stop"))
        assert not self.errors, self.errors

    @staticmethod
    def _lines(tag: str, keyword: str, untagged: list[str]) -> bytes:
        rows = [f"* {keyword} {row}" for row in untagged]
        rows.append(f"{tag} OK {keyword} completed")
        return ("\r\n".join(rows) + "\r\n").encode("ascii")

    def _respond(self, tag: str, keyword: str, args: str) -> bytes | None:
        if keyword == "CAPABILITY":
            return self._lines(tag, "CAPABILITY", [CAPABILITIES])
        if keyword == "LOGIN":
            return f"{tag} OK LOGIN completed\r\n".encode("ascii")
        if keyword == "NAMESPACE":
            return self._lines(tag, "NAMESPACE", ['(("" "/")) NIL NIL'])
        if keyword == "LIST":
            if "RETURN" in args.upper():
                return self._lines(tag, "LIST", EXTENDED_LIST)
            return self._lines(tag, "LIST", PLAIN_LIST)
        if keyword == "LSUB":
            return self._lines(tag, "LSUB", LSUB)
        if keyword == "STATUS":
            match = re.fullmatch(r'("[^"]*"|\S+) \(([^)]*)\)', args)
            assert match is not None, f"unexpected STATUS syntax: {args!r}"
            mailbox = match.group(1).strip('"')
            messages, unseen, uidvalidity, uidnext = STATUS.get(mailbox, (1, 1, 1, 2))
            response = (
                f'* STATUS "{mailbox}" (MESSAGES {messages} UNSEEN {unseen} '
                f"UIDVALIDITY {uidvalidity} UIDNEXT {uidnext})"
            )
            return self._lines(tag, "STATUS", [response])
        if keyword == "LOGOUT":
            return f"* BYE signing off\r\n{tag} OK LOGOUT completed\r\n".encode("ascii")
        return f"{tag} BAD unsupported command\r\n".encode("ascii")

    def _run(self) -> None:
        try:
            conn, _address = self._sock.accept()
            with conn, conn.makefile("rb") as reader:
                conn.sendall(
                    f"* OK [CAPABILITY {CAPABILITIES}] mini imap ready\r\n".encode("ascii")
                )
                while True:
                    raw = reader.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8").rstrip("\r\n")
                    self.commands.append(line)
                    tag, _sep, rest = line.partition(" ")
                    keyword, _sep, args = rest.partition(" ")
                    response = self._respond(tag, keyword.upper(), args)
                    if response is None:
                        break
                    conn.sendall(response)
                    if keyword.upper() == "LOGOUT":
                        break
        except OSError:
            # The test closes the listening socket in __exit__; an accept()
            # interrupted that way is expected only if the client never came.
            pass
        except BaseException as exc:  # noqa: BLE001 - surfaced by __exit__
            self.errors.append(exc)


def test_real_imapclient_round_trip_for_list_extended_status_and_utf7_names():
    with MiniImapServer() as server:
        client = IMAPClient("127.0.0.1", server.port, ssl=False, timeout=3)
        client.login("person@example.test", "secret")
        try:
            result = discover(
                client,
                server={"host": "127.0.0.1", "port": server.port},
                now=lambda: datetime(2026, 12, 19, 10, 30, tzinfo=UTC),
            )
        finally:
            client.logout()

        commands = list(server.commands)

    assert any(command.split(" ", 1)[1].upper().startswith("LIST ") for command in commands)
    assert any("RETURN (SPECIAL-USE)" in command.upper() for command in commands)
    assert not any("SELECT" in command.upper() for command in commands)
    assert not any("FETCH" in command.upper() for command in commands)

    assert result.delimiter == "/"
    by_name = {folder.name: folder for folder in result.folders}
    assert set(by_name) == {
        "INBOX",
        "[Gmail]",
        "[Gmail]/All Mail",
        "Sent",
        "Bulk Mail",
        "Café",
    }
    assert by_name["INBOX"].subscribed is True
    assert by_name["INBOX"].status == {
        "messages": 5,
        "unseen": 2,
        "uidvalidity": 7,
        "uidnext": 10,
    }
    assert by_name["[Gmail]"].selectable is False
    assert "[Gmail]" not in {command.split('"')[1] for command in commands if "STATUS" in command}
    assert by_name["[Gmail]/All Mail"].roles == [Role("all", "attribute")]
    assert by_name["[Gmail]/All Mail"].subscribed is True
    assert by_name["[Gmail]/All Mail"].status == {
        "messages": 123,
        "unseen": 4,
        "uidvalidity": 11,
        "uidnext": 500,
    }
    assert by_name["Sent"].roles == [Role("sent", "attribute")]
    assert by_name["Bulk Mail"].roles == [Role("junk", "attribute")]
    assert by_name["Café"].roles == []
    assert by_name["Café"].status == {
        "messages": 0,
        "unseen": 0,
        "uidvalidity": 1,
        "uidnext": 1,
    }
    assert result.warnings == []
