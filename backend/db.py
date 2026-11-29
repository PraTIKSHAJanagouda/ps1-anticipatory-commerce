"""SQLite catalogue store, exact filtering, keyword ranking, and size-row grouping."""
import csv
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CSV_PATH = ROOT_DIR / "catalogue.csv"
DEFAULT_DB_PATH = Path(__file__).resolve().with_name("catalogue.db")

SIZE_ORDER = {
    "": 0,
    "XS": 1, "S": 2, "M": 3, "L": 4, "XL": 5, "XXL": 6,
    "6": 10, "7": 11, "8": 12, "9": 13, "10": 14, "11": 15,
    "28": 20, "30": 21, "32": 22, "34": 23, "36": 24,
}


def _tokens(text: str) -> set:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def init_db(db_path: Path = DEFAULT_DB_PATH, csv_path: Path = DEFAULT_CSV_PATH, force: bool = False) -> int:
    """Create SQLite schema and load catalogue.csv rows. Returns row count."""
    if db_path.exists() and not force:
        with closing(sqlite3.connect(db_path)) as conn:
            cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='products'")
            if cur.fetchone():
                cnt = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
                if cnt > 0:
                    return cnt

    db_path.parent.mkdir(parents=True, exist_ok=True)
    with open(csv_path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("DROP TABLE IF EXISTS products")
        conn.execute(
            """
            CREATE TABLE products (
                product_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                brand TEXT NOT NULL,
                category TEXT NOT NULL,
                colour TEXT NOT NULL,
                size TEXT NOT NULL,
                price INTEGER NOT NULL,
                description TEXT NOT NULL,
                search_text TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX idx_products_filters ON products(category, colour, brand, size, price)")
        conn.execute("CREATE INDEX idx_products_group ON products(title, brand, colour, price)")

        to_insert = []
        for r in rows:
            combined = " ".join(
                str(r[k]) for k in ("title", "brand", "category", "colour", "size", "description")
            ).lower()
            to_insert.append(
                (
                    r["product_id"].strip(),
                    r["title"].strip(),
                    r["brand"].strip(),
                    r["category"].strip(),
                    r["colour"].strip(),
                    r["size"].strip(),
                    int(r["price"]),
                    r["description"].strip(),
                    combined,
                )
            )
        conn.executemany(
            """
            INSERT INTO products (product_id, title, brand, category, colour, size, price, description, search_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            to_insert,
        )
        conn.commit()
        return len(to_insert)


class CatalogueDB:
    """Read-only query wrapper around SQLite catalogue.db."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH, csv_path: Path = DEFAULT_CSV_PATH):
        self.db_path = Path(db_path)
        init_db(self.db_path, Path(csv_path), force=False)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def query_rows(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Return all rows matching every non-None filter exactly."""
        filters = filters or {}
        clauses = []
        params: List[Any] = []
        for field in ("category", "colour", "size", "brand"):
            val = filters.get(field)
            if val is not None and str(val) != "":
                clauses.append(f"LOWER({field}) = LOWER(?)")
                params.append(str(val))
        if filters.get("max_price") is not None:
            clauses.append("price <= ?")
            params.append(int(filters["max_price"]))
        if filters.get("min_price") is not None:
            clauses.append("price >= ?")
            params.append(int(filters["min_price"]))

        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = (
            "SELECT product_id, title, brand, category, colour, size, price, description "
            f"FROM products{where} ORDER BY price ASC, product_id ASC"
        )
        with closing(self._connect()) as conn:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def group_and_rank(
        self,
        rows: List[Dict[str, Any]],
        query_tokens: List[str],
        target_budget: Optional[int] = None,
        is_similar: bool = False,
        relaxed_filters: Optional[List[str]] = None,
        limit: int = 24,
    ) -> List[Dict[str, Any]]:
        """Group size rows of the same (title, brand, colour, price) into one card and rank."""
        grouped: Dict[Tuple[str, str, str, int], List[Dict[str, Any]]] = defaultdict(list)
        for r in rows:
            key = (r["title"], r["brand"], r["colour"], int(r["price"]))
            grouped[key].append(r)

        qset = set(t.lower() for t in query_tokens if t)
        cards = []
        for (title, brand, colour, price), variants in grouped.items():
            variants_sorted = sorted(
                variants,
                key=lambda v: (SIZE_ORDER.get(v["size"].upper(), 99), v["size"], v["product_id"]),
            )
            rep = variants_sorted[0]
            title_toks = _tokens(title)
            all_toks = _tokens(f"{title} {brand} {rep['category']} {colour} {rep['description']}")
            title_hits = len(qset & title_toks)
            all_hits = len(qset & all_toks)
            budget_gap = abs(price - target_budget) if (is_similar and target_budget is not None) else 0

            cards.append(
                {
                    "product_id": rep["product_id"],
                    "title": title,
                    "brand": brand,
                    "category": rep["category"],
                    "colour": colour,
                    "price": price,
                    "description": rep["description"],
                    "selected_size": rep["size"],
                    "sizes": [v["size"] for v in variants_sorted if v["size"]],
                    "variants": [
                        {"product_id": v["product_id"], "size": v["size"]}
                        for v in variants_sorted
                    ],
                    "is_similar": is_similar,
                    "relaxed_filters": list(relaxed_filters or []),
                    "_rank_key": (-title_hits, -all_hits, budget_gap, price, rep["product_id"]),
                }
            )

        cards.sort(key=lambda c: c["_rank_key"])
        for c in cards:
            c.pop("_rank_key", None)
        return cards[:limit]

    def get_product(self, product_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single product row plus all size variants of the same product."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT product_id, title, brand, category, colour, size, price, description "
                "FROM products WHERE UPPER(product_id) = UPPER(?)",
                (product_id.strip(),),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            sibs = conn.execute(
                "SELECT product_id, size FROM products "
                "WHERE title = ? AND brand = ? AND colour = ? AND price = ?",
                (item["title"], item["brand"], item["colour"], item["price"]),
            ).fetchall()
            variants = sorted(
                [dict(s) for s in sibs],
                key=lambda v: (SIZE_ORDER.get(v["size"].upper(), 99), v["size"], v["product_id"]),
            )
            item["variants"] = variants
            item["sizes"] = [v["size"] for v in variants if v["size"]]
            return item

    def list_grouped_metadata(self) -> List[Dict[str, Any]]:
        """Return distinct (title, brand, category, colour, price) records for autocomplete."""
        sql = (
            "SELECT MIN(product_id) AS product_id, title, brand, category, colour, MIN(price) AS min_price "
            "FROM products GROUP BY title, brand, category, colour ORDER BY title ASC"
        )
        with closing(self._connect()) as conn:
            return [dict(r) for r in conn.execute(sql).fetchall()]
