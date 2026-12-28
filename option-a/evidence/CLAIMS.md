# Pernyataan Klaim Skor — Option A

## Yang BISA diklaim
1. Skor `rule-v1` (0–100) mengurutkan antrean prioritas review manusia secara deterministik dari 5 fitur perilaku **sebelum waktu `as_of`**.
2. Setiap skor dilengkapi `reason_codes` dan bukti transaksi/login mentah (ID & timestamp `< as_of`) yang bisa diperiksa reviewer.
3. Device bersama domestik hingga 3 akun (1 akun + 2 akun lain) tanpa IP asing/fail tinggi ditandai `FAMILY_SHARED_TOLERATED` dan tidak menambah skor risiko.
4. Perbandingan `rule-v1` vs `robust-zscore-v1` mengukur **kesepakatan urutan prioritas** (overlap top-20, Jaccard, Spearman rho) untuk menemukan kasus yang perlu perhatian tambahan.
5. Re-ingest file CSV yang sama tidak menyebabkan double counting, dan baris rusak dikarantina dengan alasan.

## Yang TIDAK BISA diklaim
1. Skor tinggi **bukan bukti fraud** dan tidak boleh dipakai memblokir pelanggan otomatis tanpa review manusia.
2. Tidak ada klaim akurasi, precision, recall, atau AUC: `legacy_blocked` bukan ground truth, dan `reviewed_outcomes.csv` hanya 36 sampel bertanggal sesudah periode data.
3. Skor rendah bukan jaminan pelanggan bebas risiko (bisa berupa pola baru di luar 5 fitur atau pelanggan tanpa histori cukup).
4. Data 100% sintetis (`seed=42`); hasil tidak merepresentasikan distribusi transaksi produksi.
