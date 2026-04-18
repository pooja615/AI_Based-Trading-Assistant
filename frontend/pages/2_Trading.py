import os
import sys

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import refresh_user_data, render_auto_refresh_controls, request_api, require_login

st.set_page_config(page_title="Trading", layout="wide")
require_login()
render_auto_refresh_controls("trading")

catalog_response = request_api("GET", "/market-meta/catalog")
catalog = catalog_response.json() if catalog_response.status_code == 200 else {}
category_names = list(catalog.keys()) or ["Nepal Banks", "Nepal Blue Chips", "Nepal Hydro", "Global Watch"]
default_category = "Nepal Banks" if "Nepal Banks" in category_names else category_names[0]

st.title("Trading Desk")
st.caption("Choose a market basket, review the latest quote, inspect the chart, then place buy or sell orders.")

filters_col, details_col = st.columns([1, 2])

with filters_col:
    selected_category = st.selectbox("Market Group", category_names, index=category_names.index(default_category))
    category_symbols = catalog.get(selected_category, ["NABIL", "NTC", "NICA", "GBIME", "ADBL", "HIDCL"])
    selected_symbol = st.selectbox("Symbol", category_symbols, index=0)
    manual_symbol = st.text_input("Or type custom symbol", value=selected_symbol).strip().upper()
    symbol = manual_symbol or selected_symbol
    quick_response = request_api("POST", "/market/bulk", json=category_symbols[:8])
    if quick_response.status_code == 200:
        quick_df = pd.DataFrame(quick_response.json().get("snapshots", []))
        if not quick_df.empty:
            quick_df["current_price"] = quick_df["current_price"].map(lambda value: f"Rs. {value:,.2f}")
            for column in ["open_price", "high_price", "low_price"]:
                if column in quick_df.columns:
                    quick_df[column] = quick_df[column].map(
                        lambda value: f"Rs. {value:,.2f}" if pd.notna(value) else "N/A"
                    )
            if "change_percent" in quick_df.columns:
                quick_df["change_percent"] = quick_df["change_percent"].map(
                    lambda value: f"{value:,.2f}%" if pd.notna(value) else "N/A"
                )
            st.markdown("#### Basket Snapshot")
            st.dataframe(
                quick_df[
                    [
                        "symbol",
                        "current_price",
                        "open_price",
                        "high_price",
                        "low_price",
                        "change_percent",
                        "provider",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )

with details_col:
    market_response = request_api("GET", f"/market/{symbol}")
    chart_response = request_api("GET", f"/market-meta/chart/{symbol}?points=40")
    prediction_response = request_api("GET", f"/ai/prediction/{symbol}")

    if market_response.status_code != 200:
        st.error("Could not load market data for this symbol.")
        st.stop()

    market_data = market_response.json()
    top1, top2, top3, top4, top5 = st.columns(5)
    top1.metric("Current Price", f"Rs. {market_data.get('current_price', 0):,.2f}")
    top2.metric("Open", f"Rs. {market_data.get('open_price', 0):,.2f}" if market_data.get("open_price") is not None else "N/A")
    top3.metric("High", f"Rs. {market_data.get('high_price', 0):,.2f}" if market_data.get("high_price") is not None else "N/A")
    top4.metric("Low", f"Rs. {market_data.get('low_price', 0):,.2f}" if market_data.get("low_price") is not None else "N/A")
    change_value = market_data.get("change_percent")
    top5.metric("Change", f"{change_value:,.2f}%" if change_value is not None else "N/A")

    st.caption(
        f"Provider: {market_data.get('provider', 'unknown')} | "
        f"Source: {market_data.get('data_source', 'unknown')} | "
        f"Cached: {market_data.get('cached', False)}"
    )

    if chart_response.status_code == 200:
        chart_payload = chart_response.json()
        points = pd.DataFrame(chart_payload.get("points", []))
        if not points.empty:
            figure = go.Figure(
                data=[
                    go.Candlestick(
                        x=points["time"],
                        open=points["open"],
                        high=points["high"],
                        low=points["low"],
                        close=points["close"],
                        name=symbol,
                    )
                ]
            )
            figure.update_layout(
                title=f"{symbol} Price Chart",
                xaxis_title="Date",
                yaxis_title="Price",
                margin=dict(l=0, r=0, t=40, b=0),
            )
            st.plotly_chart(figure, use_container_width=True)

    if prediction_response.status_code == 200:
        prediction = prediction_response.json()
        suggestion = prediction.get("suggestion", "HOLD")
        st.info(
            f"AI signal for {symbol}: {prediction.get('suggestion', 'HOLD')} "
            f"({prediction.get('confidence', 50)}% confidence)"
        )
        st.caption(prediction.get("reason", ""))
        if suggestion == "BUY":
            st.success(f"Suggested action: BUY {symbol} if the setup matches your plan.")
        elif suggestion == "SELL":
            st.error(f"Suggested action: SELL or reduce exposure in {symbol} if you already hold it.")
        else:
            st.warning(f"Suggested action: HOLD {symbol}. Wait for a clearer setup before trading.")
    else:
        suggestion = "HOLD"

    order_col, holdings_col = st.columns([1, 1])
    with order_col:
        st.markdown("#### Place Order")
        quantity = st.number_input("Quantity", min_value=10.0, value=10.0, step=10.0)
        estimated_value = market_data.get("current_price", 0) * quantity
        st.caption(f"Estimated order value: Rs. {estimated_value:,.2f}")
        st.caption("Minimum trade quantity is 10.")
        buy_button, sell_button = st.columns(2)
        with buy_button:
            if st.button("Buy", use_container_width=True):
                if quantity < 10:
                    st.error("Minimum buy quantity is 10.")
                else:
                    response = request_api("POST", "/trade/buy", json={"symbol": symbol, "quantity": quantity})
                    if response.status_code == 200:
                        refresh_user_data()
                        st.success(response.json().get("message", "Buy order completed."))
                    else:
                        st.error(response.json().get("detail", "Error executing buy order."))
        with sell_button:
            if st.button("Sell", use_container_width=True):
                if quantity < 10:
                    st.error("Minimum sell quantity is 10.")
                else:
                    response = request_api("POST", "/trade/sell", json={"symbol": symbol, "quantity": quantity})
                    if response.status_code == 200:
                        refresh_user_data()
                        st.success(response.json().get("message", "Sell order completed."))
                    else:
                        st.error(response.json().get("detail", "Error executing sell order."))

    with holdings_col:
        st.markdown("#### Your Holdings")
        portfolio_response = request_api("GET", "/portfolio")
        if portfolio_response.status_code == 200:
            portfolio = pd.DataFrame(portfolio_response.json())
            if portfolio.empty:
                st.info("No holdings yet.")
            else:
                portfolio = portfolio[portfolio["symbol"].isin(category_symbols + [symbol])]
                if portfolio.empty:
                    st.info("No holdings in this basket yet.")
                else:
                    portfolio["current_price"] = portfolio["current_price"].map(lambda value: f"Rs. {value:,.2f}")
                    portfolio["profit_loss"] = portfolio["profit_loss"].map(lambda value: f"Rs. {value:,.2f}")
                    st.dataframe(
                        portfolio[["symbol", "quantity", "current_price", "profit_loss"]],
                        use_container_width=True,
                        hide_index=True,
                    )
