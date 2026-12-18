# Pengelolaan BBM

Aplikasi manajemen stok dan penjualan BBM berbasis Streamlit. Aplikasi ini membantu pengguna untuk:

- memantau stok BBM
- mencatat transaksi penjualan
- mengelola pembelian stok baru
- melihat laporan penjualan dan keuntungan
- memantau produk yang stoknya menipis

## Fitur utama

- Dashboard operasional
- Dashboard Owner dan Admin dengan filter periode/kategori, perbandingan setara, ringkasan stok, serta ekspor KPI, tren, dan peringkat CSV
- Data stok BBM
- Transaksi penjualan
- Pengajuan pembatalan transaksi dengan persetujuan Admin dan jejak audit
- Pengisian ulang stok
- Laporan penjualan dan keuntungan
- Filter produk dan kategori
- Riwayat pembelian stok
- Hak akses berbasis peran Admin, Petugas, dan Owner
- Login dengan kata sandi yang disimpan dalam bentuk hash
- Pengelolaan produk, akun, dan role oleh Admin
- Data transaksi contoh untuk menampilkan riwayat dan dashboard

## Hak akses

| Fitur | Admin | Petugas | Owner |
|---|---:|---:|---:|
| Dashboard dan melihat stok BBM | Ya | Ya | Ya |
| Transaksi penjualan | Tidak | Ya | Tidak |
| Mengajukan pembatalan transaksi | Tidak | Ya | Tidak |
| Menyetujui/menolak permohonan pembatalan | Ya | Tidak | Tidak |
| Pengisian ulang stok | Ya | Tidak | Tidak |
| Melihat detail transaksi pada laporan | Ya | Tidak | Ya |
| Melihat riwayat pembelian stok | Ya | Ya | Tidak |
| Mengelola produk, harga jual, dan harga modal | Ya | Tidak | Tidak |
| Melihat laporan penjualan dan estimasi keuntungan | Ya | Tidak | Ya |
| Mengunduh laporan | Ya | Tidak | Ya |
| Mengelola akun dan role | Ya | Tidak | Tidak |

Petugas mengajukan pembatalan dengan alasan; permohonan tercatat bersama pembuat
transaksi, pengaju, serta waktu pengajuan. Admin meninjau dan menyetujui atau
menolak permohonan; penolakan wajib disertai alasan. Sistem juga mencegah Admin
memutuskan permohonan yang diajukannya sendiri. Stok hanya dikembalikan setelah
disetujui. Transaksi batal tidak dihapus dan tidak masuk perhitungan penjualan,
tetapi tetap dapat ditelusuri di riwayat dan audit.

## Teknologi

- Python
- Streamlit
- Pandas
- SQLite

## Cara menjalankan

Aplikasi yang telah dideploy:

- https://pbbmk4.streamlit.app

Untuk menjalankan secara lokal:

1. Pastikan Python sudah terinstall.
2. Buat virtual environment (opsional tetapi disarankan).
3. Install dependency:

   ```bash
   pip install -r requirements.txt
   ```

4. Jalankan aplikasi:

   ```bash
   streamlit run app.py
   ```

5. Untuk setup pertama, atur secret `INITIAL_ADMIN_SETUP_KEY` melalui Streamlit secrets
   (di Streamlit Community Cloud: **App settings → Secrets**). Gunakan nilai acak yang
   panjang, lalu buka aplikasi untuk membuat akun Admin dengan username `AdminNE` dan
   kata sandi pilihan Anda. Hapus secret setup setelah akun Admin berhasil dibuat.

6. Masuk sebagai Admin, lalu buka **Kelola Akun** untuk membuat akun `OwnerNE` dengan
   role Owner dan `OprNE` dengan role Petugas. Akun Petugas lama (`ryan`, `wilis`,
   `amel`, dan `tasya`) tersedia tanpa kata sandi sampai Admin mengaturnya di halaman
   tersebut.

Jika akses Admin hilang, atur sementara secret `ACCOUNT_RESET_SETUP_KEY` dengan nilai
acak panjang dan belum pernah dipakai. Pada halaman login, buka **Pemulihan akun**,
masukkan secret, lalu tentukan kata sandi baru untuk Admin, Petugas, dan Owner. Reset
ini mengganti semua akun, tidak menghapus produk atau transaksi, dan mengakhiri sesi
lama setelah halaman dimuat ulang. Setiap secret hanya dapat digunakan sekali. Hapus
secret dari pengaturan aplikasi segera setelah reset berhasil.

Database baru memuat transaksi contoh Agustus–Desember 2026. Data ini hanya untuk
demonstrasi; transaksi contoh terbaru ditambahkan satu kali saat inisialisasi dan tidak
menghapus transaksi yang sudah ada.

Untuk pengembangan lokal, secret dapat ditulis pada `.streamlit/secrets.toml`:

```toml
INITIAL_ADMIN_SETUP_KEY = "ganti-dengan-kunci-acak-yang-panjang"
```

Untuk memastikan aplikasi tidak kembali menampilkan layar setup jika database
lokal/Streamlit Cloud terinisialisasi ulang, tambahkan kredensial bootstrap:

```toml
INITIAL_ADMIN_USERNAME = "adminne"
INITIAL_ADMIN_PASSWORD = "kata-sandi-admin-minimal-8-karakter"
```

Bootstrap hanya dijalankan jika belum ada akun Admin. Setelah akun Admin
terbuat, sekret bootstrap sebaiknya dihapus agar kata sandi tidak tersimpan
sebagai konfigurasi deployment.

Jangan commit file secrets atau membagikan kata sandinya.

## Struktur utama

- `app.py` = aplikasi utama
- `database.py` = koneksi database, akun, role, dan hash kata sandi
- `penjualan_bbm.db` = database SQLite
- `requirements.txt` = dependency aplikasi

## Pengujian

Jalankan seluruh pengujian dengan:

```bash
python -m unittest discover -s tests -v
```

## Catatan

Aplikasi ini dibuat untuk kebutuhan manajemen operasional SPBU dengan data stok dan penjualan yang sederhana dan mudah dipantau.
