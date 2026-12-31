# Security

The current approved version is v1.4. See [SECURITY_REVIEW.md](SECURITY_REVIEW.md) for the review scope, specific hardening changes and remaining limitations.

Do not commit customer/staff records, credentials, private reports, backup files or email logs. This is a single-user application. Data is stored in plaintext and should be protected at the operating-system level. Existing secrets or private records in Git history require separate remediation; .gitignore does not remove them.

Report security concerns privately to the repository owner where possible. Never include credentials or private business information in public issues.
