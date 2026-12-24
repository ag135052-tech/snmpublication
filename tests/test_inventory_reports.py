import os
import tempfile
import unittest
from io import BytesIO
from urllib.parse import urlencode

import app as inventory_app
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash


class InventoryReportTests(unittest.TestCase):
    def setUp(self):
        self.original_db = inventory_app.DB
        self.temp_dir = tempfile.TemporaryDirectory()
        inventory_app.DB = os.path.join(self.temp_dir.name, "reports.db")
        inventory_app.init_db()
        inventory_app.app.config.update(TESTING=True, SECRET_KEY="report-test-secret")
        with inventory_app.db() as con:
            con.execute("DELETE FROM books")
            con.executemany(
                """INSERT INTO books(title,author,category,isbn,quantity,price,supplier)
                   VALUES(?,?,?,?,?,?,?)""",
                [
                    ("Tamil Reader", "Writer One", "Tamil", "111", 3, 120, "Local Books"),
                    ("Tamil Dictionary", "Writer Two", "Tamil", "222", 0, 200, "Local Books"),
                    ("Science Reader", "Writer Three", "Science", "333", 10, 300, "Other Books"),
                ],
            )
            con.execute(
                """INSERT INTO users(name,email,password_hash,is_admin,approved)
                   VALUES(?,?,?,?,?)""",
                ("Report User", "reporter@example.com",
                 generate_password_hash("report-password"), 0, 1),
            )
        self.client = inventory_app.app.test_client()
        self.client.post("/login", data={
            "email": "reporter@example.com",
            "password": "report-password",
        })

    def tearDown(self):
        inventory_app.DB = self.original_db
        self.temp_dir.cleanup()

    def test_filters_and_selected_columns_are_applied(self):
        query = urlencode([
            ("category", "Tamil"),
            ("supplier", "Local Books"),
            ("stock_status", "low_stock"),
            ("columns", "title"),
            ("columns", "quantity"),
        ])
        response = self.client.get(f"/reports/inventory?{query}")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Tamil Reader", response.data)
        self.assertNotIn(b"Tamil Dictionary", response.data)
        self.assertNotIn(b"Science Reader", response.data)
        self.assertIn(b"<th>Title</th><th>Quantity</th>", response.data)

    def test_excel_download_contains_filtered_rows_and_columns(self):
        query = urlencode([
            ("category", "Tamil"),
            ("columns", "title"),
            ("columns", "price"),
        ])
        response = self.client.get(
            f"/reports/inventory/export/xlsx?{query}"
        )

        self.assertEqual(response.mimetype, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn("inventory_report.xlsx", response.headers["Content-Disposition"])
        workbook = load_workbook(BytesIO(response.data), read_only=True, data_only=True)
        rows = list(workbook.active.values)
        self.assertEqual(rows[0], ("Title", "Unit price (INR)"))
        self.assertEqual([row[0] for row in rows[1:]], ["Tamil Dictionary", "Tamil Reader"])

    def test_pdf_download_is_a_pdf_attachment(self):
        response = self.client.get("/reports/inventory/export/pdf")

        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn("inventory_report.pdf", response.headers["Content-Disposition"])
        self.assertTrue(response.data.startswith(b"%PDF-"))

    def test_reports_require_login(self):
        anonymous_client = inventory_app.app.test_client()
        response = anonymous_client.get("/reports/inventory")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/login"))


if __name__ == "__main__":
    unittest.main()
