import os
import sys

import pandas as pd
import streamlit as st

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import request_api, require_login

st.set_page_config(page_title="Trade History", layout="wide")
require_login()

st.title("Transaction History")
response = request_api("GET", "/trade/history")

if response.status_code == 200:
    history = response.json()
    if not history:
        st.info("No transaction history found.")
    else:
        df = pd.DataFrame(history)
        df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.strftime("%Y-%m-%d %H:%M")
        df["price"] = df["price"].map(lambda value: f"Rs. {value:,.2f}")
        df["total_value"] = df["total_value"].map(lambda value: f"Rs. {value:,.2f}")
        st.dataframe(
            df[["timestamp", "trade_type", "symbol", "quantity", "price", "total_value"]],
            use_container_width=True,
        )
else:
    st.error(response.json().get("detail", "Could not fetch history."))
