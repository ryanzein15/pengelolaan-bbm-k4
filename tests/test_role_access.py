from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

import database
from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class RoleAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "app.db"
        database.initialize_accounts()
        database.initialize_database()
        database.create_initial_admin("admin", "admin-passphrase")
        database.create_account("petugas", "petugas-passphrase", "Petugas")
        database.create_account("operator", "owner-passphrase", "Owner")

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def render_as(self, username, page="Dashboard"):
        app = AppTest.from_file(str(APP_PATH))
        account = database.get_account(username)
        app.session_state["dashboard_masuk"] = True
        app.session_state["username_login"] = username
        app.session_state["active_page"] = page
        app.session_state["auth_password_hash"] = account["password_hash"]
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        return app

    def test_petugas_only_sees_operational_pages_and_kpis(self):
        app = self.render_as("petugas")
        pages = set(app.radio[0].options)
        self.assertEqual(
            pages,
            {
                "Dashboard",
                "Data Stok BBM",
                "Transaksi Penjualan",
                "Riwayat Pembelian Stok",
            },
        )
        self.assertNotIn(
            "Estimasi laba kotor bulan ini",
            {metric.label for metric in app.metric},
        )
        self.assertNotIn("Pengisian Ulang Stok", pages)

    def test_owner_has_read_only_history_and_reports(self):
        app = self.render_as("operator")
        pages = set(app.radio[0].options)
        self.assertIn("Riwayat Transaksi", pages)
        self.assertIn("Riwayat Pembelian Stok", pages)
        self.assertIn("Laporan Penjualan dan Keuntungan", pages)
        self.assertNotIn("Transaksi Penjualan", pages)
        self.assertNotIn("Pengisian Ulang Stok", pages)
        self.assertNotIn("Proses Transaksi", {button.label for button in app.button})

    def test_petugas_cannot_reset_histories_or_download_purchase_history(self):
        app = self.render_as("petugas")
        app.radio[0].set_value("Transaksi Penjualan")
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        self.assertNotIn(
            "Reset riwayat penjualan", {button.label for button in app.button}
        )

        self.assertNotIn("Pengisian Ulang Stok", set(app.radio[0].options))
        app.radio[0].set_value("Riwayat Pembelian Stok")
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        self.assertNotIn(
            "Reset riwayat pembelian stok",
            {button.label for button in app.button},
        )
        self.assertNotIn(
            "Unduh riwayat pembelian",
            {button.label for button in app.get("download_button")},
        )

    def test_admin_can_access_management_pages(self):
        app = self.render_as("admin")
        pages = set(app.radio[0].options)
        self.assertIn("Pengisian Ulang Stok", pages)
        self.assertIn("Kelola Produk", pages)
        self.assertIn("Kelola Akun", pages)

        app.radio[0].set_value("Transaksi Penjualan")
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        self.assertNotIn(
            "Reset riwayat penjualan",
            {button.label for button in app.button},
        )

        app.radio[0].set_value("Pengisian Ulang Stok")
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        self.assertNotIn(
            "Reset riwayat pembelian stok",
            {button.label for button in app.button},
        )

        app.radio[0].set_value("Kelola Akun")
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        self.assertTrue(
            any(field.label == "Kata sandi awal" for field in app.text_input)
        )

    def test_password_change_invalidates_existing_session(self):
        app = self.render_as("petugas")
        self.assertTrue(app.session_state["dashboard_masuk"])

        self.assertTrue(
            database.update_account(
                "petugas", "updated-petugas-passphrase", "Petugas"
            )
        )
        app.run(timeout=30)

        self.assertFalse(app.exception, [str(error) for error in app.exception])
        self.assertFalse(app.session_state["dashboard_masuk"])

    def test_login_shows_recovery_form_when_temporary_key_is_configured(self):
        with patch.dict(
            "os.environ", {"ACCOUNT_RESET_SETUP_KEY": "temporary-reset-key"}
        ):
            app = AppTest.from_file(str(APP_PATH)).run(timeout=30)

        self.assertFalse(app.exception, [str(error) for error in app.exception])
        self.assertIn(
            "Kunci pemulihan",
            {field.label for field in app.text_input},
        )


if __name__ == "__main__":
    unittest.main()
