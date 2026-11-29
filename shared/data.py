from functools import lru_cache #lru_cache means that the first call read the file and the next calls will return the cached data, so we don't read the file multiple times
from pathlib import Path

import pandas as pd

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "PARADOX_X_Factory_Data.xlsx"

SHEETS = [
    "BOM Records", "Product Economics", "Orders", "Inventory",
    "Suppliers", "Incoming Shipments", "Events", "Strategy Weights",
]


@lru_cache(maxsize=1)
def load_data() -> dict[str, pd.DataFrame]:
    """Read every sheet once and keep it in memory."""
    return pd.read_excel(DATA_FILE, sheet_name=SHEETS)


def sheet(name: str) -> pd.DataFrame:
    """Return a copy of one sheet, so a tool can never change the shared data by accident."""
    return load_data()[name].copy()