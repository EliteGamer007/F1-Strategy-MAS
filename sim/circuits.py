"""Read-only circuit parameters bundled for offline racing."""
import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def circuits():
    return json.loads((Path(__file__).resolve().parents[1] / "data" / "circuits.json").read_text())


def circuit_info(key):
    if key not in circuits():
        raise ValueError("Unknown circuit")
    return circuits()[key]
