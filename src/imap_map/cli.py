"""Command-line interface for imap-map."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import ssl
import sys
from collections.abc import Sequence
from pathlib import Path

from imapclient import IMAPClient
from imapclient.exceptions import IMAPClientError

from . import __version__
from .discovery import discover
from .render import render_map, safe_text

DEFAULT_OUTPUT = "imap-map.json"
DEFAULT_PASSWORD_ENV = "IMAP_PASSWORD"
DEFAULT_TIMEOUT = 30.0
DEFAULT_PORTS = {"ssl": 993, "starttls": 143}


class CliError(Exception):
    """A problem that should be shown to the user without a traceback."""


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _non_negative_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def _port(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="imap-map",
        description=(
            "Discover an IMAP account's folder hierarchy with read-only commands "
            "and write a JSON map plus a readable tree."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    scan = subparsers.add_parser(
        "scan",
        help="connect to an IMAP account, discover its folders, and save a map",
        description=(
            "Connect with TLS, list folders and subscriptions, optionally collect "
            "message counts, and write a JSON map. No message contents are fetched "
            "and nothing in the account is modified."
        ),
    )
    scan.add_argument("--host", help="IMAP server hostname (or set IMAP_HOST)")
    scan.add_argument("--user", help="account username (or set IMAP_USER)")
    scan.add_argument(
        "--security",
        choices=("ssl", "starttls"),
        default="ssl",
        help="transport security (default: ssl, implicit TLS)",
    )
    scan.add_argument(
        "--port",
        type=_port,
        help="IMAP port (default: 993 for ssl, 143 for starttls)",
    )
    scan.add_argument(
        "--password-env",
        metavar="NAME",
        help=(
            "read the password from this environment variable instead of prompting "
            f"(default: use {DEFAULT_PASSWORD_ENV} if set, otherwise prompt)"
        ),
    )
    scan.add_argument(
        "--timeout",
        type=_positive_float,
        default=DEFAULT_TIMEOUT,
        metavar="SECONDS",
        help=f"connection and socket timeout (default: {DEFAULT_TIMEOUT:g})",
    )
    scan.add_argument(
        "--delay",
        type=_non_negative_float,
        default=0.0,
        metavar="SECONDS",
        help="wait this long between per-folder STATUS calls (default: 0)",
    )
    scan.add_argument(
        "--no-status",
        action="store_true",
        help="skip message, unseen, UIDVALIDITY, and UIDNEXT lookups",
    )
    scan.add_argument(
        "--json",
        dest="json_path",
        default=DEFAULT_OUTPUT,
        metavar="PATH",
        help=f"where to write the JSON map (default: {DEFAULT_OUTPUT})",
    )
    scan.set_defaults(handler=_command_scan)

    render = subparsers.add_parser(
        "render",
        help="print the tree for a saved map without connecting",
        description="Read a JSON map written by 'scan' and print its folder tree.",
    )
    render.add_argument(
        "map",
        nargs="?",
        default=DEFAULT_OUTPUT,
        metavar="PATH",
        help=f"JSON map to render (default: {DEFAULT_OUTPUT})",
    )
    render.set_defaults(handler=_command_render)

    return parser


def _required(value: str | None, env_name: str, flag: str) -> str:
    if value:
        return value
    env_value = os.environ.get(env_name)
    if env_value:
        return env_value
    raise CliError(f"{flag} or the {env_name} environment variable is required")


def _read_password(password_env: str | None, username: str) -> str:
    if password_env is not None:
        password = os.environ.get(password_env)
        if not password:
            raise CliError(f"Environment variable {password_env} is not set or is empty.")
        return password

    password = os.environ.get(DEFAULT_PASSWORD_ENV)
    if password:
        return password

    if not sys.stdin.isatty():
        raise CliError(
            f"No password available. Set {DEFAULT_PASSWORD_ENV}, pass --password-env, "
            "or run from an interactive terminal."
        )

    try:
        password = getpass.getpass(f"IMAP password for {username}: ")
    except EOFError as exc:
        raise CliError("Password entry was cancelled.") from exc
    if not password:
        raise CliError("No password was entered.")
    return password


def _safe_logout(client: IMAPClient) -> None:
    try:
        client.logout()
    except Exception:
        pass


def connect(
    *,
    host: str,
    port: int,
    security: str,
    timeout: float,
    username: str,
    password: str,
) -> IMAPClient:
    """Open an encrypted, authenticated IMAP connection with certificate checks on."""

    context = ssl.create_default_context()
    if security == "ssl":
        client = IMAPClient(
            host,
            port=port,
            ssl=True,
            ssl_context=context,
            timeout=timeout,
        )
    elif security == "starttls":
        client = IMAPClient(host, port=port, ssl=False, timeout=timeout)
        try:
            client.starttls(ssl_context=context)
        except Exception:
            _safe_logout(client)
            raise
    else:  # pragma: no cover - argparse restricts the choices
        raise ValueError(f"Unsupported security mode: {security}")

    try:
        client.login(username, password)
    except Exception:
        _safe_logout(client)
        raise
    return client


def _error_text(exc: BaseException) -> str:
    message = str(exc).strip()
    return safe_text(message or type(exc).__name__)


def _write_json(path_text: str, document: dict[str, object]) -> None:
    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    try:
        Path(path_text).write_text(text, encoding="utf-8")
    except OSError as exc:
        raise CliError(f"Could not write {path_text}: {exc}") from exc


def _write_stdout(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def _command_scan(args: argparse.Namespace) -> int:
    host = _required(args.host, "IMAP_HOST", "--host")
    username = _required(args.user, "IMAP_USER", "--user")
    port = args.port if args.port is not None else DEFAULT_PORTS[args.security]
    password = _read_password(args.password_env, username)

    client = connect(
        host=host,
        port=port,
        security=args.security,
        timeout=args.timeout,
        username=username,
        password=password,
    )
    try:
        account_map = discover(
            client,
            server={
                "host": host,
                "port": port,
                "security": args.security,
                "username": username,
            },
            include_status=not args.no_status,
            delay=args.delay,
        )
    finally:
        _safe_logout(client)

    document = account_map.to_dict()
    _write_json(args.json_path, document)
    _write_stdout(render_map(document))
    return 0


def _command_render(args: argparse.Namespace) -> int:
    path = Path(args.map)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CliError(f"Could not read {path}: {exc}") from exc

    try:
        document = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CliError(f"{path} is not valid JSON: {exc}") from exc

    if not isinstance(document, dict) or not isinstance(document.get("folders"), list):
        raise CliError(f"{path} is not an imap-map document (missing a 'folders' list).")

    _write_stdout(render_map(document))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except BrokenPipeError:
        # A caller such as `imap-map render map.json | head` closed the pipe.
        # Close stdout quietly so interpreter shutdown does not complain.
        try:
            sys.stdout.close()
        except OSError:
            pass
        return 0
    except CliError as exc:
        print(f"error: {safe_text(str(exc))}", file=sys.stderr)
        return 1
    except (IMAPClientError, OSError) as exc:
        print(f"error: {_error_text(exc)}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
