import re

import streamlit as st
from requests.exceptions import JSONDecodeError

from utils import API_URL, clear_session, init_session_state, load_css, refresh_user_data, request_api

st.set_page_config(page_title="NexusTrade", layout="wide", initial_sidebar_state="collapsed")
load_css()
init_session_state()

if "auth_view" not in st.session_state:
    st.session_state.auth_view = "login"
if "auth_notice" not in st.session_state:
    st.session_state.auth_notice = ""


def render_authenticated_home():
    user_data = refresh_user_data()

    st.sidebar.markdown(
        f"<h2 style='text-align:center;'>Welcome, {st.session_state.username}!</h2>",
        unsafe_allow_html=True,
    )
    if user_data:
        st.sidebar.markdown(
            f"<h3 style='text-align:center; color:#4CAF50;'>Balance: Rs. {user_data['balance']:,.2f}</h3>",
            unsafe_allow_html=True,
        )

    st.sidebar.markdown("---")
    st.sidebar.markdown(
        """
        *Navigate using the pages above.*
        <br><br>
        <small style="color: grey;">Educational Purpose Only</small>
        """,
        unsafe_allow_html=True,
    )
    st.sidebar.markdown("---")

    if st.sidebar.button("Log Out", use_container_width=True):
        clear_session()
        st.session_state.auth_view = "login"
        st.rerun()

    st.markdown(
        "<h2 style='text-align: center; margin-top: 100px;'>Please select a page from the sidebar.</h2>",
        unsafe_allow_html=True,
    )
    st.caption(f"Backend connected to `{API_URL}`")


def switch_auth_view(view: str):
    st.session_state.auth_view = view


def is_valid_email(email: str) -> bool:
    return bool(re.fullmatch(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$", email.strip()))


def handle_auth_success(access_token: str):
    st.session_state.token = access_token
    refresh_user_data()
    if st.session_state.user_data:
        st.session_state.username = st.session_state.user_data["username"]
    st.rerun()


def get_response_detail(response, fallback: str) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict):
            return payload.get("detail", fallback)
    except (ValueError, JSONDecodeError):
        pass

    text = (response.text or "").strip()
    return text or fallback


def render_auth_header():
    st.markdown("<div class='auth-center-shell'>", unsafe_allow_html=True)
    st.markdown("<h1 class='auth-main-title'>NexusTrade (NEPSE Edu)</h1>", unsafe_allow_html=True)
    st.markdown(
        "<p class='auth-main-subtitle'>Institutional-grade trading simulation platform tailored for the Nepal Stock Exchange.</p>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div class='auth-disclaimer'>Disclaimer: This application is for educational purposes only. All funds and transactions are simulated.</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <div class='auth-market-note'>
            For Nepal market live-style quotes, use fallback Nepal sources. You can still use other providers for other markets.
        </div>
        <div class='auth-badges'>
            <span>MARKET_DATA_PROVIDER=sharebazaar</span>
            <span>alphavantage</span>
            <span>twelvedata</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_auth_nav():
    login_active = "active" if st.session_state.auth_view == "login" else ""
    register_active = "active" if st.session_state.auth_view == "register" else ""
    forgot_active = "active" if st.session_state.auth_view == "forgot" else ""
    st.markdown(
        f"""
        <div class="auth-nav">
            <span class="auth-nav-item {login_active}">Log In</span>
            <span class="auth-nav-item {register_active}">Register</span>
            <span class="auth-nav-item {forgot_active}">Forgot Password</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    nav1, nav2, nav3 = st.columns(3, gap="small")
    if nav1.button("Log In", key="auth_nav_login", use_container_width=True):
        switch_auth_view("login")
        st.rerun()
    if nav2.button("Register", key="auth_nav_register", use_container_width=True):
        switch_auth_view("register")
        st.rerun()
    if nav3.button("Forgot Password", key="auth_nav_forgot", use_container_width=True):
        switch_auth_view("forgot")
        st.rerun()


def render_login_form():
    if st.session_state.auth_notice:
        st.success(st.session_state.auth_notice)
        st.session_state.auth_notice = ""

    with st.form("login_form", clear_on_submit=False):
        email = st.text_input("Email", placeholder="Enter your email", key="login_email")
        password = st.text_input("Password", type="password", placeholder="Enter your password", key="login_password")
        submitted = st.form_submit_button("Log In", use_container_width=True)

    if not submitted:
        return

    if not email or not password:
        st.error("Please enter your email and password.")
        return
    if not is_valid_email(email):
        st.error("Please enter a valid email address.")
        return

    response = request_api("POST", "/login", data={"username": email.strip().lower(), "password": password})
    if response.status_code == 200:
        handle_auth_success(response.json()["access_token"])
        return

    st.error(get_response_detail(response, "Invalid email or password."))


def render_register_form():
    with st.form("register_form", clear_on_submit=False):
        full_name = st.text_input("Full Name", placeholder="Enter your full name", key="register_full_name")
        email = st.text_input("Email", placeholder="Enter your email", key="register_email")
        password = st.text_input("Password", type="password", placeholder="Create a password", key="register_password")
        confirm_password = st.text_input(
            "Confirm Password",
            type="password",
            placeholder="Confirm your password",
            key="register_confirm_password",
        )
        submitted = st.form_submit_button("Register Account", use_container_width=True)

    if not submitted:
        return

    if not all([full_name, email, password, confirm_password]):
        st.error("Please fill in full name, email, password, and confirm password.")
        return
    if not is_valid_email(email):
        st.error("Please enter a valid email address.")
        return
    if password != confirm_password:
        st.error("Password and confirm password do not match.")
        return
    if len(password) < 6:
        st.error("Password must be at least 6 characters long.")
        return

    response = request_api(
        "POST",
        "/register",
        json={
            "full_name": full_name.strip(),
            "email": email.strip().lower(),
            "password": password,
        },
    )
    if response.status_code == 200:
        st.session_state.auth_notice = "Account has been activated successfully. Please log in with your email and password."
        switch_auth_view("login")
        st.rerun()
        return

    st.error(get_response_detail(response, "Registration failed."))


def render_forgot_password_form():
    with st.form("forgot_request_form", clear_on_submit=False):
        email = st.text_input("Email", placeholder="Enter your registered email", key="forgot_email")
        request_submitted = st.form_submit_button("Generate Reset Code", use_container_width=True)

    if request_submitted:
        if not email:
            st.error("Please enter your registered email.")
        elif not is_valid_email(email):
            st.error("Please enter a valid email address.")
        else:
            response = request_api("POST", "/forgot-password", json={"identifier": email.strip().lower()})
            if response.status_code == 200:
                data = response.json()
                st.success(data["message"])
                if data.get("reset_token"):
                    st.info(f"Reset code: `{data['reset_token']}`")
            else:
                st.error(get_response_detail(response, "Could not generate reset code."))

    with st.form("reset_password_form", clear_on_submit=False):
        email = st.text_input("Email", placeholder="Enter your registered email", key="reset_email")
        reset_code = st.text_input("Reset Code", placeholder="Enter reset code", key="reset_code")
        new_password = st.text_input(
            "New Password",
            type="password",
            placeholder="Enter new password",
            key="reset_new_password",
        )
        reset_submitted = st.form_submit_button("Reset Password", use_container_width=True)

    if not reset_submitted:
        return

    if not email or not reset_code or not new_password:
        st.error("Email, reset code, and new password are required.")
        return
    if not is_valid_email(email):
        st.error("Please enter a valid email address.")
        return
    if len(new_password) < 6:
        st.error("New password must be at least 6 characters long.")
        return

    response = request_api(
        "POST",
        "/reset-password",
        json={
            "identifier": email.strip().lower(),
            "reset_token": reset_code.strip(),
            "new_password": new_password,
        },
    )
    if response.status_code == 200:
        st.success(response.json()["message"])
        switch_auth_view("login")
        st.rerun()
        return

    st.error(get_response_detail(response, "Password reset failed."))


def render_auth_screen():
    render_auth_header()
    left, center, right = st.columns([1.1, 1.7, 1.1])
    with center:
        st.markdown("<div class='auth-card'>", unsafe_allow_html=True)
        render_auth_nav()
        if st.session_state.auth_view == "register":
            render_register_form()
        elif st.session_state.auth_view == "forgot":
            render_forgot_password_form()
        else:
            render_login_form()
        st.markdown("</div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)


if st.session_state.token:
    render_authenticated_home()
else:
    render_auth_screen()
