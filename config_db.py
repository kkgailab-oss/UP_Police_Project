"""Centralized database configuration.

Supports environment variables (DB_HOST, DB_USER, DB_PASS, DB_NAME)
with fallback defaults for local development.
"""

import os


class DBConfig:
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASS = os.getenv("DB_PASS", "")
    DB_NAME = os.getenv("DB_NAME", "balrampur_police")
