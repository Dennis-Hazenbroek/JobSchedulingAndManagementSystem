# Security and privacy review — v1.0.1

## Scope and results

Static review of the tested source, plus local automated regression tests. This is not a penetration test, legal compliance certification or independent security audit.

- The application imports only standard-library modules; no network requests, shell execution, external packages or embedded API/SMTP credentials were identified.
- Live data is written via an exclusive temporary file and atomic replacement. Basic JSON structure, IDs, staff references and booking intervals are validated on loading. Files that fail these checks are not overwritten automatically.
- Conflicting allocations/rescheduling are refused before saving. Existing clashes are reported, not removed.
- User-facing reports omit the internal unit costs and progress history, though report text still includes personal and business information.
- Report filenames use numeric job IDs and timestamps rather than user-supplied paths.

## Limitations and safe deployment

- Plain-text JSON and reports: no encryption or application authentication. Restrict operating-system access to a directory owned by the user; use `chmod 700` on the directory and launch under `umask 077`. Review permissions on existing files separately. Exported reports use normal filesystem permissions influenced by the process umask.
- Single-user design: concurrent instances may overwrite each other's changes. Run just one instance; it does not implement a transactional database or file locking.
- JSON validation is partial. Hand-edited or otherwise malformed nested records (for example an invalid customer reference, missing material field or invalid cost) are not fully validated and may cause errors. Only load trusted files. Keep a separate backup.
- Some exceptional non-ASCII numeric inputs or extremely long integer inputs may raise an error; ordinary invalid menu input was tested. Terminal output is not sanitised against embedded control characters in a tampered JSON file.
- Duplicate staff records for the same person have different IDs and are not recognised as the same individual. Use one record per staff member.
- No automatic backups, retention controls, permanent record deletion, multi-user roles or audit-log tamper protection are implemented in this release. Retain/delete records and report copies according to your own data-handling requirements.

## Before publishing

Review the staged Git files for real names/addresses, customer data, staff data, reports, backups, credentials and private screenshots. Ignore rules do not remove already-tracked data or prevent a forced add. If private data was ever committed, do not publish that history; remediate it first. Keep real backups outside the repository. Use only the supplied fictional sample data for demos.

For a security problem, contact the repository owner privately if a channel is agreed. Do not include real customer or staff data in public issue reports.
