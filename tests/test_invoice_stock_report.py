import os
import tempfile
import unittest
from datetime import datetime

import app as inventory_app
from werkzeug.security import generate_password_hash


class InvoiceStockReportTests(unittest.TestCase):
    def setUp(self):
        self.original_db = inventory_app.DB
        self.temp_dir = tempfile.TemporaryDirectory()
        inventory_app.DB = os.path.join(self.temp_dir.name, "stock-report.db")
        inventory_app.init_db()
        inventory_app.app.config.update(TESTING=True, SECRET_KEY="stock-report-test-secret")
        with inventory_app.db() as con:
            con.execute("DELETE FROM inventory_stock_movements")
            con.execute("DELETE FROM inventory_stock_openings")
            con.execute("DELETE FROM inventory_transactions")
            con.execute("DELETE FROM books")
            cursor = con.execute(
                """INSERT INTO books(title,author,category,isbn,quantity,price,supplier)
                   VALUES(?,?,?,?,?,?,?)""",
                ("Report Book", "Writer", "Category", "978000000012", 10, 25, "Supplier"),
            )
            self.book_id = cursor.lastrowid
            con.execute(
                """INSERT INTO inventory_stock_openings(book_id,book_title,quantity)
                   VALUES(?,?,?)""",
                (self.book_id, "Report Book", 10),
            )
            con.execute(
                """INSERT INTO users(name,email,password_hash,is_admin,approved)
                   VALUES(?,?,?,?,?)""",
                ("Report User", "stock-report@example.com",
                 generate_password_hash("report-password"), 0, 1),
            )
        self.client = inventory_app.app.test_client()
        self.client.post("/login", data={
            "email": "stock-report@example.com",
            "password": "report-password",
        })

    def tearDown(self):
        inventory_app.DB = self.original_db
        self.temp_dir.cleanup()

    def test_summary_reconciles_invoices_and_manual_stock_adjustments(self):
        self.client.post("/stock/barcode", data={
            "isbn": "978000000012", "action": "purchase", "amount": "4",
        })
        self.client.post("/stock/barcode", data={
            "isbn": "978000000012", "action": "sell", "amount": "2",
        })
        self.client.post(
            f"/stock/{self.book_id}", data={"action": "in", "amount": "3"},
        )

        today = datetime.now().date().isoformat()
        with inventory_app.app.test_request_context(
            f"/reports/invoice-stock?date_from={today}&date_to={today}"
        ):
            report = inventory_app.get_invoice_stock_report_data()
        self.assertTrue(report["valid_range"])
        self.assertEqual(len(report["stock_rows"]), 1)
        row = report["stock_rows"][0]
        self.assertEqual(row["opening_quantity"], 10)
        self.assertEqual(row["purchased"], 4)
        self.assertEqual(row["sold"], 2)
        self.assertEqual(row["adjustment_in"], 3)
        self.assertEqual(row["adjustment_out"], 0)
        self.assertEqual(row["closing_quantity"], 15)

        response = self.client.get(
            f"/reports/invoice-stock?date_from={today}&date_to={today}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Report Book", response.data)

    def test_out_of_range_dates_are_reported_without_rows(self):
        response = self.client.get(
            "/reports/invoice-stock?date_from=2027-01-02&date_to=2027-01-01"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"start date must be on or before the end date", response.data)
        self.assertIn(b"Choose a valid date range", response.data)

    def test_quantity_edits_and_deletion_are_counted_as_stock_out(self):
        self.client.post(
            f"/books/{self.book_id}/edit",
            data={
                "title": "Report Book",
                "author": "Writer",
                "category": "Category",
                "isbn": "978000000012",
                "quantity": "7",
                "price": "25",
                "supplier": "Supplier",
            },
        )
        self.client.post(f"/books/{self.book_id}/delete")

        today = datetime.now().date().isoformat()
        with inventory_app.app.test_request_context(
            f"/reports/invoice-stock?date_from={today}&date_to={today}"
        ):
            report = inventory_app.get_invoice_stock_report_data()
        self.assertEqual(len(report["stock_rows"]), 1)
        row = report["stock_rows"][0]
        self.assertEqual(row["adjustment_out"], 10)
        self.assertEqual(row["closing_quantity"], 0)


if __name__ == "__main__":
    unittest.main()
