"""Streamlit UI. Talks to the backend only through its API."""
import os

import requests
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000")


def call(method, path, **kwargs):
    headers = {}
    if "token" in st.session_state:
        headers["Authorization"] = f"Bearer {st.session_state.token}"
    try:
        r = requests.request(method, API + path, headers=headers, timeout=180, **kwargs)
    except requests.RequestException:
        st.error("Cannot reach the backend. Is it running?")
        st.stop()
    if r.status_code == 401 and "token" in st.session_state:
        del st.session_state.token
        st.rerun()
    if not r.ok:
        try:
            detail = r.json()["detail"]
        except (ValueError, KeyError):
            detail = "Something went wrong"
        if isinstance(detail, list):
            detail = "Check your input (username 3-30 letters/numbers, password 8+ characters)"
        st.error(detail)
        return None
    return r.json() if r.content else True


st.title("Ask My Company Data")

if "token" not in st.session_state:
    username = st.text_input("Username")
    password = st.text_input("Password", type="password")
    left, right = st.columns(2)
    if left.button("Log in"):
        result = call("POST", "/login", data={"username": username, "password": password})
        if result:
            st.session_state.token = result["access_token"]
            st.rerun()
    if right.button("Sign up"):
        if call("POST", "/signup", json={"username": username, "password": password}):
            st.success("Account created. Now log in.")
    st.stop()

with st.sidebar:
    if st.button("Log out"):
        del st.session_state.token
        st.rerun()
    files = st.file_uploader("Upload PDFs", type="pdf", accept_multiple_files=True)
    if st.button("Index files") and files:
        for f in files:
            with st.spinner(f"Indexing {f.name}..."):
                if call("POST", "/documents", files={"file": (f.name, f.getvalue())}):
                    st.success(f"Indexed {f.name}")
    for doc in call("GET", "/documents") or []:
        st.write(doc["name"])
        if st.button("Delete", key=f"del{doc['id']}"):
            call("DELETE", f"/documents/{doc['id']}")
            st.rerun()

question = st.chat_input("Ask a question about your documents")
if question:
    st.chat_message("user").write(question)
    with st.spinner("Searching..."):
        result = call("POST", "/ask", json={"question": question})
    if result:
        with st.chat_message("assistant"):
            st.write(result["answer"])
            for i, s in enumerate(result["sources"], start=1):
                with st.expander(f"[{i}] {s['source']}, page {s['page']}"):
                    st.text(s["text"])
