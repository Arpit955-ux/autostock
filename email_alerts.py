"""
email_alerts.py — Low stock email alerts for AutoStock
Uses Gmail SMTP with App Password. Config stored in autostock.db.
"""

import smtplib
import sqlite3
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime

DB_PATH = "autostock.db"

# ── Config storage in DB ──────────────────────────────────────────────────────

def init_email_config():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS email_config (
        key TEXT PRIMARY KEY,
        value TEXT)""")
    # Defaults
    defaults = {
        "sender_email":    "arpit261444@gmail.com",
        "sender_password": "xogwdujchlcsnec",
        "recipient_email": "arpit261444@gmail.com",
        "alerts_enabled":  "1",
    }
    for k, v in defaults.items():
        conn.execute("INSERT OR IGNORE INTO email_config(key,value) VALUES(?,?)", (k, v))
    conn.commit()
    conn.close()

def get_email_config() -> dict:
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT key, value FROM email_config").fetchall()
    conn.close()
    return {r[0]: r[1] for r in rows}

def save_email_config(sender_email, sender_password, recipient_email, alerts_enabled: bool):
    conn = sqlite3.connect(DB_PATH)
    for k, v in [
        ("sender_email",    sender_email),
        ("sender_password", sender_password),
        ("recipient_email", recipient_email),
        ("alerts_enabled",  "1" if alerts_enabled else "0"),
    ]:
        conn.execute("INSERT OR REPLACE INTO email_config(key,value) VALUES(?,?)", (k, v))
    conn.commit()
    conn.close()

# ── Alert sent log ────────────────────────────────────────────────────────────

def init_alert_log():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS alert_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sent_at TEXT,
        recipient TEXT,
        item_count INTEGER,
        status TEXT,
        error TEXT)""")
    conn.commit()
    conn.close()

def log_alert(recipient, item_count, status, error=None):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO alert_log(sent_at,recipient,item_count,status,error) VALUES(?,?,?,?,?)",
        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), recipient, item_count, status, error)
    )
    conn.commit()
    conn.close()

def get_alert_log(limit=20):
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT * FROM alert_log ORDER BY sent_at DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(zip([c[0] for c in conn.execute("PRAGMA table_info(alert_log)").fetchall()], r))
            for r in rows] if rows else []

def get_alert_log_safe(limit=20):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.execute("SELECT id,sent_at,recipient,item_count,status,error FROM alert_log ORDER BY sent_at DESC LIMIT ?", (limit,))
    cols = [d[0] for d in cursor.description]
    rows = [dict(zip(cols, r)) for r in cursor.fetchall()]
    conn.close()
    return rows

# ── Email builder ─────────────────────────────────────────────────────────────

def _build_email_html(low_items: list[dict]) -> str:
    rows = ""
    for item in low_items:
        status = "🔴 Out of stock" if item["qty"] == 0 else "🟡 Low stock"
        rows += f"""
        <tr>
            <td style='padding:8px 12px;border-bottom:1px solid #eee'>{item['name']}</td>
            <td style='padding:8px 12px;border-bottom:1px solid #eee'>{item['type']}</td>
            <td style='padding:8px 12px;border-bottom:1px solid #eee;text-align:center'>{item['qty']}</td>
            <td style='padding:8px 12px;border-bottom:1px solid #eee;text-align:center'>{item['threshold']}</td>
            <td style='padding:8px 12px;border-bottom:1px solid #eee'>{status}</td>
        </tr>"""

    return f"""
    <html><body style='font-family:Arial,sans-serif;color:#222;max-width:600px;margin:auto'>
        <div style='background:#FF4B4B;padding:20px 24px;border-radius:8px 8px 0 0'>
            <h2 style='color:white;margin:0'>🚗 AutoStock — Low Stock Alert</h2>
            <p style='color:#ffe0e0;margin:4px 0 0'>{datetime.now().strftime("%d %B %Y, %I:%M %p")}</p>
        </div>
        <div style='background:#fff8f8;padding:16px 24px;border:1px solid #fdd'>
            <p style='margin:0'>⚠️ <strong>{len(low_items)} item(s)</strong> are at or below their restock threshold and need attention.</p>
        </div>
        <table style='width:100%;border-collapse:collapse;background:#fff'>
            <thead>
                <tr style='background:#f5f5f5'>
                    <th style='padding:10px 12px;text-align:left;border-bottom:2px solid #ddd'>Item</th>
                    <th style='padding:10px 12px;text-align:left;border-bottom:2px solid #ddd'>Type</th>
                    <th style='padding:10px 12px;text-align:center;border-bottom:2px solid #ddd'>Stock</th>
                    <th style='padding:10px 12px;text-align:center;border-bottom:2px solid #ddd'>Threshold</th>
                    <th style='padding:10px 12px;text-align:left;border-bottom:2px solid #ddd'>Status</th>
                </tr>
            </thead>
            <tbody>{rows}</tbody>
        </table>
        <div style='background:#f9f9f9;padding:14px 24px;border:1px solid #eee;border-top:none;border-radius:0 0 8px 8px'>
            <p style='margin:0;font-size:0.85rem;color:gray'>
                This alert was sent automatically by AutoStock Inventory Manager.<br>
                Login to your dashboard to place purchase orders.
            </p>
        </div>
    </body></html>"""

# ── Core send function ────────────────────────────────────────────────────────

def send_low_stock_alert(low_items: list[dict]) -> tuple[bool, str]:
    """
    Send low stock alert email.
    Returns (success: bool, message: str)
    """
    if not low_items:
        return False, "No low stock items to report."

    cfg = get_email_config()
    if cfg.get("alerts_enabled") == "0":
        return False, "Email alerts are disabled."

    sender    = cfg["sender_email"]
    password  = cfg["sender_password"]
    recipient = cfg["recipient_email"]

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"⚠️ AutoStock Alert: {len(low_items)} item(s) need restocking"
    msg["From"]    = f"AutoStock <{sender}>"
    msg["To"]      = recipient

    msg.attach(MIMEText(_build_email_html(low_items), "html"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
            smtp.login(sender, password)
            smtp.sendmail(sender, recipient, msg.as_string())
        log_alert(recipient, len(low_items), "sent")
        return True, f"✅ Alert sent to {recipient} for {len(low_items)} item(s)."
    except smtplib.SMTPAuthenticationError:
        err = "Gmail authentication failed. Check your App Password."
        log_alert(recipient, len(low_items), "failed", err)
        return False, f"❌ {err}"
    except Exception as e:
        err = str(e)
        log_alert(recipient, len(low_items), "failed", err)
        return False, f"❌ Failed to send: {err}"
