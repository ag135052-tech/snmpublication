import os
import tempfile
import unittest

import app as inventory_app
from werkzeug.security import generate_password_hash


class InvoiceReportTests(unittest.TestCase):
    def setUp(self):
        self.original_db = inventory_app.DB
        self.temp_dir = tempfile.TemporaryDirectory()
        inventory_app.DB = os.path.join(self.temp_dir.name, "invoices.db")
        inventory_app.init_db()
        inventory_app.app.config.update(TESTING=True, SECRET_KEY="invoice-test-secret")
        with inventory_app.db() as con:
            con.execute("DELETE FROM books")
            con.execute(
                """INSERT INTO books(title,author,category,isbn,quantity,price,supplier)
                   VALUES(?,?,?,?,?,?,?)""",
                ("Test Book", "Test Author", "Test Category",
                 "978000000011", 5, 12.5, "Test Supplier"),
            )
            con.execute(
                """INSERT INTO users(name,email,password_hash,is_admin,approved)
                   VALUES(?,?,?,?,?)""",
                ("Invoice User", "invoice@example.com",
                 generate_password_hash("invoice-password"), 0, 1),
            )
        self.client = inventory_app.app.test_client()
        self.client.post("/login", data={
            "email": "invoice@example.com",
            "password": "invoice-password",
        })

    def tearDown(self):
        inventory_app.DB = self.original_db
        self.temp_dir.cleanup()

    def post_stock_transaction(self, action, amount):
        return self.client.post("/stock/barcode", data={
            "isbn": "978000000011",
            "action": action,
            "amount": str(amount),
        })

    def test_purchase_and_sale_create_invoice_records_and_update_stock(self):
        self.post_stock_transaction("sell", 2)
        self.post_stock_transaction("purchase", 4)

        with inventory_app.db() as con:
            book = con.execute(
                "SELECT quantity FROM books WHERE isbn='978000000011'"
            ).fetchone()
            invoices = con.execute(
                """SELECT invoice_no,transaction_type,quantity,unit_price,
                          total_amount,supplier
                   FROM inventory_transactions ORDER BY id"""
            ).fetchall()
        self.assertEqual(book["quantity"], 7)
        self.assertEqual(len(invoices), 2)
        self.assertTrue(invoices[0]["invoice_no"].startswith("SAL-"))
        self.assertEqual(invoices[0]["transaction_type"], "sale")
        self.assertEqual(invoices[0]["total_amount"], 25)
        self.assertEqual(invoices[0]["supplier"], "")
        self.assertTrue(invoices[1]["invoice_no"].startswith("PUR-"))
        self.assertEqual(invoices[1]["transaction_type"], "purchase")
        self.assertEqual(invoices[1]["supplier"], "Test Supplier")

    def test_failed_sale_does_not_create_invoice(self):
        self.post_stock_transaction("sell", 6)

        with inventory_app.db() as con:
            transaction_count = con.execute(
                "SELECT COUNT(*) FROM inventory_transactions"
            ).fetchone()[0]
            quantity = con.execute(
                "SELECT quantity FROM books WHERE isbn='978000000011'"
            ).fetchone()[0]
        self.assertEqual(transaction_count, 0)
        self.assertEqual(quantity, 5)

    def test_invoice_report_filters_by_transaction_type(self):
        self.post_stock_transaction("sell", 1)
        self.post_stock_transaction("purchase", 1)

        response = self.client.get("/reports/invoices?type=purchase")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Purchase", response.data)
        self.assertIn(b"Test Supplier", response.data)
        self.assertNotIn(b"Sale</span>", response.data)
        self.assertIn(b"Invoice tracking starts with this update", response.data)


if __name__ == "__main__":
    unittest.main()
