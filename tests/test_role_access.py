import csv
import io
from datetime import date
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

import database
import streamlit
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

    def test_owner_only_accesses_dashboard_and_reports(self):
        app = self.render_as("operator")
        pages = set(app.radio[0].options)
        self.assertEqual(
            pages,
            {"Dashboard", "Laporan Penjualan dan Keuntungan"},
        )
        self.assertNotIn("Proses Transaksi", {button.label for button in app.button})
        self.assertIn(
            "Periode dashboard",
            {widget.label for widget in app.date_input},
        )
        self.assertIn(
            "Kategori dashboard",
            {widget.label for widget in app.multiselect},
        )
        self.assertTrue(
            {
                "Omzet periode",
                "Estimasi laba kotor",
                "Volume terjual",
                "Jumlah transaksi",
                "Perlu restok (≤100 L)",
                "Stok habis",
                "Stok tersedia",
            }.issubset({metric.label for metric in app.metric})
        )
        self.assertIn(
            "Unduh data dashboard (CSV)",
            {button.label for button in app.get("download_button")},
        )
        self.assertNotIn(
            "Unduh stok",
            {button.label for button in app.get("download_button")},
        )
        table_columns = [set(table.value.columns) for table in app.dataframe]
        self.assertFalse(
            any(
                {"Tanggal", "Harga modal (Rp)", "Stok (liter)"} & columns
                for columns in table_columns
            )
        )

        period_filter = next(
            widget for widget in app.date_input
            if widget.label == "Periode dashboard"
        )
        period_filter.set_value((date(2026, 8, 3), date(2026, 8, 3)))
        category_filter = next(
            widget for widget in app.multiselect
            if widget.label == "Kategori dashboard"
        )
        category_filter.set_value(["Bahan Bakar Premium"])
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        omzet_metric = next(
            metric for metric in app.metric if metric.label == "Omzet periode"
        )
        self.assertEqual(omzet_metric.value, "Rp48.000")
        product_table = app.dataframe[0].value
        self.assertEqual(product_table.iloc[0]["Produk"], "Pertamax")
        self.assertEqual(product_table.iloc[0]["Omzet"], 48000)

        app.radio[0].set_value("Laporan Penjualan dan Keuntungan")
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        self.assertTrue(
            any(metric.label == "Omzet" for metric in app.metric)
        )
        self.assertTrue(
            any(
                button.label == "Unduh CSV"
                for button in app.get("download_button")
            )
        )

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
        self.assertIn(
            "Periode dashboard",
            {widget.label for widget in app.date_input},
        )
        self.assertIn(
            "Unduh data dashboard (CSV)",
            {button.label for button in app.get("download_button")},
        )
        admin_period_filter = next(
            widget for widget in app.date_input
            if widget.label == "Periode dashboard"
        )
        admin_period_filter.set_value((date(2026, 8, 3), date(2026, 8, 3)))
        admin_category_filter = next(
            widget for widget in app.multiselect
            if widget.label == "Kategori dashboard"
        )
        admin_category_filter.set_value(["Bahan Bakar Premium"])
        app.run(timeout=30)
        self.assertFalse(app.exception, [str(error) for error in app.exception])
        admin_omzet_metric = next(
            metric for metric in app.metric if metric.label == "Omzet periode"
        )
        self.assertEqual(admin_omzet_metric.value, "Rp48.000")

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

    def test_dashboard_csv_includes_filtered_sections_for_admin_and_owner(self):
        for username in ("admin", "operator"):
            with self.subTest(role=username), patch(
                "streamlit.download_button", wraps=streamlit.download_button
            ) as download_button:
                app = self.render_as(username)
                period_filter = next(
                    widget for widget in app.date_input
                    if widget.label == "Periode dashboard"
                )
                period_filter.set_value((date(2026, 8, 3), date(2026, 8, 3)))
                category_filter = next(
                    widget for widget in app.multiselect
                    if widget.label == "Kategori dashboard"
                )
                category_filter.set_value(["Bahan Bakar Premium"])
                app.run(timeout=30)
                self.assertFalse(
                    app.exception, [str(error) for error in app.exception]
                )

                export_call = next(
                    call
                    for call in reversed(download_button.call_args_list)
                    if call.args[0] == "Unduh data dashboard (CSV)"
                )
                rows = list(
                    csv.DictReader(
                        io.StringIO(
                            export_call.kwargs["data"].decode("utf-8-sig")
                        ),
                        delimiter=";",
                    )
                )
                sections = {row["Bagian"] for row in rows}
                self.assertTrue(
                    {
                        "KPI",
                        "Tren bulanan",
                        "Peringkat produk",
                        "Komposisi kategori",
                        "Status stok saat ini",
                    }.issubset(sections)
                )
                omzet_row = next(
                    row
                    for row in rows
                    if row["Bagian"] == "KPI" and row["Metrik"] == "Omzet"
                )
                self.assertEqual(float(omzet_row["Nilai"]), 48000)
                product_row = next(
                    row
                    for row in rows
                    if row["Bagian"] == "Peringkat produk"
                    and row["Nama"] == "Pertamax"
                    and row["Metrik"] == "Omzet"
                )
                self.assertEqual(float(product_row["Nilai"]), 48000)
                if username == "admin":
                    self.assertIn("Kinerja hari ini", sections)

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
