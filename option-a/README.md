# Option A: Fraud & Risk Intelligence

**Status: selesai (minimum vertical slice).**

Perusahaan dompet digital fiktif. Tim risk kecil mereview sekitar 20 kasus per hari.
Skor adalah **prioritas review manusia, bukan bukti fraud**.

## Minimum

- [x] Ingestion + validasi, record invalid dikarantina dengan alasan
- [x] SQLite, ingestion ulang tidak double counting
- [x] Minimal 5 fitur point-in-time terdokumentasi (hanya data sebelum as-of)
- [x] Skor rule-based 0–100 + reason codes + method version, deterministik
- [x] Satu metode alternatif (`robust-zscore-v1`) dibandingkan dengan rule, tanpa klaim akurasi
- [x] API: antrean review + detail pelanggan dengan bukti
- [x] UI sederhana (HTML server-rendered)
- [x] Test: duplikat, identifier hilang, temporal leakage, pelanggan tidak dikenal, device keluarga
- [x] Bukti eksekusi + pernyataan apa yang bisa/tidak bisa diklaim di [`evidence/`](evidence/)

## Cara menjalankan

Semua perintah dijalankan dari root repo:

```bash
python option-a/cli.py generate
python option-a/cli.py ingest
python option-a/cli.py score --limit 20
python option-a/cli.py score --customer-id CUST-0019
python -m uvicorn app.main:app --app-dir option-a
```

Test:

```bash
python -m pytest option-a/tests -v
```

## 5 Fitur Point-in-Time (`ts < as_of`)

| Fitur | Definisi | Bobot `rule-v1` |
|---|---|---|
| `tx_velocity_24h` | Jumlah transaksi dalam 24 jam sebelum `as_of` | >=5: +25, >=3: +12 |
| `amount_spike_ratio` | Nominal transaksi terbesar 7 hari terakhir dibagi rata-rata historis (`< as_of - 7d`) | >=4.0: +25, >=2.5: +12 |
| `failed_login_ratio_7d` | Rasio login `fail` dalam 7 hari terakhir | >=0.5 (min 2 fail): +20, >=0.25 (min 1 fail): +10 |
| `shared_device_excess` | Akun lain di device yang sama dikurangi toleransi keluarga (2 akun lain bila hanya IP `ID` dan fail < 3) | >=3: +20, >=1: +10 |
| `foreign_or_large_cashout_7d` | Jumlah login non-`ID` + transaksi `cashout >= Rp 1.000.000` dalam 7 hari terakhir | >=1: +10 |

## Keputusan desain

- **Rule-based + robust z-score murni stdlib**: tanpa dependency ML berat (`scikit-learn`/`pandas`) agar mudah diaudit, deterministik, dan cepat dijalankan saat live defense.
- **Karantina transparan**: baris duplikat, identifier rusak, timestamp invalid, nominal <= 0, dan FK tak dikenal masuk tabel `quarantine` dengan alasan eksplisit; re-ingest menghapus/mengisi ulang tabel karantina dan memakai `INSERT OR IGNORE` sehingga tidak double counting.
- **Anti-leakage**: seluruh query fitur memakai `ts < as_of`. `legacy_blocked` dan `reviewed_outcomes` tidak pernah dibaca saat menghitung skor (hanya ditampilkan sebagai konteks terpisah).
- **Pelanggan tidak dikenal**: API mengembalikan HTTP 404, CLI keluar dengan exit code 2, dan fungsi Python melempar `CustomerNotFoundError` (bukan skor 0).

## Keterbatasan

- Toleransi device keluarga masih heuristik (`FAMILY_DEVICE_TOLERANCE = 2` akun lain); rumah tangga besar bisa memicu peringatan bila belum ada atribut verifikasi.
- Tidak bisa mengklaim akurasi, precision, atau recall karena `legacy_blocked` berisik (bukan ground truth) dan `reviewed_outcomes.csv` hanya 36 sampel pasca-periode.
- Belum ada autentikasi operator pada UI/API.
- Data 100% sintetis (`seed=42`).

## Bukti eksekusi

- [`evidence/01_generate.json`](evidence/01_generate.json) — ringkasan generator deterministik
- [`evidence/02_ingest.json`](evidence/02_ingest.json) — hasil ingestion dan karantina
- [`evidence/03_scores_queue.json`](evidence/03_scores_queue.json) — antrean top-20 + perbandingan `rule-v1` vs `robust-zscore-v1`
- [`evidence/04_family_device_detail.json`](evidence/04_family_device_detail.json) — bukti device keluarga (`CUST-0019`) ditoleransi
- [`evidence/05_pytest.txt`](evidence/05_pytest.txt) — hasil pytest
- [`evidence/CLAIMS.md`](evidence/CLAIMS.md) — apa yang bisa dan tidak bisa diklaim oleh skor
