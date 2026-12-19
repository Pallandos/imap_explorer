# imap-map

`imap-map` is a small, read-only command-line tool that asks an IMAP server for its
actual mailbox layout. It is useful when a mail provider has no documentation for
the folder hierarchy, or when you need the exact folder paths and special-use
roles that an application should use.

It works with any IMAP server that supports password or app-password login. There
are no provider-specific code paths. Yahoo Mail is used below as a worked example.

The tool produces:

- a readable folder tree on standard output;
- a machine-readable JSON map with exact folder names, delimiters, attributes,
  subscriptions, roles, and optional message counts.

## Read-only by design

A scan uses only these IMAP operations after login:

- `CAPABILITY`
- `NAMESPACE` (only when advertised)
- `LIST`, and an additional `LIST ... RETURN (SPECIAL-USE)` when supported
- `LSUB` for subscriptions
- `STATUS` for message/unseen counts and UID values
- `LOGOUT`

It never selects a folder, fetches message bodies or headers, changes flags,
creates or deletes folders, or expunges messages. No test email is sent.
The only account data written to the map are folder names, counts, UID metadata,
host, port, and username. The password is never written to the JSON, printed, or
accepted as a command-line argument.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- Python 3.12 (uv can install it automatically)

## Run from this checkout

```sh
uv sync
uv run imap-map --help
```

To install it as a tool on your `PATH`:

```sh
uv tool install .
imap-map --help
```

The same also works directly from the repository once it is published:

```sh
uv tool install git+https://github.com/Pallandos/imap_explorer.git
```

## Yahoo Mail example

Yahoo Mail uses `imap.mail.yahoo.com` on port 993 with implicit TLS. Yahoo
generally requires an app password for third-party IMAP access rather than your
normal Yahoo account password. Generate one in Yahoo Account Security, then run:

```sh
uv run imap-map scan \
  --host imap.mail.yahoo.com \
  --user you@yahoo.com \
  --json yahoo-map.json
```

The app password is prompted for without echo. To supply it through the
environment instead, for example in a script or CI job, read it without putting it
in shell history:

```sh
read -rs IMAP_PASSWORD
export IMAP_PASSWORD
uv run imap-map scan --host imap.mail.yahoo.com --user you@yahoo.com
unset IMAP_PASSWORD
```

`IMAP_PASSWORD` is used when it is set. Use `--password-env OTHER_NAME` to read a
different environment variable without falling back to a prompt. `IMAP_HOST` and
`IMAP_USER` are also read when `--host` or `--user` is omitted. Never paste a
password or app password into a chat, issue, or commit.

Re-render a saved map at any time without reconnecting:

```sh
uv run imap-map render yahoo-map.json
```

If a provider throttles `STATUS` requests, add `--delay 0.5` (seconds between
selectable folders). For a quick structure-only scan, use `--no-status`.

## Other IMAP servers

```sh
# Implicit TLS (default)
uv run imap-map scan \
  --host imap.example.com \
  --user me@example.com \
  --json account-map.json

# STARTTLS on port 143 (the default port for this mode)
uv run imap-map scan \
  --host mail.example.com \
  --user me \
  --security starttls \
  --port 143 \
  --json account-map.json
```

All options for `scan`:

```text
--host HOST             IMAP server hostname (or IMAP_HOST)
--user USER             account username (or IMAP_USER)
--security {ssl,starttls}
                        transport security (default: ssl, implicit TLS)
--port PORT             default: 993 for ssl, 143 for starttls
--password-env NAME     read the password from NAME; otherwise use
                        IMAP_PASSWORD if set, else prompt
--timeout SECONDS       connection and socket timeout (default: 30)
--delay SECONDS         wait between per-folder STATUS calls (default: 0)
--no-status             skip message, unseen, and UID lookups
--json PATH             JSON output path (default: imap-map.json)
```

TLS certificate and hostname verification are always on. The system trust store is
used; for a private CA, Python's standard `SSL_CERT_FILE` environment variable can
point to a CA bundle.

## Reading the output

The tree is illustrative:

```text
IMAP map: imap.example.test
generated 2026-12-19T10:30:00Z | delimiter '/'
8 folders (7 selectable, 1 non-selectable)

├── INBOX  [inbox]  [subscribed]  42 messages, 3 unseen
│   └── Work  1 message, 0 unseen
│       └── 2026  0 messages, 0 unseen
├── [Gmail]  (container)
│   ├── All Mail  [all]  [subscribed]  14,822 messages, 3 unseen
│   └── Drafts  [drafts?]  status error: IMAPClientError: mailbox is busy
├── Archive  [archive?]  status unavailable
└── Projects
    └── 2026
        └── Q1  5 messages, 1 unseen
```

- `[inbox]`, `[all]`, and other tags in square brackets are roles. A role from
  the server's special-use attributes has no suffix. `[drafts?]` and
  `[archive?]` come from English name guesses and are marked as inferred.
- `[subscribed]` means the folder appeared in the server's `LSUB` response.
- `(container)` is a folder that exists only to hold children (`\Noselect`).
  `(non-existent)` marks a `\NonExistent` entry; `(non-selectable)` covers any
  other entry that cannot be selected.
- `status unavailable` means the server returned an empty `STATUS` response for
  that folder. `status error: ...` records a failed lookup; the scan continues
  with other folders.
- A name such as `Projects` or `2026` above with no details is a structural parent
  synthesized for display. It was not returned as a folder of its own, so it
  cannot necessarily be selected.
- `INBOX` is sorted first at each level; the rest are sorted case-insensitively.

## JSON map

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-19T10:30:00Z",
  "server": {
    "host": "imap.mail.yahoo.com",
    "port": 993,
    "security": "ssl",
    "username": "you@yahoo.com"
  },
  "capabilities": ["IMAP4rev1", "NAMESPACE", "SPECIAL-USE", "UIDPLUS"],
  "namespaces": {
    "personal": [{"prefix": "", "delimiter": "/"}],
    "other": [],
    "shared": []
  },
  "delimiter": "/",
  "folders": [
    {
      "name": "INBOX",
      "delimiter": "/",
      "attributes": ["\\HasNoChildren"],
      "selectable": true,
      "subscribed": true,
      "roles": [{"name": "inbox", "source": "inbox"}],
      "status": {
        "messages": 42,
        "unseen": 3,
        "uidvalidity": 17,
        "uidnext": 101
      },
      "status_error": null
    }
  ],
  "warnings": []
}
```

Field notes:

- **`name`** is the mailbox name as returned by the server, decoded once from
  IMAP's modified UTF-7. It is never rebuilt by joining path segments or re-cased.
  Use it verbatim when passing it to `IMAPClient` or another library that handles
  folder-name encoding. `INBOX` itself is case-insensitive on IMAP servers.
- **`delimiter`** is the hierarchy separator reported for that folder (`/`, `.`,
  or another character), or `null` for a flat namespace. The top-level delimiter
  is the most common one observed, preferring the personal namespace on ties.
- **`attributes`** are the raw `LIST` flags, such as `\HasNoChildren`, `\Noselect`,
  or `\Sent`.
- **`selectable`** is `false` when the folder has `\Noselect` or `\NonExistent`.
- **`subscribed`** reflects `LSUB`. A subscribed folder missing from `LIST` is
  included, but `LIST` remains authoritative for its flags.
- **`roles`** lists purposes such as `inbox`, `sent`, `drafts`, `trash`, `junk`,
  `archive`, `all`, `flagged`, and `important`. `source` is `attribute` for an
  RFC 6154 special-use flag, `inbox` for `INBOX`, or `inferred` for an English
  name guess. Inference is only used for selectable folders when the server
  supplied no special-use role for that folder.
- **`status`** is `null` when it was skipped (`--no-status`, non-selectable
  folder, or later folders after a connection-level failure). `{}` means the
  server returned no requested counts. When present, keys are `messages`,
  `unseen`, `uidvalidity`, and `uidnext`; `UIDVALIDITY` and `UIDNEXT` are the
  values an application needs to cache UIDs safely.
- **`status_error`** holds the error text for a failed lookup, or `null`.
- **`namespaces`** is `null` when `NAMESPACE` is unavailable; otherwise it has
  `personal`, `other`, and `shared` entries with prefixes and delimiters.
- **`warnings`** records non-fatal problems, such as an unavailable subscription
  list or failed `STATUS` calls.

`uidvalidity` and `uidnext` come from `STATUS`, not from selecting the folder.

A generated map includes account metadata and message counts. Do not commit real
maps. The default `.gitignore` excludes `imap-map.json` and `*-map.json`.

## How discovery works

1. Authenticate over verified TLS and read capabilities.
2. Read `NAMESPACE` when the server advertises it to record personal, shared, or
   other-user prefixes and the hierarchy delimiter.
3. Run `LIST "" "*"` for all folders. If that returns nothing, try `LIST "" "%"`
   once. When both `LIST-EXTENDED` and `SPECIAL-USE` are advertised, also issue
   `LIST "" "*" RETURN (SPECIAL-USE)` so the server explicitly returns
   special-use attributes. A failure here is a warning, not a failed scan.
4. Run `LSUB "" "*"` to record subscriptions and catch any subscribed folder that
   `LIST` omitted. A failure is a warning.
5. For each selectable folder, in sorted order and sequentially, run `STATUS` for
   `MESSAGES`, `UNSEEN`, `UIDVALIDITY`, and `UIDNEXT`. A per-folder failure is
   recorded and the scan continues. A connection-level error stops the remaining
   status lookups instead of waiting for repeated timeouts.
6. Derive roles after all listings are merged, so special-use flags always take
   precedence over name guesses.

Tested against IMAPClient 3.1.x. The explicit `SPECIAL-USE` request uses guarded
IMAPClient protocol hooks because 3.x has no public `LIST-EXTENDED` API; plain
`LIST` results are already in hand if those hooks change or the request fails.

## Current limitations

- **Password authentication only.** OAuth2 / XOAUTH2 is not implemented. Accounts
  that require OAuth rather than a password or app password cannot be scanned yet.
- **TLS is required.** There is no unverified-TLS or plaintext mode. Self-signed
  servers need their CA trusted, for example through `SSL_CERT_FILE`.
- **No delivery verification.** The tool maps folders and counts. It does not send
  a test message, so it cannot prove which folder a new message will land in or
  which server-side filters exist.
- **English-only name hints.** Localized folder names without server special-use
  flags receive no guessed role.
- **Server-visible folders only.** If a provider hides folders from `LIST`, they
  cannot be discovered. Shared mailboxes appear only when exposed to the logged-in
  account.
- **Counts are a snapshot.** `STATUS` values can be stale or change immediately
  after the scan, and some providers limit how often `STATUS` may be called.

## Development

```sh
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

The test suite uses a scripted fake client for most cases and an in-process mini
IMAP server with the real `IMAPClient` to exercise `LIST`, `LSUB`,
`LIST-EXTENDED`, `STATUS`, and modified UTF-7 folder names end to end. No network
access or real credentials are used by the tests.

Source layout:

```text
src/imap_map/cli.py        argument parsing, password handling, TLS connection
src/imap_map/discovery.py  read-only folder discovery and status collection
src/imap_map/roles.py      special-use roles and English name inference
src/imap_map/models.py     dataclasses and JSON shape
src/imap_map/render.py     terminal tree rendering and safe text escaping
```
