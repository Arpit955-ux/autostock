import sqlite3
import hashlib
from datetime import datetime

DB_PATH = "autostock.db"

# ── Auth helpers ──────────────────────────────────────────────────────────────
def _hash(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_conn() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT, name TEXT, sku TEXT, brand TEXT,
            year INTEGER, qty INTEGER, price REAL, threshold INTEGER)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER, name TEXT, type TEXT,
            qty INTEGER, price REAL, total REAL, date TEXT,
            customer_id INTEGER)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT, phone TEXT, email TEXT,
            address TEXT, notes TEXT, created TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT, contact_person TEXT, phone TEXT,
            email TEXT, address TEXT, category TEXT,
            notes TEXT, created TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS purchase_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id INTEGER, item_id INTEGER,
            item_name TEXT, qty INTEGER, unit_cost REAL,
            total_cost REAL, status TEXT, date TEXT, notes TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','salesperson')),
            is_active INTEGER DEFAULT 1,
            created TEXT DEFAULT (date('now')),
            last_login TEXT)""")
        # Default admin (password: admin123) — created only on first run
        if not conn.execute("SELECT 1 FROM users WHERE username='admin'").fetchone():
            conn.execute("INSERT INTO users(username,full_name,password_hash,role) VALUES(?,?,?,?)",
                         ("admin","Administrator",_hash("admin123"),"admin"))

def seed_demo_data():
    with get_conn() as conn:
        if conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
            conn.executemany("INSERT INTO items(type,name,sku,brand,year,qty,price,threshold) VALUES(?,?,?,?,?,?,?,?)", [
                ("Vehicle","Toyota Camry","VIN001","Toyota",2022,3,2500000,1),
                ("Vehicle","Honda City","VIN002","Honda",2023,1,1800000,2),
                ("Part","Brake Pad Set","BP-101","Bosch",None,15,3500,3),
                ("Part","Air Filter","AF-202","Denso",None,2,1200,5),
            ])
        if conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
            conn.executemany("INSERT INTO customers(name,phone,email,address,notes,created) VALUES(?,?,?,?,?,?)", [
                ("Rahul Sharma","9876543210","rahul@email.com","Delhi","Regular customer", datetime.now().strftime("%Y-%m-%d")),
                ("Priya Patel","9123456780","priya@email.com","Mumbai","Prefers Honda", datetime.now().strftime("%Y-%m-%d")),
            ])
        if conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0] == 0:
            conn.executemany("INSERT INTO suppliers(name,contact_person,phone,email,address,category,notes,created) VALUES(?,?,?,?,?,?,?,?)", [
                ("Bosch Auto Parts","Ramesh Kumar","9811223344","ramesh@bosch.com","Delhi","Parts","Reliable supplier", datetime.now().strftime("%Y-%m-%d")),
                ("Honda Motors India","Suresh Verma","9922334455","suresh@honda.com","Mumbai","Vehicles","Official dealer", datetime.now().strftime("%Y-%m-%d")),
            ])

# ── Items ─────────────────────────────────────────────────────────────────────
def get_all_items():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM items ORDER BY type,name")]

def get_item(item_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        return dict(r) if r else None

def add_item(type_,name,sku,brand,year,qty,price,threshold):
    with get_conn() as conn:
        conn.execute("INSERT INTO items(type,name,sku,brand,year,qty,price,threshold) VALUES(?,?,?,?,?,?,?,?)",
                     (type_,name,sku,brand,year,qty,price,threshold))

def update_item(item_id,type_,name,sku,brand,year,qty,price,threshold):
    with get_conn() as conn:
        conn.execute("UPDATE items SET type=?,name=?,sku=?,brand=?,year=?,qty=?,price=?,threshold=? WHERE id=?",
                     (type_,name,sku,brand,year,qty,price,threshold,item_id))

def delete_item(item_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM items WHERE id=?", (item_id,))

def record_sale(item_id, qty, price, customer_id=None):
    item = get_item(item_id)
    if not item or item["qty"] < qty:
        return False
    with get_conn() as conn:
        conn.execute("UPDATE items SET qty=qty-? WHERE id=?", (qty, item_id))
        conn.execute("INSERT INTO sales(item_id,name,type,qty,price,total,date,customer_id) VALUES(?,?,?,?,?,?,?,?)",
                     (item_id, item["name"], item["type"], qty, price, qty*price,
                      datetime.now().strftime("%Y-%m-%d %H:%M"), customer_id))
    return True

def get_all_sales():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("""
            SELECT s.*, c.name as customer_name
            FROM sales s LEFT JOIN customers c ON s.customer_id = c.id
            ORDER BY s.date DESC""")]

# ── Customers ─────────────────────────────────────────────────────────────────
def get_all_customers():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM customers ORDER BY name")]

def get_customer(customer_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM customers WHERE id=?", (customer_id,)).fetchone()
        return dict(r) if r else None

def add_customer(name, phone, email, address, notes):
    with get_conn() as conn:
        conn.execute("INSERT INTO customers(name,phone,email,address,notes,created) VALUES(?,?,?,?,?,?)",
                     (name, phone, email, address, notes, datetime.now().strftime("%Y-%m-%d")))

def update_customer(customer_id, name, phone, email, address, notes):
    with get_conn() as conn:
        conn.execute("UPDATE customers SET name=?,phone=?,email=?,address=?,notes=? WHERE id=?",
                     (name, phone, email, address, notes, customer_id))

def delete_customer(customer_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM customers WHERE id=?", (customer_id,))

def get_customer_sales(customer_id):
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM sales WHERE customer_id=? ORDER BY date DESC", (customer_id,))]

# ── Suppliers ─────────────────────────────────────────────────────────────────
def get_all_suppliers():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM suppliers ORDER BY name")]

def get_supplier(supplier_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
        return dict(r) if r else None

def add_supplier(name, contact_person, phone, email, address, category, notes):
    with get_conn() as conn:
        conn.execute("INSERT INTO suppliers(name,contact_person,phone,email,address,category,notes,created) VALUES(?,?,?,?,?,?,?,?)",
                     (name, contact_person, phone, email, address, category, notes, datetime.now().strftime("%Y-%m-%d")))

def update_supplier(supplier_id, name, contact_person, phone, email, address, category, notes):
    with get_conn() as conn:
        conn.execute("UPDATE suppliers SET name=?,contact_person=?,phone=?,email=?,address=?,category=?,notes=? WHERE id=?",
                     (name, contact_person, phone, email, address, category, notes, supplier_id))

def delete_supplier(supplier_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM suppliers WHERE id=?", (supplier_id,))

# ── Purchase Orders ───────────────────────────────────────────────────────────
def get_all_purchase_orders():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("""
            SELECT po.*, s.name as supplier_name
            FROM purchase_orders po LEFT JOIN suppliers s ON po.supplier_id = s.id
            ORDER BY po.date DESC""")]

def get_supplier_orders(supplier_id):
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM purchase_orders WHERE supplier_id=? ORDER BY date DESC", (supplier_id,))]

def add_purchase_order(supplier_id, item_id, item_name, qty, unit_cost, notes):
    total_cost = qty * unit_cost
    with get_conn() as conn:
        conn.execute("INSERT INTO purchase_orders(supplier_id,item_id,item_name,qty,unit_cost,total_cost,status,date,notes) VALUES(?,?,?,?,?,?,?,?,?)",
                     (supplier_id, item_id, item_name, qty, unit_cost, total_cost,
                      "Pending", datetime.now().strftime("%Y-%m-%d %H:%M"), notes))

def receive_purchase_order(order_id):
    with get_conn() as conn:
        order = conn.execute("SELECT * FROM purchase_orders WHERE id=?", (order_id,)).fetchone()
        if order and order["status"] == "Pending":
            conn.execute("UPDATE purchase_orders SET status='Received' WHERE id=?", (order_id,))
            if order["item_id"]:
                conn.execute("UPDATE items SET qty=qty+? WHERE id=?", (order["qty"], order["item_id"]))
            return True
    return False

def delete_purchase_order(order_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM purchase_orders WHERE id=?", (order_id,))

# ── Users / Auth ──────────────────────────────────────────────────────────────
def authenticate_user(username: str, password: str):
    """Returns user dict if credentials valid + active, else None."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username=? AND password_hash=? AND is_active=1",
            (username, _hash(password))
        ).fetchone()
        if row:
            conn.execute("UPDATE users SET last_login=datetime('now') WHERE id=?", (row["id"],))
            return dict(row)
    return None

def get_all_users():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY created DESC")]

def add_user(username, full_name, password, role):
    try:
        with get_conn() as conn:
            conn.execute("INSERT INTO users(username,full_name,password_hash,role) VALUES(?,?,?,?)",
                         (username, full_name, _hash(password), role))
        return True, "User created."
    except Exception as e:
        return False, f"Username '{username}' already exists."

def update_user_password(user_id, new_password):
    with get_conn() as conn:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (_hash(new_password), user_id))

def toggle_user_active(user_id, is_active: bool):
    with get_conn() as conn:
        conn.execute("UPDATE users SET is_active=? WHERE id=?", (int(is_active), user_id))

def change_user_role(user_id, new_role):
    with get_conn() as conn:
        conn.execute("UPDATE users SET role=? WHERE id=?", (new_role, user_id))

def delete_user(user_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))

# ── Repair / Service Jobs ─────────────────────────────────────────────────────
def init_repair_jobs():
    with get_conn() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS repair_jobs (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            job_no          TEXT UNIQUE,
            customer_id     INTEGER,
            vehicle_desc    TEXT,
            vehicle_reg     TEXT,
            issue           TEXT,
            diagnosis       TEXT,
            mechanic        TEXT,
            status          TEXT DEFAULT 'Pending',
            labour_cost     REAL DEFAULT 0,
            parts_cost      REAL DEFAULT 0,
            total_cost      REAL DEFAULT 0,
            created_date    TEXT DEFAULT (date('now')),
            est_completion  TEXT,
            completed_date  TEXT,
            notes           TEXT,
            created_by      TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS repair_parts (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id      INTEGER NOT NULL,
            item_id     INTEGER,
            part_name   TEXT NOT NULL,
            qty         INTEGER DEFAULT 1,
            unit_price  REAL DEFAULT 0,
            total       REAL DEFAULT 0,
            FOREIGN KEY (job_id) REFERENCES repair_jobs(id))""")

def _next_job_no():
    with get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM repair_jobs").fetchone()[0]
        return f"JOB-{count+1:04d}"

def get_all_repair_jobs():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("""
            SELECT rj.*, c.name as customer_name, c.phone as customer_phone
            FROM repair_jobs rj
            LEFT JOIN customers c ON rj.customer_id = c.id
            ORDER BY rj.id DESC""")]

def get_repair_job(job_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM repair_jobs WHERE id=?", (job_id,)).fetchone()
        return dict(r) if r else None

def get_job_parts(job_id):
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM repair_parts WHERE job_id=?", (job_id,))]

def add_repair_job(customer_id, vehicle_desc, vehicle_reg, issue, mechanic, est_completion, notes, created_by):
    job_no = _next_job_no()
    with get_conn() as conn:
        conn.execute("""INSERT INTO repair_jobs
            (job_no,customer_id,vehicle_desc,vehicle_reg,issue,mechanic,est_completion,notes,created_by)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (job_no, customer_id, vehicle_desc, vehicle_reg, issue, mechanic, est_completion, notes, created_by))
        return job_no

def update_repair_job_status(job_id, status, diagnosis="", labour_cost=0, notes=""):
    completed = datetime.now().strftime("%Y-%m-%d") if status == "Done" else None
    with get_conn() as conn:
        conn.execute("""UPDATE repair_jobs SET
            status=?, diagnosis=?, labour_cost=?,
            completed_date=?, notes=?,
            total_cost=(SELECT COALESCE(SUM(total),0) FROM repair_parts WHERE job_id=?)+?
            WHERE id=?""",
            (status, diagnosis, labour_cost, completed, notes, job_id, labour_cost, job_id))

def add_part_to_job(job_id, item_id, part_name, qty, unit_price):
    total = qty * unit_price
    with get_conn() as conn:
        conn.execute("""INSERT INTO repair_parts(job_id,item_id,part_name,qty,unit_price,total)
            VALUES(?,?,?,?,?,?)""", (job_id, item_id, part_name, qty, unit_price, total))
        # deduct from inventory if linked
        if item_id:
            conn.execute("UPDATE items SET qty=qty-? WHERE id=? AND qty>=?", (qty, item_id, qty))
        # recalc total cost
        parts_total = conn.execute(
            "SELECT COALESCE(SUM(total),0) FROM repair_parts WHERE job_id=?", (job_id,)).fetchone()[0]
        labour = conn.execute(
            "SELECT labour_cost FROM repair_jobs WHERE id=?", (job_id,)).fetchone()[0] or 0
        conn.execute("UPDATE repair_jobs SET parts_cost=?, total_cost=? WHERE id=?",
                     (parts_total, parts_total + labour, job_id))

def remove_part_from_job(part_id):
    with get_conn() as conn:
        part = conn.execute("SELECT * FROM repair_parts WHERE id=?", (part_id,)).fetchone()
        if part:
            if part["item_id"]:
                conn.execute("UPDATE items SET qty=qty+? WHERE id=?", (part["qty"], part["item_id"]))
            conn.execute("DELETE FROM repair_parts WHERE id=?", (part_id,))
            parts_total = conn.execute(
                "SELECT COALESCE(SUM(total),0) FROM repair_parts WHERE job_id=?", (part["job_id"],)).fetchone()[0]
            labour = conn.execute(
                "SELECT labour_cost FROM repair_jobs WHERE id=?", (part["job_id"],)).fetchone()[0] or 0
            conn.execute("UPDATE repair_jobs SET parts_cost=?, total_cost=? WHERE id=?",
                         (parts_total, parts_total + labour, part["job_id"]))

def delete_repair_job(job_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM repair_parts WHERE job_id=?", (job_id,))
        conn.execute("DELETE FROM repair_jobs WHERE id=?", (job_id,))
