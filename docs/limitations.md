# Current limitations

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
  Use `--delay` or `--no-status` when a provider throttles status requests.
