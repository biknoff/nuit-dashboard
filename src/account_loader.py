"""Account spec loader for the Pyodide port.

Loads from data/accounts.json instead of per-file YAML. Mirrors the
public surface of the source dashboard's account_loader.py for the
test suite.
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Dict, Any

ROOT = Path(__file__).parent.parent
ACCOUNTS_JSON = ROOT / "data" / "accounts.json"

ACCOUNT_KEYS = [
    "purdia_100k",
    "tradeify_growth",
    "tradeify_select_flex",
    "tradeify_select_daily",
]


def _load_all() -> Dict[str, Dict[str, Any]]:
    with open(ACCOUNTS_JSON, "r") as f:
        return json.load(f)


def load_spec(key: str) -> Dict[str, Any]:
    return _load_all()[key]


def load_all_specs() -> Dict[str, Dict[str, Any]]:
    return _load_all()
