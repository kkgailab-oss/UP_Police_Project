"""Centralized database configuration.

Reads credentials dynamically from environment variables, Streamlit secrets
(for Streamlit Community Cloud), or falls back to local development defaults.
"""

import os


def get_setting(key: str, default: str) -> str:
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
    @staticmethod
    def host() -> str:
        return get_setting("DB_HOST", "localhost")

    @staticmethod
    def port() -> int:
        return int(get_setting("DB_PORT", "3306"))

    @staticmethod
    def user() -> str:
        return get_setting("DB_USER", "root")

    @staticmethod
    def password() -> str:
        return get_setting("DB_PASS", "")

    @staticmethod
    def database() -> str:
        return get_setting("DB_NAME", "balrampur_police")

    DB_HOST = property(lambda self: self.host())
    DB_PORT = property(lambda self: self.port())
    DB_USER = property(lambda self: self.user())
    DB_PASS = property(lambda self: self.password())
    DB_NAME = property(lambda self: self.database())
