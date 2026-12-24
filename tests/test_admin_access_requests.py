import os
import tempfile
import unittest

import app as inventory_app
from werkzeug.security import generate_password_hash


class AdminAccessRequestTests(unittest.TestCase):
    def setUp(self):
        self.original_db = inventory_app.DB
        self.temp_dir = tempfile.TemporaryDirectory()
        inventory_app.DB = os.path.join(self.temp_dir.name, "test.db")
        inventory_app.init_db()
        inventory_app.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        with inventory_app.db() as con:
            con.execute(
                """INSERT INTO users(name,email,password_hash,is_admin,approved)
                   VALUES(?,?,?,?,?)""",
                ("Test Admin", "test-admin@example.com",
                 generate_password_hash("admin-password"), 1, 1),
            )
            con.execute(
                """INSERT INTO users(name,email,password_hash,is_admin,approved)
                   VALUES(?,?,?,?,?)""",
                ("Regular User", "user@example.com",
                 generate_password_hash("user-password"), 0, 1),
            )
        self.admin_client = inventory_app.app.test_client()
        self.user_client = inventory_app.app.test_client()
        self.admin_client.post("/login", data={
            "email": "test-admin@example.com",
            "password": "admin-password",
        })
        self.user_client.post("/login", data={
            "email": "user@example.com",
            "password": "user-password",
        })

    def tearDown(self):
        inventory_app.DB = self.original_db
        self.temp_dir.cleanup()

    def test_admin_can_review_request_and_grant_access(self):
        response = self.user_client.post(
            "/admin/access-request",
            data={"reason": "I need to manage user accounts."},
            follow_redirects=True,
        )
        self.assertIn(b"request has been submitted", response.data)

        duplicate = self.user_client.post(
            "/admin/access-request",
            data={"reason": "A duplicate request."},
            follow_redirects=True,
        )
        self.assertIn(b"already have a pending", duplicate.data)
        with inventory_app.db() as con:
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM admin_access_requests"
                ).fetchone()[0],
                1,
            )

        review_page = self.admin_client.get("/admin/users")
        self.assertIn(b"I need to manage user accounts.", review_page.data)
        with inventory_app.db() as con:
            request_id = con.execute(
                "SELECT id FROM admin_access_requests"
            ).fetchone()["id"]
        self.admin_client.post(
            f"/admin/access-requests/{request_id}/approve",
            follow_redirects=True,
        )

        with inventory_app.db() as con:
            user = con.execute(
                "SELECT is_admin FROM users WHERE email='user@example.com'"
            ).fetchone()
            status = con.execute(
                "SELECT status FROM admin_access_requests WHERE id=?",
                (request_id,),
            ).fetchone()["status"]
        self.assertEqual(user["is_admin"], 1)
        self.assertEqual(status, "approved")

        access_page = self.user_client.get("/admin/access-request")
        self.assertEqual(access_page.status_code, 302)
        self.assertTrue(access_page.headers["Location"].endswith("/admin/users"))
        self.user_client.get("/logout")
        self.user_client.post("/login", data={
            "email": "user@example.com",
            "password": "user-password",
        })
        with self.user_client.session_transaction() as user_session:
            self.assertTrue(user_session["is_admin"])

    def test_regular_user_cannot_review_admin_request(self):
        self.user_client.post(
            "/admin/access-request",
            data={"reason": "I need elevated permissions."},
        )
        with inventory_app.db() as con:
            request_id = con.execute(
                "SELECT id FROM admin_access_requests"
            ).fetchone()["id"]

        response = self.user_client.post(
            f"/admin/access-requests/{request_id}/approve",
            follow_redirects=True,
        )
        self.assertIn(b"Administrator access required.", response.data)
        with inventory_app.db() as con:
            user = con.execute(
                "SELECT is_admin FROM users WHERE email='user@example.com'"
            ).fetchone()
            status = con.execute(
                "SELECT status FROM admin_access_requests WHERE id=?",
                (request_id,),
            ).fetchone()["status"]
        self.assertEqual(user["is_admin"], 0)
        self.assertEqual(status, "pending")

    def test_rejected_user_can_submit_another_request(self):
        self.user_client.post(
            "/admin/access-request",
            data={"reason": "Please review my access request."},
        )
        with inventory_app.db() as con:
            request_id = con.execute(
                "SELECT id FROM admin_access_requests"
            ).fetchone()["id"]
        self.admin_client.post(
            f"/admin/access-requests/{request_id}/reject",
        )

        rejected_page = self.user_client.get(
            "/admin/access-request", follow_redirects=True,
        )
        self.assertIn(b"previous request was rejected", rejected_page.data)
        self.user_client.post(
            "/admin/access-request",
            data={"reason": "Here is additional context."},
        )
        with inventory_app.db() as con:
            requests = con.execute(
                "SELECT status FROM admin_access_requests ORDER BY id"
            ).fetchall()
        self.assertEqual([row["status"] for row in requests], ["rejected", "pending"])


if __name__ == "__main__":
    unittest.main()
