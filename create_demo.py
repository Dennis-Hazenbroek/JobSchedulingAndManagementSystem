#! /usr/bin/env python3
"""Create a separate, disposable demonstration workspace without touching live data."""
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

import JobSchedulingandManagementSystem_v1_4 as app


def demonstration_data(today):
    data = app.empty_data()
    for index, company, contact in [(1, "Example Workshop", "Demo Alex"),
                                     (2, "Example Depot", "Demo Morgan"),
                                     (3, "Example Services", "Demo Casey")]:
        app.new_record(data, "customers", {
            "name": company, "contact": contact, "phone": "",
            "email": f"customer{index}@example.invalid",
            "address": f"Fictional Site {index}", "notes": "Synthetic demonstration data."})
    for index, name, role in [(1, "Demo Technician A", "Engineer"),
                              (2, "Demo Technician B", "Maintenance"),
                              (3, "Demo Technician C", "Inspector")]:
        app.new_record(data, "staff", {"name": name, "role": role, "phone": "",
                                       "email": f"staff{index}@example.invalid"})

    def stamp(offset, time):
        return f"{today + timedelta(days=offset):%Y-%m-%d} {time}"

    scenarios = [
        (1, "Completed pump repair", -3, "09:00", -3, "11:00", "Completed", [1]),
        (2, "Overdue inspection", -2, "13:00", -2, "14:00", "Booked", [2]),
        (1, "Today's service", 0, "09:00", 0, "10:00", "In progress", [1]),
        (3, "Unassigned equipment check", 1, "10:00", 1, "12:00", "Booked", []),
        (2, "Overnight maintenance", 2, "22:00", 3, "02:00", "Booked", [2, 3]),
        (3, "Cancelled visit", 5, "11:00", 5, "12:00", "Cancelled", []),
    ]
    created = stamp(-7, "08:00").replace(" ", "T") + ":00"
    for cid, title, start_day, start_time, end_day, end_time, status, staff in scenarios:
        job = app.new_record(data, "jobs", {
            "customer_id": cid, "title": title, "description": "Demonstration work only.",
            "address": f"Fictional Site {cid}", "start": stamp(start_day, start_time),
            "end": stamp(end_day, end_time), "status": status, "staff_ids": staff,
            "history": [{"at": created, "note": "Demonstration booking created."}],
            "materials": [], "completion": None, "created_at": created})
        if status == "Completed":
            job["materials"].append({"name": "Demo seal", "unit": "each", "quantity": "2",
                                     "unit_cost": "4.50", "recorded_at": created})
            job["completion"] = {"completed_at": stamp(end_day, end_time),
                                 "work": "Replaced fictional seals.", "follow_up": "None",
                                 "recorded_by": "Demo Technician A", "signoff": "Demo Alex",
                                 "recorded_at": stamp(end_day, end_time).replace(" ", "T") + ":00"}
    app.validate_records(data)
    return data


def main():
    base = Path(__file__).resolve().parent
    # A unique private directory means an existing database is never replaced.
    destination = Path(tempfile.mkdtemp(prefix="job_demo_", dir=base))
    script = destination / Path(app.__file__).name
    shutil.copy2(app.__file__, script)
    app.write_json(demonstration_data(date.today()), destination / "job_management.json")
    print("Created an isolated demonstration workspace (email disabled, no SMTP settings copied).")
    print(f'Run: cd "{destination}" && python3 "{script.name}"')
    print("All names, addresses and email addresses are fictional. Do not enable real email here.")


if __name__ == "__main__":
    main()
