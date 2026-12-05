# Security

Run one workspace per trusted group. The operator can issue credentials from the server shell. Each reviewer can read both project queues, including descriptions and notes. Keep the host and database directory private. A reviewer session is attributable to the name supplied by the operator. Anyone who receives that person's unused code can redeem it.

Browser codes expire after five minutes and can be used once. Sessions expire after twelve hours. Use HTTPS outside loopback, set TRACKER_ORIGIN to the exact external origin, and preserve the Host header at your reverse proxy. Browser cookies are HttpOnly and SameSite=Strict, with Secure on HTTPS. The server checks Origin on browser writes. Bearer tokens are separate, scoped by project and action, and remain valid until revoked.

Use `python3 -m tracker revoke-reviewer NAME` to invalidate that reviewer's sessions and unused codes. Use `python3 -m tracker revoke PROJECT SUBJECT` to retire an agent. Sign out to invalidate the current browser session. Run `python3 -m tracker revoke-owner` to retire every owner session and unused owner code. Reissuing an agent token for the same project and subject restores that subject’s authority over its existing claims. An already delivered response or previously downloaded copy cannot be recalled.

Content backups exclude authentication. Both live databases and backups are unencrypted. Protect them with filesystem permissions, disk encryption and restricted backup storage. Restore into a fresh directory and issue new credentials. Review assignments before giving a restored agent subject authority over old claims.

Report a suspected vulnerability privately to the repository owner before posting technical details. Exclude credentials and real workspace data from reports.
