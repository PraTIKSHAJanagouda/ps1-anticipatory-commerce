"""SQLite store for Stage 4 users, sessions, cart, mock checkout orders, and notifications."""
import hashlib
import hmac
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.db import DEFAULT_DB_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hash_password(password: str, salt: Optional[str] = None) -> tuple:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 100_000)
    return dk.hex(), salt_hex


def _verify_password(password: str, expected_hash: str, salt: str) -> bool:
    dk_hex, _ = _hash_password(password, salt)
    return hmac.compare_digest(dk_hex, expected_hash)


class UserStore:
    """Manages users, sessions, cart items, orders, and notifications in SQLite."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)
        self._init_tables()
        self._seed_demo_users()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_tables(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    interface_type TEXT NOT NULL CHECK(interface_type IN ('normal', 'accessibility')),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                );
                CREATE TABLE IF NOT EXISTS cart_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    product_id TEXT NOT NULL,
                    quantity INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, product_id)
                );
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    total_price INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS order_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    size TEXT NOT NULL,
                    colour TEXT NOT NULL,
                    price INTEGER NOT NULL,
                    quantity INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS stock (
                    product_id TEXT PRIMARY KEY,
                    in_stock INTEGER NOT NULL DEFAULT 1,
                    quantity INTEGER NOT NULL DEFAULT 10,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS restock_subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    product_id TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, product_id)
                );
                """
            )
            conn.commit()
        self._seed_stock()

    def _seed_stock(self) -> None:
        """Seed product/size stock from products table, marking a few demo items out of stock."""
        default_oos = {"P0002", "P0062", "P0554", "P0651", "P0892", "P0983"}
        now = _utc_now()
        with closing(self._connect()) as conn:
            has_products = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='products'"
            ).fetchone()
            if not has_products:
                return
            existing = conn.execute("SELECT COUNT(*) FROM stock").fetchone()[0]
            if existing > 0:
                return
            pids = [r[0] for r in conn.execute("SELECT product_id FROM products").fetchall()]
            rows = [
                (pid, 0 if pid in default_oos else 1, 0 if pid in default_oos else 10, now)
                for pid in pids
            ]
            conn.executemany(
                "INSERT OR IGNORE INTO stock (product_id, in_stock, quantity, updated_at) VALUES (?, ?, ?, ?)",
                rows,
            )
            conn.commit()

    def _seed_demo_users(self) -> None:
        for uname, pwd, iface in (
            ("normal_demo", "demo123", "normal"),
            ("access_demo", "demo123", "accessibility"),
        ):
            try:
                self.register_user(uname, pwd, iface)
            except ValueError:
                pass

    # ---- Auth ----
    def register_user(self, username: str, password: str, interface_type: str) -> Dict[str, Any]:
        uname = (username or "").strip().lower()
        if len(uname) < 2:
            raise ValueError("Username must be at least 2 characters.")
        if len(password or "") < 3:
            raise ValueError("Password must be at least 3 characters.")
        if interface_type not in ("normal", "accessibility"):
            raise ValueError("interface_type must be 'normal' or 'accessibility'.")

        pw_hash, salt = _hash_password(password)
        now = _utc_now()
        with closing(self._connect()) as conn:
            existing = conn.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone()
            if existing:
                raise ValueError(f"User '{uname}' already exists.")
            cur = conn.execute(
                "INSERT INTO users (username, password_hash, salt, interface_type, created_at) VALUES (?, ?, ?, ?, ?)",
                (uname, pw_hash, salt, interface_type, now),
            )
            uid = cur.lastrowid
            conn.execute(
                "INSERT INTO notifications (user_id, kind, title, message, is_read, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (
                    uid,
                    "welcome",
                    "Welcome to Anticipatory Commerce",
                    f"Account ready in {interface_type} mode. Say or type a product query to begin.",
                    now,
                ),
            )
            conn.commit()
            return {"id": uid, "username": uname, "interface_type": interface_type}

    def login_user(self, username: str, password: str) -> Dict[str, Any]:
        uname = (username or "").strip().lower()
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, salt, interface_type FROM users WHERE username = ?",
                (uname,),
            ).fetchone()
            if not row or not _verify_password(password or "", row["password_hash"], row["salt"]):
                raise ValueError("Invalid username or password.")
            token = secrets.token_urlsafe(24)
            conn.execute(
                "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
                (token, row["id"], _utc_now()),
            )
            conn.commit()
            return {
                "token": token,
                "user": {
                    "id": row["id"],
                    "username": row["username"],
                    "interface_type": row["interface_type"],
                },
            }

    def get_user_by_token(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT u.id, u.username, u.interface_type FROM sessions s JOIN users u ON s.user_id = u.id WHERE s.token = ?",
                (token,),
            ).fetchone()
            return dict(row) if row else None

    def logout(self, token: Optional[str]) -> None:
        if not token:
            return
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()

    # ---- Cart ----
    def get_cart(self, user_id: int) -> Dict[str, Any]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT c.id AS cart_item_id, c.product_id, c.quantity,
                       p.title, p.brand, p.category, p.colour, p.size, p.price, p.description
                FROM cart_items c
                JOIN products p ON UPPER(c.product_id) = UPPER(p.product_id)
                WHERE c.user_id = ?
                ORDER BY c.id ASC
                """,
                (user_id,),
            ).fetchall()
            items = [dict(r) for r in rows]
            total_qty = sum(i["quantity"] for i in items)
            total_price = sum(i["price"] * i["quantity"] for i in items)
            return {"items": items, "total_quantity": total_qty, "total_price": total_price}

    def add_to_cart(self, user_id: int, product_id: str, quantity: int = 1) -> Dict[str, Any]:
        pid = product_id.strip().upper()
        qty = max(1, int(quantity))
        with closing(self._connect()) as conn:
            prod = conn.execute(
                "SELECT product_id, title, size, price FROM products WHERE UPPER(product_id) = ?",
                (pid,),
            ).fetchone()
            if not prod:
                raise ValueError(f"Product '{product_id}' not found.")
            st_row = conn.execute(
                "SELECT in_stock, quantity FROM stock WHERE UPPER(product_id) = ?",
                (pid,),
            ).fetchone()
            if st_row and not st_row["in_stock"]:
                self.auto_subscribe_if_oos(user_id, [prod["product_id"]])
                raise ValueError(
                    f"{prod['title']} ({prod['product_id']}) is currently out of stock. "
                    "You have been subscribed to a restock alert."
                )
            existing = conn.execute(
                "SELECT id, quantity FROM cart_items WHERE user_id = ? AND UPPER(product_id) = ?",
                (user_id, pid),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE cart_items SET quantity = quantity + ? WHERE id = ?",
                    (qty, existing["id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO cart_items (user_id, product_id, quantity, created_at) VALUES (?, ?, ?, ?)",
                    (user_id, prod["product_id"], qty, _utc_now()),
                )
            conn.commit()
        return self.get_cart(user_id)

    def update_cart_item(self, user_id: int, item_id: int, quantity: int) -> Dict[str, Any]:
        with closing(self._connect()) as conn:
            if quantity <= 0:
                conn.execute("DELETE FROM cart_items WHERE id = ? AND user_id = ?", (item_id, user_id))
            else:
                conn.execute(
                    "UPDATE cart_items SET quantity = ? WHERE id = ? AND user_id = ?",
                    (int(quantity), item_id, user_id),
                )
            conn.commit()
        return self.get_cart(user_id)

    def remove_cart_item(self, user_id: int, item_id: int) -> Dict[str, Any]:
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM cart_items WHERE id = ? AND user_id = ?", (item_id, user_id))
            conn.commit()
        return self.get_cart(user_id)

    def clear_cart(self, user_id: int) -> Dict[str, Any]:
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
            conn.commit()
        return self.get_cart(user_id)

    # ---- Orders & Checkout ----
    def checkout(self, user_id: int) -> Dict[str, Any]:
        cart = self.get_cart(user_id)
        if not cart["items"]:
            raise ValueError("Your cart is empty.")
        order_id = f"ORD-{secrets.token_hex(3).upper()}"
        now = _utc_now()
        total = cart["total_price"]
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT INTO orders (order_id, user_id, total_price, status, created_at) VALUES (?, ?, ?, 'confirmed', ?)",
                (order_id, user_id, total, now),
            )
            for item in cart["items"]:
                conn.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, title, size, colour, price, quantity)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        item["product_id"],
                        item["title"],
                        item["size"],
                        item["colour"],
                        item["price"],
                        item["quantity"],
                    ),
                )
            conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
            conn.execute(
                "INSERT INTO notifications (user_id, kind, title, message, is_read, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (
                    user_id,
                    "order",
                    f"Order {order_id} Confirmed",
                    f"Order {order_id} placed for {cart['total_quantity']} item(s), total {total} rupees.",
                    now,
                ),
            )
            conn.commit()
        return {
            "order_id": order_id,
            "total_price": total,
            "status": "confirmed",
            "created_at": now,
            "items": cart["items"],
        }

    def list_orders(self, user_id: int) -> List[Dict[str, Any]]:
        with closing(self._connect()) as conn:
            orders = [
                dict(r)
                for r in conn.execute(
                    "SELECT order_id, total_price, status, created_at FROM orders WHERE user_id = ? ORDER BY created_at DESC",
                    (user_id,),
                ).fetchall()
            ]
            for o in orders:
                o["items"] = [
                    dict(it)
                    for it in conn.execute(
                        "SELECT product_id, title, size, colour, price, quantity FROM order_items WHERE order_id = ?",
                        (o["order_id"],),
                    ).fetchall()
                ]
            return orders

    # ---- Notifications ----
    def create_notification(self, user_id: int, kind: str, title: str, message: str) -> Dict[str, Any]:
        now = _utc_now()
        with closing(self._connect()) as conn:
            cur = conn.execute(
                "INSERT INTO notifications (user_id, kind, title, message, is_read, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (user_id, kind, title, message, now),
            )
            conn.commit()
            return {
                "id": cur.lastrowid,
                "kind": kind,
                "title": title,
                "message": message,
                "is_read": False,
                "created_at": now,
            }

    def list_notifications(self, user_id: int) -> Dict[str, Any]:
        with closing(self._connect()) as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, kind, title, message, is_read, created_at FROM notifications WHERE user_id = ? ORDER BY id DESC",
                    (user_id,),
                ).fetchall()
            ]
            for r in rows:
                r["is_read"] = bool(r["is_read"])
            unread = sum(1 for r in rows if not r["is_read"])
            return {"unread_count": unread, "notifications": rows}

    def mark_notifications_read(self, user_id: int) -> Dict[str, Any]:
        with closing(self._connect()) as conn:
            conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user_id,))
            conn.commit()
        return self.list_notifications(user_id)

    # ---- Stock & Restock Subscriptions ----
    def get_stock_map(self, product_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        if not product_ids:
            return {}
        clean_ids = list({p.strip().upper() for p in product_ids if p})
        placeholders = ",".join("?" for _ in clean_ids)
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"SELECT product_id, in_stock, quantity FROM stock WHERE UPPER(product_id) IN ({placeholders})",
                clean_ids,
            ).fetchall()
            return {
                r["product_id"]: {"in_stock": bool(r["in_stock"]), "quantity": int(r["quantity"])}
                for r in rows
            }

    def get_user_subscriptions(self, user_id: int) -> Dict[str, bool]:
        """Return {product_id: is_active} for all subscription rows of a user."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT product_id, active FROM restock_subscriptions WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            return {r["product_id"]: bool(r["active"]) for r in rows}

    def auto_subscribe_if_oos(self, user_id: int, oos_product_ids: List[str]) -> List[str]:
        """Auto-subscribe user to restock alerts unless they previously opted out (active=0)."""
        if not oos_product_ids:
            return []
        now = _utc_now()
        newly_subscribed: List[str] = []
        with closing(self._connect()) as conn:
            for pid in oos_product_ids:
                pid_up = pid.strip().upper()
                existing = conn.execute(
                    "SELECT active FROM restock_subscriptions WHERE user_id = ? AND UPPER(product_id) = ?",
                    (user_id, pid_up),
                ).fetchone()
                if existing is None:
                    conn.execute(
                        "INSERT INTO restock_subscriptions (user_id, product_id, active, created_at) VALUES (?, ?, 1, ?)",
                        (user_id, pid_up, now),
                    )
                    newly_subscribed.append(pid_up)
            conn.commit()
        return newly_subscribed

    def subscribe_restock(self, user_id: int, product_id: str) -> Dict[str, Any]:
        pid = product_id.strip().upper()
        now = _utc_now()
        with closing(self._connect()) as conn:
            prod = conn.execute(
                "SELECT product_id FROM products WHERE UPPER(product_id) = ?",
                (pid,),
            ).fetchone()
            if not prod:
                raise ValueError(f"Product '{product_id}' not found.")
            conn.execute(
                """
                INSERT INTO restock_subscriptions (user_id, product_id, active, created_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(user_id, product_id) DO UPDATE SET active = 1
                """,
                (user_id, prod["product_id"], now),
            )
            conn.commit()
        return {"product_id": prod["product_id"], "subscribed": True}

    def unsubscribe_restock(self, user_id: int, product_id: str) -> Dict[str, Any]:
        pid = product_id.strip().upper()
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO restock_subscriptions (user_id, product_id, active, created_at)
                VALUES (?, ?, 0, ?)
                ON CONFLICT(user_id, product_id) DO UPDATE SET active = 0
                """,
                (user_id, pid, _utc_now()),
            )
            conn.commit()
        return {"product_id": pid, "subscribed": False}

    def list_admin_stock(self, limit: int = 50, only_oos: bool = False) -> List[Dict[str, Any]]:
        where = "WHERE s.in_stock = 0" if only_oos else ""
        sql = f"""
            SELECT p.product_id, p.title, p.brand, p.category, p.colour, p.size, p.price,
                   COALESCE(s.in_stock, 1) AS in_stock, COALESCE(s.quantity, 10) AS quantity,
                   (SELECT COUNT(*) FROM restock_subscriptions rs
                    WHERE UPPER(rs.product_id) = UPPER(p.product_id) AND rs.active = 1) AS subscriber_count
            FROM products p
            LEFT JOIN stock s ON UPPER(s.product_id) = UPPER(p.product_id)
            {where}
            ORDER BY COALESCE(s.in_stock, 1) ASC, p.product_id ASC
            LIMIT ?
        """
        with closing(self._connect()) as conn:
            rows = [dict(r) for r in conn.execute(sql, (limit,)).fetchall()]
            for r in rows:
                r["in_stock"] = bool(r["in_stock"])
            return rows

    def set_stock(self, product_id: str, in_stock: bool, quantity: Optional[int] = None) -> Dict[str, Any]:
        """Update stock for a product_id; if transitioning out-of-stock -> in-stock, notify subscribers."""
        pid = product_id.strip().upper()
        now = _utc_now()
        new_in_stock = 1 if in_stock else 0
        new_qty = int(quantity) if quantity is not None else (10 if in_stock else 0)

        notified_user_ids: List[int] = []
        with closing(self._connect()) as conn:
            prod = conn.execute(
                "SELECT product_id, title, size, colour, price FROM products WHERE UPPER(product_id) = ?",
                (pid,),
            ).fetchone()
            if not prod:
                raise ValueError(f"Product '{product_id}' not found.")

            prev = conn.execute(
                "SELECT in_stock FROM stock WHERE UPPER(product_id) = ?",
                (prod["product_id"],),
            ).fetchone()
            was_oos = (prev is not None and not bool(prev["in_stock"]))

            conn.execute(
                """
                INSERT INTO stock (product_id, in_stock, quantity, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(product_id) DO UPDATE SET in_stock = excluded.in_stock,
                                                      quantity = excluded.quantity,
                                                      updated_at = excluded.updated_at
                """,
                (prod["product_id"], new_in_stock, new_qty, now),
            )

            if was_oos and in_stock:
                subs = conn.execute(
                    "SELECT user_id FROM restock_subscriptions WHERE UPPER(product_id) = ? AND active = 1",
                    (prod["product_id"],),
                ).fetchall()
                size_part = f" (size {prod['size']})" if prod["size"] else ""
                for s in subs:
                    uid = s["user_id"]
                    conn.execute(
                        "INSERT INTO notifications (user_id, kind, title, message, is_read, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                        (
                            uid,
                            "restock",
                            f"Back in Stock: {prod['title']}",
                            f"{prod['title']}{size_part} in {prod['colour']} ({prod['product_id']}) is back in stock at {prod['price']} rupees.",
                            now,
                        ),
                    )
                    notified_user_ids.append(uid)
                conn.execute(
                    "UPDATE restock_subscriptions SET active = 0 WHERE UPPER(product_id) = ? AND active = 1",
                    (prod["product_id"],),
                )
            conn.commit()

        return {
            "product_id": prod["product_id"],
            "in_stock": bool(new_in_stock),
            "quantity": new_qty,
            "notified_user_ids": notified_user_ids,
        }
