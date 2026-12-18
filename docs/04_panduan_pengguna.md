# 04 Panduan Pengguna

## 1. Sebelum mulai

Sistem Pengelolaan BBM Nusa Energy adalah aplikasi web untuk mencatat penjualan BBM,
memantau stok, mengelola pembelian pasokan, membatalkan transaksi dengan alasan,
serta menyajikan laporan dan dasbor keputusan.

Aplikasi live:

- https://pbbmk4.streamlit.app

Semua data yang digunakan pada aplikasi adalah data simulasi.

### Akun demo

| Peran | Nama pengguna | Kata sandi | Tugas utama |
|---|---|---|---|
| Petugas | `oprne` | Gunakan kata sandi demo kelompok | Mencatat penjualan dan mengajukan pembatalan |
| Admin | `adminne` | Gunakan kata sandi demo kelompok | Mengelola stok, produk, akun, dan pembatalan |
| Owner | `ownerne` | Gunakan kata sandi demo kelompok | Membaca dasbor dan laporan |

Kata sandi demo harus ditentukan oleh kelompok dan jangan menggunakan kata sandi
pribadi. Gunakan kata sandi minimal 8 karakter.

### Struktur menu

| Peran | Menu yang tersedia |
|---|---|
| Petugas | Dashboard, Data Stok BBM, Transaksi Penjualan, Riwayat Transaksi, Riwayat Pembelian Stok |
| Admin | Dashboard, Data Stok BBM, Riwayat Transaksi, Permohonan Pembatalan, Pengisian Ulang Stok, Laporan Penjualan dan Keuntungan, Kelola Produk, Kelola Akun |
| Owner | Dashboard, Laporan Penjualan dan Keuntungan |

## 2. Masuk, ganti sandi, dan keluar

1. Buka aplikasi melalui URL live atau jalankan aplikasi lokal dengan
   `streamlit run app.py`.
2. Isi nama pengguna dan kata sandi, lalu klik **Masuk**.
3. Untuk mengganti kata sandi, buka menu atau halaman penggantian kata sandi.
4. Isi kata sandi lama, kata sandi baru, dan ulangi kata sandi baru.
5. Kata sandi baru minimal 8 karakter.
6. Klik **Simpan Sandi Baru**.
7. Klik **Keluar** setelah selesai menggunakan aplikasi.

Jika nama pengguna atau kata sandi salah, aplikasi akan menampilkan pesan bahwa
akun dan kata sandi tidak sesuai. Sandi lama yang sudah diganti tidak akan diterima.

## 3. Panduan pengguna Petugas

### 3.1 Melihat dashboard dan stok

1. Masuk menggunakan akun Petugas.
2. Buka **Dashboard** untuk melihat ringkasan operasional.
3. Buka **Data Stok BBM** untuk melihat produk, stok, kategori, dan status stok.

Petugas dapat melihat nama produk dan jumlah stok, tetapi tidak dapat mengubah
harga modal atau mengelola produk.

### 3.2 Mencatat transaksi penjualan

1. Buka **Transaksi Penjualan**.
2. Pilih produk BBM.
3. Periksa harga satuan dan stok tersedia.
4. Masukkan jumlah beli dalam liter.
5. Untuk BBM bersubsidi, isi 4 angka terakhir plat nomor bila diminta.
6. Periksa total harga dan sisa stok.
7. Klik **Proses Transaksi**.

Transaksi akan mengurangi stok dan menambahkan transaksi ke riwayat penjualan.
Jumlah pembelian tidak boleh nol atau melebihi stok tersedia.

### 3.3 Mengajukan pembatalan

1. Buka **Riwayat Transaksi**.
2. Pilih transaksi yang akan diajukan pembatalannya.
3. Isi alasan pembatalan secara jelas.
4. Klik **Ajukan pembatalan**.

Petugas tidak dapat menyetujui atau menolak permohonan pembatalan. Permohonan
harus diproses oleh Admin.

### 3.4 Riwayat pembelian stok

Buka **Riwayat Pembelian Stok** untuk melihat daftar pembelian pasokan BBM
yang pernah dicatat oleh Admin.

## 4. Panduan pengguna Admin

### 4.1 Memantau dashboard dan riwayat

Admin dapat membuka dashboard, melihat data stok, membaca riwayat transaksi,
serta melihat laporan penjualan dan keuntungan.

### 4.2 Mengisi ulang stok

1. Buka **Pengisian Ulang Stok**.
2. Pilih produk BBM.
3. Masukkan jumlah liter yang dibeli.
4. Periksa harga dan total pembelian.
5. Simpan pembelian pasokan.

Pengisian stok menambah stok produk yang dipilih.

### 4.3 Mengelola produk

1. Buka **Kelola Produk**.
2. Periksa daftar produk yang tersedia.
3. Ubah harga jual atau harga modal sesuai kebutuhan.
4. Tambahkan produk baru bila diperlukan.

Perubahan produk dan harga harus dilakukan oleh Admin.

### 4.4 Meninjau pembatalan

1. Buka **Permohonan Pembatalan**.
2. Pilih permohonan yang berstatus menunggu.
3. Periksa transaksi, pengaju, alasan, dan waktu pengajuan.
4. Klik **Setujui** atau **Tolak**.
5. Isi alasan keputusan bila diperlukan.

Admin tidak dapat memutuskan permohonan pembatalan yang diajukannya sendiri.
Transaksi yang dibatalkan tidak dihitung sebagai penjualan aktif dan stok dikembalikan
setelah permohonan disetujui.

### 4.5 Mengelola akun

1. Buka **Kelola Akun**.
2. Tambahkan akun dengan role Petugas, Admin, atau Owner.
3. Isi nama pengguna dan kata sandi awal.
4. Ubah role atau kata sandi akun yang sudah ada bila diperlukan.

Admin tidak dapat menghapus atau menurunkan satu-satunya akun Admin.

Admin tidak dapat mencatat transaksi penjualan karena transaksi lapangan
dilakukan oleh Petugas.

## 5. Panduan pengguna Owner

1. Masuk menggunakan akun Owner.
2. Buka **Dashboard**.
3. Pilih periode dashboard.
4. Pilih kategori produk bila ingin menyaring laporan.
5. Periksa KPI omzet, laba, volume penjualan, jumlah transaksi, dan kondisi stok.
6. Bandingkan KPI periode dengan periode pembanding yang setara.
7. Periksa daftar produk terlaris dan komposisi penjualan.
8. Unduh CSV bila diperlukan.

Dashboard Owner bersifat baca-saja untuk data bisnis. Owner tidak dapat mencatat
penjualan, mengisi ulang stok, mengubah produk, atau mengelola akun.

Contoh tindak lanjut:

- Jika produk berstatus habis atau menipis, cek stok fisik dan siapkan pengisian
  ulang melalui Admin.
- Jika omzet naik atau turun dibanding periode sebelumnya, periksa faktor produk,
  kategori, dan volume penjualan sebelum mengambil keputusan pembelian.

## 6. Pesan yang mungkin muncul

| Pesan | Arti | Tindakan |
|---|---|---|
| Username atau kata sandi tidak sesuai | Akun atau kata sandi salah | Periksa kembali data login |
| Kata sandi lama tidak sesuai | Kata sandi lama salah | Ketik ulang kata sandi lama |
| Kata sandi dan konfirmasi tidak sama | Dua isian kata sandi baru berbeda | Ketik ulang keduanya |
| Kata sandi minimal 8 karakter | Kata sandi baru terlalu pendek | Gunakan kata sandi minimal 8 karakter |
| Jumlah beli harus lebih dari 0 liter | Tidak ada jumlah penjualan | Masukkan jumlah lebih besar dari nol |
| Jumlah beli melebihi stok | Penjualan melebihi stok tersedia | Kurangi jumlah atau isi ulang stok |
| Plat nomor tidak sesuai | 4 angka terakhir plat tidak sesuai aturan subsidi | Periksa nomor plat dan tanggal transaksi |
| Alasan pembatalan wajib diisi | Pembatalan diajukan tanpa alasan | Tulis alasan yang dapat diperiksa |
| Tidak ada data pada periode | Tidak ada transaksi pada rentang yang dipilih | Pilih periode atau kategori lain |
| Pembanding tidak tersedia | Periode sebelumnya tidak memiliki data setara | Baca nilai periode tanpa persentase perubahan |

## 7. Bukti panduan pengguna

Masukkan tangkapan layar ke folder `docs/screenshot/` dengan nama file yang jelas,
misalnya `01-halaman-login.png`, `05-transaksi-petugas.png`, dan
`10-dashboard-owner.png`.

Kemudian masukkan setiap gambar ke bagian yang sesuai menggunakan format:

```md
![Halaman login](screenshot/01-halaman-login.png)
```
