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
st.caption("Manage your demo balance with wallet methods like eSewa and Khalti, then download receipts for each transaction.")

wallet_response = request_api("GET", "/wallet")
if wallet_response.status_code != 200:
    st.error(wallet_response.json().get("detail", "Could not load wallet data."))
    st.stop()

wallet = wallet_response.json()
balance = wallet.get("balance", 0.0)

provider_map = {
    "eSewa": {
        "label": "eSewa",
        "title": "eSewa Wallet",
        "note": "Fast top-up and payment-style demo wallet flow.",
        "color": "#60bb46",
    },
    "Khalti": {
        "label": "Khalti",
        "title": "Khalti Wallet",
        "note": "Clean digital wallet demo flow for deposit and withdrawal.",
        "color": "#5C2D91",
    },
}

top1, top2 = st.columns([1.05, 1.95], gap="large")
with top1:
    st.metric("Available Balance", f"Rs. {balance:,.2f}")
    provider = st.radio(
        "Choose Wallet Method",
        options=list(provider_map.keys()),
        horizontal=True,
    )
    provider_info = provider_map[provider]
    st.markdown(
        f"""
        <div style="background:linear-gradient(135deg,{provider_info['color']}18 0%, #ffffff 100%);
                    border:1px solid {provider_info['color']}55;border-radius:18px;padding:16px;margin-bottom:14px;">
            <div style="font-size:1.05rem;font-weight:700;color:{provider_info['color']};">{provider_info['title']}</div>
            <div style="font-size:0.92rem;color:#5f5751;">{provider_info['note']}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    amount = st.number_input("Amount", min_value=1.0, value=1000.0, step=500.0)
    note = st.text_input("Note", value=f"{provider} wallet update")
    action1, action2 = st.columns(2)
    with action1:
        if st.button(f"Deposit via {provider}", use_container_width=True):
            response = request_api(
                "POST",
                "/wallet/deposit",
                json={"amount": amount, "note": note, "provider": provider},
            )
            if response.status_code == 200:
                refresh_user_data()
                st.success(response.json().get("message", "Deposit completed."))
                st.rerun()
            else:
                st.error(response.json().get("detail", "Deposit failed."))
    with action2:
        if st.button(f"Withdraw via {provider}", use_container_width=True):
            response = request_api(
                "POST",
                "/wallet/withdraw",
                json={"amount": amount, "note": note, "provider": provider},
            )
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
        if "provider" not in transactions.columns:
            transactions["provider"] = "Wallet"
        transactions["provider"] = transactions["provider"].fillna("Wallet")

        receipt_options = [
            f"{row['id']} | {row['provider']} | {row['transaction_type']} | Rs. {row['amount']:,.2f}"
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
            transactions[["timestamp", "provider", "transaction_type", "amount", "note"]],
            use_container_width=True,
            hide_index=True,
        )
