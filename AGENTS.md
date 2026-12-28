# AGENTS.md: aturan kerja repo ini

Dibaca oleh asisten AI dan manusia yang mengubah repo ini.

## Konteks

Take-home assessment AI Solution Engineer milik M. Reno Hidayat (fresh graduate S1 Informatika).
Empat vertical slice dalam satu repo. Deadline **Kamis, 31 Des 2026, 07.00 WIB**.
Ada live defense: Reno harus bisa demo, debug, dan mengubah kode ini sendiri.
Peran asisten: senior engineer yang membimbing. Kode harus sederhana dan dipahami,
bukan canggih tapi rapuh.

## Aturan

1. Python saja. FastAPI tipis + SQLite + halaman HTML server-rendered. Tanpa build frontend.
   `pandas` / `scikit-learn` hanya bila perlu.
2. Data 100% sintetis dari generator deterministik (seed tetap). Tidak ada data asli.
3. Tidak ada API key berbayar. LLM opsional, wajib punya fallback mock/deterministik.
4. Empat slice minimum yang jalan mengalahkan satu yang polished. Jangan bangun platform,
   jangan tambah fitur di luar minimum.
5. Tiap opsi: validasi input, failure handling eksplisit, test normal dan negatif (pytest),
   bukti eksekusi berupa output file dan hasil test.
6. Keamanan: secrets tidak di kode, data sensitif tidak masuk log, akses dicek sebelum data keluar.

## Konvensi kode

- Semua perintah dijalankan dari root repo.
- Tiap opsi berdiri sendiri: `option-x/app/`, `tests/`, `data/`, `evidence/`.
  Opsi tidak boleh saling import. Yang dipakai bersama hanya `shared/`.
- CLI tiap opsi: `option-x/cli.py`, yang menambahkan root repo ke `sys.path` agar `shared` terbaca.
- Buka database lewat `shared.db.connect`. Query selalu pakai parameter `?`, tidak pernah f-string.
- Log lewat `shared.logsafe.get_logger`. Masking hanya jaring pengaman: jangan log nilai sensitif.
- Data sensitif tidak dikirim lewat query string URL (uvicorn mencatat URL di access log).
- Jangan menambah dependency tanpa alasan yang bisa dijelaskan.

## Konvensi commit

Format: `tipe(scope): ringkasan`

- tipe: `feat`, `test`, `docs`, `fix`, `chore`
- scope: `option-a`, `option-b`, `option-c`, `option-d`, `shared`
- contoh: `feat(option-a): ingestion dengan karantina`, `fix(option-c): retry tidak mengulang pembayaran`
- pengecualian: commit awal `chore: scaffold assessment repository` tanpa scope.

## Definisi "selesai" per opsi

- [ ] Semua item minimum di README opsi tercentang
- [ ] `python run_tests.py` menunjukkan LULUS untuk opsi itu, termasuk test negatif
- [ ] Bukti eksekusi ada di `option-x/evidence/` (output aplikasi dan hasil test)
- [ ] README opsi terisi: cara menjalankan, keputusan desain, keterbatasan
- [ ] Sudah di-commit
- [ ] Reno bisa menjelaskan ulang bagian itu dengan kata-katanya sendiri

## Ritme kerja

Setelah setiap tahap: jalankan test, tunjukkan hasilnya, commit, jelaskan ke Reno sampai ia
bisa mengulang, lalu tanya sebelum lanjut.

## Kejujuran

- Jangan menulis klaim yang tidak didukung test atau bukti.
- Jangan menyunting bukti eksekusi dengan tangan.
- Penggunaan AI wajib didisclose di README utama.
