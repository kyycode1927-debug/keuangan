import sqlite3
import json
from flask import Flask, render_template, request, redirect, session
from datetime import datetime
from urllib.parse import urlparse

app = Flask(__name__)
app.secret_key = "rahasia_app"

USERS = {
    "admin": "test",
    "mama": "12345",
    "papa": "12345"
}

# ---------- DATABASE ----------
def get_db():
    return sqlite3.connect("database.db")

def migrate_db():
    """Tambah kolom time jika belum ada"""
    db = get_db()
    c = db.cursor()
    try:
        c.execute("ALTER TABLE transactions ADD COLUMN time TEXT DEFAULT '00:00'")
        db.commit()
        print("✓ Migration: kolom 'time' ditambahkan")
    except:
        pass  # Kolom sudah ada
    db.close()

def init_db():
    db = get_db()
    c = db.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user TEXT,
            type TEXT,
            amount INTEGER,
            description TEXT,
            date TEXT,
            time TEXT DEFAULT '00:00'
        )
    """)
    db.commit()
    db.close()

init_db()
migrate_db()
# ------------------------------

def _safe_next(next_page):
    """Pastikan redirect internal saja, fallback ke /dashboard."""
    if not next_page:
        return "/dashboard"
    parsed = urlparse(next_page)
    if parsed.netloc:  # kalau ada netloc berarti external -> block
        return "/dashboard"
    return next_page

@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form["username"]
        p = request.form["password"]
        if u in USERS and USERS[u] == p:
            session["user"] = u
            return redirect("/dashboard")
        return render_template("login.html", error="Login gagal")
    return render_template("login.html")

@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "user" not in session:
        return redirect("/")

    db = get_db()
    c = db.cursor()

    # INPUT DATA
    if request.method == "POST":
        from datetime import datetime as dt
        current_time = dt.now().strftime("%H:%M")
        c.execute("""
            INSERT INTO transactions (user, type, amount, description, date, time)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            session["user"],
            request.form["type"],
            int(request.form.get("amount", "0").replace(".", "")),
            request.form["description"],
            request.form["date"],
            current_time
        ))
        db.commit()
        db.close()
        
        # Ambil month, year, view dari form atau args agar tetap di tab yg sama
        month = request.form.get("month", request.args.get("month", datetime.now().strftime("%m")))
        year = request.form.get("year", request.args.get("year", datetime.now().strftime("%Y")))
        view = request.form.get("view", request.args.get("view", "month"))
        
        # Redirect ke url yang berisi query yang sama
        return redirect(f"/dashboard?month={month}&year={year}&view={view}")

    month = request.args.get("month", datetime.now().strftime("%m"))
    year = request.args.get("year", datetime.now().strftime("%Y"))
    view = request.args.get("view", "month")

    # LIST DATA
    c.execute("""
        SELECT id, type, amount, description, date, time
        FROM transactions
        WHERE user=? AND strftime('%Y', date)=? AND strftime('%m', date)=?
        ORDER BY date DESC, time DESC
    """, (session["user"], year, month))
    data = c.fetchall()

    # ================= GRAFIK =================
    labels = []
    balances = []
    
    if view == "month":
        c.execute("""
            SELECT date, type, amount
            FROM transactions
            WHERE user=? AND strftime('%Y', date)=? AND strftime('%m', date)=?
            ORDER BY date ASC
        """, (session["user"], year, month))
        rows = c.fetchall()
        saldo = 0
        for d, t, a in rows:
            saldo += a if t == "income" else -a
            labels.append(d)
            balances.append(saldo)
    else:
        month_names = ['Januari','Februari','Maret','April','Mei','Juni','Juli','Agustus','September','Oktober','November','Desember']
        nets = {f"{i:02d}": 0 for i in range(1,13)}
        c.execute("""
            SELECT strftime('%m', date) as mon, type, amount
            FROM transactions
            WHERE user=? AND strftime('%Y', date)=?
        """, (session["user"], year))
        rows = c.fetchall()
        for mon, t, a in rows:
            nets[mon] += a if t == "income" else -a
        saldo = 0
        for i in range(1, 13):
            m = f"{i:02d}"
            saldo += nets[m]
            labels.append(month_names[i-1])
            balances.append(saldo)

    # TOTAL
    if view == "month":
        c.execute("""
            SELECT
                SUM(CASE WHEN type='income' THEN amount ELSE 0 END),
                SUM(CASE WHEN type='expense' THEN amount ELSE 0 END)
            FROM transactions
            WHERE user=? AND strftime('%Y', date)=? AND strftime('%m', date)=?
        """, (session["user"], year, month))
    else:
        c.execute("""
            SELECT
                SUM(CASE WHEN type='income' THEN amount ELSE 0 END),
                SUM(CASE WHEN type='expense' THEN amount ELSE 0 END)
            FROM transactions
            WHERE user=? AND strftime('%Y', date)=?
        """, (session["user"], year))
    income, expense = c.fetchone()
    income = income or 0
    expense = expense or 0
    total = income - expense

    db.close()

    return render_template(
        "dashboard.html",
        data=data,
        month=month,
        year=year,
        view=view,
        income=income,
        expense=expense,
        total=total,
        labels=json.dumps(labels),
        balances=json.dumps(balances)
    )

@app.route("/delete/<int:id>", methods=["POST"])
def delete(id):
    if "user" not in session:
        return redirect("/")
    next_page = _safe_next(request.form.get("next") or request.referrer or "/dashboard")
    db = get_db()
    c = db.cursor()
    c.execute("DELETE FROM transactions WHERE id=? AND user=?", (id, session["user"]))
    db.commit()
    db.close()
    return redirect(next_page)

@app.route("/edit/<int:id>", methods=["GET", "POST"])
def edit(id):
    if "user" not in session:
        return redirect("/")

    db = get_db()
    c = db.cursor()

    if request.method == "POST":
        c.execute("""
            UPDATE transactions 
            SET type=?, amount=?, description=?, date=?
            WHERE id=? AND user=?
        """, (
            request.form["type"],
            int(request.form.get("amount", "0").replace(".", "")),
            request.form["description"],
            request.form["date"],
            id,
            session["user"]
        ))
        db.commit()
        
        # Use next param if ada, otherwise referrer
        next_page = _safe_next(request.form.get("next") or request.referrer or "/dashboard")
        db.close()
        return redirect(next_page)

    # hanya ambil data milik user yang login
    c.execute("SELECT type, amount, description, date, time FROM transactions WHERE id=? AND user=?", (id, session["user"]))
    data = c.fetchone()
    db.close()

    if not data:
        return redirect("/dashboard")

    # kirimkan next default supaya template bisa memasukkannya ke hidden input
    next_default = request.args.get("next") or request.referrer or f"/dashboard?month={request.args.get('month', datetime.now().strftime('%m'))}&year={request.args.get('year', datetime.now().strftime('%Y'))}&view={request.args.get('view','month')}"
    return render_template("edit.html", data=data, id=id, next=next_default)


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
