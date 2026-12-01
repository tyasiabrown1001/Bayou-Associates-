import argparse
import sqlite3
from datetime import date
from pathlib import Path

from billing import billing_menu
from case_management import case_menu
from client_management import client_menu
from db_connection import DB, get_connection
from hearing_document import hearing_document_menu
from query_runner import run_queries
from time_entry import time_entry_menu


def main_menu(conn, as_of="2026-12-01"):
    actions = {
        "1": client_menu,
        "2": case_menu,
        "3": hearing_document_menu,
        "4": time_entry_menu,
        "5": billing_menu,
        "6": lambda connection: run_queries(connection, as_of),
    }
    while True:
        print("\nBayou & Associates")
        print("1. Clients")
        print("2. Cases")
        print("3. Hearings and documents")
        print("4. Time entries")
        print("5. Billing and payments")
        print("6. Run five queries")
        print("0. Exit")
        try:
            choice = input("Choose an option: ").strip()
            if choice == "0":
                print("Goodbye.")
                return
            action = actions.get(choice)
            if action is None:
                print("Choose a number from 0 through 6.")
                continue
            action(conn)
        except (sqlite3.Error, ValueError) as error:
            print(f"Could not complete that action: {error}")
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            return


def main():
    parser = argparse.ArgumentParser(description="Bayou & Associates database application")
    parser.add_argument("--db", type=Path, default=DB)
    parser.add_argument("--as-of", default="2026-12-01")
    args = parser.parse_args()
    conn = None
    try:
        date.fromisoformat(args.as_of)
        conn = get_connection(args.db)
        main_menu(conn, args.as_of)
    except (sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Could not start application: {error}\n")
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()
