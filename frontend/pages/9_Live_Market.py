import os
import sys
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import render_auto_refresh_controls, request_api, require_login

st.set_page_config(page_title="Live Market", layout="wide")
require_login()
render_auto_refresh_controls("live_market")

st.title("Live Nepal Market")
st.caption("This page polls backend quotes on each refresh and builds a rolling intraday-style chart for selected NEPSE symbols.")

default_symbols = ["NABIL", "NTC", "NICA", "GBIME", "ADBL", "HIDCL", "NHPC", "UPPER"]
selected_symbols = st.multiselect(
    "Choose Nepal market symbols",
    options=default_symbols,
    default=default_symbols[:5],
)

if not selected_symbols:
    st.info("Select at least one symbol to view live market tracking.")
    st.stop()

response = request_api("POST", "/market/bulk", json=selected_symbols)
if response.status_code != 200:
    st.error(response.json().get("detail", "Could not load live market data."))
    st.stop()

payload = response.json()
snapshots = payload.get("snapshots", [])
provider = payload.get("provider", "unknown")
refresh_seconds = payload.get("refresh_seconds", "unknown")
st.caption(f"Backend provider: {provider} | Cache interval: {refresh_seconds} seconds")

timestamp = datetime.now().strftime("%H:%M:%S")
history_key = "live_market_history"
if history_key not in st.session_state:
    st.session_state[history_key] = []

for snapshot in snapshots:
    st.session_state[history_key].append(
        {
            "time": timestamp,
            "symbol": snapshot["symbol"],
            "current_price": snapshot["current_price"],
            "change_percent": snapshot.get("change_percent"),
            "provider": snapshot.get("provider"),
        }
    )

st.session_state[history_key] = st.session_state[history_key][-1000:]

history_df = pd.DataFrame(st.session_state[history_key])
live_chart = go.Figure()
for symbol in selected_symbols:
    symbol_df = history_df[history_df["symbol"] == symbol]
    if symbol_df.empty:
        continue
    live_chart.add_trace(
        go.Scatter(
            x=symbol_df["time"],
            y=symbol_df["current_price"],
            mode="lines+markers",
            name=symbol,
        )
    )

live_chart.update_layout(
    title="Rolling Live Price Chart",
    xaxis_title="Refresh Time",
    yaxis_title="Price (Rs.)",
    hovermode="x unified",
)
st.plotly_chart(live_chart, use_container_width=True)

table_df = pd.DataFrame(snapshots)
if not table_df.empty:
    numeric_cols = {"current_price": "Rs. {:,.2f}", "open_price": "Rs. {:,.2f}", "high_price": "Rs. {:,.2f}", "low_price": "Rs. {:,.2f}"}
    for column, template in numeric_cols.items():
        if column in table_df.columns:
            table_df[column] = table_df[column].map(lambda value: template.format(value) if pd.notna(value) else "N/A")
    if "change_percent" in table_df.columns:
        table_df["change_percent"] = table_df["change_percent"].map(lambda value: f"{value:,.2f}%" if pd.notna(value) else "N/A")
    st.dataframe(table_df, use_container_width=True)
