"""auth.py — Login screen + session helpers for AutoStock."""
import streamlit as st
from database import authenticate_user

# Pages each role can see in the sidebar radio
ROLE_PAGES = {
    "admin":       ["📦 Inventory", "📊 Analytics", "🧾 Sales", "👥 Customers", "🏭 Suppliers", "👤 Staff", "🔔 Alerts", "🔧 Service", "📅 Reorder"],
    "salesperson": ["📦 Inventory", "🧾 Sales", "👥 Customers", "🔧 Service"],
}

def get_allowed_pages() -> list[str]:
    return ROLE_PAGES.get(st.session_state.get("user_role", "salesperson"), [])

def is_admin() -> bool:
    return st.session_state.get("user_role") == "admin"

def require_login() -> bool:
    """Show login screen if not authenticated. Returns True once logged in."""
    if st.session_state.get("logged_in"):
        return True
    _show_login()
    return False

def _show_login():
    st.markdown("""
        <div style='max-width:380px;margin:80px auto 0;text-align:center'>
            <div style='font-size:3rem'>🚗</div>
            <h2 style='margin:0.3rem 0 0.1rem'>AutoStock</h2>
            <p style='color:gray;margin:0'>Vehicle & Parts Inventory</p>
        </div>
    """, unsafe_allow_html=True)

    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        st.markdown("<br>", unsafe_allow_html=True)
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            login_btn = st.form_submit_button("Login", use_container_width=True, type="primary")

        if login_btn:
            if not username or not password:
                st.error("Enter both username and password.")
            else:
                user = authenticate_user(username, password)
                if user:
                    st.session_state.update({
                        "logged_in": True,
                        "user_id":   user["id"],
                        "username":  user["username"],
                        "full_name": user["full_name"],
                        "user_role": user["role"],
                    })
                    st.rerun()
                else:
                    st.error("❌ Invalid credentials or account disabled.")

        st.markdown(
            "<p style='text-align:center;color:gray;font-size:0.78rem;margin-top:0.8rem'>"
            "Default: <b>admin</b> / <b>admin123</b></p>",
            unsafe_allow_html=True
        )

def logout():
    for k in ["logged_in","user_id","username","full_name","user_role"]:
        st.session_state.pop(k, None)
    st.rerun()

def show_user_badge():
    """Renders the logged-in user badge + logout button in the sidebar."""
    role  = st.session_state.get("user_role", "")
    name  = st.session_state.get("full_name", "")
    color = "#d62728" if role == "admin" else "#1f77b4"
    label = "Admin" if role == "admin" else "Salesperson"

    st.sidebar.markdown(f"""
        <div style='background:{color}18;border-left:4px solid {color};
                    border-radius:6px;padding:0.5rem 0.75rem;margin-bottom:0.4rem'>
            <div style='font-weight:600'>👤 {name}</div>
            <span style='background:{color};color:#fff;font-size:0.68rem;font-weight:700;
                         padding:2px 8px;border-radius:20px;text-transform:uppercase;
                         letter-spacing:0.05em'>{label}</span>
        </div>
    """, unsafe_allow_html=True)

    if st.sidebar.button("🚪 Logout", use_container_width=True):
        logout()
