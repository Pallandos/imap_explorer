# How discovery works

## Read-only operations

A scan uses only these IMAP operations after login:

- `CAPABILITY`
- `NAMESPACE` (only when advertised)
- `LIST`, and an additional `LIST ... RETURN (SPECIAL-USE)` when supported
- `LSUB` for subscriptions
- `STATUS` for message/unseen counts and UID values
- `LOGOUT`

It never selects a folder, fetches message bodies or headers, changes flags,
creates or deletes folders, or expunges messages. No test email is sent. The only
account data written to the map are folder names, counts, UID metadata, host,
port, security mode, username, capabilities, and namespaces. The password is
never written to the JSON, printed, or accepted as a command-line argument.

## Discovery steps

1. Authenticate over verified TLS and read capabilities.
2. Read `NAMESPACE` when the server advertises it to record personal, shared, or
   other-user prefixes and the hierarchy delimiter. A failure is a warning.
3. Run `LIST "" "*"` for all folders. If that returns nothing, try `LIST "" "%"`
   once. When both `LIST-EXTENDED` and `SPECIAL-USE` are advertised, also issue
   `LIST "" "*" RETURN (SPECIAL-USE)` so the server explicitly returns
   special-use attributes. A failure here is a warning, not a failed scan.
4. Run `LSUB "" "*"` to record subscriptions and catch any subscribed folder that
   `LIST` omitted. A failure is a warning. A subscribed folder missing from
   `LIST` is included, while a case difference on `INBOX` never creates a second
   `INBOX`.
5. Derive roles after all listings are merged, so special-use flags always take
   precedence over name guesses.
6. For each selectable folder, in sorted order and sequentially, run `STATUS` for
   `MESSAGES`, `UNSEEN`, `UIDVALIDITY`, and `UIDNEXT`. A per-folder failure is
   recorded in `status_error` and the scan continues. A connection-level error
   (socket/EOF/abort) stops the remaining status lookups instead of waiting for
   repeated timeouts; skipped folders keep a `null` status. Non-selectable
   folders are skipped. `--delay` inserts a pause between attempts, and
   `--no-status` skips the whole step.

## Role derivation

Roles are derived in priority order:

1. RFC 6154 special-use attributes from the server (`\All`, `\Archive`,
   `\Drafts`, `\Flagged`, `\Important`, `\Junk`, `\Sent`, `\Trash`), recorded
   with source `attribute`.
2. The `INBOX` folder itself (matched case-insensitively), recorded with source
   `inbox`.
3. An English leaf-name guess, recorded with source `inferred`, only when no
   role was found by the previous steps.

Non-selectable folders keep server-provided and `INBOX` roles, but name-based
guesses are dropped because a container cannot itself be the Sent or Archive
mailbox. See [JSON format](json-format.md#inferred-role-hints) for the
recognised names.

## Implementation note

Tested against IMAPClient 3.1.x. The explicit `SPECIAL-USE` request uses guarded
IMAPClient protocol hooks because 3.x has no public `LIST-EXTENDED` API; plain
`LIST` results are already in hand if those hooks change or the request fails.

## Rendering details

- Folder names are split on their own delimiter to build the tree; any missing
  structural parents are synthesized for display only.
- `INBOX` is sorted first at each level, the rest case-insensitively. If two
  distinct mailbox names collapse to the same display path, both are shown rather
  than dropping one.
- Folder names, errors, warnings, and other server-provided text pass through an
  escaper that replaces control and format characters with visible `\n`, `\r`,
  `\t`, or `\uXXXX` sequences.
