"""reorder_reminders.py — Reorder Reminders & Scheduled Alerts for AutoStock."""

import sqlite3
import smtplib
import ssl
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import streamlit as st

DB_PATH = "autostock.db"


# ── DB helpers ────────────────────────────────────────────────────────────────

def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_reorder_tables():
    """Create tables needed for reorder reminders (safe to call every startup)."""
    with _conn() as conn:
        # Per-item reorder rules
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reorder_rules (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id     INTEGER UNIQUE NOT NULL,
                reorder_qty INTEGER DEFAULT 10,
                lead_days   INTEGER DEFAULT 3,
                notes       TEXT,
                created     TEXT DEFAULT (date('now')),
                FOREIGN KEY(item_id) REFERENCES items(id) ON DELETE CASCADE
            )
        """)
        # Log of every reminder sent / dismissed
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reorder_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id     INTEGER,
                item_name   TEXT,
                action      TEXT,          -- 'email_sent' | 'dismissed' | 'snoozed'
                note        TEXT,
                ts          TEXT DEFAULT (datetime('now')),
                snooze_until TEXT
            )
        """)
        # Scheduler config (single row, upserted)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reorder_schedule (
                id              INTEGER PRIMARY KEY CHECK(id=1),
                schedule_type   TEXT DEFAULT 'manual',   -- 'manual'|'daily'|'weekly'
                schedule_hour   INTEGER DEFAULT 9,
                schedule_day    INTEGER DEFAULT 1,        -- weekday 0=Mon for weekly
                last_run        TEXT,
                email_to        TEXT
            )
        """)
        # Insert default row if missing
        if not conn.execute("SELECT 1 FROM reorder_schedule WHERE id=1").fetchone():
            conn.execute("INSERT INTO reorder_schedule(id) VALUES(1)")


# ── Reorder rules CRUD ────────────────────────────────────────────────────────

def get_reorder_rule(item_id):
    with _conn() as conn:
        r = conn.execute("SELECT * FROM reorder_rules WHERE item_id=?", (item_id,)).fetchone()
        return dict(r) if r else None


def upsert_reorder_rule(item_id, reorder_qty, lead_days, notes=""):
    with _conn() as conn:
        existing = conn.execute("SELECT id FROM reorder_rules WHERE item_id=?", (item_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE reorder_rules SET reorder_qty=?,lead_days=?,notes=? WHERE item_id=?",
                (reorder_qty, lead_days, notes, item_id)
            )
        else:
            conn.execute(
                "INSERT INTO reorder_rules(item_id,reorder_qty,lead_days,notes) VALUES(?,?,?,?)",
                (item_id, reorder_qty, lead_days, notes)
            )


def delete_reorder_rule(item_id):
    with _conn() as conn:
        conn.execute("DELETE FROM reorder_rules WHERE item_id=?", (item_id,))


def get_all_reorder_rules():
    with _conn() as conn:
        return [dict(r) for r in conn.execute("""
            SELECT rr.*, i.name as item_name, i.qty as current_qty,
                   i.threshold, i.sku, i.type
            FROM reorder_rules rr
            JOIN items i ON rr.item_id = i.id
            ORDER BY i.name
        """)]


# ── Schedule config ───────────────────────────────────────────────────────────

def get_schedule():
    with _conn() as conn:
        r = conn.execute("SELECT * FROM reorder_schedule WHERE id=1").fetchone()
        return dict(r) if r else {}


def save_schedule(schedule_type, schedule_hour, schedule_day, email_to):
    with _conn() as conn:
        conn.execute("""
            UPDATE reorder_schedule
            SET schedule_type=?, schedule_hour=?, schedule_day=?, email_to=?
            WHERE id=1
        """, (schedule_type, schedule_hour, schedule_day, email_to))


def update_last_run():
    with _conn() as conn:
        conn.execute(
            "UPDATE reorder_schedule SET last_run=datetime('now') WHERE id=1"
        )


# ── Reminder log ──────────────────────────────────────────────────────────────

def log_action(item_id, item_name, action, note="", snooze_until=None):
    with _conn() as conn:
        conn.execute(
            "INSERT INTO reorder_log(item_id,item_name,action,note,snooze_until) VALUES(?,?,?,?,?)",
            (item_id, item_name, action, note, snooze_until)
        )


def get_reorder_log(limit=50):
    with _conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM reorder_log ORDER BY ts DESC LIMIT ?", (limit,)
        )]


def get_snoozed_items():
    """Items snoozed and snooze hasn't expired yet."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _conn() as conn:
        rows = conn.execute("""
            SELECT item_id, MAX(snooze_until) as snooze_until
            FROM reorder_log
            WHERE action='snoozed' AND snooze_until > ?
            GROUP BY item_id
        """, (now,)).fetchall()
    return {r["item_id"]: r["snooze_until"] for r in rows}


# ── Core logic — which items need reorder? ────────────────────────────────────

def get_items_needing_reorder():
    """
    Returns items whose qty <= threshold (low/out of stock).
    Merges with reorder_rules if available.
    """
    with _conn() as conn:
        rows = conn.execute("""
            SELECT i.*,
                   rr.reorder_qty, rr.lead_days, rr.notes as rule_notes
            FROM items i
            LEFT JOIN reorder_rules rr ON rr.item_id = i.id
            WHERE i.qty <= i.threshold
            ORDER BY i.qty ASC, i.name
        """).fetchall()
    return [dict(r) for r in rows]


def is_due_for_scheduled_run():
    """Check if the scheduler should fire right now based on config."""
    sched = get_schedule()
    if sched.get("schedule_type") == "manual":
        return False

    now = datetime.now()
    last_run_str = sched.get("last_run")
    last_run = datetime.fromisoformat(last_run_str) if last_run_str else None

    if sched["schedule_type"] == "daily":
        target_hour = int(sched.get("schedule_hour", 9))
        # Due if: past today's target hour AND (never run OR last run was yesterday or earlier)
        today_target = now.replace(hour=target_hour, minute=0, second=0, microsecond=0)
        if now >= today_target:
            if last_run is None or last_run.date() < now.date():
                return True

    elif sched["schedule_type"] == "weekly":
        target_day  = int(sched.get("schedule_day", 0))   # 0=Mon
        target_hour = int(sched.get("schedule_hour", 9))
        if now.weekday() == target_day:
            today_target = now.replace(hour=target_hour, minute=0, second=0, microsecond=0)
            if now >= today_target:
                if last_run is None or (now - last_run).days >= 7:
                    return True
    return False


# ── Email sending ─────────────────────────────────────────────────────────────

def _build_html_email(items):
    rows = ""
    for it in items:
        status = "🔴 Out of stock" if it["qty"] == 0 else "🟡 Low stock"
        reorder_qty = it.get("reorder_qty") or "—"
        lead_days   = it.get("lead_days") or "—"
        rows += f"""
        <tr>
          <td style="padding:8px;border-bottom:1px solid #eee">{it['name']}</td>
          <td style="padding:8px;border-bottom:1px solid #eee;text-align:center">{it['sku'] or '—'}</td>
          <td style="padding:8px;border-bottom:1px solid #eee;text-align:center">{it['qty']}</td>
          <td style="padding:8px;border-bottom:1px solid #eee;text-align:center">{it['threshold']}</td>
          <td style="padding:8px;border-bottom:1px solid #eee;text-align:center">{reorder_qty}</td>
          <td style="padding:8px;border-bottom:1px solid #eee;text-align:center">{lead_days} days</td>
          <td style="padding:8px;border-bottom:1px solid #eee;text-align:center">{status}</td>
        </tr>"""

    return f"""
    <html><body style="font-family:Arial,sans-serif;color:#222;max-width:700px;margin:auto">
      <div style="background:#1a1a2e;color:#fff;padding:20px 24px;border-radius:8px 8px 0 0">
        <h2 style="margin:0">🚗 AutoStock — Reorder Reminder</h2>
        <p style="margin:4px 0 0;opacity:.8;font-size:0.9rem">
          Generated on {datetime.now().strftime("%d %b %Y, %I:%M %p")}
        </p>
      </div>
      <div style="background:#fff3cd;border-left:4px solid #ffc107;padding:12px 16px;margin:16px 0;border-radius:4px">
        ⚠️ <strong>{len(items)} item(s)</strong> need restocking in your AutoStock inventory.
      </div>
      <table style="width:100%;border-collapse:collapse;font-size:0.9rem">
        <thead>
          <tr style="background:#f5f5f5">
            <th style="padding:10px 8px;text-align:left">Item</th>
            <th style="padding:10px 8px">SKU</th>
            <th style="padding:10px 8px">Current Qty</th>
            <th style="padding:10px 8px">Threshold</th>
            <th style="padding:10px 8px">Reorder Qty</th>
            <th style="padding:10px 8px">Lead Time</th>
            <th style="padding:10px 8px">Status</th>
          </tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
      <p style="color:#888;font-size:0.78rem;margin-top:24px">
        Sent by AutoStock Inventory Manager · Do not reply to this email.
      </p>
    </body></html>"""


def send_reorder_email(items, email_cfg: dict, to_email: str):
    """
    Send reorder reminder email.
    email_cfg must have: smtp_host, smtp_port, smtp_user, smtp_pass, from_email
    Returns (success: bool, message: str)
    """
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"⚠️ AutoStock Reorder Reminder — {len(items)} item(s) need restocking"
        msg["From"]    = email_cfg.get("from_email", email_cfg["smtp_user"])
        msg["To"]      = to_email

        plain = f"AutoStock Reorder Reminder\n\n{len(items)} item(s) need restocking:\n\n"
        for it in items:
            plain += f"• {it['name']} (SKU: {it['sku'] or '—'}) — Qty: {it['qty']}, Threshold: {it['threshold']}\n"

        msg.attach(MIMEText(plain, "plain"))
        msg.attach(MIMEText(_build_html_email(items), "html"))

        port = int(email_cfg.get("smtp_port", 587))
        ctx  = ssl.create_default_context()

        with smtplib.SMTP(email_cfg["smtp_host"], port, timeout=10) as s:
            s.ehlo()
            s.starttls(context=ctx)
            s.login(email_cfg["smtp_user"], email_cfg["smtp_pass"])
            s.sendmail(msg["From"], [to_email], msg.as_string())

        for it in items:
            log_action(it["id"], it["name"], "email_sent", f"Reorder reminder sent to {to_email}")
        update_last_run()
        return True, f"✅ Reorder reminder emailed to {to_email}!"
    except Exception as e:
        return False, f"❌ Email failed: {e}"


# ═══════════════════════════════════════════════════════════════════════════════
# STREAMLIT PAGE
# ═══════════════════════════════════════════════════════════════════════════════

def show_reorder_reminders_page():
    """Full Streamlit page for 📅 Reorder Reminders."""
    st.header("📅 Reorder Reminders")

    # Auto-run scheduled check (silent — fires at most once per session)
    if not st.session_state.get("_reorder_schedule_checked"):
        st.session_state["_reorder_schedule_checked"] = True
        if is_due_for_scheduled_run():
            items_due = get_items_needing_reorder()
            snoozed   = get_snoozed_items()
            items_due = [i for i in items_due if i["id"] not in snoozed]
            if items_due:
                sched = get_schedule()
                to_email = sched.get("email_to", "")
                if to_email:
                    # Pull email config from email_alerts if available
                    try:
                        import email_alerts
                        cfg = email_alerts.get_email_config()
                        if cfg.get("smtp_host"):
                            ok, msg = send_reorder_email(items_due, cfg, to_email)
                            st.toast(msg, icon="✅" if ok else "❌")
                    except Exception:
                        pass
                else:
                    st.toast(f"📅 Scheduled check: {len(items_due)} item(s) need reorder!", icon="⚠️")

    tab1, tab2, tab3, tab4 = st.tabs(["🔔 Alerts", "⚙️ Reorder Rules", "📅 Schedule", "📋 Log"])

    # ── TAB 1: IN-APP ALERTS ─────────────────────────────────────────────────
    with tab1:
        items_due = get_items_needing_reorder()
        snoozed   = get_snoozed_items()
        active    = [i for i in items_due if i["id"] not in snoozed]
        silenced  = [i for i in items_due if i["id"] in snoozed]

        if not items_due:
            st.success("✅ All items are above their reorder threshold. No action needed!")
        else:
            c1, c2, c3 = st.columns(3)
            c1.metric("Items needing reorder", len(items_due), delta=f"-{len(items_due)}", delta_color="inverse")
            c2.metric("Active alerts",  len(active))
            c3.metric("Snoozed",        len(silenced))

        if active:
            st.divider()
            st.subheader("🚨 Active Reorder Alerts")

            # Bulk email button
            sched = get_schedule()
            to_email = sched.get("email_to", "")
            col_e, col_s = st.columns([2, 3])
            with col_e:
                if st.button("📧 Email all reorder alerts now", type="primary", use_container_width=True):
                    if not to_email:
                        st.warning("Set a recipient email in the 📅 Schedule tab first.")
                    else:
                        try:
                            import email_alerts
                            cfg = email_alerts.get_email_config()
                            if not cfg.get("smtp_host"):
                                st.warning("Configure SMTP in the 🔔 Alerts page first.")
                            else:
                                ok, msg = send_reorder_email(active, cfg, to_email)
                                st.toast(msg, icon="✅" if ok else "❌")
                                st.rerun()
                        except Exception as ex:
                            st.error(f"Email error: {ex}")

            st.markdown("")

            for item in active:
                out_of_stock = item["qty"] == 0
                color = "#d62728" if out_of_stock else "#ff7f0e"
                label = "OUT OF STOCK" if out_of_stock else "LOW STOCK"
                rule  = get_reorder_rule(item["id"])

                with st.container(border=True):
                    h1, h2 = st.columns([5, 1])
                    with h1:
                        st.markdown(
                            f"**{item['name']}** &nbsp;"
                            f"<span style='background:{color};color:#fff;font-size:0.72rem;"
                            f"padding:2px 8px;border-radius:20px;font-weight:700'>{label}</span>",
                            unsafe_allow_html=True
                        )
                    with h2:
                        if st.button("🔕 Snooze 24h", key=f"snooze_{item['id']}"):
                            until = (datetime.now() + timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
                            log_action(item["id"], item["name"], "snoozed",
                                       "Snoozed for 24 hours", snooze_until=until)
                            st.toast(f"🔕 {item['name']} snoozed for 24h")
                            st.rerun()

                    m1, m2, m3, m4 = st.columns(4)
                    m1.metric("Current Stock", item["qty"])
                    m2.metric("Threshold",     item["threshold"])
                    m3.metric("Reorder Qty",   rule["reorder_qty"] if rule else "Not set")
                    m4.metric("Lead Time",      f"{rule['lead_days']} days" if rule else "Not set")

                    if rule and rule.get("notes"):
                        st.caption(f"📝 {rule['notes']}")

                    ba, bb = st.columns(2)
                    with ba:
                        if st.button(f"✅ Mark as Ordered", key=f"ord_{item['id']}", use_container_width=True):
                            log_action(item["id"], item["name"], "dismissed",
                                       "Manually marked as ordered")
                            st.toast(f"✅ {item['name']} marked as ordered!")
                            st.rerun()
                    with bb:
                        needed = (item["threshold"] - item["qty"] + (rule["reorder_qty"] if rule else 10))
                        st.info(f"💡 Suggest ordering **{max(needed, rule['reorder_qty'] if rule else 10)}** units")

        if silenced:
            with st.expander(f"🔕 Snoozed alerts ({len(silenced)})"):
                for item in silenced:
                    until = snoozed[item["id"]]
                    st.markdown(f"• **{item['name']}** — snoozed until `{until}`")
                    if st.button(f"Wake up {item['name']}", key=f"wake_{item['id']}"):
                        # Log a new non-snoozed entry to effectively un-snooze
                        log_action(item["id"], item["name"], "dismissed", "Snooze cancelled")
                        st.rerun()

    # ── TAB 2: REORDER RULES ─────────────────────────────────────────────────
    with tab2:
        st.subheader("⚙️ Reorder Rules")
        st.caption("Set how much to reorder and expected lead time for each item.")

        import database as db
        all_items = db.get_all_items()
        rules     = {r["item_id"]: r for r in get_all_reorder_rules()}

        # Add/edit rule
        with st.expander("➕ Add / Edit a Rule", expanded=True):
            with st.form("rule_form"):
                item_opts = [f"{i['name']} (SKU: {i['sku'] or '—'})" for i in all_items]
                sel = st.selectbox("Select item", item_opts)
                idx = item_opts.index(sel)
                chosen = all_items[idx]
                existing_rule = rules.get(chosen["id"])

                c1, c2 = st.columns(2)
                r_qty  = c1.number_input("Reorder quantity", min_value=1,
                                          value=int(existing_rule["reorder_qty"]) if existing_rule else 10)
                r_days = c2.number_input("Lead time (days)", min_value=1,
                                          value=int(existing_rule["lead_days"]) if existing_rule else 3)
                r_note = st.text_input("Notes (optional)",
                                        value=existing_rule["notes"] or "" if existing_rule else "")

                s1, s2 = st.columns([1, 4])
                if s1.form_submit_button("💾 Save Rule", type="primary"):
                    upsert_reorder_rule(chosen["id"], r_qty, r_days, r_note)
                    st.success(f"Rule saved for **{chosen['name']}**!")
                    st.rerun()
                if s2.form_submit_button("🗑️ Delete Rule"):
                    delete_reorder_rule(chosen["id"])
                    st.success("Rule deleted.")
                    st.rerun()

        st.divider()
        st.subheader("All Rules")
        all_rules = get_all_reorder_rules()
        if all_rules:
            import pandas as pd
            df = pd.DataFrame(all_rules)[["item_name", "sku", "current_qty", "threshold",
                                           "reorder_qty", "lead_days", "notes"]]
            df.columns = ["Item", "SKU", "Current Qty", "Threshold", "Reorder Qty", "Lead Days", "Notes"]
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("No reorder rules set yet. Add one above.")

    # ── TAB 3: SCHEDULE ──────────────────────────────────────────────────────
    with tab3:
        st.subheader("📅 Reminder Schedule")
        st.caption("Configure when AutoStock should automatically check and email reorder reminders.")

        sched = get_schedule()

        with st.form("schedule_form"):
            stype = st.selectbox(
                "Schedule type",
                ["manual", "daily", "weekly"],
                index=["manual", "daily", "weekly"].index(sched.get("schedule_type", "manual")),
                format_func=lambda x: {"manual": "⚡ Manual only", "daily": "📆 Daily", "weekly": "📅 Weekly"}[x]
            )

            col1, col2 = st.columns(2)
            s_hour = col1.number_input("Run at hour (24h)", min_value=0, max_value=23,
                                        value=int(sched.get("schedule_hour", 9)),
                                        disabled=(stype == "manual"))
            day_names = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
            s_day = col2.selectbox("Day of week (weekly only)", day_names,
                                    index=int(sched.get("schedule_day", 0)),
                                    disabled=(stype != "weekly"))

            s_email = st.text_input(
                "Send reminders to (email)",
                value=sched.get("email_to", ""),
                placeholder="manager@example.com"
            )

            st.info(
                "💡 **How it works:** AutoStock checks this schedule every time the app loads. "
                "If it's time to run, it sends a reorder email automatically — no separate server needed."
            )

            if st.form_submit_button("💾 Save Schedule", type="primary"):
                save_schedule(stype, s_hour, day_names.index(s_day), s_email)
                st.success("✅ Schedule saved!")
                st.rerun()

        # Show last run info
        st.divider()
        last_run = sched.get("last_run")
        if last_run:
            st.caption(f"🕐 Last automated run: `{last_run}`")
        else:
            st.caption("🕐 No automated run recorded yet.")

        if st.button("▶️ Run check & send email now", use_container_width=True):
            items_due = get_items_needing_reorder()
            snoozed   = get_snoozed_items()
            active    = [i for i in items_due if i["id"] not in snoozed]
            to_email  = sched.get("email_to", "")
            if not active:
                st.success("✅ Nothing to reorder right now.")
            elif not to_email:
                st.warning("Set a recipient email above first.")
            else:
                try:
                    import email_alerts
                    cfg = email_alerts.get_email_config()
                    if not cfg.get("smtp_host"):
                        st.warning("Configure SMTP in the 🔔 Alerts page first.")
                    else:
                        ok, msg = send_reorder_email(active, cfg, to_email)
                        st.toast(msg, icon="✅" if ok else "❌")
                        if ok:
                            st.rerun()
                except Exception as ex:
                    st.error(f"Error: {ex}")

    # ── TAB 4: LOG ───────────────────────────────────────────────────────────
    with tab4:
        st.subheader("📋 Reminder Log")
        log = get_reorder_log(limit=100)
        if log:
            import pandas as pd
            df = pd.DataFrame(log)[["ts", "item_name", "action", "note", "snooze_until"]]
            df.columns = ["Timestamp", "Item", "Action", "Note", "Snoozed Until"]
            df["Action"] = df["Action"].map({
                "email_sent": "📧 Email sent",
                "dismissed":  "✅ Dismissed",
                "snoozed":    "🔕 Snoozed",
            }).fillna(df["Action"])
            st.dataframe(df, use_container_width=True, hide_index=True)

            if st.button("🗑️ Clear log"):
                with _conn() as conn:
                    conn.execute("DELETE FROM reorder_log")
                st.success("Log cleared.")
                st.rerun()
        else:
            st.info("No activity logged yet.")
