# Option D: Data Governance & Privacy Intelligence

**Status: selesai (minimum vertical slice).**

Enterprise fiktif perlu tahu di mana data pribadi/sensitifnya berada.
Klasifikasi adalah **klaim dengan tingkat keyakinan**, bukan pernyataan bahwa sumber `"compliant"`.

## Minimum

- [x] Registrasi sumber data (`data/registry.json` + `POST /api/sources`)
- [x] Discovery metadata + profiling (`match_count`, `null_rate`, `distinct_count`)
- [x] Klasifikasi PII dengan confidence (nama kolom + pola nilai + konteks)
- [x] Klasifikasi sensitivitas (`public` / `internal` / `confidential` / `restricted`)
- [x] Deteksi kombinasi quasi-identifier (`birth_date + home_city`)
- [x] Evaluasi policy dasar (`POL-ACCESS-RESTRICTED`, `POL-PII-OPEN-LOGS`, `POL-MISSING-METADATA`, `POL-FREETEXT-LEAK`)
- [x] Findings persisten **tanpa nilai sensitif mentah** (hanya pola abstrak ter-mask)
- [x] UI review (`CONFIRMED`, `FALSE_POSITIVE`, `REMEDIATION_ASSIGNED`) + audit trail keputusan
- [x] Test: false positive 16 digit, metadata hilang, kolom ambigu/tak informatif, tidak ada kebocoran nilai ke findings/API/UI/log
- [x] Bukti eksekusi di [`evidence/`](evidence/)

## Cara menjalankan

```bash
python option-d/cli.py generate
python option-d/cli.py scan
python option-d/cli.py overview
python -m uvicorn app.main:app --app-dir option-d
```

Test:

```bash
python -m pytest option-d/tests -v
```

## Keputusan desain

- **Nomor order 16 digit bukan NIK**: `is_plausible_nik` memvalidasi kode provinsi Indonesia, komponen tanggal `DDMMYY` (termasuk +40 perempuan), dan nomor urut `!= 0000`, lalu menggabungkannya dengan bobot konteks kolom/domain (`orders` memberi penalti pada klaim `nik`).
- **Tanpa nilai mentah**: `_mask_shape` hanya mengembalikan pola statis (mis. `<local>***@***.<tld>`, `<PP>****-DDMMYY-****`), bukan potongan data asli. Logger juga tidak pernah menerima nilai sel.
- **Metadata hilang aman**: `owner` dan `description` bernilai `None` tidak menyebabkan crash, justru memicu pelanggaran `POL-MISSING-METADATA` bila sumber memuat klaim sensitif.
- **Re-scan menjaga keputusan review**: status `FALSE_POSITIVE` dan `assigned_action` tidak tertimpa saat scan ulang, dan pelanggaran untuk temuan `FALSE_POSITIVE` tidak diterbitkan kembali.

## Keterbatasan

- Validasi struktur NIK belum mengecek tabel resmi BPS kode kabupaten/kecamatan lengkap maupun tanggal kabisat penuh.
- Deteksi `full_name` masih mengandalkan petunjuk nama kolom agar tidak menimbulkan false positive besar pada kolom teks umum.
- Belum ada autentikasi reviewer pada UI/API.
- Data 100% sintetis (`seed=42`).

## Bukti eksekusi

- [`evidence/01_generate.json`](evidence/01_generate.json) — 4 sumber sintetis (CRM, HR, Orders, App Logs)
- [`evidence/02_scan_and_logs.json`](evidence/02_scan_and_logs.json) — ringkasan scan dan verifikasi log bersih tanpa nilai sensitif
- [`evidence/03_overview.json`](evidence/03_overview.json) — findings ter-mask & policy violations
- [`evidence/04_false_positive_review.json`](evidence/04_false_positive_review.json) — penanganan false positive + audit trail
- [`evidence/05_pytest.txt`](evidence/05_pytest.txt) — hasil pytest
