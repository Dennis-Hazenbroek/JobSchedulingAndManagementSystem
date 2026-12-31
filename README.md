# Job Scheduling and Management System v1.4

**Author:** Dennis Hazenbroek  
**Version:** 1.4 (approved for publication)  
**Platform:** Linux Mint  

Single-user Python CLI. Requires Python 3.8+ (standard library only). No migration required for v1.0–v1.3 JSON data, email settings or activity logs. Back up existing data before upgrading. Previous releases remain unchanged.

## Install and run

Extract this archive into the existing project directory, alongside the older program and its data files. On Linux Mint:

```bash
bash install.sh
./JobSchedulingandManagementSystem_v1_4.py
```

Run the 31 offline tests:

```bash
./test_JobSchedulingandManagementSystem_v1_4.py
```

Tests mock SMTP, use temporary files, and never send real emails.

## Features

The CLI includes customer and staff management; bookings, staff conflict detection,
progress, materials and completion records; customer service reports; CSV exports;
automatic/manual backups and confirmed restoration; SMTP notifications and direct email;
and daily/weekly/monthly schedules. All eleven original menu options are preserved.

## Try demonstration data (without touching live records)

Run:

```bash
python3 create_demo.py
```

Follow the printed command to open a newly created private demonstration directory.
It contains three fictional customers, three staff members and six bookings including
completed, overdue, today's, unassigned, overnight and cancelled jobs. Dates are
relative to the day the generator runs. Email defaults to disabled and addresses
use the reserved example.invalid domain. No live settings, logs or credentials are copied.
The static sample at examples/demo_job_management.json is also fictional (dated
31 December 2026); it is documentation only and is never installed as live data.

## Email management (main menu option 10)

Existing settings and notification prompts are preserved. If needed, configure SMTP (option 1), enable email (option 2), and test authentication (option 3). With Gmail, use smtp.gmail.com, port 587 and STARTTLS, or port 465 and SSL/TLS, your account email and an app password. Password is read from JOB_SMTP_PASSWORD.

- 6: Send an email — choose a customer, staff member or enter a single address. Enter a subject and message; enter a single period on its own line to finish. An empty message cancels.
- 7: Send a test email — default recipient is the configured sender address; change if desired.
- 8: Email existing job report — select a job, send the customer-facing report to the saved customer address.
- 4 and 5: view email activity and manually retry failed or unresolved submissions.

All sends require email enabled, preview and explicit confirmation. An accepted message means the SMTP server accepted it, not proof that it reached the inbox. Verify receipt locally. A retry of an uncertain submission may produce a duplicate. Logs contain recipients and message bodies; keep them private.

## Optional password launcher for Linux Mint

Use the launcher instead of the direct Python command:

```bash
./run_job_management.sh
```

If the password is not already set or stored in the desktop keyring, the launcher asks once, without echoing it. To store your password in your Linux desktop keyring (optional, requires an available unlocked Secret Service, such as GNOME Keyring):

```bash
sudo apt install libsecret-tools
./run_job_management.sh --store-password
./run_job_management.sh
```

To remove the saved secret:

```bash
./run_job_management.sh --clear-password
```

Passwords are not written to the Python file, launcher, or JSON. If desktop keyring retrieval fails, the launcher prompts for the password in an interactive terminal. The shell environment variable is passed only to the launched process; an already-exported variable takes precedence. The launcher uses the same keyring identifier as v1.3, so there is no need to store the password again if your earlier setup worked.

## Calendar and scheduling (main menu option 11)

- Today, selected date, week (Monday to Sunday), and monthly calendar.
- Month grid counts active jobs for each date (not completed or cancelled); monthly details list all statuses.
- Upcoming open jobs (today plus 29 days), overdue open jobs, unassigned open jobs, and staff schedules for the next 30 calendar days.
- Jobs which span midnight show on all affected dates; a job ending exactly at midnight is excluded from the following day.
- Views are read-only and use the existing booking records and local time.

## Data and privacy

No real job records or secrets are distributed in this archive. Keep job_management.json, job_email_settings.json, job_email_activity.json, job_backups/, job_exports/ and job_reports/ private. Back up email settings/activity separately from the job JSON backups. Do not publish customer data or credentials.


## Preparing a GitHub repository

This repository contains the approved v1.4 release. Earlier v1.0.1 source remains available for reference. Before committing,
review the staged files with `git status --short` and `git diff --cached --stat`.
The included .gitignore excludes runtime data and common credential files, but it
does not remove files that Git already tracks or secrets in existing history.
Publish a fresh copy of this clean package rather than your working data directory.
Choose a licence before describing the code as open source; no licence has been
assumed on your behalf.

See [INSTALL.md](INSTALL.md) for upgrade guidance, [CHANGELOG.md](CHANGELOG.md) for release history, [SECURITY_REVIEW.md](SECURITY_REVIEW.md) for security findings
and limitations, and requirements.txt for dependency documentation.

## Operational limitations

Single-user local CLI; do not run two instances against the same directory.
Daily backups are refreshed on successful saves and startup; the process must run
to perform backups. JSON, reports and logs are not encrypted. Use a private
directory and separate encrypted/off-device backups for business records.
The email activity log is not part of automatic job backups.
