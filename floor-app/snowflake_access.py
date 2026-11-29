"""Snowflake connections for this app. Server code only."""

from __future__ import annotations

import os
from pathlib import Path

import snowflake.connector

TOKEN_FILE = Path("/snowflake/session/token")
_OPTIONAL_ENV = {"database": "SNOWFLAKE_DATABASE", "schema": "SNOWFLAKE_SCHEMA",
                 "protocol": "SNOWFLAKE_PROTOCOL", "port": "SNOWFLAKE_PORT"}


def in_container() -> bool:
    return TOKEN_FILE.is_file()


def _service_params() -> dict:
    params = {
        "authenticator": "oauth",
        "account": os.environ["SNOWFLAKE_ACCOUNT"],
        "host": os.environ["SNOWFLAKE_HOST"],
        "client_session_keep_alive": True,
    }
    params.update({k: os.environ[v] for k, v in _OPTIONAL_ENV.items() if os.environ.get(v)})
    return params


def owner_connection():
    """Owner's rights: the app's service identity in a container, your own connection locally."""
    if not in_container():
        return snowflake.connector.connect()
    return snowflake.connector.connect(**_service_params(), token_file_path=str(TOKEN_FILE))
