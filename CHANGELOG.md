# Changelog

## 1.0.1 — 2026-12-30

### Fixed
- Compare parsed date/time intervals instead of raw date strings.
- Normalise numeric-string staff references when loading existing data.
- Reject overlapping staff allocations and rescheduling attempts; leave the original booking unchanged.

### Added
- Clear conflict warnings showing the affected job number, title, schedule and staff ID/name.
- Startup detection of existing double bookings without silently deleting assignments.
- Release documentation, private-data exclusions, synthetic example records and automated regression tests.

### Unchanged
- Standalone Python CLI, standard-library-only dependencies, JSON storage and existing seven-menu workflow.
- Completed and cancelled jobs do not block new assignments; back-to-back jobs are permitted.

### Acceptance
- User reported all 10 local regression checklist items passed on Linux Mint.
- This package preserves the already-tested v1.0.1 application source exactly.

## 1.0 — Initial tested release
Customer details, bookings, staff allocation, progress, materials, completion records and plain-text reports.
