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
if "advisor_prompt_box" not in st.session_state:
    st.session_state.advisor_prompt_box = ""
if "advisor_error" not in st.session_state:
    st.session_state.advisor_error = ""
if "advisor_clear_prompt" not in st.session_state:
    st.session_state.advisor_clear_prompt = False


def queue_prompt(prompt_text: str):
    st.session_state.advisor_prompt_box = prompt_text


def clear_prompt_next_run():
    st.session_state.advisor_clear_prompt = True


def render_message_bubble(role: str, content: str):
    bubble_class = "advisor-user-bubble" if role == "user" else "advisor-assistant-bubble"
    label = "You" if role == "user" else "Advisor"
    safe_content = content.replace("\n", "<br>")
    st.markdown(
        f"""
        <div class="advisor-bubble-row {bubble_class}">
            <div class="advisor-bubble-label">{label}</div>
            <div class="advisor-bubble-body">{safe_content}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def send_message(prompt: str, uploaded_image, recorded_audio):
    has_text = bool(prompt and prompt.strip())
    has_image = uploaded_image is not None
    has_audio = recorded_audio is not None

    if not any([has_text, has_image, has_audio]):
        st.session_state.advisor_error = "Please type a message, record a voice note, or upload an image before sending."
        st.rerun()

    user_message = prompt.strip() or (
        "I have sent an attachment about trading. Please answer with practical guidance about buy, sell, hold, risk, and market context."
    )

    files = []
    if uploaded_image is not None:
        files.append(("file", (uploaded_image.name, uploaded_image.getvalue(), uploaded_image.type)))
    if recorded_audio is not None:
        files.append(("voice_note", ("voice_note.wav", recorded_audio, "audio/wav")))

    with st.spinner("Analyzing market context..."):
        response = request_api(
            "POST",
            "/ai/chat",
            data={"message": user_message},
            files=files if files else None,
        )

    if response.status_code == 200:
        reply = response.json().get("reply", "No response received.")
        st.session_state.chat_history.append({"role": "user", "content": user_message})
        st.session_state.chat_history.append({"role": "assistant", "content": reply})
        clear_prompt_next_run()
        st.session_state.advisor_error = ""
    else:
        try:
            st.session_state.advisor_error = response.json().get("detail", "Advisor connection failed.")
        except Exception:
            st.session_state.advisor_error = "Advisor connection failed."
    st.rerun()


left_col, right_col = st.columns([1.05, 2.1], gap="large")

with left_col:
    st.markdown("### Inputs")

    st.caption("Upload chart image")
    uploaded_image = st.file_uploader(
        "Upload chart image",
        type=["png", "jpg", "jpeg"],
        key="advisor_image",
        label_visibility="collapsed",
    )

    st.markdown("### Voice Note")
    recorded_audio = st_audiorec()

    st.markdown("### Quick Prompts")
    quick_prompts = [
        "Give me a buy-hold-sell view on NABIL.",
        "Compare NICA, GBIME, and ADBL for medium-term investing.",
        "Explain this uploaded chart and key support-resistance areas.",
        "What should I check before buying hydropower stocks in Nepal?",
        "Compare AAPL and MSFT for risk and momentum.",
    ]
    for prompt_text in quick_prompts:
        if st.button(prompt_text, key=f"quick_{prompt_text}", use_container_width=True):
            queue_prompt(prompt_text)
            st.rerun()

    if st.button("Clear Conversation", use_container_width=True):
        st.session_state.chat_history = []
        st.session_state.advisor_prompt_box = ""
        st.session_state.advisor_error = ""
        st.rerun()

with right_col:
    top_prompt, top_send = st.columns([12, 1], gap="small")
    with top_prompt:
        if st.session_state.advisor_clear_prompt:
            st.session_state.advisor_prompt_box = ""
            st.session_state.advisor_clear_prompt = False
        prompt = st.text_input(
            "Message",
            placeholder="Ask about NABIL, NTC, GBIME, ADBL, hydropower stocks, or any global stock.",
            key="advisor_prompt_box",
            label_visibility="collapsed",
        )
    with top_send:
        send_clicked = st.button("➤", use_container_width=True, key="advisor_send_button")

    if send_clicked:
        send_message(prompt, uploaded_image, recorded_audio)

    chat_box = st.container(border=True)
    with chat_box:
        st.markdown("<div class='advisor-chat-anchor'></div>", unsafe_allow_html=True)
        if st.session_state.advisor_error:
            st.markdown(
                f"""
                <div class="advisor-inline-error">
                    {st.session_state.advisor_error}
                </div>
                """,
                unsafe_allow_html=True,
            )
        if not st.session_state.chat_history:
            st.markdown(
                """
                <div class="advisor-empty-state">
                    Answers will appear here after you send a message, image, or voice note.
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            for message in st.session_state.chat_history:
                render_message_bubble(message["role"], message["content"])
