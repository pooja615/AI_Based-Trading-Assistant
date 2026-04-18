import os
import sys

import streamlit as st
from st_audiorec import st_audiorec

FRONTEND_DIR = os.path.dirname(os.path.dirname(__file__))
if FRONTEND_DIR not in sys.path:
    sys.path.append(FRONTEND_DIR)

from utils import render_auto_refresh_controls, request_api, require_login

st.set_page_config(page_title="Market Advisor", layout="wide")
require_login()
render_auto_refresh_controls("advisor")

st.title("Global Market Advisor")
st.caption("Ask about Nepal stocks, global equities, buy-sell-hold logic, chart reading, portfolio ideas, or sector analysis.")

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

side_col, main_col = st.columns([1, 2])

with side_col:
    st.markdown("### Inputs")
    uploaded_image = st.file_uploader("Upload chart image", type=["png", "jpg", "jpeg"], key="advisor_image")
    if uploaded_image is not None:
        st.image(uploaded_image, caption="Chart preview", use_container_width=True)

    st.markdown("#### Voice Note")
    recorded_audio = st_audiorec()
    if recorded_audio is not None:
        st.audio(recorded_audio, format="audio/wav")
        st.success("Voice note attached.")

    st.markdown("#### Quick Prompts")
    quick_prompts = [
        "Give me a buy-hold-sell view on NABIL.",
        "Compare NICA, GBIME, and ADBL for medium-term investing.",
        "Explain this uploaded chart and key support-resistance areas.",
        "What should I check before buying hydropower stocks in Nepal?",
        "Compare AAPL and MSFT for risk and momentum.",
    ]
    for prompt_text in quick_prompts:
        if st.button(prompt_text, key=prompt_text, use_container_width=True):
            st.session_state.advisor_quick_prompt = prompt_text

    if st.button("Clear Conversation", use_container_width=True):
        st.session_state.chat_history = []
        st.rerun()

with main_col:
    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    placeholder = "Ask about NABIL, NTC, GBIME, ADBL, hydropower stocks, or any global stock."
    prompt = st.chat_input(placeholder)
    if not prompt and st.session_state.get("advisor_quick_prompt"):
        prompt = st.session_state.pop("advisor_quick_prompt")

    if prompt:
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        st.chat_message("user").markdown(prompt)

        files = []
        if uploaded_image is not None:
            files.append(("file", (uploaded_image.name, uploaded_image.getvalue(), uploaded_image.type)))
        if recorded_audio is not None:
            files.append(("voice_note", ("voice_note.wav", recorded_audio, "audio/wav")))

        with st.chat_message("assistant"):
            with st.spinner("Analyzing market context..."):
                response = request_api(
                    "POST",
                    "/ai/chat",
                    data={"message": prompt},
                    files=files if files else None,
                )
            if response.status_code == 200:
                reply = response.json().get("reply", "No response received.")
                st.markdown(reply)
                st.session_state.chat_history.append({"role": "assistant", "content": reply})
            else:
                st.error(response.json().get("detail", "Advisor connection failed."))
