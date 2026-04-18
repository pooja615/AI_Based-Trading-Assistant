import streamlit as st

from utils import API_URL, clear_session, init_session_state, load_css, refresh_user_data, request_api

st.set_page_config(page_title="NexusTrade", layout="wide")
load_css()
init_session_state()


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
        st.rerun()

    st.markdown(
        "<h2 style='text-align: center; margin-top: 100px;'>Please select a page from the sidebar.</h2>",
        unsafe_allow_html=True,
    )
    st.caption(f"Backend connected to `{API_URL}`")


def render_auth_screen():
    st.markdown(
        "<h1 style='text-align: center; margin-top: 50px;'>NexusTrade (NEPSE Edu)</h1>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<p style='text-align: center; color: #a1a1aa;'>Institutional-grade trading simulation platform tailored for the Nepal Stock Exchange.</p>",
        unsafe_allow_html=True,
    )
    st.warning(
        "Disclaimer: This application is for educational purposes only. All funds and transactions are simulated."
    )
    st.caption(
        "For Nepal market live-style quotes, use `MARKET_DATA_PROVIDER=sharebazaar` or fallback Nepal sources. You can still use `alphavantage` or `twelvedata` for other markets."
    )

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<div class='glass-card'>", unsafe_allow_html=True)
        t_login, t_register, t_forgot = st.tabs(["Log In", "Register", "Forgot Password"])

        with t_login:
            l_username = st.text_input("Username", key="login_username")
            l_password = st.text_input("Password", type="password", key="login_password")
            if st.button("Log In", use_container_width=True):
                if not l_username or not l_password:
                    st.error("Please enter both username and password.")
                else:
                    response = request_api(
                        "POST",
                        "/login",
                        data={"username": l_username.strip(), "password": l_password},
                    )
                    if response.status_code == 200:
                        data = response.json()
                        st.session_state.token = data["access_token"]
                        st.session_state.username = l_username.strip()
                        refresh_user_data()
                        st.rerun()
                    else:
                        st.error(response.json().get("detail", "Invalid credentials."))

        with t_register:
            r_username = st.text_input("New Username", key="register_username")
            r_email = st.text_input("Email (optional)", key="register_email")
            r_password = st.text_input("New Password", type="password", key="register_password")
            if st.button("Register Account", use_container_width=True):
                if not r_username or not r_password:
                    st.error("Username and password are required.")
                else:
                    response = request_api(
                        "POST",
                        "/register",
                        json={
                            "username": r_username.strip(),
                            "email": r_email.strip() or None,
                            "password": r_password,
                        },
                    )
                    if response.status_code == 200:
                        st.success(
                            "Account created successfully. Your demo account now has Rs. 1,00,000 virtual capital."
                        )
                    else:
                        st.error(response.json().get("detail", "Registration failed."))

        with t_forgot:
            f_username = st.text_input("Username", key="forgot_username")
            if st.button("Generate Reset Code", use_container_width=True):
                if not f_username:
                    st.error("Enter your username to generate a reset code.")
                else:
                    response = request_api("POST", "/forgot-password", json={"username": f_username.strip()})
                    if response.status_code == 200:
                        data = response.json()
                        st.session_state.generated_reset_code = data["reset_token"]
                        st.success(data["message"])
                        st.info(
                            f"Demo reset code: `{data['reset_token']}` (valid for {data['expires_in_minutes']} minutes)"
                        )
                    else:
                        st.error(response.json().get("detail", "Could not generate reset code."))

            reset_code = st.text_input("Reset Code", key="reset_code")
            new_password = st.text_input("New Password", type="password", key="reset_new_password")
            if st.button("Reset Password", use_container_width=True):
                if not f_username or not reset_code or not new_password:
                    st.error("Username, reset code, and new password are required.")
                else:
                    response = request_api(
                        "POST",
                        "/reset-password",
                        json={
                            "username": f_username.strip(),
                            "reset_token": reset_code.strip(),
                            "new_password": new_password,
                        },
                    )
                    if response.status_code == 200:
                        st.success(response.json()["message"])
                    else:
                        st.error(response.json().get("detail", "Password reset failed."))

        st.markdown("</div>", unsafe_allow_html=True)


if st.session_state.token:
    render_authenticated_home()
else:
    render_auth_screen()
