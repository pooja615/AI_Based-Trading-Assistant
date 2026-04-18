import os
import sys

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import render_auto_refresh_controls, request_api, require_login

st.set_page_config(page_title="Predictions", layout="wide")
require_login()
render_auto_refresh_controls("predictions")

catalog_response = request_api("GET", "/market-meta/catalog")
catalog = catalog_response.json() if catalog_response.status_code == 200 else {}
category_names = list(catalog.keys()) or ["Nepal Banks", "Nepal Blue Chips", "Nepal Hydro", "Global Watch"]

st.title("Prediction Center")
st.caption(
    "This page trains the prediction engine once on the tracked market baskets, then reuses that trained model for the selected symbols only."
)

top_left, top_right = st.columns([1, 2])
with top_left:
    selected_category = st.selectbox("Prediction Basket", category_names, index=0)
    category_symbols = catalog.get(selected_category, [])
    if not category_symbols:
        fallback_symbols = []
        for value in catalog.values():
            fallback_symbols.extend(value)
        category_symbols = fallback_symbols or ["NABIL", "NTC", "NICA", "GBIME", "ADBL"]
    selected_symbols = st.multiselect(
        "Choose symbols to predict",
        options=category_symbols,
        default=category_symbols[: min(5, len(category_symbols))],
    )
    custom_symbols = st.text_input(
        "Optional extra symbols",
        placeholder="Example: NABIL, GBIME, AAPL",
    ).strip()
    extra_symbols = [symbol.strip().upper() for symbol in custom_symbols.split(",") if symbol.strip()]
    run_symbols = list(dict.fromkeys(selected_symbols + extra_symbols))

    st.markdown("#### How It Works")
    st.write("1. The model trains once using the tracked symbols from this workspace.")
    st.write("2. It then predicts only for the selected basket symbols.")
    st.write("3. Output is simplified into buy, sell, or hold with confidence and reason.")

    run_predictions = st.button("Train Once and Predict", use_container_width=True)

with top_right:
    st.markdown("#### Tracked Universe")
    universe_rows = []
    for category in category_names:
        for symbol in catalog.get(category, []):
            universe_rows.append({"category": category, "symbol": symbol})
    if universe_rows:
        st.dataframe(pd.DataFrame(universe_rows), use_container_width=True, hide_index=True)

if run_predictions:
    if not run_symbols:
        st.error("Select at least one symbol to predict.")
    else:
        with st.spinner("Training prediction engine once and generating signals..."):
            response = request_api("POST", "/ai/predictions", json=run_symbols)

        if response.status_code != 200:
            st.error(response.json().get("detail", "Prediction request failed."))
        else:
            payload = response.json()
            model_status = payload.get("model_status", {})
            predictions = payload.get("predictions", [])
            if not predictions:
                st.warning("No predictions were returned for the selected symbols.")
                st.stop()

            st.success(
                f"Training complete. The engine used {model_status.get('sample_count', 0)} rows and reused that training for {len(predictions)} selected symbols."
            )
            st.caption(
                f"Trained at: {model_status.get('trained_at', 'N/A')} | "
                f"Training symbols: {', '.join(model_status.get('symbols_used', []))}"
            )

            if predictions:
                predictions_df = pd.DataFrame(predictions)
                summary_cols = st.columns(min(4, len(predictions)))
                for index, prediction in enumerate(predictions[:4]):
                    with summary_cols[index]:
                        st.metric(
                            f"{prediction['symbol']} ({prediction['suggestion']})",
                            f"Rs. {prediction['current_price']:,.2f}",
                            f"{prediction['confidence']}% confidence",
                        )

                signal_counts = predictions_df["suggestion"].value_counts().to_dict()
                st.caption(
                    f"Signals summary: BUY {signal_counts.get('BUY', 0)} | "
                    f"HOLD {signal_counts.get('HOLD', 0)} | "
                    f"SELL {signal_counts.get('SELL', 0)}"
                )

                chart = go.Figure()
                chart.add_trace(
                    go.Bar(
                        x=predictions_df["symbol"],
                        y=predictions_df["confidence"],
                        marker_color=[
                            "#10b981" if suggestion == "BUY" else "#ef4444" if suggestion == "SELL" else "#f59e0b"
                            for suggestion in predictions_df["suggestion"]
                        ],
                        text=predictions_df["suggestion"],
                        textposition="outside",
                    )
                )
                chart.update_layout(
                    title="Prediction Confidence by Symbol",
                    xaxis_title="Symbol",
                    yaxis_title="Confidence (%)",
                )
                st.plotly_chart(chart, use_container_width=True)

                result_tabs = st.tabs([prediction["symbol"] for prediction in predictions])
                for tab, prediction in zip(result_tabs, predictions):
                    with tab:
                        left, right = st.columns([1, 1])
                        with left:
                            st.metric("Signal", prediction["suggestion"])
                            st.metric("Current Price", f"Rs. {prediction['current_price']:,.2f}")
                            st.metric("Predicted Price", f"Rs. {prediction['predicted_price']:,.2f}")
                        with right:
                            st.metric("Confidence", f"{prediction['confidence']}%")
                            st.write(f"**Horizon:** {prediction['prediction_horizon']}")
                            st.write(f"**Data Source:** {prediction['data_source']}")
                        st.info(prediction["reason"])

                display_df = predictions_df[
                    [
                        "symbol",
                        "suggestion",
                        "confidence",
                        "current_price",
                        "predicted_price",
                        "prediction_horizon",
                        "data_source",
                        "reason",
                    ]
                ].copy()
                display_df["current_price"] = display_df["current_price"].map(lambda value: f"Rs. {value:,.2f}")
                display_df["predicted_price"] = display_df["predicted_price"].map(lambda value: f"Rs. {value:,.2f}")
                display_df["confidence"] = display_df["confidence"].map(lambda value: f"{value}%")
                st.dataframe(display_df, use_container_width=True, hide_index=True)
