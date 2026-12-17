from contextlib import closing
import hashlib
import hmac
from pathlib import Path
import re
import secrets
import sqlite3


DB_PATH = Path(__file__).with_name("penjualan_bbm.db")
ACCOUNT_ROLES = ("Admin", "Petugas", "Owner")
PASSWORD_HASH_ITERATIONS = 600_000
USERNAME_PATTERN = re.compile(r"[a-z0-9_.-]{3,32}\Z")
SEED_PRODUCTS = [
    ("Pertamax", "Bahan Bakar Premium", 16000),
    ("Pertalite", "Bahan Bakar Subsidi", 10000),
    ("Dexlite", "Bahan Bakar Premium", 24000),
    ("Bio Solar", "Bahan Bakar Subsidi", 7000),
    ("Pertamina Dex", "Bahan Bakar Premium", 26000),
]
# (tanggal, nama produk, harga per liter saat transaksi, jumlah liter)
SEED_SALES = [
    ("2026-08-03", "Pertamax", 16000, 3),
    ("2026-08-03", "Pertalite", 10000, 2),
    ("2026-08-05", "Dexlite", 24000, 2),
    ("2026-08-07", "Bio Solar", 7000, 4),
    ("2026-08-10", "Pertamina Dex", 26000, 5),
    ("2026-08-14", "Pertamax", 16000, 5),
    ("2026-08-17", "Pertalite", 10000, 6),
    ("2026-08-17", "Dexlite", 24000, 6),
    ("2026-08-19", "Bio Solar", 7000, 3),
    ("2026-08-21", "Pertamina Dex", 26000, 3),
    ("2026-08-26", "Pertamax", 16000, 3),
    ("2026-08-28", "Pertalite", 10000, 4),
    ("2026-08-31", "Dexlite", 24000, 1),
    ("2026-09-01", "Bio Solar", 7000, 4),
    ("2026-09-02", "Pertamina Dex", 26000, 4),
    ("2026-09-07", "Pertamax", 16000, 5),
    ("2026-09-09", "Pertalite", 10000, 4),
    ("2026-09-11", "Dexlite", 24000, 3),
    ("2026-09-14", "Bio Solar", 7000, 6),
    ("2026-09-16", "Pertamina Dex", 26000, 2),
    ("2026-09-21", "Pertamax", 16000, 5),
    ("2026-09-23", "Pertalite", 10000, 3),
    ("2026-09-25", "Dexlite", 24000, 5),
    ("2026-09-28", "Bio Solar", 7000, 2),
    ("2026-09-30", "Pertamina Dex", 26000, 3),
]
# Transaksi contoh terbaru agar dashboard dan riwayat menampilkan periode
# berjalan serta bulan sebelumnya pada deployment yang sudah memiliki data.
RECENT_SEED_SALES = [
    ("2026-10-02", "Pertalite", 10000, 13),
    ("2026-10-05", "Pertamax", 16000, 9),
    ("2026-10-08", "Bio Solar", 7000, 17),
    ("2026-10-11", "Dexlite", 24000, 8),
    ("2026-10-14", "Pertamina Dex", 26000, 6),
    ("2026-10-17", "Pertalite", 10000, 16),
    ("2026-10-20", "Pertamax", 16000, 11),
    ("2026-10-23", "Bio Solar", 7000, 19),
    ("2026-10-26", "Dexlite", 24000, 9),
    ("2026-10-29", "Pertamina Dex", 26000, 7),
    ("2026-11-01", "Pertalite", 10000, 12),
    ("2026-11-02", "Pertamax", 16000, 8),
    ("2026-11-03", "Bio Solar", 7000, 20),
    ("2026-11-05", "Dexlite", 24000, 10),
    ("2026-11-06", "Pertamina Dex", 26000, 9),
    ("2026-11-08", "Pertalite", 10000, 15),
    ("2026-11-10", "Pertamax", 16000, 10),
    ("2026-11-12", "Dexlite", 24000, 8),
    ("2026-11-14", "Bio Solar", 7000, 15),
    ("2026-11-16", "Pertalite", 10000, 18),
    ("2026-11-18", "Pertamina Dex", 26000, 7),
    ("2026-11-20", "Pertamax", 16000, 12),
    ("2026-11-22", "Dexlite", 24000, 10),
    ("2026-11-24", "Bio Solar", 7000, 22),
    ("2026-11-26", "Pertalite", 10000, 14),
    ("2026-11-28", "Pertamax", 16000, 9),
    ("2026-11-30", "Dexlite", 24000, 11),
    ("2026-12-01", "Pertalite", 10000, 16),
    ("2026-12-02", "Pertamax", 16000, 10),
    ("2026-12-03", "Bio Solar", 7000, 18),
    ("2026-12-04", "Dexlite", 24000, 9),
    ("2026-12-05", "Pertamina Dex", 26000, 8),
    ("2026-12-06", "Pertalite", 10000, 12),
    ("2026-12-07", "Pertamax", 16000, 11),
    ("2026-12-08", "Bio Solar", 7000, 14),
]


def get_connection():
    """Buka koneksi SQLite dan aktifkan pemeriksaan foreign key."""
    connection = sqlite3.connect(DB_PATH)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_accounts():
    """Buat dan migrasikan tabel akun; akun lama perlu kata sandi baru."""
    with closing(get_connection()) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                username TEXT PRIMARY KEY,
                role TEXT NOT NULL DEFAULT 'Petugas',
                password_hash TEXT
            )
            """
        )
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(accounts)")
        }
        if "role" not in columns:
            connection.execute(
                "ALTER TABLE accounts ADD COLUMN role TEXT NOT NULL DEFAULT 'Petugas'"
            )
        if "password_hash" not in columns:
            connection.execute("ALTER TABLE accounts ADD COLUMN password_hash TEXT")
        account_count = connection.execute(
            "SELECT COUNT(*) FROM accounts"
        ).fetchone()[0]
        if account_count == 0:
            connection.executemany(
                "INSERT OR IGNORE INTO accounts (username, role) VALUES (?, 'Petugas')",
                [(username.lower(),) for username in ALLOWED_USERNAMES],
            )
        connection.commit()


def get_account(username):
    """Ambil identitas dan role akun tanpa membuka data kata sandi."""
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT username, role, password_hash FROM accounts WHERE username = ?",
            (username.strip().lower(),),
        ).fetchone()
    if row is None:
        return None
    return {"username": row[0], "role": row[1], "password_hash": row[2]}


def hash_password(password):
    """Hash kata sandi dengan salt acak dan PBKDF2-HMAC-SHA256."""
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
    )
    return f"pbkdf2_sha256${PASSWORD_HASH_ITERATIONS}${salt.hex()}${password_hash.hex()}"


def verify_password(password, encoded_hash):
    """Verifikasi kata sandi akun dan tolak hash yang formatnya tidak dikenal."""
    if not encoded_hash:
        return False
    try:
        algorithm, iterations, salt_hex, hash_hex = encoded_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations)
        if not 100_000 <= iterations <= 2_000_000:
            return False
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            iterations,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def create_account(username, password, role):
    """Buat akun dengan role dan hash kata sandi."""
    username = username.strip().lower()
    if (
        not USERNAME_PATTERN.fullmatch(username)
        or role not in ACCOUNT_ROLES
        or len(password) < 8
    ):
        return False
    with closing(get_connection()) as connection:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO accounts (username, role, password_hash)
            VALUES (?, ?, ?)
            """,
            (username, role, hash_password(password)),
        )
        connection.commit()
        return cursor.rowcount == 1


def update_account(username, password, role):
    """Atur role dan kata sandi akun yang sudah ada."""
    if role not in ACCOUNT_ROLES or (password and len(password) < 8):
        return False
    with closing(get_connection()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        username = username.strip().lower()
        current_role = connection.execute(
            "SELECT role FROM accounts WHERE username = ?", (username,)
        ).fetchone()
        if current_role is None:
            connection.rollback()
            return False
        if current_role[0] == "Admin" and role != "Admin":
            admin_count = connection.execute(
                "SELECT COUNT(*) FROM accounts WHERE role = 'Admin'"
            ).fetchone()[0]
            if admin_count <= 1:
                connection.rollback()
                return False
        if password:
            cursor = connection.execute(
                """
                UPDATE accounts SET role = ?, password_hash = ?
                WHERE username = ?
                """,
                (role, hash_password(password), username),
            )
        else:
            cursor = connection.execute(
                "UPDATE accounts SET role = ? WHERE username = ?",
                (role, username),
            )
        connection.commit()
        return cursor.rowcount == 1


def list_accounts():
    """Ambil daftar akun tanpa menyertakan hash kata sandi."""
    with closing(get_connection()) as connection:
        return connection.execute(
            "SELECT username, role FROM accounts ORDER BY username"
        ).fetchall()


def has_admin_account():
    """Periksa apakah akun Admin dengan kata sandi sudah tersedia."""
    with closing(get_connection()) as connection:
        return (
            connection.execute(
                """
                SELECT 1 FROM accounts
                WHERE role = 'Admin' AND password_hash IS NOT NULL
                LIMIT 1
                """
            ).fetchone()
            is not None
        )


def create_initial_admin(username, password):
    """Buat satu-satunya akun Admin awal secara atomik."""
    username = username.strip().lower()
    if not USERNAME_PATTERN.fullmatch(username) or len(password) < 8:
        return False
    with closing(get_connection()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        has_admin = connection.execute(
            "SELECT 1 FROM accounts WHERE role = 'Admin' LIMIT 1"
        ).fetchone()
        if has_admin:
            connection.rollback()
            return False
        existing_account = connection.execute(
            "SELECT 1 FROM accounts WHERE username = ?", (username,)
        ).fetchone()
        password_hash = hash_password(password)
        if existing_account:
            cursor = connection.execute(
                """
                UPDATE accounts SET role = 'Admin', password_hash = ?
                WHERE username = ?
                """,
                (password_hash, username),
            )
        else:
            cursor = connection.execute(
                """
                INSERT INTO accounts (username, role, password_hash)
                VALUES (?, 'Admin', ?)
                """,
                (username, password_hash),
            )
        connection.commit()
        return cursor.rowcount == 1


def _account_reset_key_hash(recovery_key):
    return hashlib.sha256(recovery_key.encode("utf-8")).hexdigest()


def is_account_reset_key_used(recovery_key):
    """Periksa apakah kunci pemulihan ini sudah pernah dipakai."""
    if not recovery_key:
        return False
    with closing(get_connection()) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS account_reset_keys (
                key_hash TEXT PRIMARY KEY,
                used_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.commit()
        return (
            connection.execute(
                "SELECT 1 FROM account_reset_keys WHERE key_hash = ?",
                (_account_reset_key_hash(recovery_key),),
            ).fetchone()
            is not None
        )


def reset_accounts(accounts, recovery_key):
    """Ganti seluruh akun secara atomik tanpa mengubah data operasional."""
    if not recovery_key or len(accounts) != len(ACCOUNT_ROLES):
        return False

    normalized_accounts = []
    usernames = set()
    roles = set()
    for username, role, password in accounts:
        username = username.strip().lower()
        if (
            not USERNAME_PATTERN.fullmatch(username)
            or role not in ACCOUNT_ROLES
            or len(password) < 8
            or username in usernames
            or role in roles
        ):
            return False
        usernames.add(username)
        roles.add(role)
        normalized_accounts.append((username, role, hash_password(password)))

    if roles != set(ACCOUNT_ROLES):
        return False

    with closing(get_connection()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS account_reset_keys (
                key_hash TEXT PRIMARY KEY,
                used_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        key_hash = _account_reset_key_hash(recovery_key)
        if connection.execute(
            "SELECT 1 FROM account_reset_keys WHERE key_hash = ?", (key_hash,)
        ).fetchone():
            connection.rollback()
            return False
        connection.execute("DELETE FROM accounts")
        connection.executemany(
            """
            INSERT INTO accounts (username, role, password_hash)
            VALUES (?, ?, ?)
            """,
            normalized_accounts,
        )
        connection.execute(
            "INSERT INTO account_reset_keys (key_hash) VALUES (?)", (key_hash,)
        )
        connection.commit()
    return True


def initialize_database():
    """Buat tabel, isi katalog, dan isi transaksi simulasi jika masih kosong."""
    with closing(get_connection()) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL,
                catalog_price INTEGER NOT NULL CHECK (catalog_price > 0),
                stock INTEGER NOT NULL DEFAULT 50,
                cost_price INTEGER
            );

            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sale_date TEXT NOT NULL,
                product_id INTEGER NOT NULL,
                unit_price INTEGER NOT NULL CHECK (unit_price > 0),
                unit_cost INTEGER,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                total INTEGER NOT NULL CHECK (total = unit_price * quantity),
                created_by TEXT,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'cancelled')),
                FOREIGN KEY (product_id) REFERENCES products(id)
            );

            CREATE TABLE IF NOT EXISTS sale_cancellation_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sale_id INTEGER NOT NULL,
                requested_by TEXT NOT NULL,
                reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
                requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'rejected')),
                decided_by TEXT,
                decision_reason TEXT,
                decided_at TEXT,
                FOREIGN KEY (sale_id) REFERENCES sales(id)
            );

            CREATE UNIQUE INDEX IF NOT EXISTS one_pending_cancellation_per_sale
                ON sale_cancellation_requests(sale_id)
                WHERE status = 'pending';

            CREATE TABLE IF NOT EXISTS stock_purchases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                price_per_liter INTEGER NOT NULL CHECK (price_per_liter > 0),
                quantity_liter INTEGER NOT NULL CHECK (quantity_liter > 0),
                total_price INTEGER NOT NULL CHECK (total_price > 0),
                purchased_at TEXT NOT NULL
            );
            """
        )
        product_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(products)")
        }
        if "cost_price" not in product_columns:
            connection.execute("ALTER TABLE products ADD COLUMN cost_price INTEGER")

        sales_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(sales)")
        }
        if "unit_cost" not in sales_columns:
            connection.execute("ALTER TABLE sales ADD COLUMN unit_cost INTEGER")
        if "created_by" not in sales_columns:
            connection.execute("ALTER TABLE sales ADD COLUMN created_by TEXT")
        if "status" not in sales_columns:
            connection.execute(
                "ALTER TABLE sales ADD COLUMN status TEXT NOT NULL DEFAULT 'active'"
            )

        connection.execute(
            "DELETE FROM sales WHERE product_id IN (SELECT id FROM products WHERE name = 'Nitrogen')"
        )
        connection.execute("DELETE FROM products WHERE name = 'Nitrogen'")

        connection.executemany(
            """
            INSERT OR IGNORE INTO products (name, category, catalog_price, cost_price)
            VALUES (?, ?, ?, ?)
            """,
            [(name, category, price, price - 4000) for name, category, price in SEED_PRODUCTS],
        )
        connection.execute(
            "UPDATE products SET cost_price = catalog_price - 4000 WHERE cost_price IS NULL OR cost_price <= 0"
        )

        stock_purchase_count = connection.execute(
            "SELECT COUNT(*) FROM stock_purchases"
        ).fetchone()[0]
        if stock_purchase_count == 0:
            connection.executemany(
                """
                INSERT INTO stock_purchases
                    (product_name, price_per_liter, quantity_liter, total_price, purchased_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    ("Pertamax", 15000, 2000, 30000000, "2026-10-10T09:00:00"),
                    ("Pertalite", 6000, 1500, 13500000, "2026-10-12T11:20:00"),
                ],
            )

        sales_count = connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
        if sales_count == 0:
            product_ids = dict(
                connection.execute("SELECT name, id FROM products").fetchall()
            )
            product_costs = dict(
                connection.execute("SELECT id, cost_price FROM products").fetchall()
            )
            connection.executemany(
                """
                INSERT INTO sales
                    (sale_date, product_id, unit_price, unit_cost, quantity, total)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        sale_date,
                        product_ids[name],
                        price,
                        product_costs[product_ids[name]],
                        quantity,
                        price * quantity,
                    )
                    for sale_date, name, price, quantity in SEED_SALES
                ],
            )
        else:
            connection.execute(
                """
                UPDATE sales
                SET unit_cost = (
                    SELECT products.cost_price
                    FROM products
                    WHERE products.id = sales.product_id
                )
                WHERE unit_cost IS NULL
                """
            )

        product_ids = dict(
            connection.execute("SELECT name, id FROM products").fetchall()
        )
        product_costs = dict(
            connection.execute("SELECT id, cost_price FROM products").fetchall()
        )
        connection.executemany(
            """
            INSERT INTO sales
                (sale_date, product_id, unit_price, unit_cost, quantity, total)
            SELECT ?, ?, ?, ?, ?, ?
            WHERE NOT EXISTS (
                SELECT 1 FROM sales
                WHERE sale_date = ? AND product_id = ?
                    AND unit_price = ? AND quantity = ?
            )
            """,
            [
                (
                    sale_date,
                    product_ids[name],
                    price,
                    product_costs[product_ids[name]],
                    quantity,
                    price * quantity,
                    sale_date,
                    product_ids[name],
                    price,
                    quantity,
                )
                for sale_date, name, price, quantity in RECENT_SEED_SALES
            ],
        )
        connection.commit()


def create_sale_cancellation_request(sale_id, requested_by, reason):
    """Create a pending cancellation request from a Petugas account."""
    reason = str(reason or "").strip()
    if not reason:
        return "invalid_reason"

    with closing(get_connection()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        account = connection.execute(
            "SELECT role FROM accounts WHERE username = ?", (requested_by,)
        ).fetchone()
        if not account or account[0] != "Petugas":
            return "forbidden"

        sale = connection.execute(
            "SELECT status FROM sales WHERE id = ?", (sale_id,)
        ).fetchone()
        if not sale:
            return "not_found"
        if sale[0] != "active":
            return "already_cancelled"

        pending_request = connection.execute(
            """
            SELECT 1 FROM sale_cancellation_requests
            WHERE sale_id = ? AND status = 'pending'
            """,
            (sale_id,),
        ).fetchone()
        if pending_request:
            return "pending_exists"

        connection.execute(
            """
            INSERT INTO sale_cancellation_requests (sale_id, requested_by, reason)
            VALUES (?, ?, ?)
            """,
            (sale_id, requested_by, reason),
        )
        connection.commit()
    return "created"


def decide_sale_cancellation_request(
    request_id, decided_by, decision, decision_reason=""
):
    """Approve or reject a pending request, restoring stock only on approval."""
    if decision not in ("approved", "rejected"):
        return "invalid_decision"
    decision_reason = str(decision_reason or "").strip()
    if decision == "rejected" and not decision_reason:
        return "invalid_decision_reason"

    with closing(get_connection()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        account = connection.execute(
            "SELECT role FROM accounts WHERE username = ?", (decided_by,)
        ).fetchone()
        if not account or account[0] != "Admin":
            return "forbidden"

        request = connection.execute(
            """
            SELECT sale_id, requested_by, status
            FROM sale_cancellation_requests
            WHERE id = ?
            """,
            (request_id,),
        ).fetchone()
        if not request:
            return "not_found"
        sale_id, requested_by, request_status = request
        if requested_by == decided_by:
            return "self_decision_forbidden"
        if request_status != "pending":
            return "already_decided"

        if decision == "approved":
            sale = connection.execute(
                "SELECT product_id, quantity, status FROM sales WHERE id = ?",
                (sale_id,),
            ).fetchone()
            if not sale or sale[2] != "active":
                return "already_cancelled"
            product_id, quantity, _ = sale
            cursor = connection.execute(
                "UPDATE sales SET status = 'cancelled' "
                "WHERE id = ? AND status = 'active'",
                (sale_id,),
            )
            if cursor.rowcount != 1:
                return "already_cancelled"
            cursor = connection.execute(
                "UPDATE products SET stock = stock + ? WHERE id = ?",
                (quantity, product_id),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Cannot restore stock for cancellation request {request_id}"
                )

        connection.execute(
            """
            UPDATE sale_cancellation_requests
            SET status = ?, decided_by = ?, decision_reason = ?,
                decided_at = CURRENT_TIMESTAMP
            WHERE id = ? AND status = 'pending'
            """,
            (
                decision,
                decided_by,
                decision_reason or None,
                request_id,
            ),
        )
        connection.commit()
    return decision


ALLOWED_USERNAMES = frozenset({"ryan", "wilis", "amel", "tasya"})
