from contextlib import closing
import tempfile
import unittest
from pathlib import Path

import database


class DatabaseSeedTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "test.db"

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_recent_sample_sales_are_backfilled_once_without_removing_real_sales(self):
        database.initialize_database()
        with closing(database.get_connection()) as connection:
            connection.execute("DELETE FROM sales WHERE sale_date >= '2026-10-01'")
            product_id = connection.execute(
                "SELECT id FROM products WHERE name = 'Pertamax'"
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO sales
                    (sale_date, product_id, unit_price, unit_cost, quantity, total)
                VALUES ('2026-09-15', ?, 16000, 12000, 2, 32000)
                """,
                (product_id,),
            )
            connection.commit()

        database.initialize_database()
        with closing(database.get_connection()) as connection:
            recent_sales_count = connection.execute(
                "SELECT COUNT(*) FROM sales WHERE sale_date >= '2026-10-01'"
            ).fetchone()[0]
            preserved_sale_count = connection.execute(
                "SELECT COUNT(*) FROM sales WHERE sale_date = '2026-09-15'"
            ).fetchone()[0]
            initial_count = connection.execute(
                "SELECT COUNT(*) FROM sales"
            ).fetchone()[0]

        self.assertEqual(recent_sales_count, len(database.RECENT_SEED_SALES))
        self.assertEqual(preserved_sale_count, 1)

        database.initialize_database()
        with closing(database.get_connection()) as connection:
            repeated_count = connection.execute(
                "SELECT COUNT(*) FROM sales"
            ).fetchone()[0]
        self.assertEqual(repeated_count, initial_count)


if __name__ == "__main__":
    unittest.main()
