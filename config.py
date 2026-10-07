"""
config.py
─────────
Per-provider API key/model storage. A key saved in the Settings tab wins
(see get_api_key()) -- if you typed it in, it should be the one used. An
environment variable is only a fallback for when Settings is blank, since
an ambient shell variable (e.g. left over from an unrelated project) would
otherwise silently shadow a key you just pasted in and never actually get
used. provider_settings is what the Settings screen reads/writes, storing
one row per provider so switching providers never discards another one's
key.
"""

import os
import sqlite3

from providers import PROVIDERS

ENV_VAR_BY_PROVIDER = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "grok": "XAI_API_KEY",
}


def get_api_key(conn: sqlite3.Connection, provider_id: str) -> str:
    """A key explicitly saved in the Settings tab wins -- if you typed it in,
    it should be the one used. The environment variable is only a fallback
    for when Settings is blank, since an ambient shell variable (e.g. left
    over from an unrelated project) would otherwise silently shadow a key
    you just pasted in and never actually get used."""
    row = conn.execute(
        "SELECT api_key FROM provider_settings WHERE provider_id = ?", (provider_id,)
    ).fetchone()
    if row and row["api_key"]:
        return row["api_key"]
    return os.environ.get(ENV_VAR_BY_PROVIDER.get(provider_id, ""), "")


def get_model(conn: sqlite3.Connection, provider_id: str) -> str:
    row = conn.execute(
        "SELECT model FROM provider_settings WHERE provider_id = ?", (provider_id,)
    ).fetchone()
    if row and row["model"]:
        return row["model"]
    return PROVIDERS[provider_id].default_model


def save_provider_settings(conn: sqlite3.Connection, provider_id: str, api_key: str, model: str) -> None:
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES (?, ?, ?) "
        "ON CONFLICT(provider_id) DO UPDATE SET api_key=excluded.api_key, model=excluded.model",
        (provider_id, api_key, model),
    )
    conn.commit()


def get_active_provider(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT value FROM app_settings WHERE key = 'active_provider'"
    ).fetchone()
    return row["value"] if row else "anthropic"


def set_active_provider(conn: sqlite3.Connection, provider_id: str) -> None:
    conn.execute(
        "INSERT INTO app_settings (key, value) VALUES ('active_provider', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (provider_id,),
    )
    conn.commit()
