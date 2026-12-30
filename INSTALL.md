# Installation and upgrade

## Fresh Linux Mint installation

1. Extract the ZIP to a new location under your home directory. Do not extract on top of a working installation.
2. In a terminal, navigate to the extracted project directory. If Python is missing, install it with `sudo apt update` followed by `sudo apt install python3`.
3. Restrict the directory to your account if it is to contain private records: `chmod 700 .`. Run `umask 077` in the same terminal before launching the program. This also restricts newly exported reports.
4. Run `chmod +x JobSchedulingandManagementSystem_v1_0_1.py`, then `./JobSchedulingandManagementSystem_v1_0_1.py`.
5. Use menu 1 to create your first customer. A new JSON data file is created only when a record is saved.

## Upgrade from v1.0 or the tested v1.0.1

The filename of the application is not part of the JSON schema. The storage location is relative to the script, not the terminal's current directory.

1. Close all instances of the old program.
2. Copy the existing `job_management.json` and `job_reports/` (if present) to a private backup location outside any Git repository. Confirm the backup can be read.
3. Copy the existing JSON and report folder into the new private program directory. Do not copy real records into a repository intended for public sharing.
4. Start v1.0.1. If an existing clash is reported, review both jobs and remove or reschedule the appropriate assignment. The warning does not change any assignment.
5. Verify customer and staff counts, existing bookings and reports. Retain the original installation and backup until satisfied.

## Try the synthetic data safely

From the extracted release directory:

```bash
(
  set -e
  umask 077
  demo_dir=$(mktemp -d "$HOME/job-scheduling-demo.XXXXXX")
  cp JobSchedulingandManagementSystem_v1_0_1.py "$demo_dir/"
  cp examples/job_management.example.json "$demo_dir/job_management.json"
  cd "$demo_dir"
  python3 JobSchedulingandManagementSystem_v1_0_1.py
)
```

This creates a uniquely named private directory, leaving existing data untouched. The sample has two staff members and three jobs. To test a conflict, use Staff allocation > Allocate staff to job and attempt to allocate staff #1 on job #2, which overlaps job #1. Assigning staff #2 instead is allowed. The third job is completed and is useful for report previews.

## Backups and recovery

Version 1.0.1 does not include automated backups. Close the application before copying its database and reports. Keep a dated backup, in a private directory or encrypted backup storage, separate from the live installation. If an error occurs when reading your data, do not replace it with an empty database. Preserve the damaged original, verify a known-good backup and restore it while the program is closed.
