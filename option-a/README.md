# Option A: Fraud & Risk Intelligence

**Status: belum dikerjakan.**

Perusahaan dompet digital fiktif. Tim risk kecil mereview sekitar 20 kasus per hari.
Skor adalah **prioritas review manusia, bukan bukti fraud**.

## Minimum

- [ ] Ingestion + validasi, record invalid dikarantina dengan alasan
- [ ] SQLite, ingestion ulang tidak double counting
- [ ] Minimal 5 fitur point-in-time terdokumentasi (hanya data sebelum as-of)
- [ ] Skor rule-based 0–100 + reason codes + method version, deterministik
- [ ] Satu metode alternatif dibandingkan dengan rule, tanpa klaim akurasi
- [ ] API: antrean review + detail pelanggan dengan bukti
- [ ] UI sederhana
- [ ] Test: duplikat, identifier hilang, temporal leakage, pelanggan tidak dikenal
- [ ] Bukti eksekusi + pernyataan apa yang bisa/tidak bisa diklaim

## Jebakan

`legacy_blocked` dipakai sebagai kebenaran; fitur bocor dari masa depan; device keluarga
dianggap fraud; pelanggan tidak dikenal diberi skor 0 diam-diam.

## Cara menjalankan, keputusan desain, keterbatasan

Diisi saat opsi ini dikerjakan.
