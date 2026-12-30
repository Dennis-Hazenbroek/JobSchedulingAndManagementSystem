#! /usr/bin/env python3
"""Job Scheduling and Management System v1.0.1 — single-user CLI."""
import json
import os
import tempfile
from datetime import datetime, date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSION = "1.0.1"
BASE = Path(__file__).resolve().parent
DATA_FILE = BASE / "job_management.json"
REPORTS_DIR = BASE / "job_reports"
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
    return data


def save_data(data, path):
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
        if value.isdigit() and 0 <= int(value) <= len(options):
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
        if raw.isdigit():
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
            job.update(title=title, description=description, address=address,
                       start=start, end=end)
            history(job, "Booking details updated.")
            save_data(data, DATA_FILE)
            print("Booking updated.")
        elif action == 5:
            job = select_job(data, active)
            if job and confirm("Cancel this job? Existing records will be retained"):
                reason = ask("Cancellation reason", required=True)
                job["status"] = "Cancelled"
                history(job, f"Cancelled: {reason}")
                save_data(data, DATA_FILE)
                print("Booking cancelled.")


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
            REPORTS_DIR.mkdir(exist_ok=True)
            filename = REPORTS_DIR / f'job_{job["id"]}_report_{datetime.now():%Y%m%d_%H%M%S_%f}.txt'
            with filename.open("x", encoding="utf-8") as file:
                file.write(report)
            print(f"Report exported: {filename}")


def main():
    try:
        data = load_data(DATA_FILE)
        warn_existing_conflicts(data)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Cannot load {DATA_FILE}: {exc}")
        print("Existing data has not been overwritten. Check or restore the file before restarting.")
        return 1

    menus = [customers_menu, bookings_menu, staff_menu, progress_menu,
             materials_menu, completion_menu, reports_menu]
    try:
        while True:
            print(f"\n{'=' * 60}\nJOB SCHEDULING AND MANAGEMENT SYSTEM v{VERSION}\n{'=' * 60}")
            print(f'Customers: {len(data["customers"])} | Staff: {len(data["staff"])} | '
                  f'Open jobs: {sum(active(j) for j in data["jobs"])}')
            for i, label in enumerate(("Customer details", "Job bookings", "Staff allocation",
                                       "Job progress", "Materials used", "Completion records",
                                       "Customer reports"), 1):
                print(f"{i}. {label}")
            print("0. Exit")
            value = input("Select an option: ").strip()
            if value == "0":
                print("Goodbye.")
                return 0
            if value in tuple(str(i) for i in range(1, 8)):
                menus[int(value) - 1](data)
            else:
                print("Invalid option. Select 0 to 7.")
    except (EOFError, KeyboardInterrupt):
        print("\nProgram closed.")
        return 0
    except OSError as exc:
        print(f'File operation failed: {exc}. Program stopped to avoid unsaved changes.')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
