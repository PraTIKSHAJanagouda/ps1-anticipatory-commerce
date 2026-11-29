"""CLI helper to initialize or rebuild backend/catalogue.db from catalogue.csv."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db import DEFAULT_CSV_PATH, DEFAULT_DB_PATH, init_db


def main() -> None:
    count = init_db(DEFAULT_DB_PATH, DEFAULT_CSV_PATH, force=True)
    print(f"Initialized {DEFAULT_DB_PATH} with {count} product rows from {DEFAULT_CSV_PATH.name}.")


if __name__ == "__main__":
    main()
