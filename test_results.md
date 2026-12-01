# Testing results

The combined application passed 102 automated tests using the final schema.

- Brandon's client, case, and connection tests — 19 passed.
- Joy's data and hearing/document tests — 36 passed.
- Ceionna's queries and time-entry tests — 18 passed.
- Azaria's billing tests — 20 passed.
- Combined application and workflow tests — 9 passed.

Run them with python3 -m unittest discover -v.
Tests use temporary databases and leave the packaged sample database unchanged.

## Full workflow checked

Created a client, opened a case with a Lead attorney, logged 2.5 work hours, created an invoice at the saved entry rate, marked it sent, recorded a partial payment, recorded the remaining payment, and verified Paid status with a zero balance. The test also rejected double billing and changes to the billed entry.

All five menus open from main.py and return to it. The main menu handles an invalid choice and end of input. The time-entry menu handles invalid numeric input.

## Query checks

The fixed reference date is December 1, 2026. All five queries ran against the generated final database.

1. Open cases — 8 attorneys, including one with zero open cases.
2. Overdue invoices — 18 invoices with positive unpaid balances more than 30 days overdue.
3. Billable hours — 4 practice areas, excluding Written Off entries.
4. Hearings — 6 hearings from December 1 through December 14.
5. Client billing totals — 25 clients with non-draft invoices, ranked by total amount.

An independent Python calculation over the raw case, assignment, invoice, payment, time-entry, and hearing records matched the query counts and totals. Unit tests also verify the hearing window boundaries, multiple invoice payments, draft exclusion, and an invoice exactly 30 days overdue.

## Integration fixes

1. Main's schema requires rates for attorneys and paralegals. Other branches used a less restrictive schema. Kept main's rule and gave the sample and test paralegals a rate of 100.00. All tests now use that schema.
2. The standalone query runner passed a SQLite URI without enabling URI handling. Added uri=True and a command-line regression test.
3. Time-entry changes now use savepoints, matching the other menus. A regression test verifies that they preserve a caller's transaction and roll back with it.
4. Standalone time entry and hearing/document access now use db_connection.get_connection.
5. Added main.py to open all five menus and run the five queries.

The schema now has 11 tables. The generated database has 30 clients, 13 employees, 4 practice areas, 40 cases, 52 assignments, 4 courts, 25 hearings, 60 documents, 120 time entries, 35 invoices, and 31 payments.

## Evidence

See evidence/automated_tests.txt, evidence/data_verification.txt, and evidence/query_outputs.txt. The PNG illustrations were rendered from actual application menu output. Full captured menu sessions are also included.

Final packaging is checked by extracting the ZIP into a new folder, running the application and queries, checking data integrity, rebuilding the sample data, and running all tests there.

Gradescope submission and verification remain for the team member uploading the files.
