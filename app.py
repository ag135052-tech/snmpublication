from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash
from contextlib import contextmanager
from datetime import datetime
from io import BytesIO
import sqlite3, os
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret")
DB = os.path.join(os.path.dirname(__file__), "database.db")
REPORT_COLUMN_LABELS = {
    "title": "Title",
    "author": "Author",
    "category": "Category",
    "isbn": "ISBN",
    "quantity": "Quantity",
    "price": "Unit price (INR)",
    "supplier": "Supplier",
}
DEFAULT_REPORT_COLUMNS = ["title", "category", "isbn", "quantity", "price", "supplier"]
REPORT_STOCK_FILTERS = {
    "in_stock": ("In stock", "quantity > 5"),
    "low_stock": ("Low stock", "quantity BETWEEN 1 AND 5"),
    "out_of_stock": ("Out of stock", "quantity = 0"),
}
INVOICE_TYPE_LABELS = {"sale": "Sale", "purchase": "Purchase"}

@contextmanager
def db():
    con=sqlite3.connect(DB)
    con.row_factory=sqlite3.Row
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def record_stock_movement(con, book_id, book_title, movement_type,
                          quantity, stock_after, invoice_no=None):
    con.execute(
        """INSERT INTO inventory_stock_movements(
               book_id,book_title,movement_type,quantity,stock_after,invoice_no)
           VALUES(?,?,?,?,?,?)""",
        (book_id, book_title, movement_type, quantity, stock_after, invoice_no),
    )


def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL)""")
        columns = {row["name"] for row in con.execute("PRAGMA table_info(users)").fetchall()}
        if "is_admin" not in columns:
            con.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
        if "approved" not in columns:
            con.execute("ALTER TABLE users ADD COLUMN approved INTEGER NOT NULL DEFAULT 1")
        con.execute("""CREATE TABLE IF NOT EXISTS admin_access_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'approved', 'rejected')),
            requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT,
            reviewed_by INTEGER)""")
        con.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_pending_admin_request_per_user
            ON admin_access_requests(user_id) WHERE status='pending'""")
        admin_email = os.environ.get("ADMIN_EMAIL", "snmpublication@gmail.com").strip().lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "admin123")
        admin = con.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone()
        if not admin:
            con.execute(
                "INSERT INTO users(name,email,password_hash,is_admin,approved) VALUES(?,?,?,?,1)",
                ("Administrator", admin_email, generate_password_hash(admin_password), 1),
            )
        else:
            con.execute("UPDATE users SET is_admin=1, approved=1 WHERE email=?", (admin_email,))
        con.execute("""CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            author TEXT NOT NULL, category TEXT DEFAULT 'General',
            isbn TEXT DEFAULT '', quantity INTEGER NOT NULL DEFAULT 0,
            price REAL NOT NULL DEFAULT 0, supplier TEXT DEFAULT '')""")
        con.execute("""CREATE TABLE IF NOT EXISTS inventory_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_no TEXT UNIQUE,
            transaction_type TEXT NOT NULL CHECK(transaction_type IN ('sale', 'purchase')),
            book_id INTEGER NOT NULL,
            book_title TEXT NOT NULL,
            isbn TEXT NOT NULL DEFAULT '',
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            unit_price REAL NOT NULL CHECK(unit_price >= 0),
            total_amount REAL NOT NULL CHECK(total_amount >= 0),
            supplier TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE INDEX IF NOT EXISTS inventory_transactions_date_type
            ON inventory_transactions(created_at, transaction_type)""")
        con.execute("""CREATE TABLE IF NOT EXISTS inventory_stock_openings (
            book_id INTEGER PRIMARY KEY,
            book_title TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity >= 0),
            captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS inventory_stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id INTEGER NOT NULL,
            book_title TEXT NOT NULL,
            movement_type TEXT NOT NULL
                CHECK(movement_type IN ('purchase', 'sale', 'adjustment_in', 'adjustment_out')),
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            stock_after INTEGER NOT NULL CHECK(stock_after >= 0),
            invoice_no TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE INDEX IF NOT EXISTS inventory_stock_movements_date
            ON inventory_stock_movements(book_id, created_at)""")
        if con.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 0:
            con.executemany("INSERT INTO books(title,author,category,isbn,quantity,price,supplier) VALUES(?,?,?,?,?,?,?)", [
                ("Python Programming","John Smith","Programming","978000000001",15,450,"ABC Books"),
                ("Database Systems","Jane Doe","Computer Science","978000000002",8,520,"XYZ Suppliers"),
                ("Web Development","Alex Brown","Programming","978000000003",3,399,"ABC Books")])
        con.execute(
            """INSERT OR IGNORE INTO inventory_stock_openings(book_id,book_title,quantity)
               SELECT id,title,quantity FROM books"""
        )

@app.route("/")
def dashboard():
    with db() as con:
        total_titles=con.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        total_stock=con.execute("SELECT COALESCE(SUM(quantity),0) FROM books").fetchone()[0]
        low=con.execute("SELECT COUNT(*) FROM books WHERE quantity <= 5").fetchone()[0]
        inventory_value=con.execute("SELECT COALESCE(SUM(quantity*price),0) FROM books").fetchone()[0]
        books=con.execute("SELECT * FROM books ORDER BY id DESC LIMIT 6").fetchall()
    return render_template("dashboard.html", total_titles=total_titles,total_stock=total_stock,low=low,inventory_value=inventory_value,books=books)

@app.route("/books")
def books():
    q=request.args.get("q","").strip()
    with db() as con:
        rows=con.execute("SELECT * FROM books WHERE title LIKE ? OR author LIKE ? OR isbn LIKE ? ORDER BY title",
                         (f"%{q}%",f"%{q}%",f"%{q}%")).fetchall()
    return render_template("books.html", books=rows, q=q)


def get_inventory_report_data():
    requested_columns = request.args.getlist("columns")
    selected_columns = [
        column for column in REPORT_COLUMN_LABELS if column in requested_columns
    ] or DEFAULT_REPORT_COLUMNS
    category = request.args.get("category", "").strip()
    supplier = request.args.get("supplier", "").strip()
    stock_status = request.args.get("stock_status", "all")
    if stock_status not in ("all", *REPORT_STOCK_FILTERS):
        stock_status = "all"

    with db() as con:
        categories = [
            row["category"] for row in con.execute(
                """SELECT DISTINCT category FROM books
                   WHERE category IS NOT NULL AND trim(category)<>'' ORDER BY category"""
            ).fetchall()
        ]
        suppliers = [
            row["supplier"] for row in con.execute(
                """SELECT DISTINCT supplier FROM books
                   WHERE supplier IS NOT NULL AND trim(supplier)<>'' ORDER BY supplier"""
            ).fetchall()
        ]
        if category not in categories:
            category = ""
        if supplier not in suppliers:
            supplier = ""

    conditions = []
    parameters = []
    if category:
        conditions.append("category=?")
        parameters.append(category)
    if supplier:
        conditions.append("supplier=?")
        parameters.append(supplier)
    if stock_status != "all":
        conditions.append(REPORT_STOCK_FILTERS[stock_status][1])
    query = "SELECT * FROM books"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY title"

    with db() as con:
        books = con.execute(query, parameters).fetchall()

    total_units = sum(book["quantity"] for book in books)
    inventory_value = sum(book["quantity"] * book["price"] for book in books)
    return {
        "books": books,
        "categories": categories,
        "suppliers": suppliers,
        "category": category,
        "supplier": supplier,
        "stock_status": stock_status,
        "stock_status_label": (
            "All stock statuses" if stock_status == "all"
            else REPORT_STOCK_FILTERS[stock_status][0]
        ),
        "selected_columns": selected_columns,
        "column_labels": REPORT_COLUMN_LABELS,
        "total_units": total_units,
        "inventory_value": inventory_value,
    }


@app.route("/reports/inventory")
def inventory_report():
    return render_template("inventory_report.html", **get_inventory_report_data())


def get_invoice_report_data():
    transaction_type = request.args.get("type", "all")
    if transaction_type not in ("all", *INVOICE_TYPE_LABELS):
        flash("Choose a valid invoice type.")
        transaction_type = "all"
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()
    for field_name, value in (("start", date_from), ("end", date_to)):
        if value:
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError:
                flash("Enter dates in YYYY-MM-DD format.")
                if field_name == "start":
                    date_from = ""
                else:
                    date_to = ""
    if date_from and date_to and date_from > date_to:
        flash("The start date must be on or before the end date.")
        date_from = ""
        date_to = ""

    conditions = []
    parameters = []
    if transaction_type != "all":
        conditions.append("transaction_type=?")
        parameters.append(transaction_type)
    if date_from:
        conditions.append("date(created_at)>=?")
        parameters.append(date_from)
    if date_to:
        conditions.append("date(created_at)<=?")
        parameters.append(date_to)
    query = "SELECT * FROM inventory_transactions"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY created_at DESC, id DESC"
    with db() as con:
        transactions = con.execute(query, parameters).fetchall()

    sales_total = sum(
        row["total_amount"] for row in transactions
        if row["transaction_type"] == "sale"
    )
    purchases_total = sum(
        row["total_amount"] for row in transactions
        if row["transaction_type"] == "purchase"
    )
    return {
        "transactions": transactions,
        "transaction_type": transaction_type,
        "date_from": date_from,
        "date_to": date_to,
        "type_labels": INVOICE_TYPE_LABELS,
        "sales_total": sales_total,
        "purchases_total": purchases_total,
        "transaction_count": len(transactions),
    }


@app.route("/reports/invoices")
def invoice_report():
    return render_template("invoice_report.html", **get_invoice_report_data())


def get_invoice_stock_report_data():
    today = datetime.now().date().isoformat()
    with db() as con:
        first_opening = con.execute(
            "SELECT MIN(date(captured_at)) FROM inventory_stock_openings"
        ).fetchone()[0]
    tracking_start = first_opening or today
    date_from = request.args.get("date_from", tracking_start).strip() or tracking_start
    date_to = request.args.get("date_to", today).strip() or today
    for label, value in (("start", date_from), ("end", date_to)):
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError:
            flash("Enter dates in YYYY-MM-DD format.")
            if label == "start":
                date_from = tracking_start
            else:
                date_to = today
    if date_from < tracking_start:
        flash("Stock movement history is available only from {} onward.".format(
            tracking_start,
        ))
        date_from = tracking_start
    valid_range = date_from <= date_to
    if not valid_range:
        flash("The start date must be on or before the end date.")

    rows = []
    if valid_range:
        with db() as con:
            rows = con.execute(
                """SELECT o.book_id,
                          COALESCE(
                              b.title,
                              (SELECT m.book_title
                               FROM inventory_stock_movements m
                               WHERE m.book_id=o.book_id
                               ORDER BY m.created_at DESC,m.id DESC LIMIT 1),
                              o.book_title
                          ) AS book_title,
                          o.quantity + COALESCE(SUM(
                              CASE WHEN date(m.created_at) < ? THEN
                                  CASE WHEN m.movement_type IN ('purchase','adjustment_in')
                                       THEN m.quantity ELSE -m.quantity END
                              ELSE 0 END
                          ),0) AS opening_quantity,
                          COALESCE(SUM(CASE
                              WHEN date(m.created_at)>=? AND m.movement_type='purchase'
                              THEN m.quantity ELSE 0 END),0) AS purchased,
                          COALESCE(SUM(CASE
                              WHEN date(m.created_at)>=? AND m.movement_type='sale'
                              THEN m.quantity ELSE 0 END),0) AS sold,
                          COALESCE(SUM(CASE
                              WHEN date(m.created_at)>=? AND m.movement_type='adjustment_in'
                              THEN m.quantity ELSE 0 END),0) AS adjustment_in,
                          COALESCE(SUM(CASE
                              WHEN date(m.created_at)>=? AND m.movement_type='adjustment_out'
                              THEN m.quantity ELSE 0 END),0) AS adjustment_out
                   FROM inventory_stock_openings o
                   LEFT JOIN books b ON b.id=o.book_id
                   LEFT JOIN inventory_stock_movements m
                       ON m.book_id=o.book_id AND date(m.created_at)<=?
                   WHERE date(o.captured_at)<=?
                   GROUP BY o.book_id
                   ORDER BY book_title""",
                (date_from, date_from, date_from, date_from, date_from, date_to, date_to),
            ).fetchall()
    report_rows = []
    for row in rows:
        item = dict(row)
        item["closing_quantity"] = (
            item["opening_quantity"] + item["purchased"] + item["adjustment_in"]
            - item["sold"] - item["adjustment_out"]
        )
        report_rows.append(item)
    summary = {
        column: sum(row[column] for row in report_rows)
        for column in (
            "opening_quantity", "purchased", "sold", "adjustment_in",
            "adjustment_out", "closing_quantity",
        )
    }
    return {
        "stock_rows": report_rows,
        "date_from": date_from,
        "date_to": date_to,
        "tracking_start": tracking_start,
        "summary": summary,
        "valid_range": valid_range,
    }


@app.route("/reports/invoice-stock")
def invoice_stock_report():
    return render_template(
        "invoice_stock_report.html",
        **get_invoice_stock_report_data(),
    )


@app.route("/reports/inventory/export/<report_format>")
def export_inventory_report(report_format):
    if report_format not in ("xlsx", "pdf"):
        abort(404)
    report = get_inventory_report_data()

    if report_format == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "Inventory"
        worksheet.append([
            REPORT_COLUMN_LABELS[column] for column in report["selected_columns"]
        ])
        for book in report["books"]:
            worksheet.append([book[column] for column in report["selected_columns"]])
        for cell in worksheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="172033")
            cell.alignment = Alignment(vertical="center")
        for index, column in enumerate(report["selected_columns"], start=1):
            values = [str(worksheet.cell(row=row, column=index).value or "")
                      for row in range(1, worksheet.max_row + 1)]
            worksheet.column_dimensions[
                worksheet.cell(row=1, column=index).column_letter
            ].width = min(max(max(map(len, values), default=0) + 2, 12), 40)
            if column == "price":
                for row in range(2, worksheet.max_row + 1):
                    worksheet.cell(row=row, column=index).number_format = '"INR "0.00'
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        worksheet.sheet_view.showGridLines = False
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name="inventory_report.xlsx",
        )

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    styles = getSampleStyleSheet()
    header_style = ParagraphStyle(
        "InventoryReportHeader", parent=styles["Heading5"],
        fontName="Helvetica-Bold", fontSize=8, leading=9,
        textColor=colors.white, spaceAfter=0,
    )
    cell_style = ParagraphStyle(
        "InventoryReportCell", parent=styles["BodyText"],
        fontName="Helvetica", fontSize=7, leading=9, spaceAfter=0,
    )
    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=landscape(A4),
        leftMargin=12 * mm, rightMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
        title="Inventory Report",
    )
    story = [
        Paragraph("Inventory Report", styles["Title"]),
        Paragraph(
            "Category: {} | Supplier: {} | Stock status: {}".format(
                escape(report["category"] or "All"),
                escape(report["supplier"] or "All"),
                escape(report["stock_status_label"]),
            ),
            styles["Normal"],
        ),
        Spacer(1, 5 * mm),
    ]
    headers = [
        Paragraph(escape(REPORT_COLUMN_LABELS[column]), header_style)
        for column in report["selected_columns"]
    ]
    rows = [headers]
    for book in report["books"]:
        values = []
        for column in report["selected_columns"]:
            value = book[column]
            if value is None or value == "":
                value = "-"
            elif column == "price":
                value = "INR {:.2f}".format(value)
            values.append(Paragraph(escape(str(value)), cell_style))
        rows.append(values)
    if not report["books"]:
        story.append(Paragraph("No books match these report filters.", styles["Normal"]))
    else:
        available_width = landscape(A4)[0] - 24 * mm
        weights = {
            "title": 2.1, "author": 1.7, "category": 1.4, "isbn": 1.6,
            "quantity": 0.9, "price": 1.2, "supplier": 1.6,
        }
        selected_weights = [
            weights[column] for column in report["selected_columns"]
        ]
        weight_total = sum(selected_weights)
        table = Table(
            rows,
            colWidths=[
                available_width * weight / weight_total
                for weight in selected_weights
            ],
            repeatRows=1,
        )
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#172033")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("LEADING", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d7dce5")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(table)
    document.build(story)
    output.seek(0)
    return send_file(
        output,
        mimetype="application/pdf",
        as_attachment=True,
        download_name="inventory_report.pdf",
    )


@app.route("/purchase")
def purchase_page():
    with db() as con:
        books=con.execute("SELECT id,title,author,isbn,quantity,price,supplier FROM books ORDER BY title").fetchall()
    return render_template("barcode_stock.html", action="purchase", heading="Purchase Books", books=books)

@app.route("/sell")
def sell_page():
    with db() as con:
        books=con.execute("SELECT id,title,author,isbn,quantity,price,supplier FROM books ORDER BY title").fetchall()
    return render_template("barcode_stock.html", action="sell", heading="Sell Books", books=books)

@app.route("/api/books/by-isbn/<isbn>")
def book_by_isbn(isbn):
    normalized="".join(ch for ch in isbn if ch.isdigit() or ch.upper()=="X")
    if not normalized:
        return {"found": False}, 404
    with db() as con:
        book=con.execute("SELECT * FROM books WHERE replace(replace(isbn,'-',''),' ','')=?",(normalized,)).fetchone()
    if not book:
        return {"found": False}, 404
    return {
        "found": True,
        "id": book["id"],
        "title": book["title"],
        "author": book["author"],
        "category": book["category"],
        "isbn": book["isbn"],
        "quantity": book["quantity"],
        "price": book["price"],
        "supplier": book["supplier"],
    }

@app.route("/books/add", methods=["GET","POST"])
def add_book():
    if request.method=="POST":
        title=request.form.get("title","").strip(); author=request.form.get("author","").strip()
        if not title or not author:
            flash("Title and author are required."); return redirect(url_for("add_book"))
        try:
            quantity=max(0,int(request.form.get("quantity",0)))
            price=max(0,float(request.form.get("price",0)))
        except ValueError:
            flash("Quantity and price must be valid numbers."); return redirect(url_for("add_book"))
        with db() as con:
            cursor = con.execute("INSERT INTO books(title,author,category,isbn,quantity,price,supplier) VALUES(?,?,?,?,?,?,?)",
                (title,author,request.form.get("category","General"),request.form.get("isbn",""),quantity,price,request.form.get("supplier","")))
            book_id = cursor.lastrowid
            con.execute(
                "INSERT INTO inventory_stock_openings(book_id,book_title,quantity) VALUES(?,?,0)",
                (book_id, title),
            )
            if quantity:
                record_stock_movement(
                    con, book_id, title, "adjustment_in", quantity, quantity,
                )
        flash("Book added successfully."); return redirect(url_for("books"))
    return render_template("book_form.html", book=None)

@app.route("/books/<int:book_id>/edit", methods=["GET","POST"])
def edit_book(book_id):
    with db() as con: book=con.execute("SELECT * FROM books WHERE id=?",(book_id,)).fetchone()
    if not book: return redirect(url_for("books"))
    if request.method=="POST":
        try: quantity=max(0,int(request.form.get("quantity",0))); price=max(0,float(request.form.get("price",0)))
        except ValueError: flash("Quantity and price must be valid."); return redirect(url_for("edit_book",book_id=book_id))
        quantity_change = quantity - book["quantity"]
        with db() as con:
            con.execute("UPDATE books SET title=?,author=?,category=?,isbn=?,quantity=?,price=?,supplier=? WHERE id=?",
                (request.form["title"],request.form["author"],request.form.get("category","General"),request.form.get("isbn",""),quantity,price,request.form.get("supplier",""),book_id))
            if quantity_change:
                record_stock_movement(
                    con, book_id, request.form["title"],
                    "adjustment_in" if quantity_change > 0 else "adjustment_out",
                    abs(quantity_change), quantity,
                )
        flash("Book updated."); return redirect(url_for("books"))
    return render_template("book_form.html", book=book)

@app.route("/books/<int:book_id>/delete", methods=["POST"])
def delete_book(book_id):
    with db() as con:
        book = con.execute(
            "SELECT id,title,quantity FROM books WHERE id=?",
            (book_id,),
        ).fetchone()
        if book and book["quantity"] > 0:
            record_stock_movement(
                con, book_id, book["title"], "adjustment_out",
                book["quantity"], 0,
            )
        con.execute("DELETE FROM books WHERE id=?", (book_id,))
    flash("Book deleted."); return redirect(url_for("books"))

@app.route("/stock/<int:book_id>", methods=["POST"])
def stock_update(book_id):
    action=request.form.get("action"); amount=request.form.get("amount","0")
    if action not in ("in", "out"):
        flash("Choose stock in or stock out.")
        return redirect(url_for("books"))
    try: amount=int(amount)
    except ValueError: amount=0
    if amount<=0: flash("Enter a positive quantity."); return redirect(url_for("books"))
    with db() as con:
        row=con.execute("SELECT id,title,quantity FROM books WHERE id=?",(book_id,)).fetchone()
        if row:
            qty=row["quantity"] + amount if action=="in" else row["quantity"]-amount
            if qty<0: flash("Not enough stock available.")
            else:
                con.execute("UPDATE books SET quantity=? WHERE id=?",(qty,book_id))
                record_stock_movement(
                    con, book_id, row["title"],
                    "adjustment_in" if action == "in" else "adjustment_out",
                    amount, qty,
                )
                flash("Stock updated.")
    return redirect(url_for("books"))

@app.route("/stock/barcode", methods=["POST"])
def stock_update_by_barcode():
    isbn=request.form.get("isbn","")
    action=request.form.get("action","")
    normalized="".join(ch for ch in isbn if ch.isdigit() or ch.upper()=="X")
    try:
        amount=int(request.form.get("amount","0"))
    except ValueError:
        amount=0
    if action not in ("purchase","sell"):
        flash("Choose purchase or sell.")
        return redirect(url_for("books"))
    if amount<=0:
        flash("Enter a positive quantity.")
        return redirect(url_for("books"))
    with db() as con:
        book=con.execute("SELECT id,title,isbn,quantity,price,supplier FROM books WHERE replace(replace(isbn,'-',''),' ','')=?",(normalized,)).fetchone()
        if not book:
            flash("No book found for this barcode.")
            return redirect(url_for("books"))
        quantity=book["quantity"] + amount if action=="purchase" else book["quantity"]-amount
        if quantity<0:
            flash(f"Not enough stock available for {book['title']}.")
        else:
            con.execute("UPDATE books SET quantity=? WHERE id=?",(quantity,book["id"]))
            transaction_type = "purchase" if action == "purchase" else "sale"
            cursor = con.execute(
                """INSERT INTO inventory_transactions(
                       transaction_type,book_id,book_title,isbn,quantity,
                       unit_price,total_amount,supplier)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (
                    transaction_type, book["id"], book["title"], book["isbn"] or "",
                    amount, book["price"], amount * book["price"],
                    book["supplier"] or "" if transaction_type == "purchase" else "",
                ),
            )
            prefix = "PUR" if transaction_type == "purchase" else "SAL"
            invoice_no = "{}-{}-{:06d}".format(
                prefix, datetime.now().strftime("%Y%m%d"), cursor.lastrowid,
            )
            con.execute(
                "UPDATE inventory_transactions SET invoice_no=? WHERE id=?",
                (invoice_no, cursor.lastrowid),
            )
            record_stock_movement(
                con, book["id"], book["title"], transaction_type,
                amount, quantity, invoice_no,
            )
            flash(f"{'Purchased' if action=='purchase' else 'Sold'} {amount} copy/copies of {book['title']}.")
    return redirect(url_for("books"))

init_db()

@app.before_request
def require_login():
    public_routes = {"login", "register", "static"}
    if "user_id" not in session and request.endpoint not in public_routes:
        return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.")
            return redirect(url_for("login"))
        if not user["approved"] and not user["is_admin"]:
            flash("Your account is pending administrator approval.")
            return redirect(url_for("login"))
        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        session["user_email"] = user["email"]
        session["is_admin"] = bool(user["is_admin"])
        return redirect(url_for("dashboard"))
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        if not name or not email or not password:
            flash("Name, email and password are required.")
            return redirect(url_for("register"))
        if len(password) < 6:
            flash("Password must be at least 6 characters.")
            return redirect(url_for("register"))
        if password != confirm:
            flash("Passwords do not match.")
            return redirect(url_for("register"))
        with db() as con:
            if con.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
                flash("An account with this email already exists.")
                return redirect(url_for("register"))
            cursor = con.execute(
                "INSERT INTO users(name,email,password_hash,is_admin,approved) VALUES(?,?,?,?,0)",
                (name, email, generate_password_hash(password), 0),
            )
        flash("Registration submitted. Your account awaits administrator approval.")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/admin/users")
def admin_users():
    if not session.get("is_admin"):
        flash("Administrator access required.")
        return redirect(url_for("dashboard"))
    with db() as con:
        access_requests = con.execute(
            """SELECT r.id,r.reason,r.requested_at,u.name,u.email
               FROM admin_access_requests r
               JOIN users u ON u.id=r.user_id
               WHERE r.status='pending' AND u.approved=1 AND u.is_admin=0
               ORDER BY r.requested_at,r.id"""
        ).fetchall()
        pending = con.execute(
            "SELECT id,name,email FROM users WHERE approved=0 AND is_admin=0 ORDER BY id"
        ).fetchall()
        approved = con.execute(
            "SELECT id,name,email FROM users WHERE approved=1 AND is_admin=0 ORDER BY name"
        ).fetchall()
    return render_template(
        "admin_users.html", pending=pending, approved=approved,
        access_requests=access_requests,
    )


@app.route("/admin/users/<int:user_id>/<action>", methods=["POST"])
def admin_user_action(user_id, action):
    if not session.get("is_admin"):
        flash("Administrator access required.")
        return redirect(url_for("dashboard"))
    if action not in ("approve", "reject"):
        return redirect(url_for("admin_users"))
    with db() as con:
        user = con.execute("SELECT is_admin FROM users WHERE id=?", (user_id,)).fetchone()
        if user and not user["is_admin"]:
            if action == "approve":
                con.execute("UPDATE users SET approved=1 WHERE id=?", (user_id,))
                flash("User account approved.")
            else:
                con.execute("DELETE FROM users WHERE id=?", (user_id,))
                flash("Registration rejected.")
    return redirect(url_for("admin_users"))


@app.route("/admin/access-request", methods=["GET", "POST"])
def admin_access_request():
    with db() as con:
        current_user = con.execute(
            "SELECT is_admin FROM users WHERE id=?",
            (session["user_id"],),
        ).fetchone()
    if current_user and current_user["is_admin"]:
        session["is_admin"] = True
        return redirect(url_for("admin_users"))
    if request.method == "POST":
        reason = request.form.get("reason", "").strip()
        if not reason:
            flash("Please explain why you need administrator access.")
            return redirect(url_for("admin_access_request"))
        if len(reason) > 500:
            flash("The request reason must be 500 characters or fewer.")
            return redirect(url_for("admin_access_request"))
        with db() as con:
            pending = con.execute(
                "SELECT id FROM admin_access_requests WHERE user_id=? AND status='pending'",
                (session["user_id"],),
            ).fetchone()
            if pending:
                flash("You already have a pending administrator access request.")
                return redirect(url_for("admin_access_request"))
            try:
                con.execute(
                    "INSERT INTO admin_access_requests(user_id,reason) VALUES(?,?)",
                    (session["user_id"], reason),
                )
            except sqlite3.IntegrityError:
                flash("You already have a pending administrator access request.")
                return redirect(url_for("admin_access_request"))
        flash("Your administrator access request has been submitted.")
        return redirect(url_for("admin_access_request"))

    with db() as con:
        latest_request = con.execute(
            """SELECT status,reason,requested_at FROM admin_access_requests
               WHERE user_id=? ORDER BY id DESC LIMIT 1""",
            (session["user_id"],),
        ).fetchone()
    return render_template("admin_access_request.html", latest_request=latest_request)


@app.route("/admin/access-requests/<int:request_id>/<action>", methods=["POST"])
def admin_access_request_action(request_id, action):
    if not session.get("is_admin"):
        flash("Administrator access required.")
        return redirect(url_for("dashboard"))
    if action not in ("approve", "reject"):
        flash("Invalid administrator access decision.")
        return redirect(url_for("admin_users"))

    with db() as con:
        access_request = con.execute(
            """SELECT r.user_id,u.approved FROM admin_access_requests r
               JOIN users u ON u.id=r.user_id
               WHERE r.id=? AND r.status='pending'""",
            (request_id,),
        ).fetchone()
        if not access_request:
            flash("This request has already been processed or does not exist.")
            return redirect(url_for("admin_users"))
        if not access_request["approved"]:
            flash("The requester must have an approved account.")
            return redirect(url_for("admin_users"))
        if action == "approve":
            con.execute(
                "UPDATE users SET is_admin=1 WHERE id=?",
                (access_request["user_id"],),
            )
        con.execute(
            """UPDATE admin_access_requests
               SET status=?,reviewed_at=CURRENT_TIMESTAMP,reviewed_by=?
               WHERE id=? AND status='pending'""",
            ("approved" if action == "approve" else "rejected",
             session["user_id"], request_id),
        )
    flash("Administrator access granted." if action == "approve"
          else "Administrator access request rejected.")
    return redirect(url_for("admin_users"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__=="__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
