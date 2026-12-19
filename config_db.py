"""Centralized database configuration.

Reads credentials from environment variables, Streamlit secrets (for
Streamlit Community Cloud), or falls back to local development defaults.
"""

import os


def _get_setting(key: str, default: str) -> str:
    val = os.getenv(key)
    if val is not None and val != "":
        return val
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return default


class DBConfig:
    DB_HOST = _get_setting("DB_HOST", "localhost")
    DB_USER = _get_setting("DB_USER", "root")
    DB_PASS = _get_setting("DB_PASS", "")
    DB_NAME = _get_setting("DB_NAME", "balrampur_police")
    DB_PORT = int(_get_setting("DB_PORT", "3306"))
