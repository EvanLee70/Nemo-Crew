from __future__ import annotations

import os
from pathlib import Path

PRODUCTS_DIR = Path(
    os.getenv("PRODUCTS_DIR", str(Path(__file__).resolve().parent.parent.parent / "products"))
)


def _model() -> str:
    return os.getenv("CREW_MODEL", "gpt-4o-mini")
