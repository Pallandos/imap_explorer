from __future__ import annotations

import json
import ssl
from types import SimpleNamespace

import pytest
from imapclient.exceptions import IMAPClientError, LoginError

import imap_map.cli as cli

SERVER_FOLDERS = [
    ((b"\\HasNoChildren",), b"/", "INBOX"),
    ((), b"/", "Archive"),
]


def test_scan_writes_json_prints_tree_and_never_outputs_the_password(
    make_client, namespace_factory, monkeypatch, capsys, tmp_path
):
    monkeypatch.setenv("IMAP_PASSWORD", "s3cret-value")
    fake = make_client(
        folders=SERVER_FOLDERS,
        subscriptions=[((), b"/", "INBOX")],
        capabilities=("IMAP4rev1", "NAMESPACE"),
        namespace=namespace_factory(personal=(("", "/"),)),
        statuses={
            "INBOX": {b"MESSAGES": 2, b"UNSEEN": 1, b"UIDVALIDITY": 5, b"UIDNEXT": 8},
            "Archive": {b"MESSAGES": 10, b"UNSEEN": 0, b"UIDVALIDITY": 3, b"UIDNEXT": 20},
        },
    )
    connect_calls = []

    def fake_connect(**kwargs):
        connect_calls.append(kwargs)
        return fake

    monkeypatch.setattr(cli, "connect", fake_connect)
    output = tmp_path / "map.json"

    code = cli.main(
        [
            "scan",
            "--host",
            "imap.example.test",
            "--user",
            "person@example.test",
            "--json",
            str(output),
        ]
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert fake.logged_out is True
    assert connect_calls == [
        {
            "host": "imap.example.test",
            "port": 993,
            "security": "ssl",
            "timeout": 30.0,
            "username": "person@example.test",
            "password": "s3cret-value",
        }
    ]

    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["schema_version"] == 1
    assert document["server"] == {
        "host": "imap.example.test",
        "port": 993,
        "security": "ssl",
        "username": "person@example.test",
    }
    assert document["delimiter"] == "/"
    folders = {item["name"]: item for item in document["folders"]}
    assert folders["INBOX"]["roles"] == [{"name": "inbox", "source": "inbox"}]
    assert folders["INBOX"]["status"] == {
        "messages": 2,
        "unseen": 1,
        "uidvalidity": 5,
        "uidnext": 8,
    }
    assert folders["Archive"]["roles"] == [{"name": "archive", "source": "inferred"}]
    assert "s3cret-value" not in output.read_text(encoding="utf-8")

    assert "IMAP map: imap.example.test" in captured.out
    assert "├── INBOX  [inbox]  [subscribed]  2 messages, 1 unseen" in captured.out
    assert "└── Archive  [archive?]  10 messages, 0 unseen" in captured.out
    assert "s3cret-value" not in captured.out
    assert "s3cret-value" not in captured.err


def test_scan_reads_connection_details_from_environment_and_custom_password_env(
    make_client, namespace_factory, monkeypatch, capsys, tmp_path
):
    monkeypatch.setenv("IMAP_HOST", "env.example.test")
    monkeypatch.setenv("IMAP_USER", "env-user@example.test")
    monkeypatch.setenv("MY_IMAP_SECRET", "from-custom-env")
    monkeypatch.delenv("IMAP_PASSWORD", raising=False)
    fake = make_client(
        folders=SERVER_FOLDERS,
        subscriptions=[],
        capabilities=("IMAP4rev1", "NAMESPACE"),
        namespace=namespace_factory(personal=(("", "/"),)),
    )
    connect_calls = []
    seen_discover = {}
    real_discover = cli.discover

    def fake_connect(**kwargs):
        connect_calls.append(kwargs)
        return fake

    def recording_discover(client, **kwargs):
        seen_discover.update(kwargs)
        return real_discover(client, **kwargs)

    def fail_if_prompted(_prompt):
        raise AssertionError("getpass must not be called when the env variable exists")

    monkeypatch.setattr(cli, "connect", fake_connect)
    monkeypatch.setattr(cli, "discover", recording_discover)
    monkeypatch.setattr(cli.getpass, "getpass", fail_if_prompted)
    output = tmp_path / "map.json"

    code = cli.main(
        [
            "scan",
            "--security",
            "starttls",
            "--port",
            "1143",
            "--timeout",
            "5",
            "--delay",
            "0.5",
            "--no-status",
            "--password-env",
            "MY_IMAP_SECRET",
            "--json",
            str(output),
        ]
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert connect_calls[0]["host"] == "env.example.test"
    assert connect_calls[0]["username"] == "env-user@example.test"
    assert connect_calls[0]["password"] == "from-custom-env"
    assert connect_calls[0]["port"] == 1143
    assert connect_calls[0]["security"] == "starttls"
    assert connect_calls[0]["timeout"] == 5.0
    assert seen_discover["include_status"] is False
    assert seen_discover["delay"] == 0.5
    assert seen_discover["server"] == {
        "host": "env.example.test",
        "port": 1143,
        "security": "starttls",
        "username": "env-user@example.test",
    }
    assert fake.status_calls == []
    document = json.loads(output.read_text(encoding="utf-8"))
    assert all(item["status"] is None for item in document["folders"])
    assert "messages" not in captured.out


def test_starttls_default_port_is_143(make_client, namespace_factory, monkeypatch, tmp_path):
    monkeypatch.setenv("IMAP_PASSWORD", "pw")
    fake = make_client(
        folders=SERVER_FOLDERS,
        subscriptions=[],
        capabilities=("IMAP4rev1", "NAMESPACE"),
        namespace=namespace_factory(personal=(("", "/"),)),
    )
    connect_calls = []

    def fake_connect(**kwargs):
        connect_calls.append(kwargs)
        return fake

    monkeypatch.setattr(cli, "connect", fake_connect)

    code = cli.main(
        [
            "scan",
            "--host",
            "h",
            "--user",
            "u",
            "--security",
            "starttls",
            "--no-status",
            "--json",
            str(tmp_path / "map.json"),
        ]
    )

    assert code == 0
    assert connect_calls[0]["port"] == 143


def test_explicit_password_env_must_exist(monkeypatch, capsys):
    monkeypatch.delenv("MISSING_SECRET", raising=False)
    code = cli.main(["scan", "--host", "h", "--user", "u", "--password-env", "MISSING_SECRET"])

    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == "error: Environment variable MISSING_SECRET is not set or is empty.\n"


def test_missing_host_is_reported_without_traceback(monkeypatch, capsys):
    monkeypatch.delenv("IMAP_HOST", raising=False)
    monkeypatch.setenv("IMAP_USER", "u")

    code = cli.main(["scan", "--password-env", "NOT_NEEDED"])

    captured = capsys.readouterr()
    assert code == 1
    assert "--host or the IMAP_HOST environment variable is required" in captured.err
    assert "Traceback" not in captured.err


def test_password_prompt_requires_a_terminal_and_nonempty_input(monkeypatch):
    monkeypatch.delenv("IMAP_PASSWORD", raising=False)
    monkeypatch.setattr(cli.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    with pytest.raises(cli.CliError, match="No password available"):
        cli._read_password(None, "person@example.test")

    monkeypatch.setattr(cli.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    prompts = []

    def fake_getpass(prompt):
        prompts.append(prompt)
        return "prompted-secret"

    monkeypatch.setattr(cli.getpass, "getpass", fake_getpass)
    assert cli._read_password(None, "person@example.test") == "prompted-secret"
    assert prompts == ["IMAP password for person@example.test: "]

    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "")
    with pytest.raises(cli.CliError, match="No password was entered"):
        cli._read_password(None, "person@example.test")


def test_login_failure_is_clean_and_does_not_print_a_traceback(monkeypatch, capsys):
    def fake_connect(**_kwargs):
        raise LoginError("[AUTHENTICATIONFAILED] Invalid credentials")

    monkeypatch.setenv("IMAP_PASSWORD", "wrong")
    monkeypatch.setattr(cli, "connect", fake_connect)

    code = cli.main(["scan", "--host", "h", "--user", "u", "--json", "unused.json"])

    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == "error: [AUTHENTICATIONFAILED] Invalid credentials\n"
    assert "Traceback" not in captured.err


def test_connection_is_logged_out_when_discovery_fails(
    make_client, namespace_factory, monkeypatch, capsys
):
    monkeypatch.setenv("IMAP_PASSWORD", "pw")
    fake = make_client(
        folders=SERVER_FOLDERS,
        capabilities=("IMAP4rev1", "NAMESPACE"),
        namespace=namespace_factory(personal=(("", "/"),)),
    )
    monkeypatch.setattr(cli, "connect", lambda **_kwargs: fake)

    def failing_discover(_client, **_kwargs):
        raise IMAPClientError("server went away")

    monkeypatch.setattr(cli, "discover", failing_discover)

    code = cli.main(["scan", "--host", "h", "--user", "u", "--no-status"])

    captured = capsys.readouterr()
    assert code == 1
    assert fake.logged_out is True
    assert "server went away" in captured.err


def test_unwritable_json_path_is_a_clean_error(
    make_client, namespace_factory, monkeypatch, capsys, tmp_path
):
    monkeypatch.setenv("IMAP_PASSWORD", "pw")
    fake = make_client(
        folders=SERVER_FOLDERS,
        capabilities=("IMAP4rev1", "NAMESPACE"),
        namespace=namespace_factory(personal=(("", "/"),)),
    )
    monkeypatch.setattr(cli, "connect", lambda **_kwargs: fake)
    output = tmp_path / "missing" / "map.json"

    code = cli.main(["scan", "--host", "h", "--user", "u", "--no-status", "--json", str(output)])

    captured = capsys.readouterr()
    assert code == 1
    assert f"Could not write {output}" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""


def test_render_subcommand_round_trips_a_saved_map(
    make_client, namespace_factory, monkeypatch, capsys, tmp_path
):
    monkeypatch.setenv("IMAP_PASSWORD", "pw")
    fake = make_client(
        folders=SERVER_FOLDERS,
        capabilities=("IMAP4rev1", "NAMESPACE"),
        namespace=namespace_factory(personal=(("", "/"),)),
    )
    monkeypatch.setattr(cli, "connect", lambda **_kwargs: fake)
    output = tmp_path / "map.json"
    assert (
        cli.main(["scan", "--host", "h", "--user", "u", "--no-status", "--json", str(output)]) == 0
    )
    scan_out = capsys.readouterr().out

    assert cli.main(["render", str(output)]) == 0
    render_out = capsys.readouterr().out
    assert render_out == scan_out


def test_render_errors_are_clean(capsys, tmp_path):
    missing = tmp_path / "missing.json"
    assert cli.main(["render", str(missing)]) == 1
    assert "Could not read" in capsys.readouterr().err

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{not json", encoding="utf-8")
    assert cli.main(["render", str(invalid)]) == 1
    assert "is not valid JSON" in capsys.readouterr().err

    wrong_shape = tmp_path / "wrong.json"
    wrong_shape.write_text('{"hello": "world"}', encoding="utf-8")
    assert cli.main(["render", str(wrong_shape)]) == 1
    assert "is not an imap-map document" in capsys.readouterr().err


class _RecordingImapClient:
    instances: list[_RecordingImapClient] = []
    fail_starttls = False
    fail_login = False

    def __init__(self, host, **kwargs):
        self.host = host
        self.init_kwargs = kwargs
        self.calls = []
        _RecordingImapClient.instances.append(self)

    def starttls(self, ssl_context=None):
        self.calls.append(("starttls", ssl_context))
        if self.fail_starttls:
            raise IMAPClientError("STARTTLS not supported")

    def login(self, username, password):
        self.calls.append(("login", username, password))
        if self.fail_login:
            raise LoginError("bad credentials")

    def logout(self):
        self.calls.append(("logout",))


def test_connect_uses_verified_tls_and_logs_in(monkeypatch):
    _RecordingImapClient.instances = []
    _RecordingImapClient.fail_starttls = False
    _RecordingImapClient.fail_login = False
    monkeypatch.setattr(cli, "IMAPClient", _RecordingImapClient)

    client = cli.connect(
        host="imap.example.test",
        port=993,
        security="ssl",
        timeout=12.5,
        username="user",
        password="pw",
    )

    assert client is _RecordingImapClient.instances[0]
    assert client.init_kwargs["ssl"] is True
    assert client.init_kwargs["port"] == 993
    assert client.init_kwargs["timeout"] == 12.5
    context = client.init_kwargs["ssl_context"]
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert [call[0] for call in client.calls] == ["login"]


def test_connect_starttls_negotiates_before_login(monkeypatch):
    _RecordingImapClient.instances = []
    _RecordingImapClient.fail_starttls = False
    _RecordingImapClient.fail_login = False
    monkeypatch.setattr(cli, "IMAPClient", _RecordingImapClient)

    client = cli.connect(
        host="imap.example.test",
        port=143,
        security="starttls",
        timeout=3.0,
        username="user",
        password="pw",
    )

    assert client.init_kwargs["ssl"] is False
    assert [call[0] for call in client.calls] == ["starttls", "login"]
    assert isinstance(client.calls[0][1], ssl.SSLContext)


def test_connect_logs_out_when_starttls_or_login_fails(monkeypatch):
    _RecordingImapClient.instances = []
    _RecordingImapClient.fail_starttls = True
    _RecordingImapClient.fail_login = False
    monkeypatch.setattr(cli, "IMAPClient", _RecordingImapClient)

    with pytest.raises(IMAPClientError):
        cli.connect(
            host="h",
            port=143,
            security="starttls",
            timeout=3.0,
            username="user",
            password="pw",
        )
    assert [call[0] for call in _RecordingImapClient.instances[-1].calls] == [
        "starttls",
        "logout",
    ]

    _RecordingImapClient.instances = []
    _RecordingImapClient.fail_starttls = False
    _RecordingImapClient.fail_login = True
    monkeypatch.setattr(cli, "IMAPClient", _RecordingImapClient)

    with pytest.raises(LoginError):
        cli.connect(
            host="h",
            port=993,
            security="ssl",
            timeout=3.0,
            username="user",
            password="pw",
        )
    assert [call[0] for call in _RecordingImapClient.instances[-1].calls] == [
        "login",
        "logout",
    ]
