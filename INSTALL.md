# Installation and upgrade — v1.4

## Linux Mint

Clone this repository into a separate directory, or extract the approved release archive. Run as your normal user.

```bash
python3 --version
bash install.sh
./run_job_management.sh
```

Python 3.8+ with SSL support is required. No pip dependencies. See [README.md](README.md) for SMTP configuration and the optional desktop keyring.

## Upgrade an existing installation

Close the old program; back up the job JSON, email settings and activity files, reports, exports and backup directories to a private location outside Git. Copy the approved v1.4 application and launcher to your **private** working directory. Do not copy real data into a public repository. Keep one instance running at a time. The launcher preserves the v1.3 keyring identifier.

Review existing permissions and check the customer/staff counts, scheduling and email settings before using the updated program. Old source releases remain available.

## Demo and tests

```bash
python3 create_demo.py
python3 test_JobSchedulingandManagementSystem_v1_4.py
```

The demo creates a separate directory with entirely fictional data; email is disabled by default. Tests use mocked SMTP and temporary files. See [SECURITY_REVIEW.md](SECURITY_REVIEW.md) for storage and backup limitations.
