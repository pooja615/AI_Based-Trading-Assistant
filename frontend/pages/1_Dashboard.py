import os
import sys
from datetime import datetime

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import render_auto_refresh_controls, request_api, require_login

st.set_page_config(page_title="Dashboard", layout="wide")
require_login()
render_auto_refresh_controls("dashboard")

user_data = st.session_state.user_data
portfolio_response = request_api("GET", "/portfolio")
portfolio = portfolio_response.json() if portfolio_response.status_code == 200 else []

total_invested = sum(item["quantity"] * item["average_price"] for item in portfolio)
current_value = sum(item["quantity"] * item["current_price"] for item in portfolio)
total_pnl = sum(item["profit_loss"] for item in portfolio)

st.title("NexusTrade Dashboard")
st.caption("Nepal market watch is configured for live-style polling. Use sidebar auto refresh for near-live updates.")
st.markdown("<div class='hero-panel'>", unsafe_allow_html=True)

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Cash Balance", f"Rs. {user_data['balance']:,.2f}")
with col2:
    st.metric("Total Invested", f"Rs. {total_invested:,.2f}")
with col3:
    st.metric("Portfolio Value", f"Rs. {current_value:,.2f}")
with col4:
    st.metric("Total P/L", f"Rs. {total_pnl:,.2f}", delta=f"Rs. {total_pnl:,.2f}")
st.markdown("</div>", unsafe_allow_html=True)

st.markdown("---")
left_col, right_col = st.columns([2, 1])

with left_col:
    st.subheader("Current Holdings")
    if portfolio:
        df = pd.DataFrame(portfolio)
        chart_df = df.copy()
        chart_df["current_value"] = chart_df["quantity"] * chart_df["current_price"]

        pie_chart = px.pie(
            chart_df,
            names="symbol",
            values="current_value",
            title="Portfolio Allocation",
            hole=0.45,
        )
        st.plotly_chart(pie_chart, use_container_width=True)

        pnl_chart = px.bar(
            chart_df,
            x="symbol",
            y="profit_loss",
            color="profit_loss",
            color_continuous_scale=["#ef4444", "#f59e0b", "#10b981"],
            title="Holding Profit / Loss",
        )
        st.plotly_chart(pnl_chart, use_container_width=True)

        df["average_price"] = df["average_price"].map(lambda value: f"Rs. {value:,.2f}")
        df["current_price"] = df["current_price"].map(lambda value: f"Rs. {value:,.2f}")
        df["profit_loss"] = df["profit_loss"].map(lambda value: f"Rs. {value:,.2f}")
        st.dataframe(
            df[["symbol", "quantity", "average_price", "current_price", "profit_loss"]],
            use_container_width=True,
        )
    else:
        st.info("No active holdings yet. Buy a stock from the Trading page to get started.")

with right_col:
    st.subheader("AI Snapshot")
    symbols_to_check = [item["symbol"] for item in portfolio[:3]] or ["NABIL", "NTC", "CIT"]
    for symbol in symbols_to_check:
        with st.spinner(f"Analyzing {symbol}..."):
            prediction_response = request_api("GET", f"/ai/prediction/{symbol}")
        if prediction_response.status_code == 200:
            prediction = prediction_response.json()
            st.write(
                f"**{symbol}**: {prediction.get('suggestion', 'HOLD')} "
                f"({prediction.get('confidence', 50)}% confidence)"
            )
            st.caption(f"Predicted price: Rs. {prediction.get('predicted_price', 0):,.2f}")
            st.caption(prediction.get("reason", ""))
        else:
            st.caption(f"AI snapshot unavailable for {symbol}.")

st.markdown("---")
st.subheader("Live Market Snapshot")
default_symbols = ["NABIL", "NTC", "NICA", "GBIME", "ADBL", "HIDCL", "NHPC", "UPPER"]
portfolio_symbols = [item["symbol"] for item in portfolio]
available_symbols = list(dict.fromkeys(default_symbols + portfolio_symbols))
selected_snapshot_symbols = st.multiselect(
    "Choose symbols for dashboard charts",
    options=available_symbols,
    default=available_symbols,
)
snapshot_symbols = selected_snapshot_symbols or available_symbols
snapshot_response = request_api("POST", "/market/bulk", json=snapshot_symbols)
if snapshot_response.status_code == 200:
    snapshots = snapshot_response.json().get("snapshots", [])
    if snapshots:
        market_df = pd.DataFrame(snapshots)
        timestamp = datetime.now().strftime("%H:%M:%S")
        for snapshot in snapshots:
            st.session_state.live_snapshots.append(
                {
                    "time": timestamp,
                    "symbol": snapshot["symbol"],
                    "current_price": snapshot["current_price"],
                    "volume": snapshot.get("volume"),
                    "previous_close": snapshot.get("previous_close"),
                    "change_percent": snapshot.get("change_percent"),
                }
            )
        st.session_state.live_snapshots = st.session_state.live_snapshots[-400:]

        st.markdown("---")
        st.subheader("Focused Market Graph")
        focus_col, range_col = st.columns([2, 2])
        with focus_col:
            focus_symbol = st.selectbox("Focus Symbol", snapshot_symbols, index=0, key="dashboard_focus_symbol")
        with range_col:
            range_option = st.radio(
                "Range",
                options=["1D", "5D", "1M", "1Y", "5Y", "Max"],
                horizontal=True,
                key="dashboard_range",
            )

        range_points = {"1D": 24, "5D": 40, "1M": 60, "1Y": 120, "5Y": 180, "Max": 240}
        focus_snapshot = next((item for item in snapshots if item["symbol"] == focus_symbol), snapshots[0])
        chart_response = request_api("GET", f"/market-meta/chart/{focus_symbol}?points={range_points[range_option]}")
        chart_points = pd.DataFrame(chart_response.json().get("points", [])) if chart_response.status_code == 200 else pd.DataFrame()

        live_focus_df = pd.DataFrame(st.session_state.live_snapshots)
        live_focus_df = live_focus_df[live_focus_df["symbol"] == focus_symbol].copy() if not live_focus_df.empty else pd.DataFrame()

        if range_option == "1D" and not live_focus_df.empty:
            focus_df = live_focus_df.rename(columns={"time": "label", "current_price": "close"}).copy()
            focus_df["open"] = focus_df["close"].shift(1).fillna(focus_df["close"])
            focus_df["high"] = focus_df[["open", "close"]].max(axis=1) * 1.003
            focus_df["low"] = focus_df[["open", "close"]].min(axis=1) * 0.997
            focus_df["volume"] = focus_df["volume"].fillna(0)
            focus_df["label"] = focus_df["label"].astype(str)
        elif not chart_points.empty:
            focus_df = chart_points.copy()
            focus_df["label"] = pd.to_datetime(focus_df["time"]).dt.strftime("%b %d")
            focus_df["volume"] = focus_df["volume"].fillna(0)
        else:
            focus_df = pd.DataFrame()

        price_change = focus_snapshot.get("change_percent")
        price_color = "#1f8a5c" if (price_change or 0) >= 0 else "#d1495b"
        stat1, stat2 = st.columns([2, 3])
        with stat1:
            st.markdown(
                f"""
                <div class="glass-card">
                    <div style="font-size:1rem; color:var(--muted); font-weight:600;">{focus_symbol}</div>
                    <div style="font-size:3rem; font-weight:800; margin-top:0.4rem;">Rs. {focus_snapshot.get('current_price', 0):,.2f}</div>
                    <div style="font-size:1.4rem; font-weight:700; color:{price_color};">
                        {price_change if price_change is not None else 0:+.2f}% today
                    </div>
                    <div class="soft-note" style="margin-top:0.6rem;">
                        Provider: {focus_snapshot.get('provider', 'unknown')} | Last update: {focus_snapshot.get('last_traded_on', timestamp)}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with stat2:
            stats_left, stats_mid, stats_right = st.columns(3)
            stats_left.metric("Open", f"Rs. {focus_snapshot.get('open_price', 0):,.2f}" if focus_snapshot.get("open_price") is not None else "N/A")
            stats_left.metric("Low", f"Rs. {focus_snapshot.get('low_price', 0):,.2f}" if focus_snapshot.get("low_price") is not None else "N/A")
            stats_mid.metric("High", f"Rs. {focus_snapshot.get('high_price', 0):,.2f}" if focus_snapshot.get("high_price") is not None else "N/A")
            stats_mid.metric("Volume", f"{focus_snapshot.get('volume', 0):,}" if focus_snapshot.get("volume") is not None else "N/A")
            stats_right.metric("Prev Close", f"Rs. {focus_snapshot.get('previous_close', 0):,.2f}" if focus_snapshot.get("previous_close") is not None else "N/A")
            stats_right.metric("Source", focus_snapshot.get("provider", "unknown").upper())

        if not focus_df.empty:
            previous_close = focus_snapshot.get("previous_close")
            graph = make_subplots(
                rows=2,
                cols=1,
                shared_xaxes=True,
                vertical_spacing=0.06,
                row_heights=[0.72, 0.28],
            )
            graph.add_trace(
                go.Candlestick(
                    x=focus_df["label"],
                    open=focus_df["open"],
                    high=focus_df["high"],
                    low=focus_df["low"],
                    close=focus_df["close"],
                    increasing_line_color="#1f8a5c",
                    decreasing_line_color="#d1495b",
                    increasing_fillcolor="#1f8a5c",
                    decreasing_fillcolor="#d1495b",
                    name="Candles",
                ),
                row=1,
                col=1,
            )
            if previous_close is not None:
                graph.add_hline(
                    y=previous_close,
                    line_dash="dash",
                    line_color="#7b6a62",
                    annotation_text=f"Previous Close: {previous_close:,.2f}",
                    annotation_position="top right",
                    row=1,
                    col=1,
                )
            graph.add_trace(
                go.Bar(
                    x=focus_df["label"],
                    y=focus_df["volume"],
                    marker_color="rgba(123,106,98,0.45)",
                    name="Volume",
                ),
                row=2,
                col=1,
            )
            graph.update_layout(
                title=f"{focus_symbol} Market Graph",
                plot_bgcolor="rgba(255,255,255,0.82)",
                paper_bgcolor="rgba(255,255,255,0)",
                height=620,
                margin=dict(l=10, r=10, t=60, b=10),
                showlegend=False,
                xaxis_rangeslider_visible=False,
                font=dict(color="#2b1f1a", size=14),
                title_font=dict(color="#2b1f1a", size=24),
            )
            graph.update_yaxes(
                title_text="Price",
                row=1,
                col=1,
                gridcolor="rgba(123,106,98,0.15)",
                tickfont=dict(color="#2b1f1a"),
                title_font=dict(color="#2b1f1a"),
            )
            graph.update_yaxes(
                title_text="Vol",
                row=2,
                col=1,
                gridcolor="rgba(123,106,98,0.12)",
                tickfont=dict(color="#2b1f1a"),
                title_font=dict(color="#2b1f1a"),
            )
            graph.update_xaxes(showgrid=False, tickfont=dict(color="#2b1f1a"), title_font=dict(color="#2b1f1a"))
            st.plotly_chart(graph, use_container_width=True)

        top_live_left, top_live_right = st.columns([2, 1])
        with top_live_left:
            st.markdown("#### Live Market Board")
            st.caption(f"Last refresh: {timestamp}")
        with top_live_right:
            best_symbol = market_df.sort_values("current_price", ascending=False).iloc[0]
            st.metric("Highest Tracked Price", f"{best_symbol['symbol']} | Rs. {best_symbol['current_price']:,.2f}")

        market_chart = px.bar(
            market_df,
            x="symbol",
            y="current_price",
            color="change_percent" if "change_percent" in market_df.columns else None,
            title="Current Market Prices Across Selected Symbols",
        )
        st.plotly_chart(market_chart, use_container_width=True)

        trend_df = pd.DataFrame(st.session_state.live_snapshots)
        if not trend_df.empty:
            live_line = go.Figure()
            for symbol in snapshot_symbols:
                symbol_df = trend_df[trend_df["symbol"] == symbol]
                if not symbol_df.empty:
                    live_line.add_trace(
                        go.Scatter(
                            x=symbol_df["time"],
                            y=symbol_df["current_price"],
                            mode="lines+markers",
                            name=symbol,
                            line=dict(width=3),
                            marker=dict(size=6),
                            fill="tozeroy" if symbol == snapshot_symbols[0] else None,
                        )
                    )
            live_line.update_layout(
                title="Near-Real-Time Market Movement",
                xaxis_title="Refresh Time",
                yaxis_title="Price (Rs.)",
                legend_title="Symbol",
                plot_bgcolor="rgba(255,255,255,0.72)",
                paper_bgcolor="rgba(255,255,255,0)",
                hovermode="x unified",
            )
            st.plotly_chart(live_line, use_container_width=True)

        display_df = market_df[
            ["symbol", "current_price", "change_percent", "volume", "provider", "last_traded_on"]
            if "last_traded_on" in market_df.columns
            else ["symbol", "current_price", "change_percent", "volume", "provider"]
        ].copy()
        if "current_price" in display_df.columns:
            display_df["current_price"] = display_df["current_price"].map(lambda value: f"Rs. {value:,.2f}")
        if "change_percent" in display_df.columns:
            display_df["change_percent"] = display_df["change_percent"].map(
                lambda value: f"{value:,.2f}%" if pd.notna(value) else "N/A"
            )
        st.dataframe(display_df, use_container_width=True)
