# Take-home Assessment: AI Solution Engineer

M. Reno Hidayat

Empat vertical slice kecil dalam satu repo. Semua data sintetis, semua berjalan tanpa API key.

**Status saat ini: baru fondasi. Belum ada opsi yang diimplementasikan.**

## Empat slice

| Folder | Topik | Pertanyaan yang dijawab | Status |
|---|---|---|---|
| [`option-a/`](option-a/README.md) | Fraud & Risk Intelligence | Pelanggan mana yang direview duluan, dan kenapa? | Belum dikerjakan |
| [`option-b/`](option-b/README.md) | Regulatory & Document Intelligence | Kewajiban apa yang ada, dan di kalimat mana? | Belum dikerjakan |
| [`option-c/`](option-c/README.md) | Agentic Workforce Automation | Bagaimana request diproses tanpa aksi dobel atau tanpa approval? | Belum dikerjakan |
| [`option-d/`](option-d/README.md) | Data Governance & Privacy | Di mana data sensitif, dan apa yang harus diperbaiki? | Belum dikerjakan |

## Setup

Butuh Python 3 (diuji hanya dengan 3.13).

```bash
python -m venv .venv
source .venv/bin/activate          # Linux/macOS
# .venv\Scripts\Activate.ps1       # Windows PowerShell
pip install -r requirements.txt
```

## Test

```bash
python run_tests.py                      # semua folder
python -m pytest option-a/tests -v       # satu opsi saja
```

Pakai `run_tests.py`, bukan `pytest` polos. Tiap opsi punya package bernama `app`,
jadi masing-masing harus dites dalam proses terpisah. `pytest` polos hanya menjalankan `shared/`.

## Menjalankan aplikasi

Belum ada aplikasi. Perintah tiap opsi akan ditulis di README opsi masing-masing.

## Arsitektur (rencana untuk tiap opsi)

```
generator sintetis (seed tetap)
        |
        v
  option-x/data/  -->  ingestion + validasi  -->  SQLite  -->  logika opsi  -->  FastAPI + HTML
                              |                                     |
                              v                                     v
                     record ditolak + alasan                 option-x/evidence/
```

```
shared/          koneksi SQLite dan logging yang menyamarkan data sensitif
option-x/app/    kode opsi
option-x/tests/  test normal dan negatif
option-x/data/   data sintetis
option-x/evidence/  bukti eksekusi
run_tests.py     menjalankan semua test
AGENTS.md        aturan kerja repo
```

## Keterbatasan

- Ini slice minimum untuk assessment, bukan sistem siap produksi.
- Data sintetis: hasil di sini tidak membuktikan perilaku pada data nyata.
- Belum ada autentikasi. Role pada opsi yang membutuhkannya akan disimulasikan.
- Masking log berbasis regex: tidak mengenali nama orang, alamat, atau format tak terduga.
- Masking log hanya berlaku untuk logger dari `shared.logsafe`, bukan log library (mis. uvicorn).
- SQLite dipakai untuk satu mesin, tidak diuji untuk banyak penulis bersamaan.

## Penggunaan AI

- Fondasi repo (struktur, dokumen, `shared/`, test awal) dibuat oleh Claude (claude.ai)
  dari brief yang ditulis Reno.
- Bagian ini diperbarui setiap tahap, termasuk alat AI lain yang dipakai.
