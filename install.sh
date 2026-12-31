#!/usr/bin/env bash
# In-place, non-destructive setup for Linux Mint; no root privileges or network access.
set -eu
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
command -v python3 >/dev/null || { echo "Python 3 is required."; exit 1; }
python3 -c 'import sys, ssl; sys.exit(0 if sys.version_info >= (3, 8) else 1)' || {
    echo "Python 3.8+ with SSL support is required."; exit 1;
}
for file in JobSchedulingandManagementSystem_v1_4.py test_JobSchedulingandManagementSystem_v1_4.py create_demo.py run_job_management.sh install.sh; do
    [[ -f "$file" && ! -L "$file" ]] || { echo "Expected regular file: $file"; exit 1; }
done
chmod u+x JobSchedulingandManagementSystem_v1_4.py test_JobSchedulingandManagementSystem_v1_4.py create_demo.py run_job_management.sh install.sh
echo "Installed in place. No data, credentials, or system packages changed."
if ! command -v secret-tool >/dev/null 2>&1; then
    echo "Optional desktop keyring not detected. For Linux Mint: sudo apt install libsecret-tools"
fi
echo "Launch: ./run_job_management.sh"
echo "Tests:  ./test_JobSchedulingandManagementSystem_v1_4.py"
