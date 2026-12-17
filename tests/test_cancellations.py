from contextlib import closing
import tempfile
import unittest
from pathlib import Path

import database


class CancellationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "app.db"
        database.initialize_accounts()
        database.initialize_database()
        database.create_initial_admin("admin", "admin-passphrase")
        database.create_account("admin2", "admin2-passphrase", "Admin")
        database.create_account("petugas", "petugas-passphrase", "Petugas")
        database.create_account("petugas2", "petugas2-passphrase", "Petugas")
        database.create_account("owner", "owner-passphrase", "Owner")

        with closing(database.get_connection()) as connection:
            self.sale = connection.execute(
                """
                SELECT id, product_id, quantity
                FROM sales
                WHERE status = 'active'
                ORDER BY id
                LIMIT 1
                """
            ).fetchone()
            self.initial_stock = connection.execute(
                "SELECT stock FROM products WHERE id = ?", (self.sale[1],)
            ).fetchone()[0]

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_request_requires_reason_and_prevents_duplicate_pending_requests(self):
        sale_id = self.sale[0]
        self.assertEqual(
            database.create_sale_cancellation_request(sale_id, "petugas", "  "),
            "invalid_reason",
        )
        self.assertEqual(
            database.create_sale_cancellation_request(
                sale_id, "owner", "Data transaksi keliru"
            ),
            "forbidden",
        )
        self.assertEqual(
            database.create_sale_cancellation_request(
                sale_id, "petugas", "Data transaksi keliru"
            ),
            "created",
        )
        self.assertEqual(
            database.create_sale_cancellation_request(
                sale_id, "admin", "Admin tidak dapat mengajukan"
            ),
            "forbidden",
        )
        self.assertEqual(
            database.create_sale_cancellation_request(
                sale_id, "petugas2", "Permintaan duplikat"
            ),
            "pending_exists",
        )

    def test_only_admin_can_decide_and_rejection_does_not_change_stock(self):
        sale_id = self.sale[0]
        self.assertEqual(
            database.create_sale_cancellation_request(
                sale_id, "petugas", "Jumlah transaksi salah"
            ),
            "created",
        )
        with closing(database.get_connection()) as connection:
            request_id = connection.execute(
                "SELECT id FROM sale_cancellation_requests WHERE sale_id = ?",
                (sale_id,),
            ).fetchone()[0]

        self.assertEqual(
            database.decide_sale_cancellation_request(
                request_id, "petugas", "rejected", "Tidak disetujui"
            ),
            "forbidden",
        )
        self.assertEqual(
            database.decide_sale_cancellation_request(
                request_id, "admin", "rejected", ""
            ),
            "invalid_decision_reason",
        )
        self.assertEqual(
            database.decide_sale_cancellation_request(
                request_id, "admin", "rejected", "Bukti transaksi sesuai"
            ),
            "rejected",
        )
        with closing(database.get_connection()) as connection:
            sale_status = connection.execute(
                "SELECT status FROM sales WHERE id = ?", (sale_id,)
            ).fetchone()[0]
            stock = connection.execute(
                "SELECT stock FROM products WHERE id = ?", (self.sale[1],)
            ).fetchone()[0]
            request = connection.execute(
                """
                SELECT status, requested_by, decided_by, reason, decision_reason,
                       requested_at, decided_at
                FROM sale_cancellation_requests WHERE id = ?
                """,
                (request_id,),
            ).fetchone()

        self.assertEqual(sale_status, "active")
        self.assertEqual(stock, self.initial_stock)
        self.assertEqual(request[:5], (
            "rejected",
            "petugas",
            "admin",
            "Jumlah transaksi salah",
            "Bukti transaksi sesuai",
        ))
        self.assertTrue(request[5])
        self.assertTrue(request[6])

    def test_admin_cannot_decide_own_request_but_another_admin_can(self):
        sale_id = self.sale[0]
        with closing(database.get_connection()) as connection:
            cursor = connection.execute(
                """
                INSERT INTO sale_cancellation_requests
                    (sale_id, requested_by, reason)
                VALUES (?, 'admin', 'Permohonan Admin yang diuji')
                """,
                (sale_id,),
            )
            request_id = cursor.lastrowid
            connection.commit()

        self.assertEqual(
            database.create_sale_cancellation_request(
                sale_id, "admin", "Admin tidak boleh mengajukan"
            ),
            "forbidden",
        )
        self.assertEqual(
            database.decide_sale_cancellation_request(
                request_id, "admin", "approved"
            ),
            "self_decision_forbidden",
        )
        self.assertEqual(
            database.decide_sale_cancellation_request(
                request_id, "admin2", "approved"
            ),
            "approved",
        )
        with closing(database.get_connection()) as connection:
            sale_status = connection.execute(
                "SELECT status FROM sales WHERE id = ?", (sale_id,)
            ).fetchone()[0]
            stock = connection.execute(
                "SELECT stock FROM products WHERE id = ?", (self.sale[1],)
            ).fetchone()[0]

        self.assertEqual(sale_status, "cancelled")
        self.assertEqual(stock, self.initial_stock + self.sale[2])
        self.assertEqual(
            database.decide_sale_cancellation_request(
                request_id, "admin2", "approved"
            ),
            "already_decided",
        )
        with closing(database.get_connection()) as connection:
            stock_after_duplicate = connection.execute(
                "SELECT stock FROM products WHERE id = ?", (self.sale[1],)
            ).fetchone()[0]
        self.assertEqual(stock_after_duplicate, stock)
        self.assertEqual(
            database.create_sale_cancellation_request(
                sale_id, "petugas", "Diajukan kembali setelah dibatalkan"
            ),
            "already_cancelled",
        )

    def test_rejected_request_can_be_submitted_again(self):
        sale_id = self.sale[0]
        database.create_sale_cancellation_request(
            sale_id, "petugas", "Permohonan pertama"
        )
        with closing(database.get_connection()) as connection:
            request_id = connection.execute(
                "SELECT id FROM sale_cancellation_requests WHERE sale_id = ?",
                (sale_id,),
            ).fetchone()[0]
        database.decide_sale_cancellation_request(
            request_id, "admin", "rejected", "Periksa kembali"
        )

        self.assertEqual(
            database.create_sale_cancellation_request(
                sale_id, "petugas", "Permohonan dengan bukti tambahan"
            ),
            "created",
        )

    def test_existing_sales_database_is_migrated_without_losing_transactions(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.db"
        database.DB_PATH = legacy_path
        with closing(database.get_connection()) as connection:
            connection.executescript(
                """
                CREATE TABLE products (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    category TEXT NOT NULL,
                    catalog_price INTEGER NOT NULL,
                    stock INTEGER NOT NULL DEFAULT 50
                );
                CREATE TABLE sales (
                    id INTEGER PRIMARY KEY,
                    sale_date TEXT NOT NULL,
                    product_id INTEGER NOT NULL,
                    unit_price INTEGER NOT NULL,
                    quantity INTEGER NOT NULL,
                    total INTEGER NOT NULL
                );
                INSERT INTO products
                    (id, name, category, catalog_price, stock)
                VALUES (1, 'Pertamax', 'Bahan Bakar Premium', 16000, 50);
                INSERT INTO sales
                    (id, sale_date, product_id, unit_price, quantity, total)
                VALUES (1, '2026-08-03', 1, 16000, 3, 48000);
                """
            )

        database.initialize_database()
        with closing(database.get_connection()) as connection:
            sale = connection.execute(
                "SELECT created_by, status, unit_cost FROM sales WHERE id = 1"
            ).fetchone()
            request_table = connection.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name = 'sale_cancellation_requests'
                """
            ).fetchone()
        self.assertEqual(sale, (None, "active", 12000))
        self.assertEqual(request_table[0], "sale_cancellation_requests")


if __name__ == "__main__":
    unittest.main()
