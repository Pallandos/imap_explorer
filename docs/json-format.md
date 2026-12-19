# JSON map format

`imap-map scan` writes a JSON document with `schema_version` 1. The example below
is illustrative:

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

## Top-level fields

- **`schema_version`** is currently `1`.
- **`generated_at`** is the scan time in UTC, ISO 8601 with seconds and a `Z`
  suffix.
- **`server`** records `host`, `port`, `security`, and `username` as passed to
  the scan.
- **`capabilities`** is the server's capability list, deduplicated
  case-insensitively while keeping the original text.
- **`namespaces`** is `null` when `NAMESPACE` is unavailable or its request
  failed; otherwise it has `personal`, `other`, and `shared` lists of entries
  with `prefix` and `delimiter`.
- **`delimiter`** is the account's main hierarchy delimiter: the most common
  one observed in `LIST`, preferring the personal namespace on ties, or `null`
  for a flat namespace.
- **`folders`** contains the folders sorted case-insensitively by name.
- **`warnings`** records non-fatal problems, such as an unavailable subscription
  list or failed `STATUS` calls.

## Folder fields

- **`name`** is the mailbox name as returned by the server, decoded once from
  IMAP's modified UTF-7. It is never rebuilt by joining path segments or re-cased.
  Use it verbatim when passing it to `IMAPClient` or another library that handles
  folder-name encoding. `INBOX` itself is case-insensitive on IMAP servers.
- **`delimiter`** is the hierarchy separator reported for that folder (`/`, `.`,
  or another character), or `null` for a flat namespace.
- **`attributes`** are the raw `LIST` flags, such as `\HasNoChildren`, `\Noselect`,
  or `\Sent`.
- **`selectable`** is `false` when the folder has `\Noselect` or `\NonExistent`
  (case-insensitively).
- **`subscribed`** reflects `LSUB`. A subscribed folder missing from `LIST` is
  included, but when `LIST` also reports the folder, `LIST` remains authoritative
  for its flags and delimiter.
- **`roles`** lists purposes such as `inbox`, `sent`, `drafts`, `trash`, `junk`,
  `archive`, `all`, `flagged`, and `important`. `source` is `attribute` for an
  RFC 6154 special-use flag, `inbox` for `INBOX`, or `inferred` for an English
  name guess. Inference is only used for selectable folders when the server
  supplied no special-use role and the folder is not `INBOX`. Roles are sorted
  by name.
- **`status`** is `null` when it was skipped (`--no-status`, non-selectable
  folder, or later folders after a connection-level failure). `{}` means the
  server returned no requested counts. When present, keys are `messages`,
  `unseen`, `uidvalidity`, and `uidnext`; `UIDVALIDITY` and `UIDNEXT` are the
  values an application needs to cache UIDs safely.
- **`status_error`** holds the error text for a failed lookup, or `null`.

`uidvalidity` and `uidnext` come from `STATUS`, not from selecting the folder.

## Inferred role hints

Name-based inference matches the last path component, case-insensitively, after
trimming and collapsing whitespace. The English names recognised are:

| Role | Leaf names |
| --- | --- |
| `all` | all, all mail |
| `archive` | archive, archives |
| `drafts` | draft, drafts |
| `flagged` | flagged, starred |
| `important` | important |
| `junk` | bulk mail, junk, junk e-mail, junk email, spam |
| `sent` | sent, sent items, sent mail, sent messages, sent-mail |
| `trash` | bin, deleted, deleted items, deleted messages, trash |

## Privacy

A generated map includes account metadata and message counts. Do not commit real
maps. The default `.gitignore` excludes `imap-map.json` and `*-map.json`. The
password is never written to the JSON.
