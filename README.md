# Bayou-Associates-

Requires Python 3.9 or newer. No extra packages are needed.
Open a terminal in this folder. On Windows, use python instead of python3 if needed.

The ZIP includes bayou.db with sample data, so you can start with:

    python3 main.py

The main menu opens clients, cases, hearings/documents, time entries, billing/payments, and the five queries. Pick 0 to return or exit.

Run the five queries separately:

    python3 query_runner.py

Query results use December 1, 2026. To change the reference date:

    python3 query_runner.py --as-of 2026-12-15

To rebuild the sample database:

    python3 generate_data.py

This replaces bayou.db with fresh fictional sample records. Close the app first and save a copy if you want to keep changes. python3 build_db.py also replaces the database, but creates empty tables.

Check the sample database immediately after generating it:

    python3 verify_data.py --queries queries.sql

Run all tests:

    python3 -m unittest discover -v

The 102 tests use separate databases. See test_results.md for verified results and integration decisions. The data verifier describes the fixed sample dataset, so it may flag changes after you add or edit records manually.

## Files

- main.py connects the five menus and query runner.
- schema.sql creates the 11 database tables.
- db_connection.py opens the shared connection with foreign keys enabled.
- client_management.py and case_management.py manage clients and cases.
- hearing_document.py manages hearings and document information.
- time_entry.py adds, views, edits, and deletes time entries.
- billing.py creates invoices, records payments, and shows balances.
- generate_data.py creates the sample data. verify_data.py checks it.
- queries.sql contains the five demonstration queries.
- query_runner.py runs and labels their results.
- test_*.py files contain the automated tests.
- evidence/ contains query outputs, verification output, test results, and interface illustrations.

Only unbilled time entries without an invoice can be edited or deleted. Billed and Unbilled entries count as billable hours. Draft invoices are excluded from overdue and total-billed queries. The 14-day hearing window includes December 1 through December 14 for the default reference date.

The final schema keeps main's rule that attorneys and paralegals have hourly rates and other roles do not. Paralegal sample rates are 100.00. Time entries store their original hourly rate, even when an employee's current rate changes.

The application is a coursework demonstration using fictional records. Document paths are sample metadata.

## Team handoff

Use this combined folder as the integration version. The original module owners' code is included with the fixes listed in test_results.md. The final schema is main's version, with matching sample and test data.

The separate Bayou_Associates_Report.pdf is the eight-page report. Submit it with Bayou_Associates_Submission.zip. Confirm the team participation descriptions before uploading. The team member submitting must verify both files in Gradescope.
