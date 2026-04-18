import os
import sys

import pandas as pd
import streamlit as st

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import render_auto_refresh_controls, request_api, require_login

st.set_page_config(page_title="Notifications", layout="wide")
require_login()
render_auto_refresh_controls("notifications")

st.title("Notifications")
st.markdown("This feed shows your real account activity, wallet activity, and current AI trade signals.")

response = request_api("GET", "/notifications")
if response.status_code == 200:
    items = response.json()
    if not items:
        st.info("No notifications yet.")
    else:
        for item in items:
            timestamp = pd.to_datetime(item["timestamp"]).strftime("%Y-%m-%d %H:%M")
            title = item.get("title", item.get("notification_type", "Notification"))
            message = item.get("message", "")
            notification_type = item.get("notification_type", "System")

            body = f"**{title}**\n\n{message}\n\n`{timestamp}`"
            if notification_type == "Trade":
                st.success(body)
            elif notification_type == "Wallet":
                st.info(body)
            elif notification_type == "Signal":
                if "HOLD" in title.upper():
                    st.warning(body)
                elif "SELL" in title.upper():
                    st.error(body)
                else:
                    st.success(body)
            else:
                st.info(body)
else:
    st.error(response.json().get("detail", "Failed to load notifications."))
