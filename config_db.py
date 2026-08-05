"""Centralized database configuration.

Place DB credential changes here so all scripts import from a
single authoritative source.
"""

class DBConfig:

    # Local/dev defaults
    DB_HOST = "localhost"
    DB_USER = "root"

    # Live credentials
    # DB_PASS = "Virajsri@2026"
    # DB_NAME = "balrampur_police"

    #Local credentials
    DB_PASS = "Virajsri2026"
    DB_NAME = "blr_police"




    # #Setup to run live data locally 
    # DB_HOST = "178.16.139.154"
    # DB_USER = "workbench"
    # DB_PASS = "Satyendra@9125"
    # DB_NAME = "balrampur_police"