import io
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from billing import create_invoice, invoice_details, record_payment, send_invoice
from case_management import open_case
from client_management import add_client
from db_connection import get_connection
from generate_data import generate_database
from main import main_menu
from query_runner import load_queries
from time_entry import add_entry, delete_entry, edit_entry

HERE = Path(__file__).resolve().parent


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.database = Path(self.folder.name) / 'bayou.db'
        generate_database(self.database, HERE / 'schema.sql')
        self.conn = get_connection(self.database)

    def tearDown(self):
        self.conn.close()
        self.folder.cleanup()

    def test_client_to_full_payment(self):
        client_id = add_client(
            self.conn, 'Morgan', 'Demo', '1990-01-01', '2255550199',
            'morgan.demo@example.com', '123 Sample Lane', '1234'
        )
        case_id = open_case(self.conn, client_id, 1, 'Integration case',
                            'Full billing workflow', 1, '2026-11-01')
        entry_id = add_entry(self.conn, case_id, 1, '2026-11-02', 2.5, 'Research')
        rate = self.conn.execute('SELECT hourly_rate FROM Employee WHERE employee_id=1').fetchone()[0]
        invoice_id = create_invoice(self.conn, case_id, [entry_id], '2026-11-03', '2026-12-03')
        self.assertEqual(invoice_details(self.conn, invoice_id)['total_amount'], 2.5 * rate)
        send_invoice(self.conn, invoice_id)
        record_payment(self.conn, invoice_id, '2026-11-04', 100, 'Card')
        details = invoice_details(self.conn, invoice_id)
        self.assertEqual(details['paid_amount'], 100)
        balance = details['total_amount'] - details['paid_amount']
        record_payment(self.conn, invoice_id, '2026-11-05', balance, 'ACH')
        details = invoice_details(self.conn, invoice_id)
        self.assertEqual(details['status'], 'Paid')
        self.assertEqual(details['total_amount'] - details['paid_amount'], 0)
        with self.assertRaises(ValueError):
            create_invoice(self.conn, case_id, [entry_id], '2026-11-06', '2026-12-06')
        with self.assertRaises(ValueError):
            edit_entry(self.conn, entry_id, '2026-11-02', 3, 'Changed')
        with self.assertRaises(ValueError):
            delete_entry(self.conn, entry_id)
        self.assertEqual(self.conn.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_main_menu_opens_all_five_interfaces(self):
        answers = ['1','0','2','0','3','0','4','0','5','0','6','bad','0']
        output = io.StringIO()
        with patch('builtins.input', side_effect=answers), redirect_stdout(output):
            main_menu(self.conn)
        text = output.getvalue()
        for title in ['Client Management', 'Case Management', 'Hearing and Document Management',
                      'Time Entry', 'Billing Management', 'Open cases per attorney', 'Goodbye.']:
            self.assertIn(title, text)
        self.assertIn('Choose a number from 0 through 6.', text)

    def test_time_entry_preserves_outer_transaction(self):
        self.conn.execute('BEGIN')
        entry_id = add_entry(self.conn, 1, 1, '2026-11-01', 1, 'Transaction test')
        self.assertTrue(self.conn.in_transaction)
        self.conn.rollback()
        self.assertIsNone(self.conn.execute('SELECT 1 FROM TimeEntry WHERE time_entry_id=?', (entry_id,)).fetchone())

    def test_employee_rate_constraint(self):
        with self.assertRaises(sqlite3.IntegrityError), self.conn:
            self.conn.execute("UPDATE Employee SET hourly_rate=NULL WHERE job_role='Paralegal'")
        with self.assertRaises(sqlite3.IntegrityError), self.conn:
            self.conn.execute("UPDATE Employee SET hourly_rate=100 WHERE job_role='Receptionist'")

    def test_duplicate_key_missing_field_and_foreign_key(self):
        bad_statements = [
            "INSERT INTO PracticeArea VALUES (1, 'Duplicate')",
            "INSERT INTO PracticeArea (practice_area_id) VALUES (999)",
            "INSERT INTO Payment (invoice_id,payment_date,amount,method) VALUES (99999,'2026-11-01',10,'Cash')",
        ]
        for statement in bad_statements:
            with self.subTest(sql=statement), self.assertRaises(sqlite3.IntegrityError), self.conn:
                self.conn.execute(statement)

    def test_query_totals_against_python_records(self):
        queries = load_queries()
        result = [self.conn.execute(sql, {'as_of':'2026-12-01'}).fetchall() for sql in queries]
        cases = {row['case_id']: row for row in self.conn.execute('SELECT * FROM LegalCase')}
        assignments = self.conn.execute('SELECT * FROM CaseAssignment').fetchall()
        expected_open = {
            e['employee_id']: sum(1 for a in assignments if a['employee_id']==e['employee_id']
                                 and a['date_unassigned'] is None and cases[a['case_id']]['status']=='Open')
            for e in self.conn.execute("SELECT * FROM Employee WHERE job_role='Attorney'")
        }
        self.assertEqual({r[0]:r[2] for r in result[0]}, expected_open)
        invoices = self.conn.execute('SELECT * FROM Invoice').fetchall()
        payments = self.conn.execute('SELECT * FROM Payment').fetchall()
        overdue = {}
        totals = {}
        for invoice in invoices:
            if invoice['status']=='Draft':
                continue
            client = cases[invoice['case_id']]['client_id']
            totals[client] = totals.get(client, 0) + invoice['total_amount']
            balance = round(invoice['total_amount'] - sum(p['amount'] for p in payments if p['invoice_id']==invoice['invoice_id']), 2)
            if date.fromisoformat(invoice['due_date']) < date(2026,12,1)-timedelta(days=30) and balance>0:
                overdue[invoice['invoice_id']] = balance
        self.assertEqual({r[0]:r[3] for r in result[1]}, overdue)
        areas = {r['practice_area_id']:r['area_name'] for r in self.conn.execute('SELECT * FROM PracticeArea')}
        hours = {name:0 for name in areas.values()}
        for entry in self.conn.execute('SELECT * FROM TimeEntry'):
            if entry['billing_status'] in ('Billed','Unbilled'):
                hours[areas[cases[entry['case_id']]['practice_area_id']]] += entry['hours']
        self.assertEqual({r[0]:r[1] for r in result[2]}, {k:round(v,2) for k,v in hours.items()})
        hearings = [r for r in self.conn.execute('SELECT * FROM Hearing') if '2026-12-01'<=r['hearing_date']<'2026-12-15']
        self.assertEqual({r[0] for r in result[3]}, {r['hearing_id'] for r in hearings})
        self.assertEqual({r[2] for r in result[3]}, {r['hearing_time'] for r in hearings})
        self.assertEqual({r[1]:r[3] for r in result[4]}, {k:round(v,2) for k,v in totals.items()})
        self.assertEqual([r[3] for r in result[4]], sorted((round(v,2) for v in totals.values()), reverse=True))

    def test_query_runner_from_command_line(self):
        result = subprocess.run(
            [sys.executable, str(HERE / 'query_runner.py'), '--db', str(self.database)],
            capture_output=True, text=True, check=True
        )
        self.assertEqual(result.stdout.count('Rows returned:'), 5)

    def test_time_menu_handles_bad_numeric_input(self):
        output = io.StringIO()
        from time_entry import time_entry_menu
        with patch('builtins.input', side_effect=['bad', '1', 'abc', '0']), redirect_stdout(output):
            time_entry_menu(self.conn)
        self.assertIn('Check your input:', output.getvalue())
        self.assertIn('Choose 0, 1, 2, 3, or 4.', output.getvalue())

    def test_end_of_input_returns_from_main_menu(self):
        with patch('builtins.input', side_effect=EOFError), redirect_stdout(io.StringIO()):
            main_menu(self.conn)


if __name__ == '__main__':
    unittest.main(verbosity=2)
