import os
import sys

import pandas as pd
import streamlit as st

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import refresh_user_data, render_auto_refresh_controls, request_api, require_login

st.set_page_config(page_title="Wallet", layout="wide")
require_login()
render_auto_refresh_controls("wallet")

st.title("Wallet")
st.caption("Manage your demo balance, add or withdraw funds, and review wallet activity.")

wallet_response = request_api("GET", "/wallet")
if wallet_response.status_code != 200:
    st.error(wallet_response.json().get("detail", "Could not load wallet data."))
    st.stop()

wallet = wallet_response.json()
balance = wallet.get("balance", 0.0)

top1, top2 = st.columns([1, 2])
with top1:
    st.metric("Available Balance", f"Rs. {balance:,.2f}")
    amount = st.number_input("Amount", min_value=1.0, value=1000.0, step=500.0)
    note = st.text_input("Note", value="Demo wallet update")
    action1, action2 = st.columns(2)
    with action1:
        if st.button("Deposit", use_container_width=True):
            response = request_api("POST", "/wallet/deposit", json={"amount": amount, "note": note})
            if response.status_code == 200:
                refresh_user_data()
                st.success(response.json().get("message", "Deposit completed."))
                st.rerun()
            else:
                st.error(response.json().get("detail", "Deposit failed."))
    with action2:
        if st.button("Withdraw", use_container_width=True):
            response = request_api("POST", "/wallet/withdraw", json={"amount": amount, "note": note})
            if response.status_code == 200:
                refresh_user_data()
                st.success(response.json().get("message", "Withdrawal completed."))
                st.rerun()
            else:
                st.error(response.json().get("detail", "Withdrawal failed."))
    if st.button("Reset Demo Balance", use_container_width=True):
        response = request_api("POST", "/wallet/reset")
        if response.status_code == 200:
            refresh_user_data()
            st.success(response.json().get("message", "Wallet reset completed."))
            st.rerun()
        else:
            st.error(response.json().get("detail", "Wallet reset failed."))

with top2:
    st.markdown("#### Wallet Activity")
    transactions = pd.DataFrame(wallet.get("transactions", []))
    if transactions.empty:
        st.info("No wallet transactions yet.")
    else:
        receipt_options = [
            f"{row['id']} | {row['transaction_type']} | Rs. {row['amount']:,.2f}"
            for _, row in transactions.iterrows()
        ]
        selected_receipt = st.selectbox("Download Receipt", receipt_options, index=0)
        selected_transaction_id = int(selected_receipt.split("|")[0].strip())
        receipt_response = request_api("GET", f"/wallet/receipt/{selected_transaction_id}")
        if receipt_response.status_code == 200:
            st.download_button(
                label="Download PDF Receipt",
                data=receipt_response.content,
                file_name=f"wallet-receipt-{selected_transaction_id}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        else:
            st.warning("Receipt is not available for this transaction yet.")

        transactions["timestamp"] = pd.to_datetime(transactions["timestamp"]).dt.strftime("%Y-%m-%d %H:%M")
        transactions["amount"] = transactions["amount"].map(lambda value: f"Rs. {value:,.2f}")
        st.dataframe(
            transactions[["timestamp", "transaction_type", "amount", "note"]],
            use_container_width=True,
            hide_index=True,
        )
