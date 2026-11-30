
# billing tests
# azaria green - person 6

import sqlite3
import unittest
from pathlib import Path

from billing import (
    create_invoice,
    record_payment,
    update_invoice,
    delete_invoice,
    invoice_details,
    get_unbilled_entries,
    send_invoice,
    money
)


class TestBilling(unittest.TestCase):

    def setUp(self):
        # making a temporary db so we dont mess with the actual one
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")

        # loading our groups schema
        schema = Path(__file__).with_name("schema.sql")
        self.conn.executescript(
            schema.read_text(encoding="utf-8-sig")
        )

        # adding fake data to use for the tests
        self.conn.executescript("""
            INSERT INTO Client (
                client_id, government_id_last4,
                first_name, last_name, dob,
                phone, email, address
            )
            VALUES (
                1, '1234', 'Jane', 'Smith',
                '1990-01-01', '555-0100',
                'jane@example.com', 'Baton Rouge'
            );

            INSERT INTO Employee (
                employee_id, first_name, last_name,
                dob, phone, email, job_role,
                hourly_rate, bar_number
            )
            VALUES (
                1, 'John', 'Doe', '1985-01-01',
                '555-0200', 'john@example.com',
                'Attorney', 150, 'BAR001'
            );

            INSERT INTO PracticeArea
                (practice_area_id, area_name)
            VALUES (1, 'Family Law');

            INSERT INTO LegalCase (
                case_id, case_title, description,
                status, date_opened,
                client_id, practice_area_id
            )
            VALUES
                (1, 'Smith Case', 'Test case',
                 'Open', '2026-11-01', 1, 1),
                (2, 'Second Case', 'Test case',
                 'Open', '2026-11-01', 1, 1);

            INSERT INTO CaseAssignment (
                case_id, employee_id, case_role,
                date_assigned
            )
            VALUES
                (1, 1, 'Lead', '2026-11-01'),
                (2, 1, 'Lead', '2026-11-01');

            INSERT INTO TimeEntry (
                time_entry_id, case_id, employee_id,
                work_date, hours, hourly_rate,
                description
            )
            VALUES
                (1, 1, 1, '2026-11-10',
                 2, 150, 'Consultation'),
                (2, 1, 1, '2026-11-11',
                 3, 200, 'Legal research'),
                (3, 2, 1, '2026-11-12',
                 1, 150, 'Case preparation');
        """)

    # close the db after each test
    def tearDown(self):
        self.conn.close()

    # using the same invoice for most of these tests
    def make_invoice(self):
        return create_invoice(
            self.conn, 1, [1, 2],
            "2026-11-29", "2026-12-29"
        )

    # checking if the hours and rates add up correctly
    def test_01_invoice_total(self):
        invoice_id = self.make_invoice()
        invoice = invoice_details(
            self.conn, invoice_id
        )

        # 2 * 150 + 3 * 200 = 900
        self.assertEqual(invoice["total_amount"], 900)
        self.assertEqual(invoice["status"], "Draft")

    # make sure the entries are marked as billed
    def test_02_entries_marked_billed(self):
        invoice_id = self.make_invoice()

        entries = self.conn.execute("""
            SELECT billing_status, invoice_id
            FROM TimeEntry
            WHERE time_entry_id IN (1, 2)
        """).fetchall()

        for entry in entries:
            self.assertEqual(
                entry["billing_status"], "Billed"
            )
            self.assertEqual(
                entry["invoice_id"], invoice_id
            )

    # cant bill the same entries twice
    def test_03_prevent_double_billing(self):
        self.make_invoice()

        with self.assertRaises(ValueError):
            self.make_invoice()

    # need at least one entry to make an invoice
    def test_04_reject_empty_selection(self):
        with self.assertRaises(ValueError):
            create_invoice(
                self.conn, 1, [],
                "2026-11-29", "2026-12-29"
            )

    # checking for duplicate ids
    def test_05_reject_duplicate_entries(self):
        with self.assertRaises(ValueError):
            create_invoice(
                self.conn, 1, [1, 1],
                "2026-11-29", "2026-12-29"
            )

    # all the entries should belong to the same case
    def test_06_reject_wrong_case(self):
        with self.assertRaises(ValueError):
            create_invoice(
                self.conn, 1, [1, 3],
                "2026-11-29", "2026-12-29"
            )

        # make sure nothing was saved if it failed
        count = self.conn.execute(
            "SELECT COUNT(*) FROM Invoice"
        ).fetchone()[0]

        self.assertEqual(count, 0)
        self.assertEqual(
            len(get_unbilled_entries(self.conn, 1)), 2
        )

    # checking the balance after a partial payment
    def test_07_partial_payment(self):
        invoice_id = self.make_invoice()

        record_payment(
            self.conn, invoice_id,
            "2026-11-29", 300, "Card"
        )

        invoice = invoice_details(
            self.conn, invoice_id
        )

        balance = (
            money(invoice["total_amount"])
            - money(invoice["paid_amount"])
        )

        # should still owe 600
        self.assertEqual(balance, 600)
        self.assertNotEqual(invoice["status"], "Paid")

    # status should change to paid once everything is paid off
    def test_08_full_payment(self):
        invoice_id = self.make_invoice()

        record_payment(
            self.conn, invoice_id,
            "2026-11-29", 900, "ACH"
        )

        invoice = invoice_details(
            self.conn, invoice_id
        )

        self.assertEqual(invoice["status"], "Paid")
        self.assertEqual(invoice["paid_amount"], 900)

    # payment cant be more than whats owed
    def test_09_reject_overpayment(self):
        invoice_id = self.make_invoice()

        with self.assertRaises(ValueError):
            record_payment(
                self.conn, invoice_id,
                "2026-11-29", 901, "Cash"
            )

        # the invalid payment shouldnt be saved
        invoice = invoice_details(
            self.conn, invoice_id
        )
        self.assertEqual(invoice["paid_amount"], 0)

    # dont allow negative payments
    def test_10_reject_negative_payment(self):
        invoice_id = self.make_invoice()

        with self.assertRaises(ValueError):
            record_payment(
                self.conn, invoice_id,
                "2026-11-29", -100, "Cash"
            )

    # payment has to be greater than 0
    def test_11_reject_zero_payment(self):
        invoice_id = self.make_invoice()

        with self.assertRaises(ValueError):
            record_payment(
                self.conn, invoice_id,
                "2026-11-29", 0, "Cash"
            )

    # checking if we can change the due date on a draft
    def test_12_update_draft(self):
        invoice_id = self.make_invoice()

        update_invoice(
            self.conn, invoice_id, "2027-01-15"
        )

        invoice = invoice_details(
            self.conn, invoice_id
        )
        self.assertEqual(
            invoice["due_date"], "2027-01-15"
        )

    # deleting a draft should make the entries unbilled again
    def test_13_delete_draft(self):
        invoice_id = self.make_invoice()

        delete_invoice(self.conn, invoice_id)

        count = self.conn.execute(
            "SELECT COUNT(*) FROM Invoice"
        ).fetchone()[0]

        self.assertEqual(count, 0)

        # checking if both entries are available again
        entries = get_unbilled_entries(self.conn, 1)
        self.assertEqual(len(entries), 2)

    # cant delete an invoice that already has a payment
    def test_14_prevent_paid_invoice_deletion(self):
        invoice_id = self.make_invoice()

        record_payment(
            self.conn, invoice_id,
            "2026-11-29", 100, "Check"
        )

        with self.assertRaises(ValueError):
            delete_invoice(self.conn, invoice_id)

    # same thing for updating an invoice with a payment
    def test_15_prevent_paid_invoice_update(self):
        invoice_id = self.make_invoice()

        record_payment(
            self.conn, invoice_id,
            "2026-11-29", 100, "Check"
        )

        with self.assertRaises(ValueError):
            update_invoice(
                self.conn, invoice_id, "2027-01-15"
            )

    # due date cant be before the invoice date
    def test_16_reject_invalid_due_date(self):
        with self.assertRaises(ValueError):
            create_invoice(
                self.conn, 1, [1],
                "2026-11-29", "2026-11-01"
            )

    # only allow the payment methods in our schema
    def test_17_reject_invalid_payment_method(self):
        invoice_id = self.make_invoice()

        with self.assertRaises(ValueError):
            record_payment(
                self.conn, invoice_id,
                "2026-11-29", 100, "Invalid"
            )

    # checking if the status updates after sending an invoice **FIXED**
    def test_18_send_invoice(self):
        invoice_id = self.make_invoice()

        send_invoice(self.conn, invoice_id)

        invoice = invoice_details(
            self.conn, invoice_id
        )

        self.assertIn(
            invoice["status"], ("Sent", "Overdue")
        )

    # checking if  these multiple payments add up correctly
    def test_19_multiple_payments(self):
        invoice_id = self.make_invoice()

        record_payment(
            self.conn, invoice_id,
            "2026-11-29", 300, "Card"
        )

        record_payment(
            self.conn, invoice_id,
            "2026-11-29", 600, "ACH"
        )

        invoice = invoice_details(
            self.conn, invoice_id
        )

        # both payments should add up to 900
        self.assertEqual(invoice["status"], "Paid")
        self.assertEqual(invoice["paid_amount"], 900)
        self.assertEqual(invoice["payment_count"], 2)

    # invoice needs to exist before we can record a payment
    def test_20_reject_invalid_invoice(self):
        with self.assertRaises(ValueError):
            record_payment(
                self.conn, 9999,
                "2026-11-29", 100, "Cash"
            )


# run all the billing tests
if __name__ == "__main__":
    unittest.main()
