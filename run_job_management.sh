#!/usr/bin/env bash
# Optional Linux Mint launcher. No password is written to a file by this script.
set +x
set -u
cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1
app="JobSchedulingandManagementSystem_v1_4.py"
service="job-scheduling-management-system"

case "${1:-}" in
    --store-password)
        if ! command -v secret-tool >/dev/null 2>&1; then
            echo "secret-tool is unavailable. Install libsecret-tools or use the interactive launcher."
            exit 1
        fi
        read -rs -p "SMTP password (will be stored in your desktop keyring): " secret
        printf '\n'
        if [[ -z "$secret" ]]; then
            echo "No password entered. Nothing stored."
            exit 1
        fi
        printf '%s' "$secret" | secret-tool store --label="Job Management SMTP password" application "$service" credential smtp
        status=$?
        unset secret
        if [[ $status -eq 0 ]]; then
            echo "Password stored in the desktop keyring."
        else
            echo "Could not store the password. Check that your desktop keyring is available."
        fi
        exit "$status"
        ;;
    --clear-password)
        if ! command -v secret-tool >/dev/null 2>&1; then
            echo "secret-tool is unavailable."
            exit 1
        fi
        secret-tool clear application "$service" credential smtp
        exit $?
        ;;
    "")
        ;;
    *)
        echo "Usage: $0 [--store-password | --clear-password]"
        exit 2
        ;;
esac

if [[ ! -f "$app" ]]; then
    echo "Application not found: $app"
    exit 1
fi
if [[ -z "${JOB_SMTP_PASSWORD:-}" ]] && command -v secret-tool >/dev/null 2>&1; then
    JOB_SMTP_PASSWORD="$(secret-tool lookup application "$service" credential smtp 2>/dev/null)" || JOB_SMTP_PASSWORD=""
fi
if [[ -z "${JOB_SMTP_PASSWORD:-}" && -t 0 ]]; then
    read -rs -p "SMTP password (leave blank to run without authentication): " JOB_SMTP_PASSWORD
    printf '\n'
fi
if [[ -n "${JOB_SMTP_PASSWORD:-}" ]]; then
    export JOB_SMTP_PASSWORD
else
    unset JOB_SMTP_PASSWORD
fi
exec python3 "$app"
