# Security and source review — v1.4

Scope: manual review of the v1.3 source and shell launcher, targeted v1.4 changes,
offline regression tests, packaging tests and Git ignore checks. This is not a
penetration test, formal security audit or guarantee of regulatory compliance.

| Area | Review result |
| --- | --- |
| Credentials | Settings contain no password field; SMTP password is passed via JOB_SMTP_PASSWORD; optional Secret Service/keyring launcher uses stdin, hides input, preserves v1.3 service identifier. No live secrets packaged. |
| Transport | STARTTLS and implicit TLS both use ssl.create_default_context; login follows encryption. No plaintext SMTP mode. |
| Delivery | Explicit preview and confirmation; attempt recorded before contacting SMTP; no automatic retry; uncertain submission warns of duplicates; acceptance is not delivery proof. |
| Input | Mailbox/header checks, strict JSON record validation, positive IDs, material validation, date/range checks, and spreadsheet formula escaping. Hardened numeric menu parsing and saved message headers in v1.4. |
| Storage | Atomic replacement with flushed/fsynced temporary files; temporary files use private permissions. New report files/directories now use 0600/0700 on POSIX (subject to restrictive umask). |
| Recovery | Validates selected snapshot, confirms before replacing records and preserves existing raw bytes; 30-day automatic retention; manual/safety copies remain. |
| Publication | Runtime JSON, exports, backups, logs, secret-file patterns and demo workspaces excluded by .gitignore; only the synthetic example JSON is allowed. |

## Residual risks / recommended controls

- Job, email activity, backup and report data contain personal information in
  plaintext. Keep the project directory private, check existing files' permissions,
  use encrypted storage and independent backups. New permissions do not
  retroactively change existing files or directories.
- The current program is designed for one trusted local user. There is no
  database locking, role-based access control or multi-user concurrency safety.
  Concurrent instances may overwrite newer changes.
- Trust the system, PATH, configured SMTP hostname, Python interpreter, and
  desktop keyring. An environment variable is available to the launched process
  and potentially other sufficiently privileged local processes; it is not an
  encrypted secret while in process memory. Do not enable shell tracing or log
  environment variables.
- The keyring identifier is shared across installations of this application for
  compatibility. If you use multiple SMTP accounts, explicitly set the correct
  environment variable or update the saved secret before launching.
- Job backups do not include email settings/activity or exported reports.
  Back them up separately; daily snapshots require the app to run; backups
  stored beside live data do not protect against loss of the entire device.
- SMTP credentials and actual email delivery need local verification. Tests use
  mocked connections, not a live server. User reported successful v1.3
  SMTP/keyring integration; v1.4 installation still requires acceptance testing.
- CSV exports are internal reports. Formula escaping reduces spreadsheet
  injection risk but does not make arbitrary data safe in all spreadsheet apps.
- Git ignore patterns are preventative, not secret scanning or history cleanup.
  Review staged files and history; never force-add real runtime data.
- Dates use the local computer clock; no time-zone conversion or DST ambiguity
  handling is implemented. Avoid using the CLI in untrusted shared directories.

No GitHub publication, third-party dependency installation or real email sending
was performed during release preparation.
