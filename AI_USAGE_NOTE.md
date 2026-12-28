# AI Usage Note

**M. Reno Hidayat** — Take-Home Assessment: AI Solution Engineer (28 Desember 2026)

## 1. Alat AI yang Dipakai

| Alat / Model | Peran | Batas & Verifikasi |
|---|---|---|
| **Claude (claude.ai)** | Menyusun prompt kerja, kerangka awal repo (`shared/db.py`, `shared/logsafe.py`, `run_tests.py`, `requirements.txt`, `pytest.ini`, README kerangka, test awal `shared/`, dan `AGENTS.md` yang kemudian dihapus dari HEAD sebelum push). | Fondasi awal direview lalu diuji ulang dengan `pytest` dan venv bersih. |
| **Gemini (via Google Antigravity)** | Mengimplementasikan vertical slice Option A, B, C, dan D (generator sintetis, SQLite, logika, FastAPI + HTML, CLI, test, bukti eksekusi), `.github/workflows/test.yml`, dokumen ini, `TECHNICAL_DECISION_NOTE.md`, serta verifikasi clone bersih + venv baru. | Kode dijaga minimal (`ponytail` mode `full`), tanpa dependency ML/frontend berlebih, dan diverifikasi dengan eksekusi nyata. |

## 2. Waktu Asli per Tahap (berdasarkan timestamp git & log sesi, WIB)

| Tahap | Rentang Waktu (28 Des 2026) | Durasi Terukur | Catatan |
|---|---|---|---|
| Fondasi awal (scaffold) | 15:51:54 – 16:01:11 | ~9 menit | Commit scaffold awal, setup `.venv`, `.gitignore` (`study/`) |
| Option A — Fraud & Risk | 16:01:11 – 16:03:40 | ~2,5 menit | Generator, ingestion, scoring, UI, test, evidence, merge |
| Option B — Regulatory & Doc | 16:03:40 – 16:05:23 | ~1,7 menit | 5 dokumen, extractor, BM25 RBAC, UI, test, evidence, merge |
| Option C — Agentic Workforce | 16:05:23 – 16:06:49 | ~1,4 menit | Data, parser nominal, ledger idempoten, UI, test, evidence, merge |
| Option D — Data Governance | 16:06:49 – 16:08:31 | ~1,7 menit | 4 sumber, klasifikasi tanpa raw PII, UI, test, evidence, merge |
| CI, README & verifikasi clone bersih | 16:08:31 – 16:10:19 | ~2 menit | Workflow CI, audit file tracked, smoke check 4 app HTTP 200 |
| Cleanup, push & dokumentasi akhir | 17:43:28 – 18:00 | ~17 menit | Hapus `AGENTS.md`/`.gitkeep`, UTF-8 bukti, buat repo, tulis note ini |

*Catatan jujur: angka di atas adalah waktu eksekusi implementasi & pengujian berbantuan agen AI (bukan klaim jam kerja manual murni). Waktu baca, pemahaman, latihan live defense (`study/DEFENSE-option-*.md`), dan review mandiri Reno dilakukan di luar rentang commit di atas.*

## 3. Kesalahan yang Ditemukan Saat Verifikasi & Diperbaiki

1. **Option A (`tx_velocity_24h`)**: inspeksi output `03_scores_queue.json` menemukan burst transaksi jatuh di hari ke-59 (1 jam di luar jendela 24 jam sebelum `as_of`). Diperbaiki ke hari ke-60 lalu bukti dibuat ulang.
2. **Option B (URL fragment `#`)**: test API menangkap `POL-RES-01#1.1` terpotong oleh HTTP client menjadi `404` karena `#` dianggap fragment URL. Diperbaiki di akar masalah menjadi `POL-RES-01:1.1`.
3. **Option D (skrip bukti FP & format bukti Option A)**: skrip bukti Option D awalnya memilih klaim `order_id_16d` alih-alih `email` pada `col_memo` (sehingga pelanggaran tetap 12); diperbaiki agar menargetkan `email` (12 → 10). File `option-a/evidence/05_pytest.txt` juga dibuat ulang dari pytest dalam encoding UTF-8.

## 4. Transparansi Riwayat Commit

Author/committer pada commit scaffold awal diubah dari `Claude <noreply@anthropic.com>` menjadi `M. Reno Hidayat <hidayatreno085@gmail.com>` (dengan timestamp asli dipertahankan) agar widget *Contributors* GitHub tidak menampilkan akun eksternal `claude`, **sementara kontribusi Claude tetap dicatat terbuka di dokumen ini dan di `README.md`**.

## 5. Hasil Verifikasi Akhir

- `python run_tests.py`: **51/51 test lulus** (`shared` 19, `option-a` 7, `option-b` 6, `option-c` 14, `option-d` 5).
- Tidak ada API key berbayar, secret, `.env`, database `.db`, maupun catatan lokal `study/` di repository.
