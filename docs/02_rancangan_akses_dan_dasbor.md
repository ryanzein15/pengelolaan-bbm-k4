# 02 Rancangan Akses dan Dasbor

Dokumen lengkap: [02_rancangan_akses_dan_dasbor.pdf](02_rancangan_akses_dan_dasbor.pdf)

## Ringkasan

Aplikasi Nusa Energy membagi pengguna ke dalam tiga peran:

| Peran | Tanggung jawab |
|---|---|
| Petugas | Melakukan transaksi penjualan, melihat stok, dan mengajukan pembatalan |
| Admin | Mengelola stok, produk, harga, akun, dan menyetujui pembatalan |
| Owner | Membaca dashboard, laporan penjualan, dan estimasi keuntungan |

## Matriks akses

| Fitur | Admin | Petugas | Owner |
|---|---:|---:|---:|
| Dashboard dan melihat stok | Ya | Ya | Ya |
| Transaksi penjualan | Tidak | Ya | Tidak |
| Mengajukan pembatalan | Tidak | Ya | Tidak |
| Menyetujui pembatalan | Ya | Tidak | Tidak |
| Pengisian ulang stok | Ya | Tidak | Tidak |
| Melihat laporan penjualan | Ya | Tidak | Ya |
| Mengelola produk dan harga | Ya | Tidak | Tidak |
| Mengelola akun dan role | Ya | Tidak | Tidak |

## Pertanyaan dasbor

1. **Pembaca dan keputusan:** Owner memantau penjualan dan keuntungan, sedangkan Admin mengendalikan operasional dan persediaan.
2. **Definisi KPI:** Omzet, estimasi laba kotor, volume terjual, jumlah transaksi, dan status stok dihitung dari data `sales` dan `products`.
3. **Periode:** Pengguna memilih tanggal dan kategori, lalu aplikasi membandingkannya dengan periode setara sebelumnya.
4. **Tindak lanjut:** Jika omzet berubah atau stok menipis, Admin melakukan pemeriksaan stok; Owner mengevaluasi kebutuhan persediaan pada periode berikutnya.

## KPI utama

- Omzet = total `sales.total` untuk transaksi aktif pada periode terpilih.
- Estimasi laba kotor = `(harga jual - harga modal) × jumlah liter`.
- Volume terjual = jumlah liter pada transaksi aktif.
- Jumlah transaksi = banyaknya transaksi aktif pada periode terpilih.
- Produk perlu restok = stok kurang dari atau sama dengan 100 liter.
- Stok habis = stok kurang dari atau sama dengan 0 liter.

## Pembanding periode

Dashboard membandingkan periode terpilih dengan periode sebelumnya yang memiliki jumlah hari setara. KPI stok tetap menunjukkan kondisi persediaan saat ini. Transaksi dibatalkan tidak dihitung sebagai penjualan aktif.
