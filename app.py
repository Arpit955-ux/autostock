import streamlit as st
import pandas as pd
import plotly.express as px

import database as db
import utils
import invoice
from auth import require_login, show_user_badge, get_allowed_pages, is_admin
import email_alerts
import reorder_reminders

st.set_page_config(page_title="AutoStock — Inventory Manager", page_icon="🚗", layout="wide")

db.init_db()
db.seed_demo_data()

# ── Auth gate ────────────────────────────────────────────────────────────────
if not require_login():
    st.stop()

# ── Email alert init + auto-detect ───────────────────────────────────────────
email_alerts.init_email_config()
email_alerts.init_alert_log()
db.init_repair_jobs()
reorder_reminders.init_reorder_tables()
if is_admin():
    _cfg = email_alerts.get_email_config()
    if _cfg.get("alerts_enabled") == "1":
        _low = utils.get_low_stock_items(db.get_all_items())
        if _low and not st.session_state.get("_alert_sent_this_session"):
            _ok, _msg = email_alerts.send_low_stock_alert(_low)
            st.session_state["_alert_sent_this_session"] = True
            if _ok:
                st.toast(f"📧 Low stock alert emailed! ({len(_low)} items)", icon="✅")

for key in ["edit_id", "sell_id", "edit_customer_id", "edit_supplier_id", "add_order_supplier"]:
    if key not in st.session_state:
        st.session_state[key] = None

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🚗 AutoStock")
    st.caption("Vehicle & Parts Inventory")
    st.divider()
    show_user_badge()
    page = st.radio("Navigate", get_allowed_pages(), label_visibility="collapsed")
    st.divider()
    items     = db.get_all_items()
    low       = utils.get_low_stock_items(items)
    out       = utils.get_out_of_stock_items(items)
    customers = db.get_all_customers()
    suppliers = db.get_all_suppliers()
    st.metric("Total SKUs",      len(items))
    st.metric("Low stock",       len(low),  delta=f"-{len(low)}"  if low else None, delta_color="inverse")
    st.metric("Out of stock",    len(out),  delta=f"-{len(out)}"  if out else None, delta_color="inverse")
    st.metric("Customers",       len(customers))
    st.metric("Suppliers",       len(suppliers))
    st.metric("Inventory value", f"₹{utils.inventory_value(items):,.0f}")


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: INVENTORY
# ═══════════════════════════════════════════════════════════════════════════════
if page == "📦 Inventory":
    col_title, col_btn = st.columns([4, 1])
    with col_title:
        st.header("Inventory")
    with col_btn:
        if st.button("➕ Add item", use_container_width=True, type="primary"):
            st.session_state.edit_id = "new"

    items = db.get_all_items()
    low   = utils.get_low_stock_items(items)
    if low:
        names = ", ".join(i["name"] for i in low)
        st.warning(f"⚠️ **{len(low)} item(s) at or below low-stock threshold:** {names}")

    if st.session_state.edit_id is not None:
        is_new   = st.session_state.edit_id == "new"
        existing = None if is_new else db.get_item(st.session_state.edit_id)
        with st.expander("✏️ " + ("Add new item" if is_new else "Edit item"), expanded=True):
            with st.form("item_form"):
                c1, c2 = st.columns(2)
                with c1:
                    type_  = st.selectbox("Type", ["Vehicle","Part"],
                                          index=0 if not existing else ["Vehicle","Part"].index(existing["type"]))
                    name   = st.text_input("Name",         value=existing["name"]  if existing else "")
                    sku    = st.text_input("SKU / VIN",    value=existing["sku"]   if existing else "")
                    brand  = st.text_input("Brand / Make", value=existing["brand"] if existing else "")
                with c2:
                    year      = st.number_input("Year", min_value=1980, max_value=2030,
                                                value=int(existing["year"]) if existing and existing["year"] else 2023)
                    qty       = st.number_input("Quantity",  min_value=0, value=int(existing["qty"])   if existing else 1)
                    price     = st.number_input("Price (₹)", min_value=0.0, value=float(existing["price"]) if existing else 0.0, step=100.0)
                    threshold = st.number_input("Low-stock threshold", min_value=0, value=int(existing["threshold"]) if existing else 2)
                s1, s2 = st.columns([1,5])
                with s1: submitted = st.form_submit_button("💾 Save", type="primary")
                with s2: cancelled = st.form_submit_button("Cancel")
                if submitted:
                    y = int(year) if type_ == "Vehicle" else None
                    if not name.strip():
                        st.error("Name is required.")
                    else:
                        if is_new:
                            db.add_item(type_, name.strip(), sku.strip(), brand.strip(), y, qty, price, threshold)
                            st.success("Item added!")
                        else:
                            db.update_item(st.session_state.edit_id, type_, name.strip(), sku.strip(), brand.strip(), y, qty, price, threshold)
                            st.success("Item updated!")
                        st.session_state.edit_id = None
                        st.rerun()
                if cancelled:
                    st.session_state.edit_id = None
                    st.rerun()

    if st.session_state.sell_id is not None:
        item = db.get_item(st.session_state.sell_id)
        if item:
            with st.expander(f"🧾 Record sale — {item['name']}", expanded=True):
                with st.form("sell_form"):
                    st.caption(f"Currently in stock: **{item['qty']}**")
                    s_qty   = st.number_input("Qty to sell", min_value=1, max_value=item["qty"], value=1)
                    s_price = st.number_input("Sale price (₹)", min_value=0.0, value=float(item["price"]), step=100.0)
                    customers    = db.get_all_customers()
                    cust_options = ["— No customer —"] + [f"{c['name']} ({c['phone']})" for c in customers]
                    cust_select  = st.selectbox("Link to customer", cust_options)
                    customer_id  = None
                    if cust_select != "— No customer —":
                        customer_id = customers[cust_options.index(cust_select)-1]["id"]
                    st.info(f"Total: ₹{s_qty * s_price:,.0f}")
                    sc1, sc2 = st.columns([1,5])
                    with sc1: confirm     = st.form_submit_button("✅ Confirm", type="primary")
                    with sc2: cancel_sell = st.form_submit_button("Cancel")
                    if confirm:
                        if db.record_sale(st.session_state.sell_id, s_qty, s_price, customer_id):
                            st.success(f"Sale recorded! ₹{s_qty * s_price:,.0f}")
                            st.session_state.sell_id = None
                            st.rerun()
                        else:
                            st.error("Not enough stock.")
                    if cancel_sell:
                        st.session_state.sell_id = None
                        st.rerun()

    items = db.get_all_items()

    with st.expander("🔍 Search & Filters", expanded=True):
        fa, fb = st.columns([3, 1])
        with fa:
            search = st.text_input("Search", placeholder="Name, SKU, brand, compatibility…", label_visibility="collapsed")
        with fb:
            st.download_button("⬇️ Export CSV", data=utils.to_csv_bytes(utils.items_to_dataframe(items)),
                               file_name="inventory.csv", mime="text/csv", use_container_width=True)
        fc1, fc2, fc3 = st.columns(3)
        ftype  = fc1.selectbox("Type",  ["All types", "Vehicle", "Part"])
        fstock = fc2.selectbox("Stock", ["All stock", "In stock", "Low stock", "Out of stock"])
        fsort  = fc3.selectbox("Sort by", ["Name A-Z", "Price: Low→High", "Price: High→Low", "Stock: Low→High", "Newest first"])

        fc4, fc5, fc6, fc7 = st.columns(4)
        all_brands = sorted(set(i["brand"] for i in items if i.get("brand")))
        all_years  = sorted(set(str(i["year"]) for i in items if i.get("year")), reverse=True)
        fbrand = fc4.selectbox("Brand", ["All brands"] + all_brands)
        fyear  = fc5.selectbox("Year",  ["All years"]  + all_years)

        prices = [i["price"] for i in items if i.get("price")]
        pmin   = int(min(prices)) if prices else 0
        pmax   = int(max(prices)) if prices else 10000000
        if pmin == pmax: pmax = pmin + 1
        price_range = fc6.slider("Price range (₹)", pmin, pmax, (pmin, pmax),
                                  format="₹%d", key="inv_price_slider")
        fcompat = fc7.text_input("Compatibility", placeholder="e.g. Swift, Innova")

    filtered = items
    if search:
        q = search.lower()
        filtered = [i for i in filtered if
                    q in (i["name"] or "").lower() or
                    q in (i["sku"]  or "").lower() or
                    q in (i["brand"] or "").lower() or
                    q in (i.get("compatibility") or "").lower()]
    if ftype   != "All types":    filtered = [i for i in filtered if i["type"] == ftype]
    if fbrand  != "All brands":   filtered = [i for i in filtered if (i["brand"] or "") == fbrand]
    if fyear   != "All years":    filtered = [i for i in filtered if str(i.get("year") or "") == fyear]
    if fcompat.strip():
        q2 = fcompat.strip().lower()
        filtered = [i for i in filtered if q2 in (i.get("compatibility") or "").lower() or q2 in (i["name"] or "").lower()]
    filtered = [i for i in filtered if price_range[0] <= (i["price"] or 0) <= price_range[1]]
    if fstock == "Low stock":     filtered = [i for i in filtered if 0 < i["qty"] <= i["threshold"]]
    elif fstock == "In stock":    filtered = [i for i in filtered if i["qty"] > i["threshold"]]
    elif fstock == "Out of stock":filtered = [i for i in filtered if i["qty"] == 0]

    sort_map = {
        "Name A-Z":           lambda i: (i["name"] or "").lower(),
        "Price: Low→High":    lambda i: i["price"] or 0,
        "Price: High→Low":    lambda i: -(i["price"] or 0),
        "Stock: Low→High":    lambda i: i["qty"],
        "Newest first":       lambda i: i["id"] * -1,
    }
    filtered = sorted(filtered, key=sort_map[fsort])

    st.caption(f"Showing **{len(filtered)}** of **{len(items)}** items")

    st.divider()
    if not filtered:
        st.info("No items match your filters.")
    else:
        hc = st.columns([2.5,1,1.5,1.2,0.7,1.3,1.2,1.2])
        for col, label in zip(hc, ["Name","Type","SKU / VIN","Brand","Qty","Price (₹)","Stock","Actions"]):
            col.markdown(f"**{label}**")
        st.divider()
        for item in filtered:
            qty, threshold = item["qty"], item["threshold"]
            badge = "🔴 Out of stock" if qty==0 else ("🟡 Low" if qty<=threshold else "🟢 In stock")
            rc = st.columns([2.5,1,1.5,1.2,0.7,1.3,1.2,1.2])
            rc[0].write(item["name"]); rc[1].write(item["type"]); rc[2].write(item["sku"] or "—")
            rc[3].write(item["brand"] or "—"); rc[4].write(str(qty)); rc[5].write(f"₹{item['price']:,.0f}"); rc[6].write(badge)
            with rc[7]:
                bc1,bc2,bc3 = st.columns(3)
                if bc1.button("✏️", key=f"edit_{item['id']}", help="Edit"):
                    st.session_state.edit_id = item["id"]; st.session_state.sell_id = None; st.rerun()
                if bc2.button("🧾", key=f"sell_{item['id']}", help="Record sale", disabled=qty==0):
                    st.session_state.sell_id = item["id"]; st.session_state.edit_id = None; st.rerun()
                if bc3.button("🗑️", key=f"del_{item['id']}", help="Delete"):
                    db.delete_item(item["id"]); st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: ANALYTICS
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "📊 Analytics":
    st.header("📊 Analytics Dashboard")
    items = db.get_all_items(); sales = db.get_all_sales()
    m1,m2,m3,m4 = st.columns(4)
    m1.metric("Total SKUs", len(items)); m2.metric("Total Sales", len(sales))
    m3.metric("Inventory Value", f"₹{utils.inventory_value(items):,.0f}")
    m4.metric("Total Revenue",   f"₹{utils.total_revenue(sales):,.0f}")
    st.divider()
    if not sales:
        st.info("No sales data yet.")
    else:
        sales_df = utils.sales_to_dataframe(sales)
        sales_df["date"] = pd.to_datetime(sales_df["date"]); sales_df["day"] = sales_df["date"].dt.date
        c1,c2 = st.columns(2)
        with c1:
            st.subheader("Revenue Over Time")
            fig = px.line(sales_df.groupby("day")["total"].sum().reset_index(), x="day", y="total",
                          markers=True, labels={"day":"Date","total":"Revenue (₹)"}, color_discrete_sequence=["#FF4B4B"])
            fig.update_layout(margin=dict(l=0,r=0,t=10,b=0)); st.plotly_chart(fig, use_container_width=True)
        with c2:
            st.subheader("Sales by Type")
            fig2 = px.pie(sales_df.groupby("type")["qty"].sum().reset_index(), names="type", values="qty",
                          color_discrete_sequence=["#FF4B4B","#FFA07A"])
            fig2.update_layout(margin=dict(l=0,r=0,t=10,b=0)); st.plotly_chart(fig2, use_container_width=True)
        c3,c4 = st.columns(2)
        with c3:
            st.subheader("Top Selling Items")
            top_qty = sales_df.groupby("name")["qty"].sum().reset_index().sort_values("qty",ascending=True).tail(8)
            fig3 = px.bar(top_qty, x="qty", y="name", orientation="h",
                          labels={"qty":"Units Sold","name":"Item"}, color_discrete_sequence=["#FF4B4B"])
            fig3.update_layout(margin=dict(l=0,r=0,t=10,b=0)); st.plotly_chart(fig3, use_container_width=True)
        with c4:
            st.subheader("Top Items by Revenue")
            top_rev = sales_df.groupby("name")["total"].sum().reset_index().sort_values("total",ascending=True).tail(8)
            fig4 = px.bar(top_rev, x="total", y="name", orientation="h",
                          labels={"total":"Revenue (₹)","name":"Item"}, color_discrete_sequence=["#FFA07A"])
            fig4.update_layout(margin=dict(l=0,r=0,t=10,b=0)); st.plotly_chart(fig4, use_container_width=True)
    st.divider(); st.subheader("Inventory Breakdown")
    c5,c6 = st.columns(2)
    with c5:
        type_stock = {}
        for i in items: type_stock[i["type"]] = type_stock.get(i["type"],0) + i["qty"]
        fig5 = px.pie(names=list(type_stock.keys()), values=list(type_stock.values()),
                      color_discrete_sequence=["#FF4B4B","#FFA07A"])
        fig5.update_layout(margin=dict(l=0,r=0,t=10,b=0)); st.plotly_chart(fig5, use_container_width=True)
    with c6:
        low = utils.get_low_stock_items(items); out = utils.get_out_of_stock_items(items)
        ok  = [i for i in items if i["qty"] > i["threshold"]]
        fig6 = px.pie(names=["In Stock","Low Stock","Out of Stock"], values=[len(ok),len(low),len(out)],
                      color_discrete_sequence=["#00C851","#FFD700","#FF4B4B"])
        fig6.update_layout(margin=dict(l=0,r=0,t=10,b=0)); st.plotly_chart(fig6, use_container_width=True)


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: SALES
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "🧾 Sales":
    st.header("Sales History & Invoices")
    sales = db.get_all_sales(); rev = utils.total_revenue(sales)
    m1,m2,m3,m4 = st.columns(4)
    m1.metric("Total sales",   len(sales))
    m2.metric("Vehicle sales", len([s for s in sales if s["type"]=="Vehicle"]))
    m3.metric("Part sales",    len([s for s in sales if s["type"]=="Part"]))
    m4.metric("Total revenue", f"₹{rev:,.0f}")
    if not sales:
        st.info("No sales recorded yet.")
    else:
        with st.expander("🔍 Search & Filters", expanded=True):
            sa, sb = st.columns([3, 1])
            s_search = sa.text_input("Search", placeholder="Item name, customer…", label_visibility="collapsed")
            s_type   = sb.selectbox("Type", ["All types", "Vehicle", "Part"], label_visibility="collapsed")
            sc1, sc2, sc3 = st.columns(3)
            s_pay    = sc1.selectbox("Payment", ["All", "Cash", "Card", "UPI", "Finance"])
            s_sort   = sc2.selectbox("Sort by", ["Newest first", "Oldest first", "Total: High→Low", "Total: Low→High"])
            totals   = [s["total"] for s in sales]
            tmin, tmax = int(min(totals)), int(max(totals))
            if tmin == tmax: tmax = tmin + 1
            s_range  = sc3.slider("Total amount (₹)", tmin, tmax, (tmin, tmax), format="₹%d", key="sales_slider")

        fsales = sales
        if s_search:
            q = s_search.lower()
            fsales = [s for s in fsales if q in (s["name"] or "").lower() or q in (s.get("customer_name") or "").lower()]
        if s_type != "All types":
            fsales = [s for s in fsales if s["type"] == s_type]
        fsales = [s for s in fsales if s_range[0] <= s["total"] <= s_range[1]]
        sort_sales = {
            "Newest first":     lambda s: s["date"],
            "Oldest first":     lambda s: s["date"],
            "Total: High→Low":  lambda s: -s["total"],
            "Total: Low→High":  lambda s: s["total"],
        }
        fsales = sorted(fsales, key=sort_sales[s_sort], reverse=(s_sort == "Newest first"))
        st.caption(f"Showing **{len(fsales)}** of **{len(sales)}** sales")
        st.divider()
        hc = st.columns([2.5,1,0.6,1.2,1.2,1.5,1.5])
        for col, label in zip(hc, ["Item","Type","Qty","Price (₹)","Total (₹)","Customer","Invoice"]):
            col.markdown(f"**{label}**")
        st.divider()
        for s in fsales:
            customer = db.get_customer(s["customer_id"]) if s.get("customer_id") else None
            rc = st.columns([2.5,1,0.6,1.2,1.2,1.5,1.5])
            rc[0].write(s["name"]); rc[1].write(s["type"]); rc[2].write(str(s["qty"]))
            rc[3].write(f"₹{s['price']:,.0f}"); rc[4].write(f"₹{s['total']:,.0f}")
            rc[5].write(customer["name"] if customer else "—")
            with rc[6]:
                pdf_buf = invoice.generate_invoice(s, customer, invoice_no=f"INV-{s['id']:04d}")
                st.download_button("🧾 PDF", data=pdf_buf, file_name=f"invoice_{s['id']:04d}.pdf",
                                   mime="application/pdf", key=f"inv_{s['id']}")
        st.divider()
        st.download_button("⬇️ Export filtered sales CSV",
                           data=utils.to_csv_bytes(utils.sales_to_dataframe(fsales)),
                           file_name="autostock_sales.csv", mime="text/csv")


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: CUSTOMERS
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "👥 Customers":
    st.header("👥 Customer Database")
    col_title, col_btn = st.columns([4,1])
    with col_btn:
        if st.button("➕ Add customer", use_container_width=True, type="primary"):
            st.session_state.edit_customer_id = "new"

    if st.session_state.edit_customer_id is not None:
        is_new   = st.session_state.edit_customer_id == "new"
        existing = None if is_new else db.get_customer(st.session_state.edit_customer_id)
        with st.expander("✏️ " + ("Add new customer" if is_new else "Edit customer"), expanded=True):
            with st.form("customer_form"):
                c1,c2 = st.columns(2)
                with c1:
                    name    = st.text_input("Full Name", value=existing["name"]    if existing else "")
                    phone   = st.text_input("Phone",     value=existing["phone"]   if existing else "")
                    email   = st.text_input("Email",     value=existing["email"]   if existing else "")
                with c2:
                    address = st.text_input("Address",   value=existing["address"] if existing else "")
                    notes   = st.text_area("Notes",      value=existing["notes"]   if existing else "", height=100)
                s1,s2 = st.columns([1,5])
                with s1: submitted = st.form_submit_button("💾 Save", type="primary")
                with s2: cancelled = st.form_submit_button("Cancel")
                if submitted:
                    if not name.strip(): st.error("Name is required.")
                    else:
                        if is_new: db.add_customer(name.strip(),phone.strip(),email.strip(),address.strip(),notes.strip())
                        else: db.update_customer(st.session_state.edit_customer_id,name.strip(),phone.strip(),email.strip(),address.strip(),notes.strip())
                        st.success("Saved!"); st.session_state.edit_customer_id = None; st.rerun()
                if cancelled: st.session_state.edit_customer_id = None; st.rerun()

    customers = db.get_all_customers()
    all_sales = db.get_all_sales()
    cust_spent = {}
    for s in all_sales:
        if s.get("customer_id"):
            cust_spent[s["customer_id"]] = cust_spent.get(s["customer_id"], 0) + s["total"]

    with st.expander("🔍 Search & Filters", expanded=True):
        ca, cb = st.columns([3, 1])
        c_search = ca.text_input("Search", placeholder="Name, phone, email, address…", label_visibility="collapsed")
        c_sort   = cb.selectbox("Sort by", ["Name A-Z", "Most spent", "Newest first"], label_visibility="collapsed")
        cc1, cc2 = st.columns(2)
        c_has_purchase = cc1.selectbox("Purchase history", ["All customers", "Has purchases", "No purchases"])
        c_city         = cc2.text_input("City / Area", placeholder="e.g. Delhi, Mumbai")

    fcust = customers
    if c_search:
        q = c_search.lower()
        fcust = [c for c in fcust if
                 q in (c["name"] or "").lower() or
                 q in (c["phone"] or "").lower() or
                 q in (c["email"] or "").lower() or
                 q in (c["address"] or "").lower()]
    if c_city.strip():
        q3 = c_city.strip().lower()
        fcust = [c for c in fcust if q3 in (c["address"] or "").lower()]
    if c_has_purchase == "Has purchases":
        fcust = [c for c in fcust if cust_spent.get(c["id"], 0) > 0]
    elif c_has_purchase == "No purchases":
        fcust = [c for c in fcust if cust_spent.get(c["id"], 0) == 0]
    sort_cust = {
        "Name A-Z":     lambda c: (c["name"] or "").lower(),
        "Most spent":   lambda c: -cust_spent.get(c["id"], 0),
        "Newest first": lambda c: -(c["id"]),
    }
    fcust = sorted(fcust, key=sort_cust[c_sort])

    st.divider()
    if not fcust:
        st.info("No customers match your filters.")
    else:
        m1,m2 = st.columns(2)
        m1.metric("Total Customers", len(db.get_all_customers()))
        m2.metric("Customers with purchases", len(set(s["customer_id"] for s in all_sales if s.get("customer_id"))))
        st.caption(f"Showing **{len(fcust)}** of **{len(customers)}** customers")
        st.divider()
        for c in fcust:
            cust_sales  = db.get_customer_sales(c["id"])
            total_spent = sum(s["total"] for s in cust_sales)
            with st.expander(f"👤 {c['name']} — {c['phone'] or 'No phone'} | {len(cust_sales)} purchases | ₹{total_spent:,.0f} spent"):
                cc1,cc2 = st.columns(2)
                with cc1:
                    st.write(f"📧 {c['email'] or '—'}"); st.write(f"📍 {c['address'] or '—'}")
                    st.write(f"📝 {c['notes'] or '—'}"); st.caption(f"Customer since: {c['created']}")
                with cc2:
                    if cust_sales:
                        st.markdown("**Purchase history:**")
                        for s in cust_sales[:5]: st.write(f"• {s['name']} × {s['qty']} — ₹{s['total']:,.0f} on {s['date']}")
                        if len(cust_sales)>5: st.caption(f"...and {len(cust_sales)-5} more")
                    else: st.info("No purchases yet.")
                ec1,ec2 = st.columns([1,5])
                with ec1:
                    if st.button("✏️ Edit", key=f"cedit_{c['id']}"):
                        st.session_state.edit_customer_id = c["id"]; st.rerun()
                with ec2:
                    if st.button("🗑️ Delete", key=f"cdel_{c['id']}"):
                        db.delete_customer(c["id"]); st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: SUPPLIERS
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "🏭 Suppliers":
    st.header("🏭 Supplier Management")

    col_title, col_btn = st.columns([4,1])
    with col_btn:
        if st.button("➕ Add supplier", use_container_width=True, type="primary"):
            st.session_state.edit_supplier_id = "new"

    if st.session_state.edit_supplier_id is not None:
        is_new   = st.session_state.edit_supplier_id == "new"
        existing = None if is_new else db.get_supplier(st.session_state.edit_supplier_id)
        with st.expander("✏️ " + ("Add new supplier" if is_new else "Edit supplier"), expanded=True):
            with st.form("supplier_form"):
                c1,c2 = st.columns(2)
                with c1:
                    name           = st.text_input("Company Name",    value=existing["name"]           if existing else "")
                    contact_person = st.text_input("Contact Person",  value=existing["contact_person"] if existing else "")
                    phone          = st.text_input("Phone",           value=existing["phone"]          if existing else "")
                    email          = st.text_input("Email",           value=existing["email"]          if existing else "")
                with c2:
                    address  = st.text_input("Address",  value=existing["address"]  if existing else "")
                    category = st.selectbox("Category", ["Parts","Vehicles","Both","Other"],
                                            index=["Parts","Vehicles","Both","Other"].index(existing["category"]) if existing and existing["category"] in ["Parts","Vehicles","Both","Other"] else 0)
                    notes    = st.text_area("Notes", value=existing["notes"] if existing else "", height=80)
                s1,s2 = st.columns([1,5])
                with s1: submitted = st.form_submit_button("💾 Save", type="primary")
                with s2: cancelled = st.form_submit_button("Cancel")
                if submitted:
                    if not name.strip(): st.error("Company name is required.")
                    else:
                        if is_new: db.add_supplier(name.strip(),contact_person.strip(),phone.strip(),email.strip(),address.strip(),category,notes.strip())
                        else: db.update_supplier(st.session_state.edit_supplier_id,name.strip(),contact_person.strip(),phone.strip(),email.strip(),address.strip(),category,notes.strip())
                        st.success("Saved!"); st.session_state.edit_supplier_id = None; st.rerun()
                if cancelled: st.session_state.edit_supplier_id = None; st.rerun()

    # ── Purchase Order Form ───────────────────────────────────────────────────
    if st.session_state.add_order_supplier is not None:
        supplier = db.get_supplier(st.session_state.add_order_supplier)
        if supplier:
            with st.expander(f"🛒 New Purchase Order — {supplier['name']}", expanded=True):
                with st.form("order_form"):
                    items = db.get_all_items()
                    item_options = ["— Select item —"] + [f"{i['name']} (Stock: {i['qty']})" for i in items]
                    item_select  = st.selectbox("Item", item_options)
                    item_id, item_name = None, ""
                    if item_select != "— Select item —":
                        idx = item_options.index(item_select) - 1
                        item_id   = items[idx]["id"]
                        item_name = items[idx]["name"]
                    o_qty  = st.number_input("Quantity to order", min_value=1, value=1)
                    o_cost = st.number_input("Unit cost (₹)", min_value=0.0, value=0.0, step=100.0)
                    o_note = st.text_input("Notes (optional)")
                    st.info(f"Total cost: ₹{o_qty * o_cost:,.0f}")
                    oc1,oc2 = st.columns([1,5])
                    with oc1: o_submit = st.form_submit_button("✅ Place Order", type="primary")
                    with oc2: o_cancel = st.form_submit_button("Cancel")
                    if o_submit:
                        if not item_name: st.error("Please select an item.")
                        else:
                            db.add_purchase_order(st.session_state.add_order_supplier, item_id, item_name, o_qty, o_cost, o_note)
                            st.success("Purchase order placed!"); st.session_state.add_order_supplier = None; st.rerun()
                    if o_cancel: st.session_state.add_order_supplier = None; st.rerun()

    # ── Supplier list ─────────────────────────────────────────────────────────
    search    = st.text_input("🔍 Search suppliers", placeholder="Name, contact, category…")
    suppliers = db.get_all_suppliers()
    if search:
        q = search.lower()
        suppliers = [s for s in suppliers if q in s["name"].lower() or q in (s["contact_person"] or "").lower() or q in (s["category"] or "").lower()]

    st.divider()
    all_orders = db.get_all_purchase_orders()
    pending    = [o for o in all_orders if o["status"] == "Pending"]
    m1,m2,m3  = st.columns(3)
    m1.metric("Total Suppliers",    len(db.get_all_suppliers()))
    m2.metric("Total Orders",       len(all_orders))
    m3.metric("Pending Orders",     len(pending), delta=f"{len(pending)} pending" if pending else None, delta_color="inverse")

    st.divider()

    if not suppliers:
        st.info("No suppliers found.")
    else:
        for s in suppliers:
            orders      = db.get_supplier_orders(s["id"])
            total_spent = sum(o["total_cost"] for o in orders)
            with st.expander(f"🏭 {s['name']} — {s['category']} | {s['contact_person'] or '—'} | {len(orders)} orders | ₹{total_spent:,.0f} spent"):
                sc1,sc2 = st.columns(2)
                with sc1:
                    st.write(f"👤 {s['contact_person'] or '—'}"); st.write(f"📞 {s['phone'] or '—'}")
                    st.write(f"📧 {s['email'] or '—'}"); st.write(f"📍 {s['address'] or '—'}")
                    st.write(f"📝 {s['notes'] or '—'}"); st.caption(f"Added: {s['created']}")
                with sc2:
                    if orders:
                        st.markdown("**Recent orders:**")
                        for o in orders[:5]:
                            status_icon = "🟡" if o["status"]=="Pending" else "🟢"
                            st.write(f"{status_icon} {o['item_name']} × {o['qty']} — ₹{o['total_cost']:,.0f} ({o['status']})")
                            if o["status"] == "Pending":
                                if st.button(f"✅ Mark Received", key=f"recv_{o['id']}"):
                                    db.receive_purchase_order(o["id"]); st.rerun()
                    else:
                        st.info("No orders yet.")

                ac1,ac2,ac3 = st.columns([1.5,1,3])
                with ac1:
                    if st.button("🛒 New Order", key=f"order_{s['id']}", type="primary"):
                        st.session_state.add_order_supplier = s["id"]; st.rerun()
                with ac2:
                    if st.button("✏️ Edit", key=f"sedit_{s['id']}"):
                        st.session_state.edit_supplier_id = s["id"]; st.rerun()
                with ac3:
                    if st.button("🗑️ Delete", key=f"sdel_{s['id']}"):
                        db.delete_supplier(s["id"]); st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: STAFF MANAGEMENT  (admin only)
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "👤 Staff":
    if not is_admin():
        st.error("🔒 Admin access required.")
        st.stop()

    st.header("👤 Staff Management")

    tab1, tab2 = st.tabs(["All Staff", "Add Staff"])

    with tab1:
        users = db.get_all_users()
        current_id = st.session_state.get("user_id")
        if not users:
            st.info("No staff accounts found.")
        for u in users:
            is_self  = u["id"] == current_id
            color    = "🔴" if u["role"] == "admin" else "🔵"
            status   = "🟢" if u["is_active"] else "⛔"
            with st.expander(f"{status} {u['full_name']}  (@{u['username']})  {color} {u['role'].title()}"):
                st.caption(f"Created: {u['created']}   Last login: {u['last_login'] or 'Never'}")
                if is_self:
                    st.info("This is your own account.")
                col_r, col_a, col_p, col_d = st.columns(4)

                with col_r:
                    new_role = st.selectbox("Role", ["admin","salesperson"],
                                            index=0 if u["role"]=="admin" else 1,
                                            key=f"r_{u['id']}", disabled=is_self)
                    if st.button("Update", key=f"ur_{u['id']}", disabled=is_self):
                        db.change_user_role(u["id"], new_role); st.rerun()

                with col_a:
                    new_active = st.toggle("Active", value=bool(u["is_active"]),
                                           key=f"a_{u['id']}", disabled=is_self)
                    if st.button("Update", key=f"ua_{u['id']}", disabled=is_self):
                        db.toggle_user_active(u["id"], new_active); st.rerun()

                with col_p:
                    new_pwd = st.text_input("New password", type="password",
                                            placeholder="Leave blank to keep", key=f"p_{u['id']}")
                    if st.button("Reset", key=f"up_{u['id']}"):
                        if new_pwd:
                            db.update_user_password(u["id"], new_pwd)
                            st.success("Password updated.")
                        else:
                            st.warning("Enter a new password first.")

                with col_d:
                    st.markdown("&nbsp;", unsafe_allow_html=True)
                    if st.button("🗑️ Delete", key=f"del_{u['id']}", disabled=is_self):
                        db.delete_user(u["id"]); st.rerun()

    with tab2:
        st.subheader("Create New Staff Account")
        with st.form("add_staff_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            fn   = c1.text_input("Full Name *")
            uname = c2.text_input("Username *")
            c3, c4 = st.columns(2)
            pwd  = c3.text_input("Password *", type="password")
            role = c4.selectbox("Role", ["salesperson","admin"])
            if st.form_submit_button("➕ Create Account", type="primary"):
                if not all([fn, uname, pwd]):
                    st.error("All fields are required.")
                else:
                    ok, msg = db.add_user(uname, fn, pwd, role)
                    if ok: st.success(f"✅ {msg}"); st.rerun()
                    else:  st.error(f"❌ {msg}")

    # Change own password section
    st.divider()
    st.subheader("🔑 Change Your Password")
    with st.form("own_pwd_form", clear_on_submit=True):
        op1 = st.text_input("New password", type="password")
        op2 = st.text_input("Confirm password", type="password")
        if st.form_submit_button("Update My Password"):
            if not op1: st.error("Enter a password.")
            elif op1 != op2: st.error("Passwords don't match.")
            else:
                db.update_user_password(current_id, op1)
                st.success("✅ Your password has been updated.")


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: ALERTS  (admin only)
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "🔔 Alerts":
    if not is_admin():
        st.error("🔒 Admin access required.")
        st.stop()

    st.header("🔔 Low Stock Email Alerts")

    tab1, tab2, tab3 = st.tabs(["📋 Low Stock Now", "⚙️ Email Settings", "📜 Alert History"])

    # ── Tab 1: Current low stock + manual send ────────────────────────────────
    with tab1:
        items    = db.get_all_items()
        low      = utils.get_low_stock_items(items)
        out      = utils.get_out_of_stock_items(items)

        m1, m2, m3 = st.columns(3)
        m1.metric("Low Stock Items",     len(low),  delta=f"-{len(low)}"  if low else None, delta_color="inverse")
        m2.metric("Out of Stock Items",  len(out),  delta=f"-{len(out)}"  if out else None, delta_color="inverse")
        m3.metric("Total SKUs",          len(items))

        st.divider()

        if not low:
            st.success("✅ All items are sufficiently stocked. No alerts needed.")
        else:
            st.warning(f"⚠️ {len(low)} item(s) need restocking:")

            hc = st.columns([2.5, 1, 0.8, 0.8, 1.2])
            for col, label in zip(hc, ["Item Name", "Type", "Stock", "Threshold", "Status"]):
                col.markdown(f"**{label}**")
            st.divider()
            for item in low:
                badge = "🔴 Out of stock" if item["qty"] == 0 else "🟡 Low stock"
                rc = st.columns([2.5, 1, 0.8, 0.8, 1.2])
                rc[0].write(item["name"])
                rc[1].write(item["type"])
                rc[2].write(str(item["qty"]))
                rc[3].write(str(item["threshold"]))
                rc[4].write(badge)

            st.divider()
            cfg = email_alerts.get_email_config()
            if cfg.get("alerts_enabled") == "0":
                st.info("📧 Email alerts are currently **disabled**. Enable them in ⚙️ Email Settings.")
            else:
                col_btn, col_info = st.columns([1, 3])
                with col_btn:
                    if st.button("📧 Send Alert Now", type="primary", use_container_width=True):
                        with st.spinner("Sending email..."):
                            ok, msg = email_alerts.send_low_stock_alert(low)
                        if ok:
                            st.success(msg)
                            st.session_state["_alert_sent_this_session"] = True
                        else:
                            st.error(msg)
                with col_info:
                    st.info(f"Will send to **{cfg['recipient_email']}** listing all {len(low)} low-stock items.")

    # ── Tab 2: Email settings ─────────────────────────────────────────────────
    with tab2:
        st.subheader("⚙️ Email Configuration")
        cfg = email_alerts.get_email_config()

        with st.form("email_config_form"):
            c1, c2 = st.columns(2)
            sender_email    = c1.text_input("Sender Gmail",     value=cfg.get("sender_email", ""))
            recipient_email = c2.text_input("Recipient Email",  value=cfg.get("recipient_email", ""))
            sender_password = st.text_input("Gmail App Password",
                                            value=cfg.get("sender_password", ""),
                                            type="password",
                                            help="16-character App Password from myaccount.google.com/apppasswords")
            alerts_enabled  = st.toggle("Enable automatic alerts on app load",
                                        value=cfg.get("alerts_enabled") == "1")
            st.caption("⚠️ Auto-alerts fire once per session when low stock is detected on login.")

            s1, s2 = st.columns([1, 4])
            with s1:
                save_btn = st.form_submit_button("💾 Save Settings", type="primary")
            with s2:
                test_btn = st.form_submit_button("📧 Test Email")

            if save_btn:
                if not sender_email or not sender_password or not recipient_email:
                    st.error("All fields are required.")
                else:
                    email_alerts.save_email_config(sender_email, sender_password, recipient_email, alerts_enabled)
                    st.success("✅ Settings saved!")

            if test_btn:
                email_alerts.save_email_config(sender_email, sender_password, recipient_email, alerts_enabled)
                test_items = [{"name": "Test Item", "type": "Part", "qty": 1, "threshold": 5}]
                with st.spinner("Sending test email..."):
                    ok, msg = email_alerts.send_low_stock_alert(test_items)
                if ok:
                    st.success(f"✅ Test email sent! Check {recipient_email}")
                else:
                    st.error(msg)

    # ── Tab 3: Alert history ──────────────────────────────────────────────────
    with tab3:
        st.subheader("📜 Recent Alert History")
        logs = email_alerts.get_alert_log_safe(20)
        if not logs:
            st.info("No alerts have been sent yet.")
        else:
            for log in logs:
                icon = "✅" if log["status"] == "sent" else "❌"
                with st.expander(f"{icon} {log['sent_at']} — {log['item_count']} items — {log['status'].upper()}"):
                    st.write(f"**Recipient:** {log['recipient']}")
                    st.write(f"**Items alerted:** {log['item_count']}")
                    st.write(f"**Status:** {log['status']}")
                    if log["error"]:
                        st.error(f"Error: {log['error']}")


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: SERVICE / REPAIR JOBS
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "🔧 Service":
    STATUSES = ["Pending", "Diagnosed", "In Progress", "Waiting for Parts", "Done", "Cancelled"]
    STATUS_ICONS = {
        "Pending":           "🕐",
        "Diagnosed":         "🔍",
        "In Progress":       "🔧",
        "Waiting for Parts": "📦",
        "Done":              "✅",
        "Cancelled":         "❌",
    }
    STATUS_COLORS = {
        "Pending":           "#888",
        "Diagnosed":         "#1f77b4",
        "In Progress":       "#ff7f0e",
        "Waiting for Parts": "#9467bd",
        "Done":              "#2ca02c",
        "Cancelled":         "#d62728",
    }

    st.header("🔧 Service & Repair Jobs")

    # ── Summary metrics ───────────────────────────────────────────────────────
    jobs = db.get_all_repair_jobs()
    m1,m2,m3,m4,m5 = st.columns(5)
    m1.metric("Total Jobs",      len(jobs))
    m2.metric("Pending",         len([j for j in jobs if j["status"] == "Pending"]))
    m3.metric("In Progress",     len([j for j in jobs if j["status"] == "In Progress"]))
    m4.metric("Waiting Parts",   len([j for j in jobs if j["status"] == "Waiting for Parts"]))
    m5.metric("Done",            len([j for j in jobs if j["status"] == "Done"]))

    tab1, tab2 = st.tabs(["📋 All Jobs", "➕ New Job"])

    # ══════════════════════════════════════════════════════════════════════════
    # TAB 1 — All Jobs
    # ══════════════════════════════════════════════════════════════════════════
    with tab1:
        # Filters
        fa, fb, fc = st.columns([3, 1.5, 1.5])
        j_search  = fa.text_input("Search", placeholder="Job no, vehicle, customer, mechanic…", label_visibility="collapsed")
        j_status  = fb.selectbox("Status", ["All"] + STATUSES, label_visibility="collapsed")
        j_sort    = fc.selectbox("Sort", ["Newest first", "Oldest first", "Status"], label_visibility="collapsed")

        fjobs = jobs
        if j_search:
            q = j_search.lower()
            fjobs = [j for j in fjobs if
                     q in (j["job_no"] or "").lower() or
                     q in (j["vehicle_desc"] or "").lower() or
                     q in (j["vehicle_reg"] or "").lower() or
                     q in (j["customer_name"] or "").lower() or
                     q in (j["mechanic"] or "").lower()]
        if j_status != "All":
            fjobs = [j for j in fjobs if j["status"] == j_status]
        if j_sort == "Newest first":    fjobs = sorted(fjobs, key=lambda j: -j["id"])
        elif j_sort == "Oldest first":  fjobs = sorted(fjobs, key=lambda j:  j["id"])
        elif j_sort == "Status":        fjobs = sorted(fjobs, key=lambda j: STATUSES.index(j["status"]))

        st.caption(f"Showing **{len(fjobs)}** of **{len(jobs)}** jobs")
        st.divider()

        if not fjobs:
            st.info("No jobs match your filters.")

        for j in fjobs:
            icon  = STATUS_ICONS.get(j["status"], "")
            color = STATUS_COLORS.get(j["status"], "#888")
            parts = db.get_job_parts(j["id"])

            header = (f"{icon} **{j['job_no']}** — {j['vehicle_desc'] or 'Unknown vehicle'}"
                      f"  |  {j['customer_name'] or 'Walk-in'}  |  🔧 {j['mechanic'] or '—'}"
                      f"  |  ₹{j['total_cost']:,.0f}")

            with st.expander(header):
                # Status badge
                st.markdown(
                    f"<span style='background:{color};color:#fff;padding:3px 10px;"
                    f"border-radius:20px;font-size:0.8rem;font-weight:700'>"
                    f"{icon} {j['status']}</span>",
                    unsafe_allow_html=True
                )
                st.markdown("")

                info1, info2, info3 = st.columns(3)
                info1.markdown(f"**Vehicle:** {j['vehicle_desc'] or '—'}")
                info1.markdown(f"**Reg No:** {j['vehicle_reg'] or '—'}")
                info2.markdown(f"**Customer:** {j['customer_name'] or 'Walk-in'}")
                info2.markdown(f"**Phone:** {j.get('customer_phone') or '—'}")
                info3.markdown(f"**Created:** {j['created_date']}")
                info3.markdown(f"**Est. completion:** {j['est_completion'] or '—'}")
                if j.get("completed_date"):
                    info3.markdown(f"**Completed:** {j['completed_date']}")

                st.markdown(f"**Issue reported:** {j['issue'] or '—'}")
                if j.get("diagnosis"):
                    st.markdown(f"**Diagnosis:** {j['diagnosis']}")
                if j.get("notes"):
                    st.caption(f"Notes: {j['notes']}")

                # Parts used
                st.markdown("**Parts used:**")
                if parts:
                    ph = st.columns([2.5, 0.8, 1.2, 1.2, 0.8])
                    for col, lbl in zip(ph, ["Part", "Qty", "Unit ₹", "Total ₹", ""]):
                        col.markdown(f"**{lbl}**")
                    for p in parts:
                        pc = st.columns([2.5, 0.8, 1.2, 1.2, 0.8])
                        pc[0].write(p["part_name"])
                        pc[1].write(str(p["qty"]))
                        pc[2].write(f"₹{p['unit_price']:,.0f}")
                        pc[3].write(f"₹{p['total']:,.0f}")
                        if pc[4].button("🗑️", key=f"rmp_{p['id']}", help="Remove part"):
                            db.remove_part_from_job(p["id"]); st.rerun()
                else:
                    st.caption("No parts linked yet.")

                # Cost summary
                labour = j["labour_cost"] or 0
                parts_c = j["parts_cost"] or 0
                cc1, cc2, cc3 = st.columns(3)
                cc1.metric("Labour", f"₹{labour:,.0f}")
                cc2.metric("Parts",  f"₹{parts_c:,.0f}")
                cc3.metric("Total",  f"₹{labour + parts_c:,.0f}")

                st.divider()

                # ── Add part to job ───────────────────────────────────────────
                with st.expander("➕ Add Part to Job"):
                    with st.form(f"add_part_{j['id']}"):
                        all_items    = db.get_all_items()
                        part_options = ["— Custom part (not in inventory) —"] + \
                                       [f"{i['name']} (Stock: {i['qty']}, ₹{i['price']:,.0f})" for i in all_items]
                        p_select = st.selectbox("Select part", part_options)
                        p_name   = st.text_input("Part name (if custom)")
                        pc1, pc2 = st.columns(2)
                        p_qty    = pc1.number_input("Qty", min_value=1, value=1)
                        p_price  = pc2.number_input("Unit price (₹)", min_value=0.0, step=100.0)
                        if st.form_submit_button("Add Part", type="primary"):
                            item_id   = None
                            final_name = p_name.strip()
                            if p_select != "— Custom part (not in inventory) —":
                                idx       = part_options.index(p_select) - 1
                                item_id   = all_items[idx]["id"]
                                final_name = final_name or all_items[idx]["name"]
                                p_price   = p_price or all_items[idx]["price"]
                            if not final_name:
                                st.error("Enter a part name.")
                            else:
                                db.add_part_to_job(j["id"], item_id, final_name, p_qty, p_price)
                                st.success("Part added!"); st.rerun()

                # ── Update status ─────────────────────────────────────────────
                with st.expander("🔄 Update Job Status"):
                    with st.form(f"upd_job_{j['id']}"):
                        new_status  = st.selectbox("New status", STATUSES,
                                                    index=STATUSES.index(j["status"]))
                        new_diag    = st.text_area("Diagnosis / findings",
                                                    value=j.get("diagnosis") or "", height=70)
                        new_labour  = st.number_input("Labour cost (₹)", min_value=0.0,
                                                       value=float(j["labour_cost"] or 0), step=100.0)
                        new_notes   = st.text_area("Notes", value=j.get("notes") or "", height=60)
                        uc1, uc2 = st.columns([1, 4])
                        with uc1:
                            if st.form_submit_button("💾 Update", type="primary"):
                                db.update_repair_job_status(j["id"], new_status, new_diag, new_labour, new_notes)
                                st.success("Job updated!"); st.rerun()
                        with uc2:
                            if st.form_submit_button("🗑️ Delete Job"):
                                db.delete_repair_job(j["id"]); st.rerun()

    # ══════════════════════════════════════════════════════════════════════════
    # TAB 2 — New Job
    # ══════════════════════════════════════════════════════════════════════════
    with tab2:
        st.subheader("Create New Repair Job")
        customers = db.get_all_customers()
        cust_opts = ["— Walk-in / No customer —"] + [f"{c['name']} ({c['phone']})" for c in customers]

        with st.form("new_job_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            cust_sel     = c1.selectbox("Customer", cust_opts)
            mechanic     = c2.text_input("Assigned Mechanic *")

            c3, c4 = st.columns(2)
            vehicle_desc = c3.text_input("Vehicle *", placeholder="e.g. Honda City 2022 White")
            vehicle_reg  = c4.text_input("Reg / VIN", placeholder="e.g. DL01AB1234")

            issue        = st.text_area("Issue reported *", placeholder="Describe the problem…", height=80)

            c5, c6 = st.columns(2)
            est_date     = c5.date_input("Estimated completion")
            notes        = c6.text_area("Internal notes", height=68)

            if st.form_submit_button("🔧 Create Job", type="primary", use_container_width=True):
                if not vehicle_desc.strip() or not issue.strip() or not mechanic.strip():
                    st.error("Vehicle, issue, and mechanic are required.")
                else:
                    customer_id = None
                    if cust_sel != "— Walk-in / No customer —":
                        customer_id = customers[cust_opts.index(cust_sel) - 1]["id"]
                    job_no = db.add_repair_job(
                        customer_id, vehicle_desc.strip(), vehicle_reg.strip(),
                        issue.strip(), mechanic.strip(),
                        str(est_date), notes.strip(),
                        st.session_state.get("username", "")
                    )
                    st.success(f"✅ Job **{job_no}** created! Go to All Jobs tab to add parts and update status.")
                    st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: REORDER REMINDERS
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "📅 Reorder":
    reorder_reminders.show_reorder_reminders_page()
