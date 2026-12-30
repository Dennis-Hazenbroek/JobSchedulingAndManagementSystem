# Job Scheduling and Management System

A standalone Python command-line application for small teams, workshops and service businesses. Manage customers, jobs, staff allocations, materials, completion records and customer service reports without a database server or external services.

**Version:** 1.0.1 (stable, locally acceptance-tested)  
**Author:** Dennis Hazenbroek  
**Platform:** Linux Mint; other platforms with Python 3 may work but have not been acceptance-tested.

## Features

- Create, search and edit customer records.
- Book jobs, view a daily or complete schedule, reschedule and cancel bookings.
- Register staff, allocate multiple people to a job and view staff schedules.
- Prevent double bookings, including when rescheduling; display conflicting job details and warn of existing clashes at startup.
- Record progress and statuses: Booked, In progress, On hold, Completed and Cancelled.
- Record materials, quantities and unit costs in pounds sterling (GBP).
- Complete jobs with outcome, recommendations and an optional customer sign-off reference.
- Preview and export customer-facing plain-text reports; review internal job details.

## Installation

Requires Python 3.10 or newer as the supported baseline. The application uses only Python's standard library. No pip installs, virtual environment or credentials are needed.

Extract the release ZIP and open a terminal in the extracted directory:

```bash
python3 --version
umask 077
chmod +x JobSchedulingandManagementSystem_v1_0_1.py
./JobSchedulingandManagementSystem_v1_0_1.py
```

Alternatively:

```bash
python3 JobSchedulingandManagementSystem_v1_0_1.py
```

Run as your normal user, not root. Keep the program in a directory you own and can write to. See [INSTALL.md](INSTALL.md) for existing-data upgrades, permissions and demonstration setup.

## Using the program

| Main menu | Purpose |
| --- | --- |
| 1. Customer details | Create, search and edit customer records |
| 2. Job bookings | Book, view, reschedule or cancel jobs |
| 3. Staff allocation | Manage staff, allocate/remove assignments, view schedules |
| 4. Job progress | Update status, add notes and view history |
| 5. Materials used | Record or remove materials and view costs |
| 6. Completion records | Complete a job and record sign-off |
| 7. Customer reports | Preview/export reports and view customer job history |
| 0. Exit | Exit the application |

Use local dates and times in `YYYY-MM-DD HH:MM` format. End time must be later than start time.

**Suggested workflow:** create a customer and staff member; book a job; allocate staff; record progress and materials; complete the job; export its customer report.

### Scheduling rules

A staff ID may not be assigned to overlapping active jobs, even if start times differ. Booked, In progress and On hold count as active. Completed and Cancelled jobs do not block a new assignment. Jobs that touch at an endpoint are allowed; no travel or setup buffer is imposed. Existing clashes are reported at startup, not automatically removed. Staff identity is based on the record ID, so avoid duplicate records for one person.

Jobs are cancelled rather than deleted. Staff assignments can be removed from active jobs; staff records themselves are not permanently deleted through the menu. Completed and cancelled jobs are retained for reporting.

## Data storage and privacy

Data is stored beside the Python script in `job_management.json` and created on the first successful write. Exported reports appear under `job_reports/`. A failed write does not intentionally replace the existing file; saves use a temporary file and atomic replacement.

**Do not publish real customer, staff, job, report or backup files.** The supplied `.gitignore` excludes the normal runtime paths but cannot protect files already tracked or arbitrary renamed copies. Inspect staged files before committing. Store business data in a private directory, back it up manually and keep only one instance of the application running.

The data is plain text and the program has no login, encryption, multi-user locking, access levels or automatic backup/restore. See [SECURITY.md](SECURITY.md) for the release review and limitations.

## Demonstration

The example dataset in [examples/job_management.example.json](examples/job_management.example.json) is entirely synthetic. It contains fictitious companies and staff, reserved non-deliverable email domains, blank phone numbers, sample bookings and a completion record. Never overwrite a real data file with the example. Follow the separate test-directory instructions in [INSTALL.md](INSTALL.md).

## Tests

From the project directory:

```bash
python3 -m unittest discover -s tests -v
```

All 27 automated tests passed on Python 3.12.16 (Linux). Tests use temporary directories, leaving live records untouched. The v1.0.1 application source is byte-for-byte identical to the user-tested version. See [CHANGELOG.md](CHANGELOG.md) and [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

## Licence

A distribution licence has not yet been selected by the author. No open-source licence is implied; obtain permission before redistribution or reuse.
