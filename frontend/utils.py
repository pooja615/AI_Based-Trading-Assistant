import os
import json
import re
import requests
import streamlit as st
import streamlit.components.v1 as components

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")


def is_valid_gmail(email: str) -> bool:
    """
    Validate Gmail address with specific rules:
    - Must end with @gmail.com
    - Local part (before @) must be 6–30 characters
    - No consecutive dots (..)
    - Cannot start or end with a dot
    """
    if not email or "@" not in email:
        return False
    
    local, domain = email.rsplit("@", 1)
    if domain.lower() != "gmail.com":
        return False
    
    if not (6 <= len(local) <= 30):
        return False
    
    if local.startswith(".") or local.endswith("."):
        return False
    
    if ".." in local:
        return False
    
    # Check for valid characters (alphanumeric, dot, underscore, hyphen)
    if not re.match(r"^[a-zA-Z0-9._-]+$", local):
        return False
    
    return True


def load_css():
    css_path = os.path.join(os.path.dirname(__file__), "style.css")
    with open(css_path, encoding="utf-8") as css_file:
        st.markdown(f"<style>{css_file.read()}</style>", unsafe_allow_html=True)


def init_session_state():
    defaults = {
        "token": None,
        "username": None,
        "user_data": None,
        "chat_history": [],
        "live_snapshots": [],
        "auth_view": "login",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def clear_session():
    st.session_state.token = None
    st.session_state.username = None
    st.session_state.user_data = None
    st.session_state.chat_history = []


def get_headers():
    if not st.session_state.get("token"):
        return {}
    return {"Authorization": f"Bearer {st.session_state.token}"}


def request_api(method: str, path: str, **kwargs):
    url = f"{API_URL}{path}"
    headers = kwargs.pop("headers", {})
    timeout = kwargs.pop("timeout", 20)
    try:
        response = requests.request(
            method=method,
            url=url,
            headers={**get_headers(), **headers},
            timeout=timeout,
            **kwargs,
        )
    except requests.exceptions.RequestException as exc:
        response = requests.Response()
        response.status_code = 503
        response._content = json.dumps({"detail": f"Backend request failed: {exc}"}).encode("utf-8")
        response.headers["Content-Type"] = "application/json"

    if response.status_code == 401:
        clear_session()
    return response


def refresh_user_data():
    if not st.session_state.get("token"):
        return None

    response = request_api("GET", "/users/me")
    if response.status_code == 200:
        st.session_state.user_data = response.json()
        st.session_state.username = st.session_state.user_data["username"]
        return st.session_state.user_data
    return None


def require_login():
    init_session_state()
    load_css()
    if not st.session_state.get("token"):
        st.warning("Please log in first.")
        st.stop()

    if refresh_user_data() is None:
        st.warning("Your session expired. Please log in again.")
        st.stop()

    user_data = st.session_state.user_data or {}
    st.sidebar.markdown(f"### Welcome, {st.session_state.username}")
    if user_data:
        st.sidebar.caption(f"Balance: Rs. {user_data.get('balance', 0):,.2f}")
    st.sidebar.markdown("Nepal market mode is active for NEPSE-focused guidance and demo trading.")
    if st.sidebar.button("Log Out", use_container_width=True):
        clear_session()
        st.rerun()


def render_auto_refresh_controls(key_prefix: str = "auto_refresh"):
    options = {
        "Off": 0,
        "15 sec": 15,
        "30 sec": 30,
        "1 min": 60,
        "5 min": 300,
    }
    label = st.sidebar.selectbox(
        "Auto Refresh",
        options=list(options.keys()),
        index=0,
        key=f"{key_prefix}_select",
    )
    seconds = options[label]
    if seconds > 0:
        components.html(
            f"""
            <script>
            setTimeout(function() {{
                window.parent.location.reload();
            }}, {seconds * 1000});
            </script>
            """,
            height=0,
        )
        st.sidebar.caption(f"This page refreshes every {seconds} seconds.")
    return seconds
