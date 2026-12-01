# Bayou-Associates-

You need Python 3.9 or newer. No extra packages are needed.

Open your terminal in the extracted project folder.

Run this command to create the database with sample data:

python3 generate_data.py

Then run this command to open the application:

python3 main.py

The main menu opens client management, case management, hearings and documents, time entries, billing and payments, and the five queries. Choose 0 to return or exit.

Run the queries separately:

python3 query_runner.py

The queries use December 1, 2026 as the reference date.

Run all tests:

python3 -m unittest discover -v

All 102 tests passed. The tests use separate databases.

Check the sample data:

python3 verify_data.py --queries queries.sql

You do not need to push your own database because generate_data.py creates it locally. Running generate_data.py again replaces the database and any changes you made.

The final submission ZIP includes the populated database. The report PDF is submitted separately.
```
