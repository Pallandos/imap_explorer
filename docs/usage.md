# Usage

## Commands

`imap-map` has two subcommands:

- `scan` — connect to an IMAP account, discover its folders, write a JSON map,
  and print the folder tree.
- `render` — print the folder tree for a saved JSON map without connecting.

Run `imap-map --help` or `imap-map scan --help` / `imap-map render --help` for the
built-in help.

## `scan`

```text
imap-map scan [options]
```

All options:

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

`--host` and `--user` fall back to the `IMAP_HOST` and `IMAP_USER` environment
variables when omitted. `--timeout` must be greater than zero; `--port` must be
between 1 and 65535; `--delay` must be zero or greater.

The scan writes the JSON map to `--json` and prints the rendered tree to standard
output. Errors are printed to standard error with an `error:` prefix and exit
with status 1 (130 on interrupt).

## `render`

```text
imap-map render [PATH]
```

Reads a map written by `scan` (default `imap-map.json`) and prints its tree. It
checks that the file is valid JSON containing a `folders` list, but does not
connect to any server.

## Password handling

The password is never accepted as a command-line argument.

1. If `--password-env NAME` is given, the password is read from environment
   variable `NAME`. If that variable is unset or empty, the command fails; it
   does not fall back to a prompt.
2. Otherwise, if `IMAP_PASSWORD` is set and non-empty, it is used.
3. Otherwise, the password is prompted for on the terminal without echo. If
   standard input is not a terminal, the command fails.

To supply the password from an environment variable without putting it in shell
history:

```sh
read -rs IMAP_PASSWORD
export IMAP_PASSWORD
uv run imap-map scan --host imap.mail.yahoo.com --user you@yahoo.com
unset IMAP_PASSWORD
```

Never paste a password or app password into a chat, issue, or commit.

## TLS

TLS certificate and hostname verification are always on. The system trust store
is used; for a private CA, Python's standard `SSL_CERT_FILE` environment variable
can point to a CA bundle. There is no unverified-TLS or plaintext mode.

With `--security ssl` (the default) the connection uses implicit TLS on port 993.
With `--security starttls` it connects on port 143 and upgrades with STARTTLS
before logging in.

## Provider examples

### Yahoo Mail

Yahoo Mail uses `imap.mail.yahoo.com` on port 993 with implicit TLS. Yahoo
generally requires an app password for third-party IMAP access rather than your
normal Yahoo account password. Generate one in Yahoo Account Security, then run:

```sh
uv run imap-map scan \
  --host imap.mail.yahoo.com \
  --user you@yahoo.com \
  --json yahoo-map.json
```

Re-render a saved map at any time without reconnecting:

```sh
uv run imap-map render yahoo-map.json
```

If a provider throttles `STATUS` requests, add `--delay 0.5` (seconds between
selectable folders). For a quick structure-only scan, use `--no-status`.

### Other IMAP servers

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
- Server-provided text (folder names, errors, warnings) is escaped so control
  characters cannot move the terminal cursor.
- Non-fatal problems collected during the scan appear under `Warnings:` after
  the tree.
