
"""Billing management for Bayou & Associates.
Person 6: Azaria Green
"""

import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from contextlib import contextmanager

from db_connection import get_connection


@contextmanager
def billing_transaction(conn):
    conn.execute("SAVEPOINT billing_operation")
    try:
        yield
        conn.execute("RELEASE SAVEPOINT billing_operation")
    except BaseException:
        conn.execute("ROLLBACK TO SAVEPOINT billing_operation")
        conn.execute("RELEASE SAVEPOINT billing_operation")
        raise


def money(value):
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValueError("Amount must be a finite number.")
    return amount.quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def validate_date(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Use YYYY-MM-DD format.")
    return value


def invoice_details(conn, invoice_id):
    row = conn.execute("""
        SELECT i.*,
               COALESCE(
                   (SELECT SUM(p.amount)
                    FROM Payment p
                    WHERE p.invoice_id = i.invoice_id), 0
               ) AS paid_amount,
               (SELECT COUNT(*)
                FROM Payment p
                WHERE p.invoice_id = i.invoice_id) AS payment_count
        FROM Invoice i
        WHERE i.invoice_id = ?
    """, (invoice_id,)).fetchone()

    if row is None:
        raise ValueError("Invoice not found.")

    return row


def get_unbilled_entries(conn, case_id):
    return conn.execute("""
        SELECT time_entry_id, work_date, description,
               hours, hourly_rate
        FROM TimeEntry
        WHERE case_id = ?
          AND billing_status = 'Unbilled'
          AND invoice_id IS NULL
        ORDER BY work_date, time_entry_id
    """, (case_id,)).fetchall()


def create_invoice(conn, case_id, entry_ids,
                   invoice_date, due_date):

    validate_date(invoice_date)
    validate_date(due_date)

    if due_date < invoice_date:
        raise ValueError(
            "Due date cannot precede invoice date."
        )

    entry_ids = list(entry_ids)

    if not entry_ids:
        raise ValueError("Select at least one time entry.")

    if len(entry_ids) != len(set(entry_ids)):
        raise ValueError("Duplicate time entries selected.")

    with billing_transaction(conn):
        case = conn.execute("""
            SELECT case_id
            FROM LegalCase
            WHERE case_id = ?
        """, (case_id,)).fetchone()

        if case is None:
            raise ValueError("Case not found.")

        total = Decimal("0.00")

        for entry_id in entry_ids:
            entry = conn.execute("""
                SELECT hours, hourly_rate
                FROM TimeEntry
                WHERE time_entry_id = ?
                  AND case_id = ?
                  AND billing_status = 'Unbilled'
                  AND invoice_id IS NULL
            """, (entry_id, case_id)).fetchone()

            if entry is None:
                raise ValueError(
                    f"Time entry {entry_id} is unavailable "
                    "or belongs to another case."
                )

            total += (
                Decimal(str(entry["hours"]))
                * Decimal(str(entry["hourly_rate"]))
            )

        total = money(total)

        cursor = conn.execute("""
            INSERT INTO Invoice
                (case_id, invoice_date, due_date,
                 total_amount, status)
            VALUES (?, ?, ?, ?, 'Draft')
        """, (
            case_id, invoice_date, due_date, float(total)
        ))

        invoice_id = cursor.lastrowid

        for entry_id in entry_ids:
            cursor = conn.execute("""
                UPDATE TimeEntry
                SET billing_status = 'Billed',
                    invoice_id = ?
                WHERE time_entry_id = ?
                  AND case_id = ?
                  AND billing_status = 'Unbilled'
                  AND invoice_id IS NULL
            """, (invoice_id, entry_id, case_id))

            if cursor.rowcount != 1:
                raise ValueError(
                    "Time entry is no longer available."
                )

    return invoice_id


def view_invoices(conn):
    rows = conn.execute("""
        SELECT i.invoice_id,
               lc.case_title,
               c.first_name || ' ' || c.last_name
                   AS client_name,
               i.invoice_date,
               i.due_date,
               i.total_amount,
               i.status,
               COALESCE(SUM(p.amount), 0) AS paid_amount
        FROM Invoice i
        JOIN LegalCase lc
            ON i.case_id = lc.case_id
        JOIN Client c
            ON lc.client_id = c.client_id
        LEFT JOIN Payment p
            ON i.invoice_id = p.invoice_id
        GROUP BY i.invoice_id
        ORDER BY i.invoice_id
    """).fetchall()

    if not rows:
        print("No invoices found.")
        return

    print("\n--- Invoices and Balances ---")

    for row in rows:
        total = money(row["total_amount"])
        paid = money(row["paid_amount"])
        balance = total - paid

        print(f"\nInvoice ID: {row['invoice_id']}")
        print(f"Client: {row['client_name']}")
        print(f"Case: {row['case_title']}")
        print(f"Invoice date: {row['invoice_date']}")
        print(f"Due date: {row['due_date']}")
        print(f"Status: {row['status']}")
        print(f"Total: ${total:.2f}")
        print(f"Paid: ${paid:.2f}")
        print(f"Balance: ${balance:.2f}")
        print("-" * 35)


def record_payment(conn, invoice_id, payment_date,
                   amount, method, reference_number=None):

    validate_date(payment_date)

    amount = money(amount)

    if amount <= 0:
        raise ValueError("Payment must be greater than zero.")

    methods = {
        "check": "Check",
        "card": "Card",
        "cash": "Cash",
        "ach": "ACH"
    }

    method = methods.get(method.strip().lower())

    if method is None:
        raise ValueError("Invalid payment method.")

    with billing_transaction(conn):
        invoice = invoice_details(conn, invoice_id)

        if payment_date < invoice["invoice_date"]:
            raise ValueError(
                "Payment date cannot precede invoice date."
            )

        if invoice["status"] == "Paid":
            raise ValueError("Invoice is already paid.")

        total = money(invoice["total_amount"])
        paid = money(invoice["paid_amount"])
        balance = total - paid

        if amount > balance:
            raise ValueError(
                f"Payment exceeds balance of ${balance:.2f}."
            )

        cursor = conn.execute("""
            INSERT INTO Payment
                (invoice_id, payment_date, amount,
                 method, reference_number)
            VALUES (?, ?, ?, ?, ?)
        """, (
            invoice_id, payment_date, float(amount),
            method, reference_number
        ))

        payment_id = cursor.lastrowid
        remaining = balance - amount

        if remaining == 0:
            status = "Paid"
        elif invoice["due_date"] < date.today().isoformat():
            status = "Overdue"
        else:
            status = "Sent"

        conn.execute("""
            UPDATE Invoice
            SET status = ?
            WHERE invoice_id = ?
        """, (status, invoice_id))

    return payment_id


def update_invoice(conn, invoice_id, due_date):
    validate_date(due_date)

    with billing_transaction(conn):
        invoice = invoice_details(conn, invoice_id)

        if (invoice["status"] != "Draft"
                or invoice["payment_count"] != 0):
            raise ValueError(
                "Only unpaid draft invoices can be updated."
            )

        if due_date < invoice["invoice_date"]:
            raise ValueError(
                "Due date cannot precede invoice date."
            )

        conn.execute("""
            UPDATE Invoice
            SET due_date = ?
            WHERE invoice_id = ?
        """, (due_date, invoice_id))


def delete_invoice(conn, invoice_id):
    with billing_transaction(conn):
        invoice = invoice_details(conn, invoice_id)

        if (invoice["status"] != "Draft"
                or invoice["payment_count"] != 0):
            raise ValueError(
                "Only unpaid draft invoices can be deleted."
            )

        conn.execute("""
            UPDATE TimeEntry
            SET billing_status = 'Unbilled',
                invoice_id = NULL
            WHERE invoice_id = ?
        """, (invoice_id,))

        conn.execute("""
            DELETE FROM Invoice
            WHERE invoice_id = ?
        """, (invoice_id,))


def send_invoice(conn, invoice_id):
    with billing_transaction(conn):
        invoice = invoice_details(conn, invoice_id)

        if invoice["status"] != "Draft":
            raise ValueError("Only draft invoices can be sent.")

        if money(invoice["total_amount"]) == 0:
            status = "Paid"
        elif invoice["due_date"] < date.today().isoformat():
            status = "Overdue"
        else:
            status = "Sent"

        conn.execute("""
            UPDATE Invoice
            SET status = ?
            WHERE invoice_id = ?
        """, (status, invoice_id))


def create_invoice_prompt(conn):
    cases = conn.execute("""
        SELECT case_id, case_title
        FROM LegalCase
        ORDER BY case_id
    """).fetchall()

    if not cases:
        print("No cases found.")
        return

    print("\n--- Available Cases ---")

    for case in cases:
        print(f"{case['case_id']}: {case['case_title']}")

    case_id = int(input("Enter case ID: "))

    entries = get_unbilled_entries(conn, case_id)

    if not entries:
        print("No unbilled time entries found.")
        return

    print("\n--- Unbilled Time Entries ---")

    for entry in entries:
        charge = money(
            Decimal(str(entry["hours"]))
            * Decimal(str(entry["hourly_rate"]))
        )

        print(
            f"ID: {entry['time_entry_id']} | "
            f"{entry['work_date']} | "
            f"{entry['description']} | "
            f"{entry['hours']} hours | "
            f"${charge:.2f}"
        )

    selection = input(
        "Enter time entry IDs separated by commas: "
    )

    entry_ids = [
        int(value.strip())
        for value in selection.split(",")
    ]

    invoice_date = input(
        "Invoice date (YYYY-MM-DD, Enter for today): "
    ).strip() or date.today().isoformat()

    due_date = input("Due date (YYYY-MM-DD): ").strip()

    invoice_id = create_invoice(
        conn, case_id, entry_ids, invoice_date, due_date
    )

    invoice = invoice_details(conn, invoice_id)

    print(f"Invoice {invoice_id} created successfully.")
    print(f"Total: ${invoice['total_amount']:.2f}")


def payment_prompt(conn):
    view_invoices(conn)

    invoice_id = int(input("\nEnter invoice ID: "))

    payment_date = input(
        "Payment date (YYYY-MM-DD, Enter for today): "
    ).strip() or date.today().isoformat()

    amount = input("Payment amount: $").strip()

    method = input(
        "Payment method (Check/Card/Cash/ACH): "
    ).strip()

    reference = input(
        "Reference number (optional): "
    ).strip() or None

    payment_id = record_payment(
        conn, invoice_id, payment_date,
        amount, method, reference
    )

    invoice = invoice_details(conn, invoice_id)

    balance = (
        money(invoice["total_amount"])
        - money(invoice["paid_amount"])
    )

    print(f"Payment {payment_id} recorded successfully.")
    print(f"Remaining balance: ${balance:.2f}")
    print(f"Invoice status: {invoice['status']}")


def billing_menu(conn):
    try:
        while True:
            print("\n=== Billing Management ===")
            print("1. Create invoice")
            print("2. View invoices and balances")
            print("3. Record payment")
            print("4. Update draft invoice")
            print("5. Delete draft invoice")
            print("6. Mark invoice as sent")
            print("0. Return to main menu")

            choice = input("Enter your choice: ").strip()

            try:
                if choice == "1":
                    create_invoice_prompt(conn)

                elif choice == "2":
                    view_invoices(conn)

                elif choice == "3":
                    payment_prompt(conn)

                elif choice == "4":
                    view_invoices(conn)
                    invoice_id = int(input("Enter invoice ID: "))
                    due_date = input(
                        "New due date (YYYY-MM-DD): "
                    ).strip()

                    update_invoice(conn, invoice_id, due_date)
                    print("Invoice updated successfully.")

                elif choice == "5":
                    view_invoices(conn)
                    invoice_id = int(input("Enter invoice ID: "))

                    confirm = input(
                        "Delete this draft invoice? (y/n): "
                    ).strip().lower()

                    if confirm == "y":
                        delete_invoice(conn, invoice_id)
                        print("Invoice deleted successfully.")
                    else:
                        print("Deletion cancelled.")

                elif choice == "6":
                    view_invoices(conn)
                    invoice_id = int(input("Enter invoice ID: "))
                    send_invoice(conn, invoice_id)
                    print("Invoice status updated successfully.")

                elif choice == "0":
                    return

                else:
                    print("Invalid choice. Please try again.")

            except (ValueError, InvalidOperation,
                    sqlite3.Error) as error:
                print(f"Error: {error}")

    except (KeyboardInterrupt, EOFError):
        print("\nReturning to main menu.")


if __name__ == "__main__":
    try:
        connection = get_connection()

        try:
            billing_menu(connection)
        finally:
            connection.close()

    except sqlite3.Error as error:
        print(f"Database error: {error}")
