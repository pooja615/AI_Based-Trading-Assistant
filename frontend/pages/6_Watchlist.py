import os
import sys

import streamlit as st

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import render_auto_refresh_controls, request_api, require_login

st.set_page_config(page_title="Watchlist", layout="wide")
require_login()
render_auto_refresh_controls("watchlist")

st.title("Watchlist")
st.caption("Quotes use the backend market-data provider and refresh based on server cache settings.")

input_col, button_col = st.columns([3, 1])
with input_col:
    new_symbol = st.text_input("Add to Watchlist", placeholder="NTC or NABIL").strip().upper()
with button_col:
    st.write("")
    st.write("")
    if st.button("Add", use_container_width=True):
        if not new_symbol:
            st.error("Enter a symbol before adding it to your watchlist.")
        else:
            response = request_api("POST", "/watchlist", json={"symbol": new_symbol})
            if response.status_code == 200:
                st.success(f"{new_symbol} added to watchlist.")
                st.rerun()
            else:
                st.error(response.json().get("detail", "Failed to add symbol."))

response = request_api("GET", "/watchlist")
if response.status_code == 200:
    watchlist = response.json()
    if not watchlist:
        st.info("Watchlist is empty.")
    else:
        for item in watchlist:
            col1, col2, col3 = st.columns([3, 2, 1])
            with col1:
                st.markdown(f"**{item['symbol']}**")
            with col2:
                st.write(f"Current price: Rs. {item['current_price']:,.2f}")
            with col3:
                if st.button("Remove", key=f"remove_{item['id']}"):
                    delete_response = request_api("DELETE", f"/watchlist/{item['id']}")
                    if delete_response.status_code == 200:
                        st.rerun()
                    else:
                        st.error(delete_response.json().get("detail", "Failed to remove item."))
else:
    st.error(response.json().get("detail", "Could not fetch watchlist."))
