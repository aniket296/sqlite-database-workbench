"""6-Table Relational E-Commerce & Telemetry Sample Database Seeder."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import random
import sqlite3
from typing import Any

from src.utils.logger import get_logger

logger = get_logger("demo_seeder")


def seed_sample_ecommerce_db(db_path: str) -> dict[str, Any]:
    """Create a fresh 6-table relational E-Commerce & Telemetry sample SQLite database."""
    target = Path(db_path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)

    # Remove any existing DB + WAL/SHM sidecar files cleanly
    for suffix in ("", "-wal", "-shm"):
        sidecar = Path(str(target) + suffix)
        if sidecar.exists():
            sidecar.unlink()

    rng = random.Random(42)

    conn = sqlite3.connect(str(target))
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        cur = conn.cursor()

        cur.executescript(
            """
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                country TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE categories (
                category_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                description TEXT
            );

            CREATE TABLE products (
                product_id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                category_id INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                stock_qty INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE RESTRICT
            );

            CREATE TABLE orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                order_date TEXT NOT NULL,
                total_amount REAL NOT NULL DEFAULT 0.0,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE RESTRICT
            );

            CREATE TABLE order_items (
                item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders(order_id) ON DELETE CASCADE,
                FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE RESTRICT
            );

            CREATE TABLE audit_logs (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                ip_address TEXT NOT NULL,
                logged_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE INDEX idx_orders_user_date ON orders (user_id, order_date);
            CREATE INDEX idx_products_category ON products (category_id);

            CREATE VIEW v_order_totals AS
            SELECT
                o.order_id,
                u.full_name AS customer_name,
                u.country,
                o.status,
                o.order_date,
                COUNT(oi.item_id) AS line_items,
                ROUND(SUM(oi.quantity * oi.unit_price), 2) AS computed_total
            FROM orders o
            JOIN users u ON u.user_id = o.user_id
            LEFT JOIN order_items oi ON oi.order_id = o.order_id
            GROUP BY o.order_id;
            """
        )

        # 1. Users (18 rows)
        base_dt = datetime(2025, 1, 10, 9, 0, 0)
        user_specs = [
            ("arjun.mehta@example.com", "Arjun Mehta", "IN"),
            ("elena.rostova@example.com", "Elena Rostova", "DE"),
            ("marcus.chen@example.com", "Marcus Chen", "US"),
            ("sofia.alvarez@example.com", "Sofia Alvarez", "ES"),
            ("liam.oconnor@example.com", "Liam O'Connor", "IE"),
            ("hana.takahashi@example.com", "Hana Takahashi", "JP"),
            ("noah.lindqvist@example.com", "Noah Lindqvist", "SE"),
            ("priya.nair@example.com", "Priya Nair", "IN"),
            ("lucas.bernard@example.com", "Lucas Bernard", "FR"),
            ("amelia.wright@example.com", "Amelia Wright", "GB"),
            ("david.kim@example.com", "David Kim", "KR"),
            ("clara.silva@example.com", "Clara Silva", "BR"),
            ("ethan.brooks@example.com", "Ethan Brooks", "US"),
            ("maya.patel@example.com", "Maya Patel", "CA"),
            ("oliver.schmidt@example.com", "Oliver Schmidt", "DE"),
            ("zoe.martin@example.com", "Zoe Martin", "AU"),
            ("mateo.gomez@example.com", "Mateo Gomez", "MX"),
            ("chloe.dubois@example.com", "Chloe Dubois", "FR"),
        ]
        user_rows = [
            (
                email,
                name,
                country,
                (base_dt + timedelta(days=i * 5, hours=i % 12)).strftime("%Y-%m-%d %H:%M:%S"),
            )
            for i, (email, name, country) in enumerate(user_specs)
        ]
        cur.executemany(
            "INSERT INTO users (email, full_name, country, created_at) VALUES (?, ?, ?, ?);",
            user_rows,
        )

        # 2. Categories (5 rows)
        categories = [
            ("Developer Hardware", "Mechanical keyboards, docks, and ergonomic workstations"),
            ("Cloud & Edge Compute", "Single-board computers, NAS enclosures, and NVMe storage"),
            ("Audio & Studio", "Studio monitors, DACs, and noise-cancelling headsets"),
            ("Displays & Optics", "4K IPS monitors, webcams, and desk lighting"),
            ("Accessories & Power", "GaN chargers, Thunderbolt cables, and travel organizers"),
        ]
        cur.executemany(
            "INSERT INTO categories (name, description) VALUES (?, ?);",
            categories,
        )

        # 3. Products (15 rows)
        products = [
            ("HW-KB-001", "Carbon TKL Mechanical Keyboard", 1, 149.00, 42),
            ("HW-MS-002", "Precision Ergonomic Vertical Mouse", 1, 89.50, 65),
            ("HW-DK-003", "Thunderbolt 4 Pro Studio Dock", 1, 279.00, 19),
            ("EC-NV-004", "2TB Gen4 NVMe Enterprise SSD", 2, 169.99, 54),
            ("EC-NS-005", "4-Bay Compact Aluminum NAS", 2, 429.00, 11),
            ("EC-SB-006", "ARM64 Edge Compute Kit 16GB", 2, 124.00, 38),
            ("AU-HS-007", "Acoustic Studio ANC Headphones", 3, 299.00, 27),
            ("AU-DC-008", "Balanced USB-C Reference DAC", 3, 139.00, 33),
            ("AU-MC-009", "Dynamic Broadcast XLR Microphone", 3, 199.00, 22),
            ("DP-MN-010", "27-Inch 4K Color-Calibrated Monitor", 4, 549.00, 14),
            ("DP-WC-011", "4K Low-Light Studio Webcam", 4, 159.00, 47),
            ("DP-LT-012", "Asymmetric Monitor LED Light Bar", 4, 79.00, 81),
            ("AC-CH-013", "140W 4-Port GaN Power Adapter", 5, 84.00, 95),
            ("AC-CB-014", "2m Braided USB4 40Gbps Cable", 5, 29.99, 140),
            ("AC-BG-015", "Weatherproof Tech Organizer Pouch", 5, 44.50, 73),
        ]
        cur.executemany(
            """
            INSERT INTO products (sku, name, category_id, unit_price, stock_qty)
            VALUES (?, ?, ?, ?, ?);
            """,
            products,
        )

        # 4. Orders (40 rows) & 5. Order Items (~95 rows)
        statuses = ["PAID", "SHIPPED", "DELIVERED", "PROCESSING", "REFUNDED"]
        order_item_count = 0
        for order_idx in range(1, 41):
            user_id = rng.randint(1, len(user_specs))
            status = rng.choices(statuses, weights=[25, 25, 35, 10, 5], k=1)[0]
            order_dt = (base_dt + timedelta(days=rng.randint(10, 260), hours=rng.randint(0, 23))).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            cur.execute(
                "INSERT INTO orders (user_id, status, order_date, total_amount) VALUES (?, ?, ?, 0.0);",
                (user_id, status, order_dt),
            )
            order_id = cur.lastrowid

            num_lines = rng.randint(1, 4)
            chosen_products = rng.sample(range(1, len(products) + 1), k=num_lines)
            running_total = 0.0
            for prod_id in chosen_products:
                qty = rng.randint(1, 3)
                unit_price = products[prod_id - 1][3]
                running_total += qty * unit_price
                cur.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, quantity, unit_price)
                    VALUES (?, ?, ?, ?);
                    """,
                    (order_id, prod_id, qty, unit_price),
                )
                order_item_count += 1

            cur.execute(
                "UPDATE orders SET total_amount = ? WHERE order_id = ?;",
                (round(running_total, 2), order_id),
            )

        # 6. Audit Logs (80 rows - intentionally unindexed on `action` for EXPLAIN FULL_SCAN demo)
        actions = [
            "USER_LOGIN",
            "CART_UPDATED",
            "CHECKOUT_COMPLETED",
            "PASSWORD_CHANGED",
            "API_KEY_ROTATED",
            "EXPORT_REQUESTED",
        ]
        audit_rows = []
        for i in range(80):
            uid = rng.randint(1, len(user_specs))
            act = rng.choice(actions)
            ip = f"10.{rng.randint(0, 255)}.{rng.randint(1, 254)}.{rng.randint(2, 250)}"
            ts = (base_dt + timedelta(days=rng.randint(1, 280), minutes=i * 17)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            audit_rows.append((uid, act, ip, ts))

        cur.executemany(
            "INSERT INTO audit_logs (user_id, action, ip_address, logged_at) VALUES (?, ?, ?, ?);",
            audit_rows,
        )

        conn.commit()
    finally:
        conn.close()

    total_rows = len(user_rows) + len(categories) + len(products) + 40 + order_item_count + len(audit_rows)
    logger.info("Seeded sample E-Commerce DB at %s (%d total rows across 6 tables)", target, total_rows)
    return {
        "db_path": str(target),
        "tables_created": 6,
        "total_rows": total_rows,
    }
