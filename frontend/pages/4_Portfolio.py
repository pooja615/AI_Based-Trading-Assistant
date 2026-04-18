import os
import sys

import pandas as pd
import streamlit as st

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import request_api, require_login

st.set_page_config(page_title="Portfolio", layout="wide")
require_login()

st.title("My Portfolio")
response = request_api("GET", "/portfolio")

if response.status_code == 200:
    portfolio = response.json()
    if not portfolio:
        st.info("Your portfolio is currently empty.")
    else:
        df = pd.DataFrame(portfolio)
        df["average_price"] = df["average_price"].map(lambda value: f"Rs. {value:,.2f}")
        df["current_price"] = df["current_price"].map(lambda value: f"Rs. {value:,.2f}")
        df["profit_loss"] = df["profit_loss"].map(lambda value: f"Rs. {value:,.2f}")
        st.dataframe(
            df[["symbol", "quantity", "average_price", "current_price", "profit_loss"]],
            use_container_width=True,
        )
else:
    st.error(response.json().get("detail", "Could not fetch portfolio."))
