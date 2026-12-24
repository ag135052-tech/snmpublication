BOOK STOCK INVENTORY MANAGEMENT SYSTEM
=====================================

Requirements:
- Windows
- Python 3.10+ installed and added to PATH

Run:
1. Extract this ZIP.
2. Double-click start.bat.
3. First run creates a virtual environment and installs Flask.
4. Browser opens at http://localhost:5000.

Features:
- Dashboard metrics: title count, total units, low stock, inventory value
- Search books by title, author, or ISBN
- Add, edit, delete books
- Stock-in and stock-out
- Custom inventory reports with category, supplier, and stock-status filters, selectable columns, and Excel/PDF downloads
- Invoice activity report for new stock purchases and sales
- Invoice-linked stock movement summary with date filters and opening/closing balances
- SQLite database auto-created with sample records
- Login and registration with hashed passwords
- Protected inventory routes
- Pending registration approval by an administrator
- Users can request administrator access; administrators can review and decide requests

Default administrator:
- Email: snmpublication@gmail.com
- Initial password: configured with ADMIN_PASSWORD, or admin123 for a fresh database when unset.

Changing ADMIN_PASSWORD does not reset an existing administrator account's password.
Set ADMIN_EMAIL and ADMIN_PASSWORD before initializing a fresh database.

Deploy the Flask app:
- Open https://dashboard.render.com/blueprints/new?repo=https://github.com/ag135052-tech/snmprakashan
- Set ADMIN_PASSWORD to a strong password when prompted, then create the Blueprint.
- Render's free service uses an ephemeral filesystem; SQLite data can be lost when the service restarts or redeploys. The GitHub Pages site is a separate static demo.

On the GitHub Pages demo, the Invoice Stock Report tracks movements in browser storage starting from the first visit. Its data is per browser and is separate from the Flask app's database.

For local learning/demo use.
