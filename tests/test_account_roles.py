import sqlite3
import tempfile
import unittest
from pathlib import Path

import database


class AccountRoleTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "test.db"
        database.initialize_accounts()

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_existing_account_table_is_migrated_with_petugas_role(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.db"
        connection = sqlite3.connect(legacy_path)
        try:
            connection.execute(
                "CREATE TABLE accounts (username TEXT PRIMARY KEY)"
            )
            connection.execute(
                "INSERT INTO accounts (username) VALUES ('olduser')"
            )
            connection.commit()
        finally:
            connection.close()

        database.DB_PATH = legacy_path
        database.initialize_accounts()

        account = database.get_account("olduser")
        self.assertEqual(account["role"], "Petugas")
        self.assertIsNone(account["password_hash"])

    def test_password_hash_and_initial_admin_creation(self):
        self.assertTrue(
            database.create_initial_admin("Admin", "secure-passphrase")
        )
        self.assertTrue(database.has_admin_account())
        account = database.get_account("admin")
        self.assertEqual(account["role"], "Admin")
        self.assertNotEqual(account["password_hash"], "secure-passphrase")
        self.assertTrue(
            database.verify_password("secure-passphrase", account["password_hash"])
        )
        self.assertFalse(
            database.verify_password("wrong-password", account["password_hash"])
        )
        self.assertFalse(
            database.create_initial_admin("another-admin", "other-passphrase")
        )

    def test_admin_can_create_users_and_last_admin_cannot_be_demoted(self):
        database.create_initial_admin("admin", "secure-passphrase")
        self.assertTrue(
            database.create_account("Operator", "owner-passphrase", "Owner")
        )
        self.assertFalse(
            database.update_account("admin", "new-passphrase", "Petugas")
        )
        self.assertTrue(
            database.update_account("operator", "new-passphrase", "Owner")
        )
        operator = database.get_account("operator")
        self.assertTrue(
            database.verify_password("new-passphrase", operator["password_hash"])
        )
        self.assertFalse(
            database.create_account("invalid", "short", "Owner")
        )

    def test_malformed_password_hash_is_rejected(self):
        self.assertFalse(database.verify_password("any-password", "not-a-hash"))

    def test_reset_accounts_replaces_old_accounts_and_hashes_new_passwords(self):
        database.initialize_database()
        connection = database.get_connection()
        sales_before_reset = connection.execute(
            "SELECT COUNT(*) FROM sales"
        ).fetchone()[0]
        connection.close()

        accounts = [
            ("AdminNE", "Admin", "admin-passphrase"),
            ("OprNE", "Petugas", "petugas-passphrase"),
            ("OwnerNE", "Owner", "owner-passphrase"),
        ]

        recovery_key = "temporary-recovery-key"
        self.assertTrue(database.reset_accounts(accounts, recovery_key))
        self.assertTrue(database.is_account_reset_key_used(recovery_key))
        database.initialize_accounts()
        self.assertEqual(
            database.list_accounts(),
            [
                ("adminne", "Admin"),
                ("oprne", "Petugas"),
                ("ownerne", "Owner"),
            ],
        )
        for username, _, password in accounts:
            account = database.get_account(username)
            self.assertTrue(
                database.verify_password(password, account["password_hash"])
            )

        connection = database.get_connection()
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0],
            sales_before_reset,
        )
        connection.close()
        self.assertFalse(database.reset_accounts(accounts, recovery_key))

    def test_invalid_account_reset_keeps_existing_accounts(self):
        database.create_initial_admin("admin", "secure-passphrase")
        original_accounts = database.list_accounts()

        self.assertFalse(
            database.reset_accounts(
                [
                    ("adminne", "Admin", "admin-passphrase"),
                    ("oprne", "Petugas", "short"),
                    ("ownerne", "Owner", "owner-passphrase"),
                ],
                "temporary-recovery-key",
            )
        )
        self.assertEqual(database.list_accounts(), original_accounts)


if __name__ == "__main__":
    unittest.main()
