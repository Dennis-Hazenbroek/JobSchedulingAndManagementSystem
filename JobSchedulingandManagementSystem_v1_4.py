#! /usr/bin/env python3
"""Job Scheduling and Management System v1.4 — single-user CLI, CSV exports, backups and optional SMTP."""
import calendar
import csv
import json
import re
import shutil
import os
import tempfile
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import formatdate
from datetime import datetime, date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSION = "1.4"
BASE = Path(__file__).resolve().parent
DATA_FILE = BASE / "job_management.json"
REPORTS_DIR = BASE / "job_reports"
EXPORTS_DIR = BASE / "job_exports"
BACKUPS_DIR = BASE / "job_backups"
DAILY_RETENTION_DAYS = 30
STATUSES = ("Booked", "In progress", "On hold", "Completed", "Cancelled")
DT_FORMAT = "%Y-%m-%d %H:%M"


def now():
    return datetime.now().isoformat(timespec="seconds")


def empty_data():
    return {"customers": [], "staff": [], "jobs": [],
            "next_ids": {"customers": 1, "staff": 1, "jobs": 1}}


def staff_id(value):
    """Accept existing numeric string references as well as integer IDs."""
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    if type(value) is not int or value < 1:
        raise ValueError("Invalid staff ID reference.")
    return value


def booking_times(start, end):
    start_dt = datetime.strptime(start, DT_FORMAT)
    end_dt = datetime.strptime(end, DT_FORMAT)
    if end_dt <= start_dt:
        raise ValueError("Job end time must be after its start time.")
    return start_dt, end_dt


def load_data(path):
    if not path.exists():
        return empty_data()
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    if (not isinstance(data, dict)
            or any(not isinstance(data.get(k), list) for k in ("customers", "staff", "jobs"))
            or not isinstance(data.get("next_ids"), dict)):
        raise ValueError("Invalid data file structure.")
    for key in ("customers", "staff", "jobs"):
        ids = [item["id"] for item in data[key]]
        if (any(type(i) is not int or i < 1 for i in ids)
                or len(set(ids)) != len(ids)
                or type(data["next_ids"].get(key)) is not int
                or data["next_ids"][key] <= max(ids, default=0)):
            raise ValueError("Invalid record IDs in data file.")
    # Canonicalise older numeric-string staff references and date formatting
    # in memory. The existing file is only written on a normal successful edit.
    valid_staff_ids = {member["id"] for member in data["staff"]}
    for job in data["jobs"]:
        if not isinstance(job["staff_ids"], list):
            raise ValueError(f'Invalid staff allocations for job {job["id"]}.')
        ids = list(dict.fromkeys(staff_id(value) for value in job["staff_ids"]))
        if not set(ids).issubset(valid_staff_ids):
            raise ValueError(f'Unknown staff reference for job {job["id"]}.')
        start, end = booking_times(job["start"], job["end"])
        job["start"], job["end"] = start.strftime(DT_FORMAT), end.strftime(DT_FORMAT)
        job["staff_ids"] = ids
    validate_records(data)
    return data


def require_text_fields(record, fields):
    if not isinstance(record, dict):
        raise ValueError("Expected a record object.")
    for field in fields:
        if not isinstance(record.get(field), str):
            raise ValueError(f"Invalid or missing text field: {field}.")


def validate_records(data):
    """Reject malformed or incomplete records before opening/restoring a file."""
    for customer in data["customers"]:
        require_text_fields(customer, ("name", "contact", "phone", "email", "address", "notes"))
    for member in data["staff"]:
        require_text_fields(member, ("name", "role", "phone", "email"))
    customer_ids = {c["id"] for c in data["customers"]}
    for job in data["jobs"]:
        require_text_fields(job, ("title", "description", "address", "start", "end",
                                  "status", "created_at"))
        if type(job.get("customer_id")) is not int or job["customer_id"] not in customer_ids:
            raise ValueError(f'Invalid customer reference for job {job["id"]}.')
        if job["status"] not in STATUSES:
            raise ValueError(f'Invalid status for job {job["id"]}.')
        for field in ("materials", "history"):
            if not isinstance(job.get(field), list):
                raise ValueError(f'Invalid {field} for job {job["id"]}.')
        for entry in job["history"]:
            require_text_fields(entry, ("at", "note"))
        for material in job["materials"]:
            require_text_fields(material, ("name", "unit", "quantity", "unit_cost", "recorded_at"))
            for field in ("quantity", "unit_cost"):
                try:
                    number = Decimal(material[field])
                    if (not number.is_finite() or number < 0 or number > Decimal("999999999")
                            or number.as_tuple().exponent < -2
                            or (field == "quantity" and number == 0)):
                        raise ValueError
                except (InvalidOperation, ValueError):
                    raise ValueError(f'Invalid material {field} for job {job["id"]}.') from None
        if "completion" not in job:
            raise ValueError("Missing completion field.")
        completion = job["completion"]
        if (job["status"] == "Completed") != (completion is not None):
            raise ValueError("Job status and completion record do not match.")
        if completion is not None:
            require_text_fields(completion, ("completed_at", "work", "follow_up",
                                             "recorded_by", "signoff", "recorded_at"))
            datetime.strptime(completion["completed_at"], DT_FORMAT)


def save_data(data, path):
    """Persist the main JSON file, then refresh today's automatic backup."""
    validate_records(data)
    write_json(data, path)
    if path == DATA_FILE:
        automatic_backup(data)


def write_json(data, path):
    """Replace the file atomically; preserve existing data if writing fails."""
    fd, temporary = tempfile.mkstemp(prefix=".jobs-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def new_record(data, key, fields):
    identifier = data["next_ids"][key]
    record = {"id": identifier, **fields}
    data[key].append(record)
    data["next_ids"][key] += 1
    return record


def find(data, key, identifier):
    return next((record for record in data[key] if record["id"] == identifier), None)


def ask(label, default=None, required=False):
    while True:
        suffix = f" [{default}]" if default is not None else ""
        value = input(f"{label}{suffix}: ").strip()
        if not value and default is not None:
            value = default
        if value or not required:
            return value
        print("This field is required.")


def confirm(message):
    return input(f"{message} [y/N]: ").strip().lower() in ("y", "yes")


def choice(options, prompt="Select an option"):
    for n, label in enumerate(options, 1):
        print(f"{n}. {label}")
    print("0. Back")
    while True:
        value = input(f"{prompt}: ").strip()
        if value.isascii() and value.isdecimal() and len(value) <= 32 and 0 <= int(value) <= len(options):
            return int(value)
        print("Enter a number from the menu.")


def ask_datetime(label, default=None):
    while True:
        raw = ask(f"{label} (YYYY-MM-DD HH:MM)", default, required=True)
        try:
            return datetime.strptime(raw, DT_FORMAT).strftime(DT_FORMAT)
        except ValueError:
            print("Please enter a valid date and time.")


def ask_decimal(label, positive=False):
    while True:
        try:
            value = Decimal(ask(label, required=True))
            if not value.is_finite() or value > Decimal("999999999"):
                raise ValueError
            if value < 0 or (positive and value == 0):
                raise ValueError
            if value.as_tuple().exponent < -2:
                raise ValueError
            return value
        except (InvalidOperation, ValueError):
            print("Enter a valid " + ("positive" if positive else "non-negative")
                  + " number with at most two decimal places (no currency symbol).")


def money(value):
    return f"£{Decimal(value):,.2f}"


def material_total(job):
    return sum((Decimal(m["quantity"]) * Decimal(m["unit_cost"])).quantize(
        Decimal("0.01")) for m in job["materials"])


def choose_record(records, label, display):
    if not records:
        print(f"No {label} records found.")
        return None
    for record in records:
        print(f'{record["id"]:>4} | {display(record)}')
    while True:
        raw = input(f"Enter {label} ID (0 to cancel): ").strip()
        if raw == "0":
            return None
        if raw.isascii() and raw.isdecimal() and len(raw) <= 32:
            result = next((r for r in records if r["id"] == int(raw)), None)
            if result is not None:
                return result
        print("Unknown ID.")


def customer_label(data, job):
    customer = find(data, "customers", job["customer_id"])
    return customer["name"] if customer else "Unknown customer"


def staff_label(data, job):
    return ", ".join(find(data, "staff", i)["name"] for i in job["staff_ids"]
                     if find(data, "staff", i)) or "Unassigned"


def job_label(data, job):
    return (f'{job["start"]} | {job["title"]} | {customer_label(data, job)}'
            f' | {job["status"]} | {staff_label(data, job)}')


def select_job(data, predicate=lambda j: True):
    jobs = sorted((j for j in data["jobs"] if predicate(j)), key=lambda j: j["start"])
    return choose_record(jobs, "job", lambda j: job_label(data, j))


def active(job):
    return job["status"] not in ("Completed", "Cancelled")


def conflicts(data, staff_ids, start, end, excluded_id=None):
    """Find active assignments overlapping [start, end); adjacent jobs are valid."""
    assigned = {staff_id(value) for value in staff_ids}
    start_dt, end_dt = booking_times(start, end)
    if not assigned:
        return []
    overlapping = []
    for job in data["jobs"]:
        if job["id"] == excluded_id or not active(job):
            continue
        if not assigned.intersection(staff_id(value) for value in job["staff_ids"]):
            continue
        other_start, other_end = booking_times(job["start"], job["end"])
        if start_dt < other_end and end_dt > other_start:
            overlapping.append(job)
    return overlapping


def show_conflicts(data, staff_ids, overlapping):
    assigned = {staff_id(value) for value in staff_ids}
    for job in overlapping:
        shared = sorted(assigned.intersection(staff_id(value) for value in job["staff_ids"]))
        names = []
        for identifier in shared:
            member = find(data, "staff", identifier)
            names.append(f'{member["name"]} (staff #{identifier})' if member else f'Staff #{identifier}')
        print(f'  Job #{job["id"]}: {job["title"]} | {job["start"]} to {job["end"]}')
        print(f'  Conflicting staff: {", ".join(names)}')


def warn_existing_conflicts(data):
    """Report existing clashes without deleting or changing assignments."""
    found = False
    for job in data["jobs"]:
        if not active(job):
            continue
        overlapping = [other for other in conflicts(
            data, job["staff_ids"], job["start"], job["end"], job["id"])
            if other["id"] > job["id"]]
        if overlapping:
            if not found:
                print("\nWARNING: Existing double bookings detected.")
                print("No assignments have been changed. Reschedule or remove conflicting staff.")
                found = True
            print(f'Job #{job["id"]}: {job["title"]} | {job["start"]} to {job["end"]}')
            show_conflicts(data, job["staff_ids"], overlapping)
    return found


def time_range(default_job=None):
    while True:
        start = ask_datetime("Start", default_job["start"] if default_job else None)
        end = ask_datetime("End", default_job["end"] if default_job else None)
        if end > start:
            return start, end
        print("End time must be after start time.")


def history(job, note):
    job["history"].append({"at": now(), "note": note})


# 1. Customer details
def customers_menu(data):
    while True:
        print("\nCUSTOMER DETAILS")
        action = choice(["Add customer", "View/search customers", "Edit customer"])
        if action == 0:
            return
        if action == 1:
            fields = {"name": ask("Customer/company name", required=True),
                      "contact": ask("Contact person"),
                      "phone": ask("Telephone"),
                      "email": ask("Email"),
                      "address": ask("Address", required=True),
                      "notes": ask("Notes")}
            customer = new_record(data, "customers", fields)
            save_data(data, DATA_FILE)
            print(f'Customer {customer["id"]} saved.')
        elif action == 2:
            term = ask("Search (blank for all)").casefold()
            records = [r for r in data["customers"]
                       if term in " ".join(str(v) for v in r.values()).casefold()]
            customer = choose_record(records, "customer",
                                     lambda r: f'{r["name"]} | {r["phone"]} | {r["address"]}')
            if customer:
                for key, value in customer.items():
                    print(f"{key.title()}: {value}")
        elif action == 3:
            customer = choose_record(data["customers"], "customer", lambda r: r["name"])
            if customer:
                for field in ("name", "contact", "phone", "email", "address", "notes"):
                    customer[field] = ask(field.title(), customer[field],
                                          required=field in ("name", "address"))
                save_data(data, DATA_FILE)
                print("Customer updated.")


# 2. Job bookings
def bookings_menu(data):
    while True:
        print("\nJOB BOOKINGS")
        action = choice(["Book job", "All bookings / schedule", "View job details",
                         "Edit or reschedule job", "Cancel booking"])
        if action == 0:
            return
        if action == 1:
            customer = choose_record(data["customers"], "customer", lambda r: r["name"])
            if not customer:
                continue
            title = ask("Job title", required=True)
            description = ask("Work required", required=True)
            address = ask("Job location", customer["address"], required=True)
            start, end = time_range()
            job = new_record(data, "jobs", {
                "customer_id": customer["id"], "title": title,
                "description": description, "address": address,
                "start": start, "end": end, "status": "Booked", "staff_ids": [],
                "history": [], "materials": [], "completion": None, "created_at": now()})
            history(job, "Job booked.")
            save_data(data, DATA_FILE)
            print(f'Job {job["id"]} booked successfully.')
            offer_notification(data, job, "booking")
        elif action == 2:
            raw = ask("Schedule date (YYYY-MM-DD, blank for all)")
            if raw:
                try:
                    day = date.fromisoformat(raw)
                    if day.isoformat() != raw:
                        raise ValueError
                    start = f"{day.isoformat()} 00:00"
                    end = f"{(day + timedelta(days=1)).isoformat()} 00:00"
                except (ValueError, OverflowError):
                    print("Invalid date.")
                    continue
                jobs = [j for j in data["jobs"] if j["start"] < end and j["end"] > start]
            else:
                jobs = data["jobs"]
            for job in sorted(jobs, key=lambda j: j["start"]):
                print(f'{job["id"]:>4} | {job_label(data, job)} | Ends {job["end"]}')
            if not jobs:
                print("No bookings found.")
        elif action == 3:
            job = select_job(data)
            if job:
                print(make_report(data, job, internal=True))
        elif action == 4:
            job = select_job(data, active)
            if not job:
                continue
            title = ask("Job title", job["title"], required=True)
            description = ask("Work required", job["description"], required=True)
            address = ask("Job location", job["address"], required=True)
            start, end = time_range(job)
            overlapping = conflicts(data, job["staff_ids"], start, end, job["id"])
            if overlapping:
                print("WARNING: Cannot reschedule — assigned staff are already booked.")
                show_conflicts(data, job["staff_ids"], overlapping)
                print("The original booking has not been changed.")
                continue
            old_slot = (job["start"], job["end"])
            job.update(title=title, description=description, address=address,
                       start=start, end=end)
            history(job, "Booking details updated.")
            save_data(data, DATA_FILE)
            print("Booking updated.")
            offer_notification(data, job, "reschedule", old_slot=old_slot)
        elif action == 5:
            job = select_job(data, active)
            if job and confirm("Cancel this job? Existing records will be retained"):
                reason = ask("Cancellation reason", required=True)
                job["status"] = "Cancelled"
                history(job, f"Cancelled: {reason}")
                save_data(data, DATA_FILE)
                print("Booking cancelled.")
                offer_notification(data, job, "cancellation")


# 3. Staff allocation
def staff_menu(data):
    while True:
        print("\nSTAFF ALLOCATION")
        action = choice(["Add staff member", "View staff", "Edit staff member",
                         "Allocate staff to job", "Remove staff from job", "Staff schedule"])
        if action == 0:
            return
        if action == 1:
            record = new_record(data, "staff", {
                "name": ask("Name", required=True), "role": ask("Role/trade"),
                "phone": ask("Telephone"), "email": ask("Email")})
            save_data(data, DATA_FILE)
            print(f'Staff member {record["id"]} saved.')
        elif action == 2:
            for member in data["staff"]:
                print(f'{member["id"]:>4} | {member["name"]} | {member["role"]} | '
                      f'{member["phone"]} | {member["email"]}')
            if not data["staff"]:
                print("No staff registered.")
        elif action == 3:
            member = choose_record(data["staff"], "staff", lambda r: r["name"])
            if member:
                for field in ("name", "role", "phone", "email"):
                    member[field] = ask(field.title(), member[field], required=field == "name")
                save_data(data, DATA_FILE)
                print("Staff details updated.")
        elif action in (4, 5):
            job = select_job(data, active)
            if not job:
                continue
            candidates = [m for m in data["staff"]
                          if (m["id"] in job["staff_ids"]) == (action == 5)]
            member = choose_record(candidates, "staff", lambda r: f'{r["name"]} | {r["role"]}')
            if not member:
                continue
            if action == 4:
                overlapping = conflicts(data, [member["id"]], job["start"], job["end"], job["id"])
                if overlapping:
                    print("WARNING: Cannot allocate — staff member already booked.")
                    show_conflicts(data, [member["id"]], overlapping)
                    print("No staff allocation has been made.")
                    continue
                job["staff_ids"].append(member["id"])
                history(job, f'Staff allocated: {member["name"]}')
            else:
                job["staff_ids"].remove(member["id"])
                history(job, f'Staff removed: {member["name"]}')
            save_data(data, DATA_FILE)
            print("Staff allocation updated.")
            offer_notification(data, job, "allocation" if action == 4 else "removal", member=member)
        elif action == 6:
            member = choose_record(data["staff"], "staff", lambda r: r["name"])
            if member:
                jobs = sorted((j for j in data["jobs"] if member["id"] in j["staff_ids"]),
                              key=lambda j: j["start"])
                for job in jobs:
                    print(f'{job["id"]:>4} | {job_label(data, job)} | Ends {job["end"]}')
                if not jobs:
                    print("No jobs assigned.")


# 4. Job progress
def progress_menu(data):
    while True:
        print("\nJOB PROGRESS")
        action = choice(["Update status", "Add progress note", "View progress history",
                         "List jobs by status"])
        if action == 0:
            return
        if action == 4:
            status = choice(STATUSES, "Select status")
            if status:
                jobs = [j for j in data["jobs"] if j["status"] == STATUSES[status - 1]]
                for job in sorted(jobs, key=lambda j: j["start"]):
                    print(f'{job["id"]:>4} | {job_label(data, job)}')
                if not jobs:
                    print("No jobs with this status.")
            continue
        job = select_job(data, active if action != 3 else lambda j: True)
        if not job:
            continue
        if action == 1:
            print("Use Completion Records to complete a job, or Job Bookings to cancel it.")
            status = choice(STATUSES[:3], "New status")
            if not status:
                continue
            new_status = STATUSES[status - 1]
            if new_status == job["status"]:
                print("Status is already set.")
                continue
            note = ask("Progress note (optional)")
            history(job, f'Status: {job["status"]} -> {new_status}' + (f" | {note}" if note else ""))
            job["status"] = new_status
        elif action == 2:
            history(job, ask("Progress note", required=True))
        elif action == 3:
            for entry in job["history"]:
                print(f'{entry["at"]} | {entry["note"]}')
            continue
        save_data(data, DATA_FILE)
        print("Progress saved.")


# 5. Materials used
def materials_menu(data):
    while True:
        print("\nMATERIALS USED")
        action = choice(["Record material", "View materials and costs", "Remove material entry"])
        if action == 0:
            return
        job = select_job(data, active if action != 2 else lambda j: True)
        if not job:
            continue
        if action == 1:
            name = ask("Material / item", required=True)
            unit = ask("Unit (e.g. each, metre, litre)", "each", required=True)
            quantity = ask_decimal("Quantity used", positive=True)
            unit_cost = ask_decimal("Cost per unit (£)")
            job["materials"].append({"name": name, "unit": unit, "quantity": str(quantity),
                                     "unit_cost": str(unit_cost), "recorded_at": now()})
            history(job, f"Material recorded: {name} ({quantity} {unit})")
        elif action == 2:
            print_materials(job)
            continue
        elif action == 3:
            if not job["materials"]:
                print("No materials recorded.")
                continue
            selected = choice([f'{m["name"]} — {m["quantity"]} {m["unit"]}'
                               for m in job["materials"]], "Remove which entry")
            if not selected or not confirm("Remove this material entry"):
                continue
            material = job["materials"].pop(selected - 1)
            history(job, f'Material removed: {material["name"]}')
        save_data(data, DATA_FILE)
        print("Materials saved.")


def materials_lines(job):
    lines = []
    for m in job["materials"]:
        subtotal = (Decimal(m["quantity"]) * Decimal(m["unit_cost"])).quantize(Decimal("0.01"))
        lines.append(f'{m["name"]}: {m["quantity"]} {m["unit"]} x {money(m["unit_cost"])} = {money(subtotal)}')
    return (lines or ["No materials recorded."]) + [f"Total materials cost: {money(material_total(job))}"]


def print_materials(job):
    print("\n".join(materials_lines(job)))


# 6. Completion records
def completion_menu(data):
    while True:
        print("\nCOMPLETION RECORDS")
        action = choice(["Complete job", "View completed jobs / completion record"])
        if action == 0:
            return
        job = select_job(data, active if action == 1 else lambda j: j["status"] == "Completed")
        if not job:
            continue
        if action == 1:
            completed_at = ask_datetime("Actual completion", datetime.now().strftime(DT_FORMAT))
            if completed_at > datetime.now().strftime(DT_FORMAT):
                print("Actual completion cannot be in the future.")
                continue
            work = ask("Work carried out / outcome", required=True)
            follow_up = ask("Follow-up work or recommendations", "None")
            name = ask("Recorded by", required=True)
            signoff = ask("Customer sign-off (optional; name or reference)")
            if not confirm("Mark this job completed and lock booking/material records"):
                continue
            job["completion"] = {"completed_at": completed_at, "work": work,
                                 "follow_up": follow_up, "recorded_by": name,
                                 "signoff": signoff, "recorded_at": now()}
            job["status"] = "Completed"
            history(job, "Job completed.")
            save_data(data, DATA_FILE)
            print("Completion record saved.")
            offer_notification(data, job, "completion")
        else:
            print(make_report(data, job, internal=True))


# 7. Customer reports
def make_report(data, job, internal=False):
    customer = find(data, "customers", job["customer_id"])
    lines = ["JOB SERVICE REPORT", "=" * 60, f'Job reference: {job["id"]}',
             f'Customer: {customer["name"]}', f'Contact: {customer["contact"] or "-"}',
             f'Job: {job["title"]}', f'Site address: {job["address"]}',
             f'Booked start: {job["start"]}', f'Booked end: {job["end"]}',
             f'Status: {job["status"]}', f'Assigned staff: {staff_label(data, job)}',
             f'Work requested: {job["description"]}', "", "MATERIALS USED"]
    if internal:
        lines.extend(materials_lines(job))
    else:
        lines.extend([f'{m["name"]}: {m["quantity"]} {m["unit"]}' for m in job["materials"]]
                     or ["No materials recorded."])
    lines.extend(["", "COMPLETION"])
    if job["completion"]:
        c = job["completion"]
        lines.extend([f'Actual completion: {c["completed_at"]}', f'Work completed: {c["work"]}',
                      f'Recommendations: {c["follow_up"]}', f'Recorded by: {c["recorded_by"]}',
                      f'Customer sign-off: {c["signoff"] or "Not recorded"}'])
    else:
        lines.append("No completion record.")
    if internal:
        lines.extend(["", "PROGRESS HISTORY"])
        lines.extend(f'{e["at"]} | {e["note"]}' for e in job["history"])
    return "\n".join(lines) + "\n"


def reports_menu(data):
    while True:
        print("\nCUSTOMER REPORTS")
        action = choice(["Preview individual job report", "Export job report to text file",
                         "Customer job history"])
        if action == 0:
            return
        customer = choose_record(data["customers"], "customer", lambda r: r["name"])
        if not customer:
            continue
        jobs = [j for j in data["jobs"] if j["customer_id"] == customer["id"]]
        if action == 3:
            print(f'Job history for {customer["name"]}')
            for job in sorted(jobs, key=lambda j: j["start"]):
                print(f'{job["id"]:>4} | {job_label(data, job)}')
            if not jobs:
                print("No jobs recorded.")
            continue
        job = choose_record(jobs, "job", lambda j: job_label(data, j))
        if not job:
            continue
        report = make_report(data, job)
        if action == 1:
            print(report)
        else:
            REPORTS_DIR.mkdir(mode=0o700, exist_ok=True)
            filename = REPORTS_DIR / f'job_{job["id"]}_report_{datetime.now():%Y%m%d_%H%M%S_%f}.txt'
            with os.fdopen(os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                           "w", encoding="utf-8") as file:
                file.write(report)
            print(f"Report exported: {filename}")



# 8. CSV exports
def csv_cell(value):
    """Neutralise spreadsheet formulas in user-supplied text."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def export_tables(data):
    """Return four rectangular tables, with job and customer IDs for joins."""
    customers = (("customer_id", "name", "contact", "phone", "email", "address", "notes"),
                 [(c["id"], c["name"], c["contact"], c["phone"], c["email"],
                   c["address"], c["notes"]) for c in data["customers"]])
    jobs = []
    allocations = []
    materials = []
    for job in sorted(data["jobs"], key=lambda j: (j["start"], j["id"])):
        customer = customer_label(data, job)
        completion = job["completion"] or {}
        jobs.append((job["id"], job["customer_id"], customer, job["title"],
                     job["description"], job["address"], job["start"], job["end"],
                     job["status"], staff_label(data, job), job["created_at"],
                     completion.get("completed_at", ""), completion.get("work", ""),
                     completion.get("follow_up", ""), completion.get("recorded_by", ""),
                     completion.get("signoff", ""), f"{material_total(job):.2f}"))
        for identifier in job["staff_ids"]:
            member = find(data, "staff", identifier)
            allocations.append((job["id"], job["customer_id"], customer, job["title"],
                                job["start"], job["end"], job["status"], identifier,
                                member["name"], member["role"]))
        for material in job["materials"]:
            subtotal = (Decimal(material["quantity"]) * Decimal(material["unit_cost"])).quantize(
                Decimal("0.01"))
            materials.append((job["id"], job["customer_id"], customer, job["title"],
                              job["status"], material["name"], material["unit"],
                              Decimal(material["quantity"]), f'{Decimal(material["unit_cost"]):.2f}',
                              f"{subtotal:.2f}", material["recorded_at"]))
    return {
        "customers": customers,
        "jobs": (("job_id", "customer_id", "customer", "title", "description", "address",
                  "start", "end", "status", "staff", "created_at", "completed_at",
                  "work_completed", "follow_up", "recorded_by", "signoff", "materials_cost_gbp"), jobs),
        "staff_allocations": (("job_id", "customer_id", "customer", "job_title", "start",
                               "end", "status", "staff_id", "staff_name", "role"), allocations),
        "materials": (("job_id", "customer_id", "customer", "job_title", "status", "material",
                       "unit", "quantity", "unit_cost_gbp", "line_cost_gbp", "recorded_at"), materials),
    }


def export_csv(data, keys):
    tables = export_tables(data)
    EXPORTS_DIR.mkdir(mode=0o700, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    paths = []
    for key in keys:
        destination = EXPORTS_DIR / f"{key}_{timestamp}.csv"
        header, rows = tables[key]
        fd, temporary = tempfile.mkstemp(prefix=".csv-", suffix=".tmp", dir=EXPORTS_DIR)
        try:
            with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(header)
                writer.writerows([csv_cell(value) for value in row] for row in rows)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        paths.append(destination)
        print(f"Exported {len(rows)} row(s): {destination}")
    return paths


def exports_menu(data):
    keys = ("customers", "jobs", "staff_allocations", "materials")
    while True:
        print("\nCSV EXPORTS")
        print("Internal business reports; may contain personal data. Store securely.")
        action = choice(["Export customers", "Export jobs", "Export staff allocations",
                         "Export materials", "Export all four CSV files"])
        if not action:
            return
        try:
            export_csv(data, keys if action == 5 else (keys[action - 1],))
        except (OSError, ValueError, InvalidOperation) as exc:
            print(f"CSV export failed: {exc}. Any files already exported are retained.")


# 9. Backup management
DAILY_PATTERN = re.compile(r"daily_(\d{4}-\d{2}-\d{2})\.json")
SNAPSHOT_PATTERN = re.compile(r"(manual|pre_restore)_\d{8}_\d{6}_\d{6}\.json")


def backup_daily_date(path):
    match = DAILY_PATTERN.fullmatch(path.name)
    if not match:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def prune_daily_backups(today):
    """Remove only recognised automatic snapshots older than 30 calendar days."""
    cutoff = today - timedelta(days=DAILY_RETENTION_DAYS - 1)
    for path in BACKUPS_DIR.iterdir():
        day = backup_daily_date(path)
        if day is not None and day < cutoff and path.is_file() and not path.is_symlink():
            path.unlink()


def automatic_backup(data):
    """Refresh today's snapshot after a committed save or on successful startup."""
    try:
        BACKUPS_DIR.mkdir(mode=0o700, exist_ok=True)
        today = date.today()
        destination = BACKUPS_DIR / f"daily_{today.isoformat()}.json"
        write_json(data, destination)
        prune_daily_backups(today)
        return True
    except OSError as exc:
        print(f"WARNING: Automatic backup/retention failed: {exc}")
        print("Your main data file is unaffected. Retry with a manual backup.")
        return False


def snapshot_path(kind):
    BACKUPS_DIR.mkdir(mode=0o700, exist_ok=True)
    return BACKUPS_DIR / f"{kind}_{datetime.now():%Y%m%d_%H%M%S_%f}.json"


def manual_backup(data):
    # Initialise an empty database if a manual backup is requested before the first edit.
    if not DATA_FILE.exists():
        save_data(data, DATA_FILE)
    path = snapshot_path("manual")
    write_json(data, path)
    return path


def backup_history():
    if not BACKUPS_DIR.exists():
        return []
    paths = [p for p in BACKUPS_DIR.iterdir() if p.is_file() and not p.is_symlink()
             and (backup_daily_date(p) is not None or SNAPSHOT_PATTERN.fullmatch(p.name))]
    return sorted(paths, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


def display_backups(paths):
    if not paths:
        print("No backups found.")
        return
    for i, path in enumerate(paths, 1):
        modified = datetime.fromtimestamp(path.stat().st_mtime).strftime(DT_FORMAT)
        print(f"{i:>3}. {path.name} | {modified} | {path.stat().st_size:,} bytes")


def preserve_current_file():
    """Preserve exact bytes before restore, even if the current JSON is corrupt."""
    if not DATA_FILE.exists():
        return None
    destination = snapshot_path("pre_restore")
    fd, temporary = tempfile.mkstemp(prefix=".restore-", suffix=".tmp", dir=BACKUPS_DIR)
    try:
        with os.fdopen(fd, "wb") as out, DATA_FILE.open("rb") as source:
            shutil.copyfileobj(source, out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return destination


def restore_backup(data=None):
    """Return recovered records only after validation, confirmation and safe write."""
    paths = backup_history()
    if not paths:
        print("No backups available.")
        return None
    display_backups(paths)
    selected = ask("Backup number (0 to cancel)", required=True)
    if selected == "0":
        return None
    if not selected.isascii() or not selected.isdecimal() or len(selected) > 9:
        print("Invalid backup number.")
        return None
    index = int(selected)
    if not 1 <= index <= len(paths):
        print("Invalid backup number.")
        return None
    path = paths[index - 1]
    # Missing files must not be treated as an empty database.
    if not path.is_file() or path.is_symlink():
        print("Backup no longer available.")
        return None
    try:
        recovered = load_data(path)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Backup rejected: {exc}. Current data is unchanged.")
        return None
    print(f"Selected: {path.name}")
    print(f'Backup contains {len(recovered["customers"])} customers, '
          f'{len(recovered["staff"])} staff and {len(recovered["jobs"])} jobs.')
    print("WARNING: Restoration replaces all current JSON records with this snapshot.")
    print("Existing CSV/text reports and email settings/activity are not restored or removed.")
    if not confirm("Restore this backup"):
        print("Restoration cancelled. Current data is unchanged.")
        return None
    try:
        safety = preserve_current_file()
        if safety:
            print(f"Pre-restoration safety copy saved: {safety}")
        # Save atomically only after the current file has been preserved.
        write_json(recovered, DATA_FILE)
    except OSError as exc:
        print(f"Restoration failed: {exc}. Current data was not replaced.")
        return None
    automatic_backup(recovered)
    if data is not None:
        data.clear()
        data.update(recovered)
    warn_existing_conflicts(recovered)
    print("Backup restored successfully.")
    return recovered


def backups_menu(data):
    while True:
        print("\nBACKUP MANAGEMENT")
        print("Daily snapshots retain the most recent 30 calendar days of use.")
        print("Manual and pre-restoration backups are retained until removed manually.")
        action = choice(["Create manual backup", "View backup history", "Restore backup"])
        if not action:
            return
        try:
            if action == 1:
                path = manual_backup(data)
                print(f"Manual backup saved: {path}")
            elif action == 2:
                display_backups(backup_history())
            else:
                restore_backup(data)
        except OSError as exc:
            print(f"Backup operation failed: {exc}")


def recover_startup():
    """Allow recovery when the main file is unreadable, without initialising over it."""
    try:
        while True:
            print("\nRECOVERY MODE")
            action = choice(["View backup history", "Restore a backup"])
            if not action:
                return None
            if action == 1:
                display_backups(backup_history())
            else:
                recovered = restore_backup()
                if recovered is not None:
                    return recovered
    except (OSError, EOFError, KeyboardInterrupt) as exc:
        print(f"Recovery stopped: {exc}")
        return None


# 10. Optional email notifications (separate from the job database)
SMTP_SETTINGS = BASE / "job_email_settings.json"
EMAIL_LOG = BASE / "job_email_activity.json"
SMTP_PASSWORD_ENV = "JOB_SMTP_PASSWORD"
EMAIL_DEFAULTS = {"enabled": False, "host": "smtp.gmail.com", "port": 587,
                  "security": "starttls", "username": "", "sender": ""}


def mailbox(value):
    """Accept one plain ASCII mailbox, never a display name or address list."""
    if not isinstance(value, str) or len(value) > 254 or not re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+", value):
        raise ValueError("Enter a single plain email address (ASCII).")
    local, domain = value.rsplit("@", 1)
    if (len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in local
            or any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", p)
                   for p in domain.split("."))):
        raise ValueError("Invalid email address.")
    return value


def validate_email_settings(settings):
    if not isinstance(settings, dict) or set(settings) != set(EMAIL_DEFAULTS):
        raise ValueError("Invalid email settings structure.")
    if type(settings["enabled"]) is not bool or type(settings["port"]) is not int:
        raise ValueError("Invalid enabled flag or SMTP port.")
    if not 1 <= settings["port"] <= 65535 or settings["security"] not in ("starttls", "ssl"):
        raise ValueError("Use STARTTLS or SSL with a valid port.")
    host = settings["host"]
    if not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host):
        raise ValueError("Invalid SMTP hostname.")
    for key in ("sender", "username"):
        value = settings[key]
        if not isinstance(value, str) or any(ord(c) < 32 or ord(c) > 126 for c in value):
            raise ValueError(f"Invalid {key}.")
    if settings["sender"] or settings["enabled"]:
        mailbox(settings["sender"])
    return settings


def read_email_settings():
    if not SMTP_SETTINGS.exists():
        return EMAIL_DEFAULTS.copy()
    with SMTP_SETTINGS.open(encoding="utf-8") as source:
        return validate_email_settings(json.load(source))


def configure_email():
    settings = read_email_settings()
    print("Leave username blank for no authentication; enter - to clear it.")
    print(f"Passwords are read only from {SMTP_PASSWORD_ENV}; never stored here.")
    settings["host"] = ask("SMTP hostname", settings["host"], required=True)
    settings["port"] = int(ask("SMTP port", str(settings["port"]), required=True))
    security = choice(["STARTTLS (usually port 587)", "SSL/TLS (usually port 465)"], "Encryption")
    if not security:
        return
    settings["security"] = ("starttls", "ssl")[security - 1]
    username = ask("SMTP username", settings["username"])
    settings["username"] = "" if username == "-" else username
    settings["sender"] = ask("Sender email address", settings["sender"], required=True)
    settings["enabled"] = confirm("Enable email notification prompts")
    validate_email_settings(settings)
    if confirm("Save these email settings"):
        write_json(settings, SMTP_SETTINGS)
        print("Email settings saved. No password has been stored.")


def connect_smtp(settings):
    """Return a verified TLS connection; authenticate only after encryption."""
    validate_email_settings(settings)
    password = os.environ.get(SMTP_PASSWORD_ENV) if settings["username"] else None
    if settings["username"] and not password:
        raise ValueError(f"Set {SMTP_PASSWORD_ENV} before connecting.")
    context = ssl.create_default_context()
    server = None
    try:
        if settings["security"] == "ssl":
            server = smtplib.SMTP_SSL(settings["host"], settings["port"], timeout=15, context=context)
        else:
            server = smtplib.SMTP(settings["host"], settings["port"], timeout=15)
            server.ehlo()
            server.starttls(context=context)
        server.ehlo()
        if settings["username"]:
            server.login(settings["username"], password)
        return server
    except BaseException:
        close_smtp(server)
        raise


def close_smtp(server):
    if server is not None:
        try:
            server.close()
        except OSError:
            pass


def safe_email_error(exc):
    # Do not print or store arbitrary server responses or credentials.
    if isinstance(exc, smtplib.SMTPResponseException):
        return f"{type(exc).__name__} (SMTP {exc.smtp_code})"
    if isinstance(exc, ValueError):
        return "Invalid settings/message or missing SMTP password."
    return type(exc).__name__


def connection_test(settings):
    if not settings["sender"]:
        print("Configure a sender before testing.")
        return False
    server = None
    try:
        server = connect_smtp(settings)
        print("SMTP TLS connection and configured authentication successful. No message sent.")
        return True
    except (OSError, ValueError, smtplib.SMTPException) as exc:
        print(f"SMTP test failed: {safe_email_error(exc)}")
        return False
    finally:
        close_smtp(server)


def read_email_log():
    if not EMAIL_LOG.exists():
        return []
    with EMAIL_LOG.open(encoding="utf-8") as source:
        records = json.load(source)
    if not isinstance(records, list):
        raise ValueError("Invalid email activity file.")
    for entry in records:
        require_text_fields(entry, ("id", "event", "recipient", "subject", "body", "created_at", "status"))
        if (entry["status"] not in ("sending", "accepted", "failed", "uncertain")
                or not isinstance(entry.get("attempts"), list)
                or type(entry.get("job_id")) is not int
                or not re.fullmatch(r"[0-9a-f]{32}", entry["id"])
                or not entry["subject"].strip()
                or any(ord(c) < 32 or ord(c) == 127 for c in entry["subject"])):
            raise ValueError("Invalid email activity entry.")
        for attempt in entry["attempts"]:
            require_text_fields(attempt, ("at", "status", "detail"))
        mailbox(entry["recipient"])
    if len({e["id"] for e in records}) != len(records):
        raise ValueError("Duplicate email activity IDs.")
    return records


def email_message(settings, entry):
    message = EmailMessage()
    message["From"] = mailbox(settings["sender"])
    message["To"] = mailbox(entry["recipient"])
    message["Subject"] = entry["subject"]
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = f'<{entry["id"]}@{settings["sender"].rsplit("@", 1)[1]}>'
    message.set_content(entry["body"])
    return message


def send_email(settings, entry, records):
    """Preview and persist the attempt before sending. Never retry automatically."""
    if not settings["enabled"]:
        print("Email is disabled. No message sent.")
        return False
    message = email_message(settings, entry)
    print(f'\nEMAIL PREVIEW\nFrom: {message["From"]}\nTo: {message["To"]}\n'
          f'Subject: {message["Subject"]}\n\n{entry["body"]}')
    if not confirm("Send this email"):
        print("Email not sent.")
        return False
    if entry["status"] in ("uncertain", "sending"):
        print("A previous attempt may already have been delivered. Check with the recipient first.")
        if not confirm("Accept the duplicate delivery risk and retry"):
            return False
    if entry not in records:
        records.append(entry)
    attempt = {"at": now(), "status": "sending", "detail": "Attempt started"}
    entry["attempts"].append(attempt)
    entry["status"] = "sending"
    # If this write fails, do not contact SMTP at all.
    write_json(records, EMAIL_LOG)
    server = None
    submitting = False
    try:
        server = connect_smtp(settings)
        submitting = True
        refused = server.send_message(message)
        if refused:
            entry["status"], detail = "failed", "Recipient refused by SMTP server."
        else:
            entry["status"], detail = "accepted", "SMTP server accepted message; delivery not guaranteed."
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as exc:
        entry["status"], detail = "failed", safe_email_error(exc)
    except (OSError, ValueError, smtplib.SMTPException) as exc:
        entry["status"] = "uncertain" if submitting else "failed"
        detail = safe_email_error(exc)
    finally:
        close_smtp(server)
    attempt.update(status=entry["status"], detail=detail)
    try:
        write_json(records, EMAIL_LOG)
    except OSError:
        print("WARNING: Could not record the final SMTP result. The saved attempt is unresolved;")
        print("check delivery before retrying. Your job data is unaffected.")
    print(f'Email {entry["status"]}: {detail}')
    return entry["status"] == "accepted"


def notification_entries(data, job, event, member=None, old_slot=None):
    customer = find(data, "customers", job["customer_id"])
    subjects = {"booking": "Booking confirmation", "reschedule": "Booking updated",
                "cancellation": "Booking cancelled", "allocation": "Job allocation",
                "removal": "Job allocation removed", "completion": "Job completed"}
    # Fixed subject with numeric ID avoids untrusted header contents.
    subject = f'{subjects[event]} - job #{job["id"]}'
    if event in ("allocation", "removal"):
        recipients = [(member, True)]
    else:
        recipients = [(customer, False)]
        if event in ("reschedule", "cancellation"):
            recipients += [(find(data, "staff", i), True) for i in job["staff_ids"]]
    for record, is_staff in recipients:
        if not record or not record["email"]:
            print(f'Skipping email: {record["name"] if record else "Unknown contact"} has no address.')
            continue
        try:
            recipient = mailbox(record["email"])
        except ValueError:
            print(f'Skipping email: invalid address for {record["name"]}.')
            continue
        greeting = record["name"] if is_staff else record["contact"] or record["name"]
        lines = [f"Hello {greeting},", "", subjects[event] + ".", "",
                 f'Job reference: {job["id"]}', f'Job: {job["title"]}',
                 f'Site: {job["address"]}', f'Start: {job["start"]}', f'End: {job["end"]}']
        if old_slot and old_slot != (job["start"], job["end"]):
            lines += [f"Previous booking: {old_slot[0]} to {old_slot[1]}"]
        if event in ("booking", "reschedule", "allocation"):
            lines += [f'Work requested: {job["description"]}']
        if event == "completion":
            lines = [f"Hello {greeting},", "", "Your job has been completed. Service report:", "",
                     make_report(data, job, internal=False)]
        yield {"id": uuid.uuid4().hex, "event": event, "job_id": job["id"],
               "recipient": recipient, "subject": subject, "body": "\n".join(lines) + "\n",
               "created_at": now(), "status": "failed", "attempts": []}


def offer_notification(data, job, event, member=None, old_slot=None):
    """Called only after the business change has been saved successfully."""
    try:
        settings = read_email_settings()
        if not settings["enabled"]:
            return
        for entry in notification_entries(data, job, event, member, old_slot):
            send_email(settings, entry, read_email_log())
    except (OSError, ValueError, KeyError, TypeError, smtplib.SMTPException) as exc:
        print(f"Email operation stopped: {safe_email_error(exc)}. Job changes remain saved.")



def manual_entry(recipient, subject, body, event="manual", job_id=0):
    recipient = mailbox(recipient)
    if not subject.strip() or any(ord(c) < 32 or ord(c) == 127 for c in subject):
        raise ValueError("Invalid email subject.")
    if not body.strip():
        raise ValueError("Email body cannot be empty.")
    return {"id": uuid.uuid4().hex, "event": event, "job_id": job_id,
            "recipient": recipient, "subject": subject, "body": body,
            "created_at": now(), "status": "failed", "attempts": []}


def manual_email(data, settings):
    """Compose a standalone message to one customer, staff member or address."""
    if not settings["enabled"]:
        print("Enable email in option 2 before sending.")
        return
    action = choice(["Customer", "Staff member", "Other email address"], "Recipient type")
    if not action:
        return
    if action in (1, 2):
        record = choose_record(data["customers" if action == 1 else "staff"],
                               "recipient", lambda r: f'{r["name"]} | {r["email"] or "No email"}')
        if record is None:
            return
        if not record["email"]:
            print("No email address recorded. Update the contact details first.")
            return
        recipient = record["email"]
    else:
        recipient = ask("Recipient email (blank to cancel)")
        if not recipient:
            return
    try:
        recipient = mailbox(recipient)
    except ValueError as exc:
        print(exc)
        return
    subject = ask("Subject (blank to cancel)")
    if not subject:
        return
    print("Enter message text, one line at a time. Enter a single . to finish; empty message cancels.")
    lines = []
    while True:
        line = input()
        if line == ".":
            break
        lines.append(line)
    if not "\n".join(lines).strip():
        print("Email cancelled.")
        return
    entry = manual_entry(recipient, subject, "\n".join(lines) + "\n")
    send_email(settings, entry, read_email_log())


def send_test_email(settings):
    if not settings["enabled"]:
        print("Enable email in option 2 before sending.")
        return
    recipient = ask("Test email recipient", settings["sender"], required=True)
    entry = manual_entry(recipient, "Job Management System - test email",
                         "This is a test email from Job Scheduling and Management System.\n"
                         "If you received it, your SMTP delivery test succeeded.\n", "test")
    send_email(settings, entry, read_email_log())


def send_existing_report(data, settings):
    if not settings["enabled"]:
        print("Enable email in option 2 before sending.")
        return
    job = select_job(data)
    if job is None:
        return
    customer = find(data, "customers", job["customer_id"])
    if not customer["email"]:
        print("Customer has no email address. Update customer details first.")
        return
    entry = manual_entry(customer["email"], f'Job service report - job #{job["id"]}',
                         make_report(data, job, internal=False), "report", job["id"])
    send_email(settings, entry, read_email_log())


def email_reference(entry):
    return f'Job #{entry["job_id"]}' if entry["job_id"] else "Standalone email"


def email_menu(data):
    while True:
        print("\nEMAIL MANAGEMENT")
        try:
            settings = read_email_settings()
            print("Email prompts: " + ("Enabled" if settings["enabled"] else "Disabled"))
        except (OSError, ValueError, TypeError) as exc:
            print(f"Email configuration unavailable: {safe_email_error(exc)}. Job functions remain available.")
            print(f"Correct or rename {SMTP_SETTINGS.name} before configuring again.")
            return
        action = choice(["Configure SMTP", "Enable/disable email", "Test SMTP connection",
                         "View email activity", "Retry failed or unresolved email",
                         "Send an email", "Send a test email", "Email existing job report"])
        if not action:
            return
        try:
            if action == 1:
                configure_email()
            elif action == 2:
                settings["enabled"] = not settings["enabled"]
                validate_email_settings(settings)
                if confirm("Save change to email prompts"):
                    write_json(settings, SMTP_SETTINGS)
            elif action == 3:
                if confirm("Connect to SMTP server (no message will be sent)"):
                    connection_test(settings)
            elif action == 6:
                manual_email(data, settings)
            elif action == 7:
                send_test_email(settings)
            elif action == 8:
                send_existing_report(data, settings)
            else:
                records = read_email_log()
                if action == 4:
                    if not records:
                        print("No email activity recorded.")
                    for entry in reversed(records):
                        print(f'{entry["created_at"]} | {email_reference(entry)} | {entry["event"]} | '
                              f'{entry["recipient"]} | {entry["status"]}')
                        for attempt in entry["attempts"]:
                            print(f'  {attempt["at"]} | {attempt["status"]} | {attempt["detail"]}')
                elif not settings["enabled"]:
                    print("Enable email before retrying.")
                else:
                    pending = [e for e in reversed(records) if e["status"] != "accepted"]
                    if not pending:
                        print("No failed or unresolved messages.")
                        continue
                    index = choice([f'{email_reference(e)} | {e["subject"]} | {e["recipient"]} | '
                                    f'{e["status"]} | {e["created_at"]}' for e in pending], "Retry which email")
                    if index:
                        print("Retry uses the original recipient and message, which may be outdated.")
                        print("Verify current job details and contact address before confirming.")
                        send_email(settings, pending[index - 1], records)
        except (OSError, ValueError, KeyError, TypeError, smtplib.SMTPException) as exc:
            print(f"Email operation failed: {safe_email_error(exc)}. Job data is unaffected.")



# 11. Calendar and scheduling overview (read-only)
def calendar_date(label, default):
    while True:
        raw = ask(f"{label} (YYYY-MM-DD, 0 to cancel)", default.isoformat())
        if raw == "0":
            return None
        try:
            day = date.fromisoformat(raw)
            # Leave enough space for week/month and 30-day range calculations.
            if day.isoformat() != raw or day.year < 2 or day.year > 9998:
                raise ValueError
            return day
        except ValueError:
            print("Enter a valid date in YYYY-MM-DD format (year 0002 to 9998).")


def jobs_in_window(data, start_day, end_day, staff=None, open_only=False):
    """Half-open date window includes overnight jobs but excludes end-at-midnight."""
    start = datetime.combine(start_day, datetime.min.time())
    end = datetime.combine(end_day, datetime.min.time())
    result = []
    for job in data["jobs"]:
        if open_only and not active(job):
            continue
        if staff is not None and staff not in job["staff_ids"]:
            continue
        job_start, job_end = booking_times(job["start"], job["end"])
        if job_start < end and job_end > start:
            result.append(job)
    return sorted(result, key=lambda job: (job["start"], job["id"]))


def schedule_rows(data, jobs):
    if not jobs:
        print("No jobs found.")
        return
    for job in jobs:
        print(f'#{job["id"]} | {job["start"]} to {job["end"]} | {job["status"]}')
        print(f'  {job["title"]} | Customer: {customer_label(data, job)} | Staff: {staff_label(data, job)}')


def show_day(data, day):
    print(f'\n{day:%A, %d %B %Y} — all statuses')
    schedule_rows(data, jobs_in_window(data, day, day + timedelta(days=1)))


def show_week(data, day):
    monday = day - timedelta(days=day.weekday())
    print(f'\nWEEK: {monday:%d %b %Y} to {monday + timedelta(days=6):%d %b %Y}')
    for offset in range(7):
        show_day(data, monday + timedelta(days=offset))


def show_month(data, day):
    first = day.replace(day=1)
    last = first + timedelta(days=calendar.monthrange(day.year, day.month)[1])
    jobs = jobs_in_window(data, first, last)
    print(f'\n{first:%B %Y} — active job count per day (in parentheses)')
    print(" Mon     Tue     Wed     Thu     Fri     Sat     Sun")
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(day.year, day.month):
        cells = []
        for entry in week:
            if entry.month != day.month:
                cells.append(" " * 7)
                continue
            n = len(jobs_in_window(data, entry, entry + timedelta(days=1), open_only=True))
            count = str(n) if n < 100 else "99+"
            cells.append(f"{entry.day:2}({count:>3})")
        print(" ".join(cells))
    print("\nMonthly job list (all statuses, each booking shown once):")
    schedule_rows(data, jobs)


def calendar_menu(data):
    while True:
        print("\nCALENDAR AND SCHEDULING")
        action = choice(["Today's schedule", "Choose a date", "Weekly schedule",
                         "Monthly calendar", "Upcoming jobs (next 30 days)",
                         "Overdue open jobs", "Unassigned open jobs",
                         "Staff schedule (next 30 days)"])
        if not action:
            return
        today = date.today()
        if action in (2, 3, 4):
            selected = calendar_date("Select date", today)
            if selected is None:
                continue
            if action == 2:
                show_day(data, selected)
            elif action == 3:
                show_week(data, selected)
            else:
                show_month(data, selected)
        elif action == 1:
            show_day(data, today)
        elif action == 5:
            print("\nUPCOMING OPEN JOBS (today plus 29 days)")
            schedule_rows(data, jobs_in_window(data, today, today + timedelta(days=30), open_only=True))
        elif action == 6:
            print("\nOVERDUE OPEN JOBS (scheduled end has passed)")
            current = datetime.now()
            jobs = [j for j in data["jobs"] if active(j) and booking_times(j["start"], j["end"])[1] <= current]
            schedule_rows(data, sorted(jobs, key=lambda j: (j["end"], j["id"])))
        elif action == 7:
            print("\nUNASSIGNED OPEN JOBS")
            jobs = [j for j in data["jobs"] if active(j) and not j["staff_ids"]]
            schedule_rows(data, sorted(jobs, key=lambda j: (j["start"], j["id"])))
        else:
            member = choose_record(data["staff"], "staff", lambda r: r["name"])
            if member:
                print(f'\nSTAFF SCHEDULE: {member["name"]} (today plus 29 days, open jobs)')
                schedule_rows(data, jobs_in_window(data, today, today + timedelta(days=30),
                                                   staff=member["id"], open_only=True))


def main():
    try:
        if not DATA_FILE.exists() and backup_history():
            raise ValueError("Main data file is missing, but backups are available.")
        data = load_data(DATA_FILE)
        warn_existing_conflicts(data)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Cannot load {DATA_FILE}: {exc}")
        print("Existing data has not been overwritten.")
        data = recover_startup()
        if data is None:
            return 1
    else:
        if DATA_FILE.exists():
            automatic_backup(data)

    last_backup_check = date.today()
    menus = [customers_menu, bookings_menu, staff_menu, progress_menu,
             materials_menu, completion_menu, reports_menu, exports_menu, backups_menu, email_menu, calendar_menu]
    try:
        while True:
            # A long-running CLI checks the date when returning to the main menu.
            today = date.today()
            if today != last_backup_check:
                if DATA_FILE.exists():
                    automatic_backup(data)
                last_backup_check = today
            print(f"\n{'=' * 60}\nJOB SCHEDULING AND MANAGEMENT SYSTEM v{VERSION}\n{'=' * 60}")
            print(f'Customers: {len(data["customers"])} | Staff: {len(data["staff"])} | '
                  f'Open jobs: {sum(active(j) for j in data["jobs"])}')
            for i, label in enumerate(("Customer details", "Job bookings", "Staff allocation",
                                       "Job progress", "Materials used", "Completion records",
                                       "Customer reports", "CSV exports", "Backup management", "Email management", "Calendar and scheduling"), 1):
                print(f"{i}. {label}")
            print("0. Exit")
            value = input("Select an option: ").strip()
            if value == "0":
                print("Goodbye.")
                return 0
            if value in tuple(str(i) for i in range(1, 12)):
                menus[int(value) - 1](data)
            else:
                print("Invalid option. Select 0 to 11.")
    except (EOFError, KeyboardInterrupt):
        print("\nProgram closed.")
        return 0
    except OSError as exc:
        print(f'File operation failed: {exc}. Program stopped to avoid unsaved changes.')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
