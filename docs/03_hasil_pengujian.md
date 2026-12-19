# 03 Hasil Pengujian

Dokumen lengkap: [03_hasil_pengujian.pdf](03_hasil_pengujian.pdf)

## Ringkasan

Pengujian dilakukan pada 19 Desember 2026 dengan Windows, Python 3.14.7,
Pytest 9.2.0, dan database SQLite.

- 20 pengujian utama berhasil.
- 2 subtes berhasil.
- Waktu pengujian: 87,79 detik.
- Pengujian mencakup akun, hak akses, pembatalan, database, dan data simulasi.

## Skenario black-box

Dokumen lengkap memuat 21 skenario pengujian, dari B01 sampai B21:

| Kelompok | Contoh skenario |
|---|---|
| Autentikasi | Login benar/salah, ganti password, login dengan password baru |
| Hak akses | Menu Admin, Petugas, Owner, serta penolakan akses server |
| Transaksi | Mencatat penjualan, menolak jumlah melebihi stok |
| Pembatalan | Menolak alasan kosong dan mengajukan pembatalan dengan alasan |
| Dashboard | Konsistensi KPI, CSV, filter periode, periode kosong |
| Deployment | Instalasi bersih, data simulasi, dan URL aplikasi live |

## Hasil pengujian otomatis

| Berkas tes | Pengujian | Hasil |
|---|---:|---|
| `test_account_roles.py` | 6 | Lulus |
| `test_cancellations.py` | 5 | Lulus |
| `test_database_seeds.py` | 1 | Lulus |
| `test_role_access.py` | 8 | Lulus |
| **Total** | **20** | **Lulus** |

Perintah pengujian:

```powershell
python -m pip install -r requirements.txt pytest
python -m pytest tests/ -v
```

## Pengujian URL live

- URL: https://pbbmk4.streamlit.app
- Tanggal uji: 18 Desember 2026
- Hasil: halaman login, dashboard, dan menu sesuai peran berhasil ditampilkan.
