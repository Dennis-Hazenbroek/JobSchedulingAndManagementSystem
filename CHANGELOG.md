# Changelog

## v1.4 — 2026-12-31
- Release preparation based on the tested v1.3 ZIP; no business workflow or JSON schema changes.
- New text reports are created with owner-only file permissions on POSIX; new report directories use owner-only permissions.
- Reject non-ASCII and excessively long numeric menu inputs without crashing.
- Reject malformed message IDs and unsafe subject headers in saved email activity before retries.
- Updated versioned launcher with existing keyring identifier preserved.
- Added in-place installer, dependency documentation, Git ignore rules, synthetic demo data and isolated demo generator, security review, and release testing.
- Original 28 automated tests retained; three additional security/regression tests added.

## v1.3
- Manual customer, staff and arbitrary-address emails; test email; existing report email.
- Calendar and scheduling views: daily, weekly, monthly, upcoming, overdue, unassigned, staff schedule.
- Optional Linux desktop keyring launcher; 28 automated tests; all 30 user acceptance checks reported passed.

## v1.2
- Configurable optional TLS SMTP, environment-variable password, connection testing, event notifications, preview and confirmation, logging and manual retries.

## v1.1
- Four CSV exports, automatic daily backup retention (30 calendar days), manual backup and confirmed restore with pre-restoration safety copy.

## v1.0.1
- Corrections to staff ID handling and overlapping booking detection.

## v1.0
- Initial CLI: customers, jobs, staff, progress, materials, completion and customer service reports; JSON storage.
