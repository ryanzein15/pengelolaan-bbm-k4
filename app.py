from contextlib import closing
from datetime import date, datetime, timedelta
from html import escape
import hmac
import os

import pandas as pd
import streamlit as st

from database import (
    ACCOUNT_ROLES,
    create_account,
    create_initial_admin,
    create_sale_cancellation_request,
    decide_sale_cancellation_request,
    get_connection,
    get_account,
    has_admin_account,
    is_account_reset_key_used,
    initialize_accounts,
    initialize_database,
    list_accounts,
    reset_accounts,
    update_account,
    verify_password,
)

JOIN_SQL = "FROM sales JOIN products ON products.id = sales.product_id"
ROLE_PAGES = {
    "Admin": [
        "Dashboard",
        "Data Stok BBM",
        "Transaksi Penjualan",
        "Riwayat Transaksi",
        "Permohonan Pembatalan",
        "Pengisian Ulang Stok",
        "Laporan Penjualan dan Keuntungan",
        "Kelola Produk",
        "Kelola Akun",
    ],
    "Petugas": [
        "Dashboard",
        "Data Stok BBM",
        "Transaksi Penjualan",
        "Riwayat Transaksi",
        "Riwayat Pembelian Stok",
    ],
    "Owner": [
        "Dashboard",
        "Laporan Penjualan dan Keuntungan",
    ],
}


def get_initial_admin_setup_key():
    """Ambil kunci setup awal dari environment atau Streamlit secrets."""
    environment_key = os.environ.get("INITIAL_ADMIN_SETUP_KEY", "").strip()
    if environment_key:
        return environment_key
    try:
        return str(st.secrets["INITIAL_ADMIN_SETUP_KEY"]).strip()
    except (KeyError, FileNotFoundError):
        return ""


def get_account_reset_key():
    """Ambil kunci sementara untuk pemulihan seluruh akun."""
    environment_key = os.environ.get("ACCOUNT_RESET_SETUP_KEY", "").strip()
    if environment_key:
        return environment_key
    try:
        return str(st.secrets["ACCOUNT_RESET_SETUP_KEY"]).strip()
    except (KeyError, FileNotFoundError):
        return ""


def get_bootstrap_admin_credentials():
    """Ambil kredensial bootstrap tetap dari environment atau Streamlit secrets."""
    username = os.environ.get("INITIAL_ADMIN_USERNAME", "").strip()
    password = os.environ.get("INITIAL_ADMIN_PASSWORD", "").strip()
    if not username or not password:
        try:
            username = str(st.secrets["INITIAL_ADMIN_USERNAME"]).strip()
            password = str(st.secrets["INITIAL_ADMIN_PASSWORD"]).strip()
        except (KeyError, FileNotFoundError):
            return "", ""
    return username, password


def exit_login():
    """Kosongkan formulir masuk dan tampilkan konfirmasi keluar."""
    st.session_state.username_masuk = ""
    st.session_state.login_denied = False
    st.session_state.keluar_dari_masuk = True


def logout_account():
    """Akhiri sesi dashboard dan kembalikan ke halaman awal login."""
    for key in [
        "dashboard_masuk",
        "username_login",
        "role_login",
        "auth_password_hash",
        "username_masuk",
        "tanggal_transaksi",
        "active_page",
        "login_denied",
        "halaman_pendaftaran",
        "keluar_dari_masuk",
        "registration_success",
    ]:
        st.session_state.pop(key, None)
    st.session_state.dashboard_masuk = False
    st.session_state.username_login = ""
    st.session_state.active_page = "Dashboard"
    for key in ["logged_in", "user", "page"]:
        if key in st.query_params:
            st.query_params.pop(key)


def plate_matches_date(plate_digits, selected_date):
    """Cocokkan empat digit nomor kendaraan dengan aturan ganjil/genap tanggal."""
    if len(plate_digits) != 4 or not plate_digits.isdecimal():
        return False
    return int(plate_digits[-1]) % 2 == selected_date.day % 2


def run_query(sql, params=()):
    """Jalankan query SELECT dan kembalikan hasilnya sebagai tabel DataFrame."""
    with closing(get_connection()) as connection:
        return pd.read_sql_query(sql, connection, params=list(params))


def get_categories():
    """Ambil daftar kategori untuk pilihan filter."""
    result = run_query("SELECT DISTINCT category FROM products ORDER BY category")
    return result["category"].tolist()


def get_date_bounds():
    """Ambil tanggal transaksi paling awal dan paling akhir."""
    result = run_query(
        """
        SELECT MIN(sale_date) AS first_date, MAX(sale_date) AS last_date
        FROM sales
        WHERE status = 'active'
        """
    )
    if pd.isna(result.iloc[0]["first_date"]):
        return date.today(), date.today()
    return (
        date.fromisoformat(result.iloc[0]["first_date"]),
        date.fromisoformat(result.iloc[0]["last_date"]),
    )


def get_total_units_sold():
    """Hitung total keseluruhan unit/liter yang sudah terjual."""
    result = run_query(
        "SELECT COALESCE(SUM(quantity), 0) AS total FROM sales WHERE status = 'active'"
    )
    return result.iloc[0]["total"]


def get_product_stock(product_name):
    """Ambil sisa stok produk tertentu."""
    result = run_query("SELECT stock FROM products WHERE name = ?", (product_name,))
    if not result.empty:
        return result.iloc[0]["stock"]
    return 0
    


def build_filter(start_date, end_date, categories):
    """Susun bagian WHERE dan nilai parameternya dari pilihan filter."""
    placeholders = ", ".join("?" for _ in categories)
    where_sql = (
        "WHERE sales.status = 'active' AND sales.sale_date BETWEEN ? AND ? "
        f"AND products.category IN ({placeholders})"
    )
    params = [start_date.isoformat(), end_date.isoformat(), *categories]
    return where_sql, params


def get_summary(where_sql, params):
    """Hitung angka ringkasan untuk semua transaksi yang lolos filter."""
    result = run_query(
        f"""
        SELECT
            COUNT(*) AS jumlah_transaksi,
            COALESCE(SUM(sales.quantity), 0) AS unit_terjual,
            COALESCE(SUM(sales.total), 0) AS omzet,
            COALESCE(AVG(sales.total), 0) AS rata_rata,
            COALESCE(MAX(sales.total), 0) AS transaksi_terbesar
        {JOIN_SQL}
        {where_sql}
        """,
        params,
    )
    return result.iloc[0]


def get_dashboard_profit(where_sql, params):
    """Hitung estimasi laba kotor dari selisih harga jual dan modal."""
    result = run_query(
        f"""
        SELECT
            COALESCE(
                SUM(
                    (sales.unit_price - COALESCE(sales.unit_cost, products.cost_price))
                    * sales.quantity
                ),
                0
            ) AS estimasi_keuntungan,
            SUM(CASE WHEN COALESCE(sales.unit_cost, products.cost_price) IS NULL THEN 1 ELSE 0 END)
                AS transaksi_tanpa_modal
        {JOIN_SQL}
        {where_sql}
        """,
        params,
    )
    return result.iloc[0]


def get_sales_chart(where_sql, params):
    """Ambil jumlah liter terjual per bulan untuk grafik dashboard."""
    return run_query(
        f"""
        SELECT
            strftime('%Y-%m', sales.sale_date) AS bulan,
            SUM(sales.quantity) AS liter_terjual
        {JOIN_SQL}
        {where_sql}
        GROUP BY bulan
        ORDER BY bulan
        """,
        params,
    )


def get_report_by_product(where_sql, params, min_revenue):
    """Laporan per produk; HAVING menyaring produk dengan omzet kecil."""
    return run_query(
        f"""
        SELECT
            products.name AS produk,
            products.category AS kategori,
            COUNT(*) AS jumlah_transaksi,
            SUM(sales.quantity) AS unit_terjual,
            SUM(sales.total) AS omzet
        {JOIN_SQL}
        {where_sql}
        GROUP BY products.id, products.name, products.category
        HAVING SUM(sales.total) >= ?
        ORDER BY omzet DESC, produk
        """,
        [*params, min_revenue],
    )


def get_report_by_category(where_sql, params):
    """Laporan per kategori produk."""
    return run_query(
        f"""
        SELECT
            products.category AS kategori,
            COUNT(*) AS jumlah_transaksi,
            SUM(sales.quantity) AS unit_terjual,
            SUM(sales.total) AS omzet
        {JOIN_SQL}
        {where_sql}
        GROUP BY products.category
        ORDER BY omzet DESC
        """,
        params,
    )


def get_report_by_month(where_sql, params):
    """Laporan per bulan; strftime mengambil tahun-bulan dari tanggal."""
    return run_query(
        f"""
        SELECT
            strftime('%Y-%m', sales.sale_date) AS bulan,
            COUNT(*) AS jumlah_transaksi,
            SUM(sales.quantity) AS unit_terjual,
            SUM(sales.total) AS omzet
        {JOIN_SQL}
        {where_sql}
        GROUP BY bulan
        ORDER BY bulan
        """,
        params,
    )


def get_sales_detail(where_sql, params):
    """Data detail (baris per transaksi) untuk menelusuri angka laporan."""
    return run_query(
        f"""
        SELECT
            sales.id AS nomor,
            sales.sale_date AS tanggal,
            products.name AS produk,
            products.category AS kategori,
            sales.unit_price AS harga_satuan,
            sales.quantity AS jumlah,
            sales.total AS total
        {JOIN_SQL}
        {where_sql}
        ORDER BY sales.sale_date, sales.id
        """,
        params,
    )


def get_stock_purchase_history(limit=10, product_name=None, month_filter=None):
    """Ambil riwayat pembelian stok dengan opsi filter produk dan bulan."""
    sql = """
        SELECT
            product_name AS jenis_bbm,
            price_per_liter AS harga_per_liter,
            quantity_liter AS jumlah_liter,
            total_price AS total_harga,
            purchased_at AS tanggal_pembelian
        FROM stock_purchases
        WHERE 1 = 1
    """
    params = []
    if product_name and product_name != "Semua":
        sql += " AND product_name = ?"
        params.append(product_name)
    if month_filter and month_filter != "Semua":
        sql += " AND strftime('%Y-%m', purchased_at) = ?"
        params.append(month_filter)
    sql += " ORDER BY id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return run_query(sql, tuple(params))


def get_purchase_status(purchased_at):
    """Tentukan status pengiriman teks secara sederhana berdasarkan waktu pembelian."""
    try:
        purchased_dt = datetime.fromisoformat(str(purchased_at))
    except ValueError:
        return "Diproses"

    delta_hours = (datetime.now() - purchased_dt).total_seconds() / 3600
    if delta_hours <= 2:
        return "Diproses"
    if delta_hours <= 24:
        return "Dalam perjalanan"
    return "Tiba"


def format_rupiah(value):
    """Ubah angka menjadi teks rupiah, misalnya 1500000 -> Rp1.500.000."""
    return f"Rp{round(value):,}".replace(",", ".")


def format_period_change(current_value, previous_value):
    """Bandingkan nilai periode berjalan dengan periode sebelumnya."""
    if previous_value == 0:
        return "Baru" if current_value > 0 else "0,0%"
    change = (current_value - previous_value) / previous_value * 100
    return f"{change:+.1f}%"


def get_stock_status(stock_value):
    """Kembalikan status stok yang mudah dibaca untuk dashboard dan tabel."""
    stock = int(stock_value)
    if stock <= 0:
        return "Habis"
    if stock <= 100:
        return "Menipis"
    return "Tersedia"


def get_stock_status_color(stock_value):
    """Warna status stok untuk tampilan visual di UI."""
    stock = int(stock_value)
    if stock <= 0:
        return "#dc2626"
    if stock <= 100:
        return "#d97706"
    return "#16a34a"


def to_csv_bytes(table):
    """Ubah DataFrame menjadi isi file CSV yang rapi saat dibuka di Excel."""
    return table.to_csv(index=False, sep=";").encode("utf-8-sig")


COLUMN_CONFIG = {
    "nomor": st.column_config.NumberColumn("No."),
    "tanggal": st.column_config.TextColumn("Tanggal"),
    "bulan": st.column_config.TextColumn("Bulan"),
    "produk": st.column_config.TextColumn("Produk"),
    "kategori": st.column_config.TextColumn("Kategori"),
    "jumlah_transaksi": st.column_config.NumberColumn("Jumlah transaksi"),
    "unit_terjual": st.column_config.NumberColumn("Unit terjual"),
    "jumlah": st.column_config.NumberColumn("Jumlah unit"),
    "harga_satuan": st.column_config.NumberColumn(
        "Harga satuan (Rp)", format="localized"
    ),
    "total": st.column_config.NumberColumn("Total (Rp)", format="localized"),
    "omzet": st.column_config.NumberColumn("Omzet (Rp)", format="localized"),
}


def show_report(table, file_stem, start_date, end_date):
    """Tampilkan tabel laporan beserta tombol unduh CSV-nya."""
    if table.empty:
        st.info("Tidak ada baris laporan untuk filter ini.")
        return False

    st.dataframe(
        table,
        column_config=COLUMN_CONFIG,
        hide_index=True,
        width="stretch",
    )
    st.download_button(
        "Unduh CSV",
        data=to_csv_bytes(table),
        file_name=f"{file_stem}_{start_date}_{end_date}.csv",
        mime="text/csv",
        key=f"download_{file_stem}",
    )
    return True


def main():
    st.set_page_config(page_title="Nusa Energy", layout="wide")
    initialize_accounts()
    if not has_admin_account():
        bootstrap_username, bootstrap_password = get_bootstrap_admin_credentials()
        if bootstrap_username and bootstrap_password:
            create_initial_admin(bootstrap_username, bootstrap_password)
    st.session_state.setdefault("dashboard_masuk", False)
    st.session_state.setdefault("username_login", "")
    st.session_state.setdefault("role_login", "")
    st.session_state.setdefault("active_page", "Dashboard")

    if st.session_state.get("dashboard_masuk", False):
        account = get_account(st.session_state.get("username_login", ""))
        if (
            account
            and account["password_hash"]
            and account["password_hash"]
            == st.session_state.get("auth_password_hash")
        ):
            st.session_state.role_login = account["role"]
        else:
            st.session_state.dashboard_masuk = False
            st.session_state.username_login = ""
            st.session_state.role_login = ""
            st.session_state.pop("auth_password_hash", None)
            st.session_state["account_reset_success"] = False

    st.markdown(
        """
        <style>
            html {
                font-size: 14px;
            }
            input, textarea {
                color: #111827 !important;
            }
            input::placeholder, textarea::placeholder {
                color: #64748b !important;
                opacity: 1;
            }
            [data-baseweb="select"] * {
                color: #111827 !important;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if not st.session_state.get("dashboard_masuk", False):
        if not has_admin_account():
            st.title("Setup awal Nusa Energy")
            st.caption(
                "Buat akun Admin terlebih dahulu. Kunci setup hanya digunakan "
                "satu kali dan tidak menggantikan kata sandi akun."
            )
            setup_key = get_initial_admin_setup_key()
            if not setup_key:
                st.title("Nusa Energy")
                st.info(
                    "Akses Admin belum tersedia pada database saat ini. "
                    "Tambahkan kredensial bootstrap atau pulihkan database."
                )
                return

            with st.form("initial_admin_setup"):
                admin_username = st.text_input("Username Admin", value="Admin")
                entered_setup_key = st.text_input(
                    "Kunci setup", type="password"
                )
                admin_password = st.text_input(
                    "Kata sandi Admin", type="password"
                )
                confirm_admin_password = st.text_input(
                    "Ulangi kata sandi Admin", type="password"
                )
                setup_submitted = st.form_submit_button(
                    "Buat akun Admin", type="primary"
                )

            if setup_submitted:
                if not hmac.compare_digest(entered_setup_key, setup_key):
                    st.error("Kunci setup tidak sesuai.")
                elif len(admin_password) < 8:
                    st.error("Kata sandi harus memiliki minimal 8 karakter.")
                elif admin_password != confirm_admin_password:
                    st.error("Kata sandi dan konfirmasi tidak sama.")
                elif not create_initial_admin(admin_username, admin_password):
                    st.error("Akun Admin gagal dibuat. Periksa username yang digunakan.")
                else:
                    st.success("Akun Admin berhasil dibuat. Silakan masuk.")
                    st.rerun()
            return

        if st.session_state.get("keluar_dari_masuk", False):
            st.title("Anda telah keluar")
            st.info("Silakan tutup tab ini untuk meninggalkan aplikasi.")
            if st.button("Kembali ke halaman masuk"):
                st.session_state.keluar_dari_masuk = False
                st.rerun()
            return

        st.markdown(
            """
            <style>
                [data-testid="stSidebar"] {display: none;}
                .block-container {
                    padding-top: 16vh;
                    max-width: 1100px;
                }
                .nusa-welcome {
                    min-height: 48vh;
                    display: flex;
                    flex-direction: column;
                    align-items: center;
                    justify-content: center;
                    text-align: center;
                }
                .nusa-logo-wrap {
                    display: flex;
                    justify-content: center;
                    margin-bottom: 1.3rem;
                }
                .nusa-logo {
                    width: 94px;
                    height: 94px;
                    filter: drop-shadow(0 10px 18px rgba(19, 134, 111, 0.26));
                }
                .nusa-mark {
                    color: #13866f;
                    font-size: 1rem;
                    font-weight: 700;
                    letter-spacing: 0.45rem;
                    margin-bottom: 1.1rem;
                }
                .nusa-title {
                    color: #172b35;
                    font-size: clamp(2.2rem, 6vw, 4rem);
                    font-weight: 750;
                    letter-spacing: 0.08em;
                    line-height: 1.08;
                    margin: 0;
                }
                .nusa-subtitle {
                    color: #6b7b82;
                    font-size: 0.95rem;
                    margin-top: 1.2rem;
                }
                div.stButton > button[kind="primary"] {
                    min-height: 3.2rem;
                    border-radius: 999px;
                    font-weight: 700;
                    letter-spacing: 0.12em;
                }
            </style>
            <section class="nusa-welcome">
                <div class="nusa-logo-wrap">
                    <svg class="nusa-logo" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-label="Nusa Energy logo">
                        <defs>
                            <linearGradient id="nusaLogoGradient" x1="0" x2="1" y1="0" y2="1">
                                <stop offset="0%" stop-color="#0f766e" />
                                <stop offset="100%" stop-color="#083344" />
                            </linearGradient>
                        </defs>
                        <rect x="8" y="8" width="104" height="104" rx="28" fill="url(#nusaLogoGradient)" />
                        <circle cx="60" cy="60" r="32" fill="rgba(255,255,255,0.12)" />
                        <path d="M60 33 L78 55.5 C80.5 58.2 80.5 62.8 78 65.5 L60 87 L42 65.5 C39.5 62.8 39.5 58.2 42 55.5 L60 33 Z" fill="#ffffff" opacity="0.95"/>
                        <path d="M60 44 L68 56.1 C69.3 57.8 69.3 60.2 68 61.9 L60 72.5 L52 61.9 C50.7 60.2 50.7 57.8 52 56.1 L60 44 Z" fill="#0f766e" opacity="0.9"/>
                        <path d="M60 21 L74 26 L69 38 L60 34 L51 38 L46 26 Z" fill="#facc15" opacity="0.95"/>
                        <path d="M32 69 L52 69 L59 82 L42 84 Z" fill="#f8fafc" opacity="0.9"/>
                        <path d="M88 69 L68 69 L61 82 L78 84 Z" fill="#f8fafc" opacity="0.9"/>
                    </svg>
                </div>
                <div class="nusa-mark">● &nbsp; ENERGI UNTUK NEGERI</div>
                <h1 class="nusa-title">NUSA ENERGY</h1>
                <p class="nusa-subtitle">
                    Sistem informasi penjualan dan persediaan BBM
                </p>
            </section>
            """,
            unsafe_allow_html=True,
        )
        _, button_column, _ = st.columns([1, 1, 1])
        with button_column:
            username = st.text_input(
                "Masukkan username",
                placeholder="Masukkan username akun",
                key="username_masuk",
            )
            password = st.text_input(
                "Kata sandi", type="password", key="password_masuk"
            )
            if st.button(
                "MASUK",
                type="primary",
                use_container_width=True,
                key="tombol_masuk_dashboard",
            ):
                username_normalized = username.strip().lower()
                account = get_account(username_normalized)
                if account and verify_password(
                    password, account["password_hash"]
                ):
                    st.session_state.username_login = username_normalized
                    st.session_state.role_login = account["role"]
                    st.session_state.auth_password_hash = account[
                        "password_hash"
                    ]
                    st.session_state.tanggal_transaksi = date.today()
                    st.session_state.dashboard_masuk = True
                    st.rerun()
                else:
                    st.session_state.login_denied = True
                    st.error("Username atau kata sandi tidak sesuai.")
            if st.session_state.get("login_denied", False):
                st.button(
                    "Keluar", use_container_width=True, on_click=exit_login
                )
        if st.session_state.pop("account_reset_success", False):
            st.success(
                "Semua akun berhasil diganti. Silakan masuk dengan akun baru."
            )
            st.warning(
                "Hapus `ACCOUNT_RESET_SETUP_KEY` dari Streamlit secrets sekarang."
            )

        with st.expander("Pemulihan akun"):
            reset_key = get_account_reset_key()
            if not reset_key:
                st.info(
                    "Untuk mengaktifkan pemulihan, tambahkan secret "
                    "`ACCOUNT_RESET_SETUP_KEY` di pengaturan aplikasi, "
                    "lalu muat ulang halaman."
                )
            elif is_account_reset_key_used(reset_key):
                st.warning(
                    "Kunci pemulihan ini sudah pernah dipakai. Hapus secret "
                    "dari pengaturan aplikasi."
                )
            else:
                st.warning(
                    "Tindakan ini mengganti semua akun lama, tetapi tidak "
                    "menghapus transaksi atau produk."
                )
                with st.form("reset_all_accounts", clear_on_submit=True):
                    entered_reset_key = st.text_input(
                        "Kunci pemulihan",
                        type="password",
                        key="reset_recovery_key",
                    )
                    admin_password = st.text_input(
                        "Kata sandi Admin baru",
                        type="password",
                        key="reset_admin_password",
                    )
                    confirm_admin_password = st.text_input(
                        "Ulangi kata sandi Admin",
                        type="password",
                        key="reset_confirm_admin_password",
                    )
                    petugas_password = st.text_input(
                        "Kata sandi Petugas baru",
                        type="password",
                        key="reset_petugas_password",
                    )
                    confirm_petugas_password = st.text_input(
                        "Ulangi kata sandi Petugas",
                        type="password",
                        key="reset_confirm_petugas_password",
                    )
                    owner_password = st.text_input(
                        "Kata sandi Owner baru",
                        type="password",
                        key="reset_owner_password",
                    )
                    confirm_owner_password = st.text_input(
                        "Ulangi kata sandi Owner",
                        type="password",
                        key="reset_confirm_owner_password",
                    )
                    confirm_reset = st.checkbox(
                        "Saya memahami semua akun lama akan diganti.",
                        key="reset_confirm_all_accounts",
                    )
                    reset_submitted = st.form_submit_button(
                        "Reset semua akun", type="primary"
                    )

                if reset_submitted:
                    if not hmac.compare_digest(
                        entered_reset_key, reset_key
                    ):
                        st.error("Kunci pemulihan tidak sesuai.")
                    elif not confirm_reset:
                        st.error("Konfirmasi reset akun terlebih dahulu.")
                    elif (
                        admin_password != confirm_admin_password
                        or petugas_password != confirm_petugas_password
                        or owner_password != confirm_owner_password
                    ):
                        st.error("Kata sandi dan konfirmasi harus sama.")
                    elif not reset_accounts(
                        [
                            ("AdminNE", "Admin", admin_password),
                            ("OprNE", "Petugas", petugas_password),
                            ("OwnerNE", "Owner", owner_password),
                        ],
                        entered_reset_key,
                    ):
                        st.error(
                            "Reset gagal. Pastikan kata sandi minimal "
                            "8 karakter dan kunci belum pernah dipakai."
                        )
                    else:
                        st.session_state["account_reset_success"] = True
                        st.rerun()
        return

    role = st.session_state.role_login
    if role not in ROLE_PAGES:
        logout_account()
        st.rerun()

    initialize_database()
    st.markdown(
        """
        <style>
            [data-testid="stAppViewContainer"] {
                background: #f3f6fa;
            }
            .block-container {
                max-width: 1500px;
                padding-top: 2rem;
                padding-bottom: 3rem;
            }
            [data-testid="stSidebar"] {
                background: #14283f;
            }
            [data-testid="stSidebar"] * {
                color: #e8eef5;
            }
            [data-testid="stSidebar"] button,
            [data-testid="stSidebar"] button * {
                color: #14283f !important;
                -webkit-text-fill-color: #14283f !important;
            }
            [data-testid="stSidebar"] [data-testid="stWidgetLabel"] {
                color: #ffffff !important;
            }
            [data-testid="stSidebar"] [data-testid="stDateInput"] *,
            [data-testid="stSidebar"] [data-testid="stMultiSelect"] *,
            [data-testid="stSidebar"] [data-testid="stSelectbox"] *,
            [data-testid="stSidebar"] [data-testid="stSlider"] [data-testid="stThumbValue"] {
                color: #111827 !important;
            }
            [data-testid="stSidebar"] label,
            [data-testid="stSidebar"] label *,
            [data-testid="stSidebar"] [data-testid="stWidgetLabel"],
            [data-testid="stSidebar"] [data-testid="stWidgetLabel"] * {
                color: #ffffff !important;
                -webkit-text-fill-color: #ffffff !important;
            }
            [data-testid="stSidebar"] [data-testid="stDateInput"] input {
                -webkit-text-fill-color: #111827 !important;
                opacity: 1 !important;
            }
            [data-testid="stMetric"] {
                background: #ffffff;
                border: 1px solid #e5ebf1;
                border-radius: 14px;
                padding: 1rem 1.1rem;
                box-shadow: 0 3px 12px rgba(25, 48, 74, 0.05);
            }
            [data-testid="stMetricLabel"] {
                color: #64748b;
            }
            .dashboard-eyebrow {
                color: #16816f;
                font-size: 0.75rem;
                font-weight: 750;
                letter-spacing: 0.16em;
                text-transform: uppercase;
                margin: 0 0 0.25rem;
            }
            .dashboard-heading {
                color: #14283f;
                font-size: clamp(1.45rem, 2.5vw, 1.9rem);
                font-weight: 750;
                line-height: 1.15;
                margin: 0;
            }
            .dashboard-subheading {
                color: #718096;
                margin: 0.45rem 0 0;
            }
            .stock-card {
                background: #ffffff;
                border: 1px solid #e5ebf1;
                border-radius: 12px;
                padding: 0.8rem 0.9rem;
                margin-bottom: 0.6rem;
            }
            .stock-card-title {
                color: #26384b;
                font-weight: 700;
            }
            .stock-card-meta {
                color: #64748b;
                font-size: 0.85rem;
                margin-top: 0.25rem;
            }
            div.stButton > button {
                border-radius: 9px;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

    first_date, last_date = get_date_bounds()
    categories = get_categories()
    df_products = run_query(
        "SELECT name, category, catalog_price, stock, cost_price FROM products"
    )
    tanggal_transaksi = st.session_state.get("tanggal_transaksi", date.today())

    with st.sidebar:
        sapaan_username = escape(
            st.session_state.get("username_login", "Pengguna").title()
        )
        greeting_column, logout_column = st.columns([4, 1])
        with greeting_column:
            st.markdown(
                f"""
                <div style="padding: 0.6rem 0 1rem;">
                    <div style="
                        font-size: 1.15rem; font-weight: 750; color: #ffffff;
                        margin-bottom: 0.25rem;">
                        Hai, {sapaan_username} :)
                    </div>
                    <div style="
                        font-size: 0.88rem; color: #c2d0df; margin-bottom: 1rem;">
                        Have a nice day :)
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        logout_column.button(
            "↪",
            help="Logout akun",
            key="logout_account",
            on_click=logout_account,
        )
        st.markdown(
            """
            <div style="padding: 0 0 1rem;">
                <div style="font-size: 1.25rem; font-weight: 800;">
                    ⛽ NUSA ENERGY
                </div>
                <div style="font-size: 0.78rem; color: #a9bbce;">
                    SISTEM OPERASIONAL SPBU
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        menu_pages = ROLE_PAGES[role]
        pending_page = st.session_state.pop("pending_page", None)
        if pending_page in menu_pages:
            st.session_state["active_page"] = pending_page
        st.session_state.setdefault("active_page", "Dashboard")
        current_page = st.session_state.get("active_page", "Dashboard")
        if current_page not in menu_pages:
            current_page = "Dashboard"
            st.session_state["active_page"] = current_page
        active_page = st.radio(
            "Navigasi",
            options=menu_pages,
            index=menu_pages.index(current_page),
            key="active_page",
            label_visibility="collapsed",
        )
        st.query_params["page"] = active_page

        if active_page == "Dashboard" and role == "Admin":
            st.divider()
            st.subheader("🛒 Input Transaksi Baru")
            pilihan_produk = st.selectbox(
                "Pilih Produk", df_products["name"].tolist()
            )
            produk_info = df_products[df_products["name"] == pilihan_produk].iloc[0]
            stok_sekarang = int(produk_info["stock"])
            harga_transaksi = int(produk_info["catalog_price"])
            is_subsidized = produk_info["category"] == "Bahan Bakar Subsidi"
            st.caption(f"Tanggal transaksi: {tanggal_transaksi:%d/%m/%Y}")
            st.write(f"Harga Satuan: {format_rupiah(harga_transaksi)}")
            st.write(f"Sisa Stok: {stok_sekarang} Liter")

            if is_subsidized:
                plat_nomor = st.text_input(
                    "4 angka terakhir plat nomor",
                    max_chars=4,
                    key=f"plat_nomor_{pilihan_produk}",
                    help="BBM bersubsidi mengikuti aturan ganjil/genap tanggal transaksi.",
                )
            else:
                plat_nomor = ""

            if stok_sekarang <= 200:
                st.error(
                    f"🚨 **PERINGATAN!** Stok {pilihan_produk} sisa "
                    f"{stok_sekarang} liter. Segera Restock!"
                )

            if pd.isna(produk_info["cost_price"]):
                st.warning("Harga modal produk ini belum diatur.")
            else:
                st.write(
                    f"Harga Modal: {format_rupiah(int(produk_info['cost_price']))}"
                )

            quantity_key = f"jumlah_beli_{pilihan_produk}"
            if st.session_state.pop(f"reset_{quantity_key}", False):
                st.session_state[quantity_key] = 0
            jumlah_beli = st.number_input(
                "Jumlah Beli (Liter)",
                min_value=0,
                value=0,
                step=1,
                key=quantity_key,
            )
            total_transaksi = harga_transaksi * jumlah_beli
            sisa_stok_setelah = stok_sekarang - jumlah_beli
            st.markdown("#### Ringkasan transaksi")
            st.write(f"Produk: {pilihan_produk}")
            st.write(f"Harga satuan: {format_rupiah(harga_transaksi)}")
            st.write(f"Jumlah beli: {jumlah_beli:,} liter")
            st.write(f"Total: {format_rupiah(total_transaksi)}")
            st.write(f"Sisa stok setelah transaksi: {max(sisa_stok_setelah, 0):,} liter")
            if st.button("Proses Transaksi", disabled=jumlah_beli == 0):
                if jumlah_beli <= 0:
                    st.error("Jumlah beli harus lebih dari 0 liter.")
                    st.stop()
                if jumlah_beli > stok_sekarang:
                    st.error(
                        f"Jumlah beli melebihi stok yang tersedia "
                        f"({stok_sekarang} liter). Kurangi jumlah pembelian."
                    )
                    st.stop()
                if is_subsidized and not plate_matches_date(
                    plat_nomor.strip(), tanggal_transaksi
                ):
                    if len(plat_nomor.strip()) != 4 or not plat_nomor.strip().isdecimal():
                        st.error(
                            "Masukkan tepat 4 angka terakhir plat nomor "
                            "untuk membeli BBM bersubsidi."
                        )
                    else:
                        aturan_hari = (
                            "genap" if tanggal_transaksi.day % 2 == 0 else "ganjil"
                        )
                        st.error(
                            f"Transaksi BBM bersubsidi tidak dapat dilakukan: "
                            f"tanggal {tanggal_transaksi:%d/%m/%Y} adalah tanggal "
                            f"{aturan_hari}, sedangkan plat nomor berakhiran "
                            f"{int(plat_nomor.strip()[-1])}."
                        )
                    st.stop()

                with closing(get_connection()) as connection:
                    cursor = connection.execute(
                        """
                        UPDATE products
                        SET stock = stock - ?
                        WHERE name = ? AND stock >= ?
                        """,
                        (jumlah_beli, pilihan_produk, jumlah_beli),
                    )
                    if cursor.rowcount:
                        product_id = connection.execute(
                            "SELECT id FROM products WHERE name = ?",
                            (pilihan_produk,),
                        ).fetchone()[0]
                        connection.execute(
                            """
                            INSERT INTO sales
                                (
                                    sale_date, product_id, unit_price, unit_cost,
                                    quantity, total, created_by
                                )
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                tanggal_transaksi.isoformat(),
                                product_id,
                                harga_transaksi,
                                (
                                    int(produk_info["cost_price"])
                                    if not pd.isna(produk_info["cost_price"])
                                    else None
                                ),
                                jumlah_beli,
                                harga_transaksi * jumlah_beli,
                                st.session_state["username_login"],
                            ),
                        )
                        connection.commit()
                    else:
                        st.error("Stok tidak mencukupi!")
                        st.stop()
                st.session_state[f"reset_{quantity_key}"] = True
                st.success("Transaksi berhasil!")
                st.rerun()

            st.divider()
            st.subheader("Filter Dashboard")
            today = date.today()
            period = st.date_input(
                "Periode dashboard",
                value=(today.replace(day=1), today),
                format="DD/MM/YYYY",
                key="dashboard_period",
            )
            selected_categories = st.multiselect(
                "Kategori dashboard",
                options=categories,
                default=categories,
                key="dashboard_categories",
            )
            min_revenue = 0
        elif active_page == "Dashboard" and role == "Owner":
            st.subheader("Filter Dashboard")
            today = date.today()
            period = st.date_input(
                "Periode dashboard",
                value=(today.replace(day=1), today),
                format="DD/MM/YYYY",
                key="dashboard_period",
            )
            selected_categories = st.multiselect(
                "Kategori dashboard",
                options=categories,
                default=categories,
                key="dashboard_categories",
            )
            min_revenue = 0

    if role == "Petugas" and active_page == "Dashboard":
        st.title("Dashboard Operasional")
        stok_bbm = df_products[df_products["category"] != "Add on"]
        today_summary = run_query(
            """
            SELECT
                COALESCE(SUM(quantity), 0) AS liter_hari_ini,
                COUNT(*) AS transaksi_hari_ini
            FROM sales
            WHERE status = 'active' AND sale_date = ?
            """,
            (date.today().isoformat(),),
        ).iloc[0]
        petugas_col1, petugas_col2, petugas_col3 = st.columns(3)
        petugas_col1.metric(
            "Penjualan hari ini",
            f"{int(today_summary['liter_hari_ini'] or 0):,} liter",
        )
        petugas_col2.metric(
            "Transaksi hari ini", int(today_summary["transaksi_hari_ini"])
        )
        petugas_col3.metric(
            "Produk perlu restok",
            int((stok_bbm["stock"] <= 100).sum()),
        )
        st.subheader("Status persediaan BBM")
        st.dataframe(
            stok_bbm[["name", "stock"]].rename(
                columns={"name": "Produk", "stock": "Stok (liter)"}
            ),
            hide_index=True,
            width="stretch",
        )
        recent_sales = run_query(
            """
            SELECT sales.sale_date AS tanggal, products.name AS produk,
                   sales.quantity AS jumlah_liter
            FROM sales JOIN products ON products.id = sales.product_id
            WHERE sales.status = 'active'
            ORDER BY sales.id DESC LIMIT 10
            """
        )
        st.subheader("Transaksi terbaru")
        st.dataframe(
            recent_sales.rename(
                columns={
                    "tanggal": "Tanggal",
                    "produk": "Produk",
                    "jumlah_liter": "Jumlah liter",
                }
            ),
            hide_index=True,
            width="stretch",
        )
        st.stop()

    if active_page != "Dashboard":
        st.title(active_page)
        cancellation_notice = st.session_state.pop("cancellation_notice", None)
        if cancellation_notice:
            st.success(cancellation_notice)
        if active_page == "Data Stok BBM":
            stock_table = df_products.copy()
            if role == "Petugas":
                stock_table = stock_table.drop(columns=["cost_price"])
            stock_table["status"] = stock_table["stock"].apply(get_stock_status)
            stock_table["status_color"] = stock_table["stock"].apply(get_stock_status_color)
            stock_table = stock_table.rename(
                columns={
                    "name": "Produk",
                    "category": "Kategori",
                    "catalog_price": "Harga jual (Rp)",
                    "stock": "Stok (liter)",
                    "cost_price": "Harga modal (Rp)",
                }
            )
            st.subheader("Filter stok")
            filter_search, filter_status = st.columns([1.5, 1])
            with filter_search:
                product_options = ["Semua"] + stock_table["Produk"].sort_values().tolist()
                search_term = st.selectbox(
                    "Cari produk",
                    options=product_options,
                    index=0,
                )
            with filter_status:
                status_filter = st.selectbox(
                    "Status stok",
                    options=["Semua", "Tersedia", "Menipis", "Habis"],
                    index=0,
                )
            filtered_stock = stock_table.copy()
            if search_term != "Semua":
                filtered_stock = filtered_stock[
                    filtered_stock["Produk"] == search_term
                ]
            if status_filter != "Semua":
                filtered_stock = filtered_stock[filtered_stock["status"] == status_filter]

            if filtered_stock.empty:
                st.info("Tidak ada data produk yang sesuai dengan filter saat ini.")
            else:
                st.dataframe(
                    filtered_stock.drop(columns=["status_color"], errors="ignore"),
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "Harga jual (Rp)": st.column_config.NumberColumn(
                            "Harga jual (Rp)", format="localized"
                        ),
                        "Harga modal (Rp)": st.column_config.NumberColumn(
                            "Harga modal (Rp)", format="localized"
                        ),
                        "Stok (liter)": st.column_config.NumberColumn(
                            "Stok (liter)", format="%d"
                        ),
                    },
                )
            st.caption("Status stok otomatis dihitung berdasarkan ambang: Tersedia > 100 liter, Menipis <= 100 liter, Habis <= 0 liter.")
        elif active_page == "Pengisian Ulang Stok":
            st.subheader("Formulir Pembelian Pasokan BBM")
            st.caption("Formulir pembelian stok baru tanpa input harga per liter, karena harga modal sudah mengikuti aturan bisnis produk.")

            produk_restock = st.selectbox(
                "Jenis BBM yang dibeli",
                options=df_products["name"].tolist(),
                key="restock_product",
            )
            produk_terpilih = df_products[df_products["name"] == produk_restock].iloc[0]
            saldo_sekarang = int(produk_terpilih["stock"])
            harga_per_liter = (
                int(produk_terpilih["cost_price"])
                if not pd.isna(produk_terpilih["cost_price"])
                else max(int(produk_terpilih["catalog_price"]) - 4000, 0)
            )

            if st.session_state.pop("reset_restock_jumlah_pasokan", False):
                st.session_state["restock_jumlah_pasokan"] = 0
            jumlah_pasokan = st.number_input(
                "Jumlah pasokan masuk (liter)",
                min_value=0,
                value=0,
                step=100,
                key="restock_jumlah_pasokan",
            )
            total_harga = harga_per_liter * jumlah_pasokan

            st.write(f"Harga per liter: {format_rupiah(harga_per_liter)}")
            st.write(f"Saldo stok yang dimiliki: {saldo_sekarang:,} liter")
            st.metric("Total harga", format_rupiah(total_harga))

            if st.button(
                "Beli",
                type="primary",
                use_container_width=True,
                disabled=jumlah_pasokan == 0,
            ):
                if jumlah_pasokan <= 0:
                    st.error("Jumlah pasokan harus lebih dari 0 liter.")
                    st.stop()
                if harga_per_liter <= 0:
                    st.error("Harga modal produk belum diatur dengan benar. Silakan atur harga modal terlebih dahulu.")
                else:
                    pembelian_waktu = datetime.now()
                    with closing(get_connection()) as connection:
                        connection.execute(
                            """
                            UPDATE products
                            SET stock = stock + ?, cost_price = ?
                            WHERE name = ?
                            """,
                            (jumlah_pasokan, harga_per_liter, produk_restock),
                        )
                        connection.execute(
                            """
                            INSERT INTO stock_purchases
                                (product_name, price_per_liter, quantity_liter, total_price, purchased_at)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (
                                produk_restock,
                                harga_per_liter,
                                jumlah_pasokan,
                                total_harga,
                                pembelian_waktu.isoformat(timespec="seconds"),
                            ),
                        )
                        connection.commit()
                    st.session_state["struk_terakhir"] = {
                        "jenis_bbm": produk_restock,
                        "harga_per_liter": harga_per_liter,
                        "jumlah_liter": jumlah_pasokan,
                        "total_harga": total_harga,
                        "datetime": pembelian_waktu,
                    }
                    st.session_state["show_struk"] = True
                    st.session_state["reset_restock_jumlah_pasokan"] = True
                    st.success(
                        f"Pembelian {produk_restock} berhasil ditambahkan sebanyak "
                        f"{jumlah_pasokan:,} liter."
                    )
                    st.rerun()

            if st.session_state.get("show_struk") and "struk_terakhir" in st.session_state:
                struk = st.session_state["struk_terakhir"]
            else:
                riwayat_terbaru = get_stock_purchase_history(1)
                if not riwayat_terbaru.empty:
                    latest = riwayat_terbaru.iloc[0]
                    struk = {
                        "jenis_bbm": latest["jenis_bbm"],
                        "harga_per_liter": int(latest["harga_per_liter"]),
                        "jumlah_liter": int(latest["jumlah_liter"]),
                        "total_harga": int(latest["total_harga"]),
                        "datetime": datetime.fromisoformat(str(latest["tanggal_pembelian"])),
                    }
                    st.session_state["struk_terakhir"] = struk
                    st.session_state["show_struk"] = True
                else:
                    struk = None

            if struk is not None:
                st.divider()
                st.subheader("Struk Pembelian")
                st.markdown(
                    f"""
                    <div style="
                        background:#ffffff; border:1px solid #e5ebf1; border-radius:12px;
                        padding:1.2rem; max-width: 480px;">
                        <h4 style="margin:0 0 0.8rem; color:#14283f;">NUSA ENERGY</h4>
                        <div style="margin-bottom:0.6rem;"><strong>Jenis BBM:</strong> {escape(struk['jenis_bbm'])}</div>
                        <div style="margin-bottom:0.6rem;"><strong>Harga per liter:</strong> {format_rupiah(struk['harga_per_liter'])}</div>
                        <div style="margin-bottom:0.6rem;"><strong>Jumlah liter:</strong> {struk['jumlah_liter']:,} liter</div>
                        <div style="margin-bottom:0.6rem;"><strong>Subtotal:</strong> {format_rupiah(struk['jumlah_liter'] * struk['harga_per_liter'])}</div>
                        <div style="margin-bottom:0.6rem;"><strong>Total harga:</strong> {format_rupiah(struk['total_harga'])}</div>
                        <div style="margin-top:1rem; color:#64748b; font-size:0.9rem;">
                            <strong>Datetime pembelian:</strong> {struk['datetime'].strftime('%d/%m/%Y %H:%M:%S')}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                st.divider()
                st.subheader("Riwayat Pembelian")

                history_df = get_stock_purchase_history(limit=None).copy()
                if not history_df.empty:
                    history_df["status_pengiriman"] = history_df["tanggal_pembelian"].apply(
                        get_purchase_status
                    )
                    history_df["harga_per_liter"] = history_df["harga_per_liter"].astype(int)
                    history_df["jumlah_liter"] = history_df["jumlah_liter"].astype(int)
                    history_df["total_harga"] = history_df["total_harga"].astype(int)

                    product_options = ["Semua"] + sorted(history_df["jenis_bbm"].unique().tolist())
                    selected_product = st.selectbox(
                        "Filter produk",
                        options=product_options,
                        index=0,
                        key="purchase_history_product_filter",
                    )
                    month_options = ["Semua"] + sorted(
                        history_df["tanggal_pembelian"].map(
                            lambda val: datetime.fromisoformat(str(val)).strftime("%Y-%m")
                        ).unique().tolist()
                    )
                    selected_month = st.selectbox(
                        "Filter bulan",
                        options=month_options,
                        index=0,
                        key="purchase_history_month_filter",
                    )

                    if selected_product != "Semua":
                        history_df = history_df[history_df["jenis_bbm"] == selected_product]
                    if selected_month != "Semua":
                        history_df = history_df[
                            history_df["tanggal_pembelian"].map(
                                lambda val: datetime.fromisoformat(str(val)).strftime("%Y-%m")
                            )
                            == selected_month
                        ]

                    if not history_df.empty:
                        total_pembelian = int(history_df["total_harga"].sum())
                        total_liter = int(history_df["jumlah_liter"].sum())
                        summary_col1, summary_col2, summary_col3 = st.columns(3)
                        summary_col1.metric("Total pembelian", format_rupiah(total_pembelian))
                        summary_col2.metric("Total liter masuk", f"{total_liter:,} liter")
                        summary_col3.metric(
                            "Status terkini",
                            get_purchase_status(history_df["tanggal_pembelian"].iloc[0]),
                        )

                        display_df = history_df.rename(
                            columns={
                                "jenis_bbm": "Jenis BBM",
                                "harga_per_liter": "Harga/Liter",
                                "jumlah_liter": "Jumlah Liter",
                                "total_harga": "Total Harga",
                                "tanggal_pembelian": "Tanggal Pembelian",
                                "status_pengiriman": "Status Pengiriman",
                            }
                        )
                        st.dataframe(
                            display_df[
                                [
                                    "Jenis BBM",
                                    "Harga/Liter",
                                    "Jumlah Liter",
                                    "Total Harga",
                                    "Tanggal Pembelian",
                                    "Status Pengiriman",
                                ]
                            ],
                            hide_index=True,
                            width="stretch",
                        )
                        if role == "Admin":
                            st.download_button(
                                "Unduh riwayat pembelian",
                                data=to_csv_bytes(display_df),
                                file_name="riwayat-pembelian-stok.csv",
                                mime="text/csv",
                                key="download_riwayat_pembelian_stok",
                            )
                    else:
                        st.info("Tidak ada riwayat yang sesuai dengan filter yang dipilih.")
                else:
                    st.info("Belum ada riwayat pembelian stok.")
        elif active_page == "Transaksi Penjualan":
            st.subheader("Formulir Transaksi Penjualan")
            pilihan_produk = st.selectbox(
                "Pilih Produk",
                options=df_products["name"].tolist(),
                key="transaksi_page_produk",
            )
            produk_info = df_products[df_products["name"] == pilihan_produk].iloc[0]
            stok_sekarang = int(produk_info["stock"])
            harga_transaksi = int(produk_info["catalog_price"])
            is_subsidized = produk_info["category"] == "Bahan Bakar Subsidi"

            col_form_1, col_form_2 = st.columns(2)
            with col_form_1:
                st.write(f"Tanggal transaksi: {tanggal_transaksi:%d/%m/%Y}")
                st.write(f"Harga satuan: {format_rupiah(harga_transaksi)}")
                st.write(f"Stok tersedia: {stok_sekarang:,} liter")
                if role != "Petugas":
                    if pd.isna(produk_info["cost_price"]):
                        st.warning("Harga modal produk belum diatur.")
                    else:
                        st.write(f"Harga modal: {format_rupiah(int(produk_info['cost_price']))}")

            with col_form_2:
                quantity_key = "transaksi_page_jumlah"
                if st.session_state.pop(f"reset_{quantity_key}", False):
                    st.session_state[quantity_key] = 0
                jumlah_beli = st.number_input(
                    "Jumlah Beli (Liter)",
                    min_value=0,
                    value=0,
                    step=1,
                    key=quantity_key,
                )
                total_harga = harga_transaksi * jumlah_beli
                sisa_stok_setelah = stok_sekarang - jumlah_beli
                st.metric("Total harga", format_rupiah(total_harga))
                st.write(f"Sisa stok setelah transaksi: {max(sisa_stok_setelah, 0):,} liter")

                if is_subsidized:
                    plat_nomor = st.text_input(
                        "4 angka terakhir plat nomor",
                        max_chars=4,
                        key="transaksi_page_plat",
                    )
                else:
                    plat_nomor = ""

            if st.button(
                "Proses Transaksi",
                type="primary",
                use_container_width=True,
                disabled=jumlah_beli == 0,
            ):
                if jumlah_beli <= 0:
                    st.error("Jumlah beli harus lebih dari 0 liter.")
                    st.stop()
                if jumlah_beli > stok_sekarang:
                    st.error(
                        f"Jumlah beli melebihi stok yang tersedia ({stok_sekarang} liter)."
                    )
                    st.stop()
                if is_subsidized and not plate_matches_date(
                    plat_nomor.strip(), tanggal_transaksi
                ):
                    if len(plat_nomor.strip()) != 4 or not plat_nomor.strip().isdecimal():
                        st.error("Masukkan tepat 4 angka terakhir plat nomor.")
                    else:
                        aturan_hari = (
                            "genap" if tanggal_transaksi.day % 2 == 0 else "ganjil"
                        )
                        st.error(
                            f"Transaksi BBM bersubsidi tidak dapat dilakukan pada tanggal "
                            f"{tanggal_transaksi:%d/%m/%Y}; aturan tanggal {aturan_hari}."
                        )
                    st.stop()

                with closing(get_connection()) as connection:
                    cursor = connection.execute(
                        """
                        UPDATE products
                        SET stock = stock - ?
                        WHERE name = ? AND stock >= ?
                        """,
                        (jumlah_beli, pilihan_produk, jumlah_beli),
                    )
                    if cursor.rowcount:
                        product_id = connection.execute(
                            "SELECT id FROM products WHERE name = ?",
                            (pilihan_produk,),
                        ).fetchone()[0]
                        connection.execute(
                            """
                            INSERT INTO sales
                                (
                                    sale_date, product_id, unit_price, unit_cost,
                                    quantity, total, created_by
                                )
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                tanggal_transaksi.isoformat(),
                                product_id,
                                harga_transaksi,
                                (
                                    int(produk_info["cost_price"])
                                    if not pd.isna(produk_info["cost_price"])
                                    else None
                                ),
                                jumlah_beli,
                                jumlah_beli * harga_transaksi,
                                st.session_state["username_login"],
                            ),
                        )
                        connection.commit()
                        st.session_state[f"reset_{quantity_key}"] = True
                        st.success("Transaksi berhasil diproses.")
                        st.rerun()
                    else:
                        st.error("Stok tidak mencukupi untuk transaksi ini.")
                        st.stop()

            st.divider()
            st.subheader("Riwayat transaksi terakhir")
            recent_transactions = run_query(
                """
                SELECT
                    sales.sale_date AS tanggal,
                    products.name AS produk,
                    sales.quantity AS jumlah_liter,
                    sales.total AS total
                FROM sales
                JOIN products ON products.id = sales.product_id
                WHERE sales.status = 'active'
                ORDER BY sales.id DESC
                LIMIT 10
                """
            )
            if recent_transactions.empty:
                st.info("Belum ada transaksi penjualan yang tercatat.")
            else:
                st.dataframe(
                    recent_transactions.rename(
                        columns={
                            "tanggal": "Tanggal",
                            "produk": "Produk",
                            "jumlah_liter": "Jumlah Liter",
                            "total": "Total",
                        }
                    ),
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "Total": st.column_config.NumberColumn("Total", format="localized"),
                        "Jumlah Liter": st.column_config.NumberColumn("Jumlah Liter", format="%d"),
                    },
                )
        elif active_page == "Riwayat Transaksi":
            st.subheader("Riwayat transaksi penjualan")
            transaction_history = run_query(
                """
                SELECT
                    sales.id AS nomor,
                    sales.sale_date AS tanggal,
                    products.name AS produk,
                    sales.quantity AS jumlah_liter,
                    sales.total AS total,
                    COALESCE(sales.created_by, 'Data lama/tidak tercatat') AS pembuat,
                    CASE
                        WHEN sales.status = 'cancelled' THEN 'Dibatalkan'
                        WHEN latest_request.status = 'pending' THEN 'Menunggu persetujuan'
                        WHEN latest_request.status = 'rejected' THEN 'Ditolak'
                        ELSE 'Aktif'
                    END AS status,
                    latest_request.requested_by AS diajukan_oleh,
                    latest_request.reason AS alasan_pembatalan,
                    latest_request.decided_by AS diputuskan_oleh,
                    latest_request.decision_reason AS alasan_keputusan
                FROM sales
                JOIN products ON products.id = sales.product_id
                LEFT JOIN (
                    SELECT cancellation_requests.*
                    FROM sale_cancellation_requests AS cancellation_requests
                    JOIN (
                        SELECT sale_id, MAX(id) AS latest_id
                        FROM sale_cancellation_requests
                        GROUP BY sale_id
                    ) AS latest
                        ON latest.latest_id = cancellation_requests.id
                ) AS latest_request
                    ON latest_request.sale_id = sales.id
                ORDER BY sales.id DESC
                """
            )
            if transaction_history.empty:
                st.info("Belum ada transaksi penjualan yang tercatat.")
            else:
                st.dataframe(
                    transaction_history.rename(
                        columns={
                            "nomor": "No. Transaksi",
                            "tanggal": "Tanggal",
                            "produk": "Produk",
                            "jumlah_liter": "Jumlah liter",
                            "total": "Total",
                            "pembuat": "Dibuat oleh",
                            "status": "Status",
                            "diajukan_oleh": "Diajukan oleh",
                            "alasan_pembatalan": "Alasan pengajuan",
                            "diputuskan_oleh": "Diputuskan oleh",
                            "alasan_keputusan": "Alasan keputusan",
                        }
                    ),
                    hide_index=True,
                    width="stretch",
                )

            if role == "Petugas":
                st.subheader("Ajukan pembatalan")
                eligible_sales = run_query(
                    """
                    SELECT sales.id, sales.sale_date, products.name AS product_name,
                           sales.quantity, sales.total
                    FROM sales
                    JOIN products ON products.id = sales.product_id
                    WHERE sales.status = 'active'
                        AND NOT EXISTS (
                            SELECT 1
                            FROM sale_cancellation_requests
                            WHERE sale_id = sales.id AND status = 'pending'
                        )
                    ORDER BY sales.id DESC
                    """
                )
                if eligible_sales.empty:
                    st.info("Tidak ada transaksi aktif yang dapat diajukan.")
                else:
                    sale_labels = {
                        int(sale["id"]): (
                            f"#{int(sale['id'])} · {sale['sale_date']} · "
                            f"{sale['product_name']} · {int(sale['quantity'])} L · "
                            f"{format_rupiah(sale['total'])}"
                        )
                        for _, sale in eligible_sales.iterrows()
                    }
                    with st.form("submit_cancellation_request"):
                        selected_sale_id = st.selectbox(
                            "Pilih transaksi",
                            options=list(sale_labels),
                            format_func=lambda sale_id: sale_labels[sale_id],
                        )
                        cancellation_reason = st.text_area(
                            "Alasan pembatalan",
                            max_chars=500,
                        )
                        request_submitted = st.form_submit_button(
                            "Ajukan pembatalan",
                            type="primary",
                        )
                    if request_submitted:
                        result = create_sale_cancellation_request(
                            selected_sale_id,
                            st.session_state["username_login"],
                            cancellation_reason,
                        )
                        if result == "created":
                            st.session_state["cancellation_notice"] = (
                                "Permohonan pembatalan berhasil diajukan dan menunggu "
                                "keputusan Admin."
                            )
                            st.rerun()
                        request_errors = {
                            "invalid_reason": "Alasan pembatalan wajib diisi.",
                            "forbidden": "Hanya Petugas yang dapat mengajukan pembatalan.",
                            "not_found": "Transaksi tidak ditemukan.",
                            "already_cancelled": "Transaksi sudah dibatalkan.",
                            "pending_exists": "Transaksi sudah memiliki permohonan yang menunggu.",
                        }
                        st.error(
                            request_errors.get(
                                result, "Permohonan pembatalan gagal diproses."
                            )
                        )
        elif active_page == "Permohonan Pembatalan" and role == "Admin":
            st.subheader("Tinjau permohonan pembatalan")
            pending_cancellations = run_query(
                """
                SELECT
                    requests.id AS request_id,
                    sales.id AS sale_id,
                    sales.sale_date,
                    products.name AS product_name,
                    sales.quantity,
                    sales.total,
                    requests.requested_by,
                    requests.reason,
                    requests.requested_at
                FROM sale_cancellation_requests AS requests
                JOIN sales ON sales.id = requests.sale_id
                JOIN products ON products.id = sales.product_id
                WHERE requests.status = 'pending'
                ORDER BY requests.requested_at, requests.id
                """
            )
            if pending_cancellations.empty:
                st.info("Tidak ada permohonan pembatalan yang menunggu.")
            else:
                for _, request in pending_cancellations.iterrows():
                    request_id = int(request["request_id"])
                    requester = str(request["requested_by"])
                    is_own_request = requester == st.session_state["username_login"]
                    with st.container(border=True):
                        st.markdown(
                            f"**Transaksi #{int(request['sale_id'])} — "
                            f"{request['product_name']}**"
                        )
                        st.write(
                            f"Tanggal: {request['sale_date']} · "
                            f"{int(request['quantity'])} liter · "
                            f"{format_rupiah(request['total'])}"
                        )
                        st.write(
                            f"Pengaju: {requester} · "
                            f"Waktu: {request['requested_at']}"
                        )
                        st.write(f"Alasan pengajuan: {request['reason']}")
                        if is_own_request:
                            st.warning(
                                "Anda mengajukan permohonan ini dan tidak dapat "
                                "memutuskan permohonan sendiri."
                            )
                        with st.form(f"decide_cancellation_{request_id}"):
                            rejection_reason = st.text_area(
                                "Alasan penolakan (wajib jika ditolak)",
                                key=f"cancellation_rejection_{request_id}",
                                max_chars=500,
                            )
                            approve_clicked = st.form_submit_button(
                                "Setujui",
                                type="primary",
                                disabled=is_own_request,
                            )
                            reject_clicked = st.form_submit_button(
                                "Tolak",
                                disabled=is_own_request,
                            )
                        if approve_clicked or reject_clicked:
                            decision = (
                                "approved" if approve_clicked else "rejected"
                            )
                            result = decide_sale_cancellation_request(
                                request_id,
                                st.session_state["username_login"],
                                decision,
                                rejection_reason,
                            )
                            decision_messages = {
                                "approved": (
                                    "Permohonan disetujui. Transaksi ditandai batal "
                                    "dan stok telah dikembalikan."
                                ),
                                "rejected": "Permohonan ditolak.",
                            }
                            if result in decision_messages:
                                st.session_state["cancellation_notice"] = (
                                    decision_messages[result]
                                )
                                st.rerun()
                            decision_errors = {
                                "forbidden": "Hanya Admin yang dapat memutuskan permohonan.",
                                "not_found": "Permohonan tidak ditemukan.",
                                "self_decision_forbidden": (
                                    "Admin tidak dapat memutuskan permohonan yang "
                                    "diajukan sendiri."
                                ),
                                "already_decided": "Permohonan ini sudah diputuskan.",
                                "already_cancelled": "Transaksi sudah tidak aktif.",
                                "invalid_decision_reason": (
                                    "Alasan penolakan wajib diisi."
                                ),
                            }
                            st.error(
                                decision_errors.get(
                                    result, "Keputusan gagal diproses."
                                )
                            )

            st.subheader("Riwayat permohonan")
            cancellation_audit = run_query(
                """
                SELECT
                    requests.id AS nomor,
                    requests.sale_id AS transaksi,
                    requests.requested_by AS pengaju,
                    requests.reason AS alasan_pengajuan,
                    requests.requested_at AS waktu_pengajuan,
                    CASE requests.status
                        WHEN 'pending' THEN 'Menunggu'
                        WHEN 'approved' THEN 'Disetujui'
                        ELSE 'Ditolak'
                    END AS status,
                    requests.decided_by AS diputuskan_oleh,
                    requests.decided_at AS waktu_keputusan,
                    requests.decision_reason AS alasan_keputusan
                FROM sale_cancellation_requests AS requests
                ORDER BY requests.id DESC
                """
            )
            if cancellation_audit.empty:
                st.info("Belum ada permohonan pembatalan.")
            else:
                st.dataframe(cancellation_audit, hide_index=True, width="stretch")
        elif active_page == "Riwayat Pembelian Stok":
            st.subheader("Riwayat pembelian stok")
            purchase_history = get_stock_purchase_history(limit=None)
            if purchase_history.empty:
                st.info("Belum ada riwayat pembelian stok.")
            else:
                purchase_history = purchase_history.rename(
                    columns={
                        "jenis_bbm": "Jenis BBM",
                        "harga_per_liter": "Harga/Liter",
                        "jumlah_liter": "Jumlah Liter",
                        "total_harga": "Total Harga",
                        "tanggal_pembelian": "Tanggal Pembelian",
                    }
                )
                st.dataframe(
                    purchase_history,
                    hide_index=True,
                    width="stretch",
                )
        elif active_page == "Kelola Produk" and role == "Admin":
            st.subheader("Kelola produk dan harga")
            st.caption(
                "Harga modal dan harga jual hanya dapat dikelola oleh Admin. "
                "Stok berubah melalui transaksi penjualan atau pengisian ulang."
            )
            product_names = df_products["name"].tolist()
            selected_product = st.selectbox(
                "Produk yang akan diubah",
                product_names,
                key="admin_product_selection",
            )
            selected_product_info = df_products[
                df_products["name"] == selected_product
            ].iloc[0]
            with st.form("edit_product_form"):
                updated_name = st.text_input(
                    "Nama produk", value=str(selected_product_info["name"])
                )
                updated_category = st.selectbox(
                    "Kategori",
                    categories,
                    index=categories.index(selected_product_info["category"]),
                )
                updated_sale_price = st.number_input(
                    "Harga jual per liter (Rp)",
                    min_value=1,
                    value=int(selected_product_info["catalog_price"]),
                    step=500,
                )
                current_cost = (
                    int(selected_product_info["cost_price"])
                    if not pd.isna(selected_product_info["cost_price"])
                    else 0
                )
                updated_cost_price = st.number_input(
                    "Harga modal per liter (Rp)",
                    min_value=1,
                    value=max(current_cost, 1),
                    step=500,
                )
                update_product_submitted = st.form_submit_button(
                    "Simpan perubahan produk"
                )
            if update_product_submitted:
                updated_name = updated_name.strip()
                duplicate_name = any(
                    name.lower() == updated_name.lower()
                    and name != selected_product
                    for name in product_names
                )
                if not updated_name:
                    st.error("Nama produk wajib diisi.")
                elif duplicate_name:
                    st.error("Nama produk tersebut sudah digunakan.")
                else:
                    with closing(get_connection()) as connection:
                        connection.execute(
                            """
                            UPDATE products
                            SET name = ?, category = ?, catalog_price = ?, cost_price = ?
                            WHERE name = ?
                            """,
                            (
                                updated_name,
                                updated_category,
                                updated_sale_price,
                                updated_cost_price,
                                selected_product,
                            ),
                        )
                        connection.commit()
                    st.success("Data dan harga produk berhasil diperbarui.")
                    st.rerun()

            st.divider()
            st.subheader("Tambah produk BBM")
            with st.form("add_product_form"):
                new_product_name = st.text_input("Nama produk baru")
                new_product_category = st.selectbox(
                    "Kategori produk baru", categories, key="new_product_category"
                )
                new_sale_price = st.number_input(
                    "Harga jual per liter (Rp)",
                    min_value=1,
                    value=1,
                    step=500,
                    key="new_product_sale_price",
                )
                new_cost_price = st.number_input(
                    "Harga modal per liter (Rp)",
                    min_value=1,
                    value=1,
                    step=500,
                    key="new_product_cost_price",
                )
                add_product_submitted = st.form_submit_button("Tambah produk")
            if add_product_submitted:
                new_product_name = new_product_name.strip()
                if not new_product_name:
                    st.error("Nama produk wajib diisi.")
                elif any(
                    name.lower() == new_product_name.lower()
                    for name in product_names
                ):
                    st.error("Nama produk tersebut sudah digunakan.")
                else:
                    with closing(get_connection()) as connection:
                        connection.execute(
                            """
                            INSERT INTO products
                                (name, category, catalog_price, stock, cost_price)
                            VALUES (?, ?, ?, 0, ?)
                            """,
                            (
                                new_product_name,
                                new_product_category,
                                new_sale_price,
                                new_cost_price,
                            ),
                        )
                        connection.commit()
                    st.success("Produk berhasil ditambahkan dengan stok awal 0 liter.")
                    st.rerun()
        elif active_page == "Kelola Akun" and role == "Admin":
            st.subheader("Kelola akun pengguna")
            st.caption(
                "Akun Petugas lama perlu diberi kata sandi sebelum dapat digunakan. "
                "Kata sandi disimpan dalam bentuk hash dan tidak ditampilkan."
            )
            account_rows = list_accounts()
            st.dataframe(
                pd.DataFrame(account_rows, columns=["Username", "Role"]),
                hide_index=True,
                width="stretch",
            )

            account_names = [account[0] for account in account_rows]
            if account_names:
                selected_account_name = st.selectbox(
                    "Pilih akun untuk diubah",
                    account_names,
                    key="admin_account_selection",
                )
                selected_account = get_account(selected_account_name)
                available_roles = list(ACCOUNT_ROLES)
                if (
                    selected_account_name == st.session_state.username_login
                    and selected_account["role"] == "Admin"
                ):
                    available_roles = ["Admin"]
                with st.form("edit_account_form"):
                    updated_role = st.selectbox(
                        "Role akun",
                        available_roles,
                        index=available_roles.index(selected_account["role"]),
                    )
                    updated_password = st.text_input(
                        "Kata sandi baru (kosongkan jika tidak diubah)",
                        type="password",
                    )
                    update_account_submitted = st.form_submit_button(
                        "Simpan akun"
                    )
                if update_account_submitted:
                    if (
                        not selected_account["password_hash"]
                        and len(updated_password) < 8
                    ):
                        st.error(
                            "Akun ini belum memiliki kata sandi. "
                            "Masukkan minimal 8 karakter."
                        )
                    elif update_account(
                        selected_account_name, updated_password, updated_role
                    ):
                        st.success("Akun berhasil diperbarui.")
                        st.rerun()
                    else:
                        st.error(
                            "Perubahan akun ditolak. Pastikan masih ada Admin "
                            "yang aktif dan data akun valid."
                        )

            st.divider()
            st.subheader("Buat akun pengguna")
            with st.form("create_account_form"):
                new_account_username = st.text_input("Username baru")
                new_account_role = st.selectbox(
                    "Role pengguna baru", ACCOUNT_ROLES
                )
                new_account_password = st.text_input(
                    "Kata sandi awal", type="password"
                )
                create_account_submitted = st.form_submit_button("Buat akun")
            if create_account_submitted:
                if len(new_account_password) < 8:
                    st.error("Kata sandi harus memiliki minimal 8 karakter.")
                elif create_account(
                    new_account_username,
                    new_account_password,
                    new_account_role,
                ):
                    st.success("Akun berhasil dibuat.")
                    st.rerun()
                else:
                    st.error(
                        "Akun gagal dibuat. Periksa username, role, dan "
                        "pastikan username belum digunakan."
                    )
        elif active_page == "Laporan Penjualan dan Keuntungan":
            st.subheader("Laporan Penjualan dan Keuntungan")
            st.caption("Pantau omzet, transaksi, dan estimasi keuntungan berdasarkan periode yang dipilih.")
            period = st.date_input(
                "Periode",
                value=(first_date, last_date),
                format="DD/MM/YYYY",
            )
            selected_categories = st.multiselect(
                "Kategori", options=categories, default=categories
            )
            min_revenue = st.slider(
                "Omzet minimum per produk (Rp)",
                min_value=0,
                max_value=500000,
                value=0,
                step=25000,
            )

            if not isinstance(period, tuple) or len(period) != 2 or None in period:
                st.info("Pilih tanggal awal dan tanggal akhir periode di sidebar.")
                st.stop()
            if not selected_categories:
                st.warning("Pilih minimal satu kategori di sidebar.")
                st.stop()

            start_date, end_date = period
            where_sql, params = build_filter(start_date, end_date, selected_categories)
            summary = get_summary(where_sql, params)

            st.subheader(f"Ringkasan {start_date:%d/%m/%Y} – {end_date:%d/%m/%Y}")
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Omzet", format_rupiah(summary["omzet"]))
            col2.metric("Jumlah transaksi", int(summary["jumlah_transaksi"]))
            col3.metric("Rata-rata per transaksi", format_rupiah(summary["rata_rata"]))
            col4.metric("Transaksi terbesar", format_rupiah(summary["transaksi_terbesar"]))

            if summary["jumlah_transaksi"] == 0:
                st.info("Tidak ada transaksi pada periode dan kategori ini.")
                st.stop()

            by_product = get_report_by_product(where_sql, params, min_revenue)
            by_category = get_report_by_category(where_sql, params)
            by_month = get_report_by_month(where_sql, params)
            detail = get_sales_detail(where_sql, params)
            tab_product, tab_category, tab_month_tab, tab_detail = st.tabs(
                ["Per Produk", "Per Kategori", "Per Bulan", "Detail Transaksi"]
            )

            with tab_product:
                st.caption(f"Produk dengan omzet minimal {format_rupiah(min_revenue)}.")
                if show_report(by_product, "laporan-produk", start_date, end_date):
                    st.bar_chart(
                        by_product,
                        x="produk",
                        y="omzet",
                        x_label="Produk",
                        y_label="Omzet (Rp)",
                        sort="-omzet",
                        horizontal=True,
                    )

            with tab_category:
                if show_report(by_category, "laporan-kategori", start_date, end_date):
                    st.bar_chart(
                        by_category,
                        x="kategori",
                        y="omzet",
                        x_label="Kategori",
                        y_label="Omzet (Rp)",
                        sort="-omzet",
                        horizontal=True,
                    )

            with tab_month_tab:
                if show_report(by_month, "laporan-bulanan", start_date, end_date):
                    st.line_chart(
                        by_month, x="bulan", y="omzet", x_label="Bulan", y_label="Omzet (Rp)"
                    )

            with tab_detail:
                show_report(detail, "detail-transaksi", start_date, end_date)

            with st.expander("Cek kecocokan angka"):
                checks = {
                    "Kartu Omzet": summary["omzet"],
                    "Total tab Per Kategori": by_category["omzet"].sum(),
                    "Total tab Per Bulan": by_month["omzet"].sum(),
                    "Total tab Detail": detail["total"].sum(),
                }
                for label, value in checks.items():
                    st.write(f"{label}: {format_rupiah(value)}")
                if len(set(checks.values())) == 1:
                    st.success("Semua total cocok. Laporan dapat ditelusuri ke data detail.")
                else:
                    st.error("Ada total yang berbeda. Periksa query laporan.")

        return

    today = date.today()
    dashboard_title = (
        "Dashboard Owner" if role == "Owner" else "Dashboard Penjualan BBM"
    )
    dashboard_subheading = (
        "Ringkasan kinerja untuk mendukung keputusan bisnis."
        if role == "Owner"
        else "Pantau penjualan, persediaan, dan kondisi operasional."
    )
    st.markdown(
        f"""
        <div style="
            display:flex; justify-content:space-between; align-items:flex-end;
            gap:1rem; margin-bottom:1.2rem;">
            <div>
                <p class="dashboard-eyebrow">Ringkasan operasional</p>
                <h1 class="dashboard-heading">{dashboard_title}</h1>
                <p class="dashboard-subheading">{dashboard_subheading}</p>
            </div>
            <div style="
                color:#64748b; background:#fff; border:1px solid #e5ebf1;
                border-radius:10px; padding:0.65rem 0.9rem; white-space:nowrap;">
                📅 &nbsp; {date.today():%d %B %Y}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    dashboard_col1, dashboard_col2, dashboard_col3, dashboard_col4 = st.columns(4)
    stok_bbm = df_products[df_products["category"] != "Add on"]
    stok_menipis = stok_bbm[stok_bbm["stock"] <= 100].sort_values("stock")
    produk_menipis = ", ".join(
        f"{produk['name']} ({int(produk['stock']):,} L)"
        for _, produk in stok_menipis.iterrows()
    )

    if role in ("Admin", "Owner"):
        if not isinstance(period, tuple) or len(period) != 2 or None in period:
            st.info("Pilih tanggal awal dan tanggal akhir periode di sidebar.")
            st.stop()
        if period[0] > period[1]:
            st.error("Tanggal awal periode tidak boleh setelah tanggal akhir.")
            st.stop()
        if not selected_categories:
            st.warning("Pilih minimal satu kategori di sidebar.")
            st.stop()

        start_date, end_date = period
        dashboard_where, dashboard_params = build_filter(
            start_date, end_date, selected_categories
        )
        period_days = (end_date - start_date).days + 1
        previous_period_end = start_date - timedelta(days=1)
        previous_period_start = previous_period_end - timedelta(
            days=period_days - 1
        )
        previous_where, previous_params = build_filter(
            previous_period_start, previous_period_end, selected_categories
        )
        dashboard_summary = get_summary(dashboard_where, dashboard_params)
        previous_summary = get_summary(previous_where, previous_params)
        dashboard_profit = get_dashboard_profit(
            dashboard_where, dashboard_params
        )
        previous_profit = get_dashboard_profit(previous_where, previous_params)
        sales_chart = get_report_by_month(dashboard_where, dashboard_params)
        product_top = run_query(
            f"""
            SELECT
                products.name AS produk,
                products.category AS kategori,
                SUM(sales.quantity) AS total_liter,
                SUM(sales.total) AS omzet
            {JOIN_SQL}
            {dashboard_where}
            GROUP BY products.id, products.name, products.category
            ORDER BY total_liter DESC, omzet DESC
            LIMIT 5
            """,
            dashboard_params,
        )
        sales_mix = run_query(
            f"""
            SELECT
                products.category AS kategori,
                COALESCE(SUM(sales.quantity), 0) AS unit_terjual
            {JOIN_SQL}
            {dashboard_where}
            GROUP BY products.category
            ORDER BY unit_terjual DESC
            """,
            dashboard_params,
        )

        st.caption(
            f"Periode {start_date:%d/%m/%Y}–{end_date:%d/%m/%Y}; "
            f"dibandingkan dengan periode setara "
            f"{previous_period_start:%d/%m/%Y}–{previous_period_end:%d/%m/%Y}."
        )
        dashboard_col1.metric(
            "Omzet periode",
            format_rupiah(dashboard_summary["omzet"]),
            delta=format_period_change(
                dashboard_summary["omzet"], previous_summary["omzet"]
            ),
        )
        profit_is_complete = (
            int(dashboard_profit["transaksi_tanpa_modal"] or 0) == 0
            and int(previous_profit["transaksi_tanpa_modal"] or 0) == 0
        )
        if profit_is_complete:
            dashboard_col2.metric(
                "Estimasi laba kotor",
                format_rupiah(dashboard_profit["estimasi_keuntungan"]),
                delta=format_period_change(
                    dashboard_profit["estimasi_keuntungan"],
                    previous_profit["estimasi_keuntungan"],
                ),
            )
        else:
            dashboard_col2.metric("Estimasi laba kotor", "Belum lengkap")
            st.info(
                "Data modal untuk salah satu periode belum lengkap; "
                "perbandingan laba tidak dapat ditampilkan."
            )
        dashboard_col3.metric(
            "Volume terjual",
            f"{int(dashboard_summary['unit_terjual'] or 0):,} liter",
            delta=format_period_change(
                dashboard_summary["unit_terjual"],
                previous_summary["unit_terjual"],
            ),
        )
        dashboard_col4.metric(
            "Jumlah transaksi",
            int(dashboard_summary["jumlah_transaksi"]),
            delta=format_period_change(
                dashboard_summary["jumlah_transaksi"],
                previous_summary["jumlah_transaksi"],
            ),
        )
        if role == "Admin":
            today_summary = run_query(
                """
                SELECT
                    COALESCE(SUM(sales.total), 0) AS omzet_hari_ini,
                    COALESCE(SUM(sales.quantity), 0) AS liter_hari_ini,
                    COUNT(*) AS transaksi_hari_ini
                FROM sales
                WHERE sales.status = 'active' AND sales.sale_date = ?
                """,
                (today.isoformat(),),
            )
            omzet_hari_ini = int(today_summary.iloc[0]["omzet_hari_ini"] or 0)
            st.subheader("Kinerja hari ini")
            st.caption(
                "Metrik hari ini memakai semua kategori dan tidak mengikuti "
                "filter dashboard."
            )
            kpi_col1, kpi_col2 = st.columns(2)
            kpi_col1.metric(
                "Penjualan hari ini",
                f"{int(today_summary.iloc[0]['liter_hari_ini'] or 0):,} liter",
            )
            kpi_col2.metric("Omzet hari ini", format_rupiah(omzet_hari_ini))

        category_filter = ", ".join(selected_categories)
        selected_period_label = (
            f"{start_date.isoformat()} s.d. {end_date.isoformat()}"
        )
        previous_period_label = (
            f"{previous_period_start.isoformat()} s.d. "
            f"{previous_period_end.isoformat()}"
        )
        dashboard_export_rows = []

        def add_dashboard_export_row(
            section,
            period_label,
            category,
            name,
            metric_name,
            value,
            unit,
            comparison_period="",
            comparison_value="",
            change="",
        ):
            dashboard_export_rows.append(
                {
                    "Bagian": section,
                    "Periode": period_label,
                    "Kategori": category,
                    "Nama": name,
                    "Metrik": metric_name,
                    "Nilai": value,
                    "Satuan": unit,
                    "Periode pembanding": comparison_period,
                    "Nilai pembanding": comparison_value,
                    "Perubahan": change,
                }
            )

        kpi_rows = [
            (
                "Omzet",
                dashboard_summary["omzet"],
                "Rp",
                previous_summary["omzet"],
                format_period_change(
                    dashboard_summary["omzet"], previous_summary["omzet"]
                ),
            ),
            (
                "Estimasi laba kotor",
                dashboard_profit["estimasi_keuntungan"]
                if profit_is_complete
                else "",
                "Rp",
                previous_profit["estimasi_keuntungan"]
                if profit_is_complete
                else "",
                (
                    format_period_change(
                        dashboard_profit["estimasi_keuntungan"],
                        previous_profit["estimasi_keuntungan"],
                    )
                    if profit_is_complete
                    else "Belum lengkap"
                ),
            ),
            (
                "Volume terjual",
                dashboard_summary["unit_terjual"],
                "liter",
                previous_summary["unit_terjual"],
                format_period_change(
                    dashboard_summary["unit_terjual"],
                    previous_summary["unit_terjual"],
                ),
            ),
            (
                "Jumlah transaksi",
                dashboard_summary["jumlah_transaksi"],
                "transaksi",
                previous_summary["jumlah_transaksi"],
                format_period_change(
                    dashboard_summary["jumlah_transaksi"],
                    previous_summary["jumlah_transaksi"],
                ),
            ),
        ]
        for metric_name, value, unit, comparison_value, change in kpi_rows:
            add_dashboard_export_row(
                "KPI",
                selected_period_label,
                category_filter,
                "",
                metric_name,
                value,
                unit,
                previous_period_label,
                comparison_value,
                change,
            )

        for _, month in sales_chart.iterrows():
            month_name = str(month["bulan"])
            for metric_name, value, unit in [
                ("Omzet", month["omzet"], "Rp"),
                ("Volume terjual", month["unit_terjual"], "liter"),
                ("Jumlah transaksi", month["jumlah_transaksi"], "transaksi"),
            ]:
                add_dashboard_export_row(
                    "Tren bulanan",
                    month_name,
                    category_filter,
                    "",
                    metric_name,
                    value,
                    unit,
                )

        for rank, (_, product) in enumerate(product_top.iterrows(), start=1):
            for metric_name, value, unit in [
                ("Peringkat", rank, "urutan"),
                ("Volume terjual", product["total_liter"], "liter"),
                ("Omzet", product["omzet"], "Rp"),
            ]:
                add_dashboard_export_row(
                    "Peringkat produk",
                    selected_period_label,
                    product["kategori"],
                    product["produk"],
                    metric_name,
                    value,
                    unit,
                )

        for _, category in sales_mix.iterrows():
            add_dashboard_export_row(
                "Komposisi kategori",
                selected_period_label,
                category["kategori"],
                "",
                "Volume terjual",
                category["unit_terjual"],
                "liter",
            )

        for metric_name, value in [
            ("Produk perlu restok (≤100 L)", int((stok_bbm["stock"] <= 100).sum())),
            ("Stok habis", int((stok_bbm["stock"] <= 0).sum())),
            ("Stok tersedia", int((stok_bbm["stock"] > 100).sum())),
        ]:
            add_dashboard_export_row(
                "Status stok saat ini",
                "Saat ini",
                "BBM",
                "",
                metric_name,
                value,
                "produk",
            )

        if role == "Admin":
            for metric_name, value, unit in [
                (
                    "Penjualan hari ini",
                    int(today_summary.iloc[0]["liter_hari_ini"] or 0),
                    "liter",
                ),
                ("Omzet hari ini", omzet_hari_ini, "Rp"),
                (
                    "Transaksi hari ini",
                    int(today_summary.iloc[0]["transaksi_hari_ini"] or 0),
                    "transaksi",
                ),
            ]:
                add_dashboard_export_row(
                    "Kinerja hari ini",
                    today.isoformat(),
                    "Semua kategori",
                    "",
                    metric_name,
                    value,
                    unit,
                )

        dashboard_export = pd.DataFrame(dashboard_export_rows)
        st.download_button(
            "Unduh data dashboard (CSV)",
            data=to_csv_bytes(dashboard_export),
            file_name=f"dashboard_{start_date}_{end_date}.csv",
            mime="text/csv",
            key="download_dashboard_csv",
        )
    if not stok_menipis.empty and role == "Admin":
        st.warning(
            "Stok menipis: "
            + ", ".join(
                f"{produk['name']} ({int(produk['stock'])} liter)"
                for _, produk in stok_menipis.iterrows()
            )
            + ". Segera lakukan pengisian ulang stok."
        )
        if st.button("Lanjut ke Pengisian Ulang Stok", type="primary"):
            st.session_state["pending_page"] = "Pengisian Ulang Stok"
            st.query_params["page"] = "Pengisian Ulang Stok"
            st.rerun()
    chart_column, status_column = st.columns([1.65, 1])
    with chart_column:
        with st.container(border=True):
            st.subheader("Tren Omzet per Bulan")
            st.caption(
                f"Omzet untuk {start_date:%d/%m/%Y}–{end_date:%d/%m/%Y} "
                "dan kategori dashboard yang dipilih."
            )
            if sales_chart.empty:
                st.info("Belum ada data penjualan untuk ditampilkan pada grafik.")
            else:
                st.bar_chart(
                    sales_chart,
                    x="bulan",
                    y="omzet",
                    x_label="Bulan",
                    y_label="Omzet (Rp)",
                    color="#16816f",
                )

    with status_column:
        with st.container(border=True):
            st.subheader("Status Persediaan BBM")
            st.caption("Status dihitung dari stok produk saat ini.")
            if stok_bbm.empty:
                st.info("Belum ada data produk BBM.")
            elif role == "Owner":
                stock_col1, stock_col2, stock_col3 = st.columns(3)
                stock_col1.metric(
                    "Perlu restok (≤100 L)",
                    int((stok_bbm["stock"] <= 100).sum()),
                )
                stock_col2.metric(
                    "Stok habis",
                    int((stok_bbm["stock"] <= 0).sum()),
                )
                stock_col3.metric(
                    "Stok tersedia",
                    int((stok_bbm["stock"] > 100).sum()),
                )
            else:
                stock_columns = st.columns(2)
                for index, (_, produk) in enumerate(stok_bbm.iterrows()):
                    stok_produk = int(produk["stock"])
                    nama_produk = escape(str(produk["name"]))
                    status = "Menipis" if stok_produk <= 100 else "Tersedia"
                    status_color = "#c2413b" if stok_produk <= 100 else "#16816f"
                    with stock_columns[index % 2]:
                        st.markdown(
                            f"""
                            <div class="stock-card">
                                <div class="stock-card-title">
                                    {nama_produk}
                                </div>
                                <div class="stock-card-meta">
                                    {stok_produk:,} liter ·
                                    <span style="color:{status_color};font-weight:700;">
                                        {status}
                                    </span>
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

    if role == "Admin":
        recent_transactions = run_query(
            """
            SELECT
                sales.sale_date AS tanggal,
                products.name AS produk,
                sales.quantity AS liter,
                sales.total AS total
            FROM sales
            JOIN products ON products.id = sales.product_id
            WHERE sales.status = 'active'
            ORDER BY sales.id DESC
            LIMIT 5
            """
        )

    if role == "Owner":
        st.subheader("Produk terlaris pada periode")
        with st.container(border=True):
            if product_top.empty:
                st.info("Belum ada penjualan pada periode dan kategori ini.")
            else:
                st.dataframe(
                    product_top.rename(
                        columns={
                            "produk": "Produk",
                            "kategori": "Kategori",
                            "total_liter": "Liter terjual",
                            "omzet": "Omzet",
                        }
                    ),
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "Omzet": st.column_config.NumberColumn("Omzet", format="localized"),
                        "Liter terjual": st.column_config.NumberColumn("Liter terjual", format="%d"),
                    },
                )
    else:
        st.subheader("Produk paling laku & transaksi terbaru")
        product_col, recent_col = st.columns([1.2, 1])
        with product_col:
            with st.container(border=True):
                st.markdown("#### Produk paling laku")
                if product_top.empty:
                    st.info("Belum ada data produk yang terjual.")
                else:
                    st.dataframe(
                        product_top.rename(
                            columns={
                                "produk": "Produk",
                                "kategori": "Kategori",
                                "total_liter": "Liter terjual",
                                "omzet": "Omzet",
                            }
                        ),
                        hide_index=True,
                        width="stretch",
                        column_config={
                            "Omzet": st.column_config.NumberColumn("Omzet", format="localized"),
                            "Liter terjual": st.column_config.NumberColumn("Liter terjual", format="%d"),
                        },
                    )
        with recent_col:
            with st.container(border=True):
                st.markdown("#### Transaksi terakhir")
                if recent_transactions.empty:
                    st.info("Belum ada transaksi terbaru.")
                else:
                    st.dataframe(
                        recent_transactions.rename(
                            columns={
                                "tanggal": "Tanggal",
                                "produk": "Produk",
                                "liter": "Liter",
                                "total": "Total",
                            }
                        ),
                        hide_index=True,
                        width="stretch",
                        column_config={
                            "Total": st.column_config.NumberColumn("Total", format="localized"),
                            "Liter": st.column_config.NumberColumn("Liter", format="%d"),
                        },
                    )

    if role == "Owner":
        st.subheader("Komposisi Penjualan")
        mix_column = st.container()
    else:
        st.subheader("Persediaan & Komposisi Penjualan")
        inventory_column, mix_column = st.columns([1.55, 1])
        with inventory_column:
            with st.container(border=True):
                st.markdown("#### Persediaan Produk")
                inventory = df_products.copy()
                inventory["status"] = inventory["stock"].apply(
                    lambda stock: "Menipis" if stock <= 100 else "Tersedia"
                )
                inventory = inventory.rename(
                    columns={
                        "name": "Produk",
                        "category": "Kategori",
                        "catalog_price": "Harga jual (Rp)",
                        "stock": "Stok (liter)",
                        "cost_price": "Harga modal (Rp)",
                        "status": "Status",
                    }
                )
                st.dataframe(
                    inventory,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "Harga jual (Rp)": st.column_config.NumberColumn(
                            "Harga jual (Rp)", format="localized"
                        ),
                        "Harga modal (Rp)": st.column_config.NumberColumn(
                            "Harga modal (Rp)", format="localized"
                        ),
                        "Stok (liter)": st.column_config.NumberColumn(
                            "Stok (liter)", format="%d"
                        ),
                    },
                )

    with mix_column:
        with st.container(border=True):
            st.markdown("#### Penjualan per Kategori")
            if sales_mix.empty or sales_mix["unit_terjual"].sum() == 0:
                st.info("Belum ada penjualan untuk ditampilkan.")
            else:
                st.vega_lite_chart(
                    sales_mix,
                    {
                        "mark": {
                            "type": "arc",
                            "innerRadius": 55,
                            "outerRadius": 95,
                        },
                        "encoding": {
                            "theta": {
                                "field": "unit_terjual",
                                "type": "quantitative",
                            },
                            "color": {
                                "field": "kategori",
                                "type": "nominal",
                                "scale": {
                                    "range": ["#16816f", "#f4a340", "#264766"]
                                },
                            },
                            "tooltip": [
                                {"field": "kategori", "type": "nominal"},
                                {"field": "unit_terjual", "type": "quantitative"},
                            ],
                        },
                    },
                    width="stretch",
                )
            if role == "Admin":
                st.markdown("#### Aksi Cepat")
                action_download, action_refresh = st.columns(2)
                action_download.download_button(
                    "Unduh stok",
                    data=to_csv_bytes(inventory),
                    file_name="persediaan-produk.csv",
                    mime="text/csv",
                    width="stretch",
                    key="download_persediaan_dashboard",
                )
                refresh_clicked = action_refresh.button(
                    "Muat ulang", width="stretch", key="refresh_dashboard"
                )
            else:
                refresh_clicked = st.button(
                    "Muat ulang", key="refresh_dashboard"
                )
            if refresh_clicked:
                st.rerun()

    if not stok_menipis.empty:
        st.warning(
            "Stok menipis: "
            + ", ".join(
                f"{produk['name']} ({int(produk['stock'])} liter)"
                for _, produk in stok_menipis.iterrows()
            )
        )

    st.caption(
        "Estimasi keuntungan adalah laba kotor dari harga jual dikurangi harga modal; "
        "transaksi tanpa data modal belum dapat dihitung."
    )

    if not isinstance(period, tuple) or len(period) != 2 or None in period:
        st.info("Pilih tanggal awal dan tanggal akhir periode di sidebar.")
        st.stop()
    if not selected_categories:
        st.warning("Pilih minimal satu kategori di sidebar.")
        st.stop()

    start_date, end_date = period
    where_sql, params = build_filter(start_date, end_date, selected_categories)
    summary = get_summary(where_sql, params)

    st.subheader(f"Ringkasan {start_date:%d/%m/%Y} – {end_date:%d/%m/%Y}")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Omzet", format_rupiah(summary["omzet"]))
    col2.metric("Jumlah transaksi", int(summary["jumlah_transaksi"]))
    col3.metric("Rata-rata per transaksi", format_rupiah(summary["rata_rata"]))
    col4.metric("Transaksi terbesar", format_rupiah(summary["transaksi_terbesar"]))

    if summary["jumlah_transaksi"] == 0:
        st.info("Tidak ada transaksi pada periode dan kategori ini.")
        st.stop()

    by_product = get_report_by_product(where_sql, params, min_revenue)
    by_category = get_report_by_category(where_sql, params)
    by_month = get_report_by_month(where_sql, params)
    detail = get_sales_detail(where_sql, params)

    tab_product, tab_category, tab_month, tab_detail = st.tabs(
        ["Per Produk", "Per Kategori", "Per Bulan", "Detail Transaksi"]
    )

    with tab_product:
        st.caption(f"Produk dengan omzet minimal {format_rupiah(min_revenue)}.")
        if show_report(by_product, "laporan-produk", start_date, end_date):
            st.bar_chart(
                by_product,
                x="produk",
                y="omzet",
                x_label="Produk",
                y_label="Omzet (Rp)",
                sort="-omzet",
                horizontal=True,
            )

    with tab_category:
        if show_report(by_category, "laporan-kategori", start_date, end_date):
            st.bar_chart(
                by_category,
                x="kategori",
                y="omzet",
                x_label="Kategori",
                y_label="Omzet (Rp)",
                sort="-omzet",
                horizontal=True,
            )

    with tab_month:
        if show_report(by_month, "laporan-bulanan", start_date, end_date):
            st.line_chart(
                by_month, x="bulan", y="omzet", x_label="Bulan", y_label="Omzet (Rp)"
            )

    with tab_detail:
        show_report(detail, "detail-transaksi", start_date, end_date)

    with st.expander("Cek kecocokan angka"):
        checks = {
            "Kartu Omzet": summary["omzet"],
            "Total tab Per Kategori": by_category["omzet"].sum(),
            "Total tab Per Bulan": by_month["omzet"].sum(),
            "Total tab Detail": detail["total"].sum(),
        }
        for label, value in checks.items():
            st.write(f"{label}: {format_rupiah(value)}")
        if len(set(checks.values())) == 1:
            st.success("Semua total cocok. Laporan dapat ditelusuri ke data detail.")
        else:
            st.error("Ada total yang berbeda. Periksa query laporan.")
        st.caption(
            "Total tab Per Produk bisa lebih kecil jika omzet minimum di atas 0, "
            f"karena HAVING menyaring produk. Saat ini: "
            f"{format_rupiah(by_product['omzet'].sum())}."
        )


if __name__ == "__main__":
    main()
