# imap-map

`imap-map` is a small, read-only command-line tool that asks an IMAP server for its
actual mailbox layout. It is useful when a mail provider has no documentation for
the folder hierarchy, or when you need the exact folder paths and special-use
roles that an application should use.

It works with any IMAP server that supports password or app-password login. There
are no provider-specific code paths.

The tool produces:

- a readable folder tree on standard output;
- a machine-readable JSON map with exact folder names, delimiters, attributes,
  subscriptions, roles, and optional message counts.

## Read-only by design

A scan only uses these IMAP operations after login: `CAPABILITY`, `NAMESPACE`
(when advertised), `LIST` (plus `RETURN (SPECIAL-USE)` when supported), `LSUB`,
`STATUS`, and `LOGOUT`. It never selects a folder, fetches message data, modifies
anything in the account, or sends test mail. The password is never written to
the JSON, printed, or accepted as a command-line argument.

See [How discovery works](docs/discovery.md) for the full operation list and flow.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- Python 3.12 (uv can install it automatically)

## Install

```sh
uv sync
uv run imap-map --help
```

To install it as a tool on your `PATH`:

```sh
uv tool install .
imap-map --help
```

Once published, it also installs directly from the repository:

```sh
uv tool install git+https://github.com/Pallandos/imap_explorer.git
```

## Quick start

Scan a Yahoo Mail account (Yahoo requires an app password for IMAP access):

```sh
uv run imap-map scan \
  --host imap.mail.yahoo.com \
  --user you@yahoo.com \
  --json yahoo-map.json
```

The app password is prompted for without echo. Set `IMAP_PASSWORD` to supply it
from the environment instead of a prompt; see
[Usage](docs/usage.md#password-handling) for details.

Re-render a saved map at any time without reconnecting:

```sh
uv run imap-map render yahoo-map.json
```

## Documentation

- [Usage](docs/usage.md) — full CLI reference, password handling, TLS, examples,
  and reading the tree output
- [JSON format](docs/json-format.md) — map schema, field notes, and privacy
- [How discovery works](docs/discovery.md) — read-only operations, discovery
  flow, and role derivation
- [Limitations](docs/limitations.md) — what the tool does not do
- [Development](docs/development.md) — tests, linting, and source layout
