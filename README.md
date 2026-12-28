# Take-home Assessment: AI Solution Engineer

M. Reno Hidayat

Empat vertical slice dalam satu repo. Semua data 100% sintetis (seed tetap), semua berjalan tanpa API key berbayar, dan seluruh test suite hijau.

**Status saat ini: keempat opsi (A, B, C, D) selesai sebagai minimum vertical slice dan telah di-merge ke `main`.**

## Empat slice

| Folder | Topik | Pertanyaan yang dijawab | Status | Test |
|---|---|---|---|---|
| [`option-a/`](option-a/README.md) | Fraud & Risk Intelligence | Pelanggan mana yang direview duluan, dan kenapa? | Selesai | 7 passed |
| [`option-b/`](option-b/README.md) | Regulatory & Document Intelligence | Kewajiban apa yang ada, dan di kalimat mana? | Selesai | 6 passed |
| [`option-c/`](option-c/README.md) | Agentic Workforce Automation | Bagaimana request diproses tanpa aksi dobel atau tanpa approval? | Selesai | 14 passed |
| [`option-d/`](option-d/README.md) | Data Governance & Privacy | Di mana data sensitif, dan apa yang harus diperbaiki? | Selesai | 5 passed |
| `shared/` | Helper SQLite & masking log | Dipakai bersama oleh keempat opsi | Selesai | 19 passed |

## Setup

Butuh Python 3 (diuji dengan Python 3.12.10 di Windows).

```bash
python -m venv .venv
source .venv/bin/activate          # Linux/macOS
# .venv\Scripts\Activate.ps1       # Windows PowerShell
pip install -r requirements.txt
```

## Test

```bash
python run_tests.py                      # semua folder (1 proses pytest per opsi)
python -m pytest option-a/tests -v       # satu opsi saja
```

Pakai `run_tests.py`, bukan `pytest` polos. Tiap opsi punya package bernama `app`, jadi masing-masing harus dites dalam proses terpisah.

## Menjalankan tiap opsi

Semua perintah dijalankan dari root repo.

### Option A — Fraud & Risk
```bash
python option-a/cli.py generate
python option-a/cli.py ingest
python option-a/cli.py score --limit 20
python -m uvicorn app.main:app --app-dir option-a
```

### Option B — Regulatory & Document
```bash
python option-b/cli.py generate
python option-b/cli.py ingest
python option-b/cli.py obligations --role viewer
python option-b/cli.py ask --role viewer --q "ESCROW-VAULT-77 audit key rotation"
python -m uvicorn app.main:app --app-dir option-b
```

### Option C — Agentic Workforce
```bash
python option-c/cli.py generate
python option-c/cli.py seed
python option-c/cli.py status
python -m uvicorn app.main:app --app-dir option-c
```

### Option D — Data Governance & Privacy
```bash
python option-d/cli.py generate
python option-d/cli.py scan
python option-d/cli.py overview
python -m uvicorn app.main:app --app-dir option-d
```

## Arsitektur

```
generator sintetis (seed tetap)
        |
        v
  option-x/data/  -->  ingestion + validasi  -->  SQLite (shared/db.py)  -->  logika opsi  -->  FastAPI + HTML
                              |                                                   |
                              v                                                   v
                     karantina / audit                                    option-x/evidence/
```

```
shared/                helper SQLite (commit/rollback/close) & logging masking regex
option-a/              Fraud & Risk (point-in-time rule-v1 vs robust-zscore-v1)
option-b/              Regulatory & Document (offset eksak, BM25, RBAC sebelum retrieval)
option-c/              Agentic Workforce (state machine, approval policy, tool_ledger idempoten)
option-d/              Data Governance & Privacy (profil PII tanpa nilai mentah, policy check)
run_tests.py           menjalankan pytest terpisah per folder
.github/workflows/     CI GitHub Actions untuk python run_tests.py
```

Tiap opsi berdiri sendiri dan tidak saling import; yang dipakai bersama hanya `shared/`.

## Keterbatasan

- Ini slice minimum untuk assessment, bukan sistem siap produksi.
- Data 100% sintetis: hasil tidak membuktikan performa pada data nyata.
- Option A tidak mengklaim akurasi/precision/recall (`legacy_blocked` bukan ground truth; `reviewed_outcomes.csv` hanya 36 sampel pasca-periode).
- Option B dan C mensimulasikan role/approver lewat parameter atau dropdown; belum ada autentikasi/SSO nyata.
- Masking log di `shared/logsafe.py` berbasis regex: hanya jaring pengaman (tidak mendeteksi nama orang/alamat dan tidak memfilter log library seperti uvicorn).
- SQLite dipakai untuk satu mesin, tidak ditujukan untuk banyak penulis bersamaan.

## Dokumen Wajib

- [`TECHNICAL_DECISION_NOTE.md`](TECHNICAL_DECISION_NOTE.md) — ringkasan arsitektur, keputusan desain, trade-off, dan keterbatasan (≤ 6 halaman).
- [`AI_USAGE_NOTE.md`](AI_USAGE_NOTE.md) — disclosure resmi penggunaan AI beserta waktu asli per tahap (≤ 1 halaman).

## Penggunaan AI

- Ringkasan lengkap dan waktu asli per tahap tersedia di [`AI_USAGE_NOTE.md`](AI_USAGE_NOTE.md).
- **Claude (claude.ai)**: menyusun struktur fondasi awal repo (`shared/`, `run_tests.py`, `requirements.txt`, README kerangka, test awal `shared/`, dan prompt kerja; `AGENTS.md` sudah dihapus dari `main`).
- **Gemini (via Google Antigravity)**: mengimplementasikan vertical slice Option A, B, C, dan D beserta generator sintetis, test pytest, bukti eksekusi, CI workflow, dokumen keputusan teknis, dan verifikasi akhir dengan prinsip kode minimal (`ponytail` mode `full`).
- Seluruh output AI diverifikasi dengan menjalankan test suite dan CLI aktual di repositori ini; catatan belajar defense lokal disimpan di `study/` (tidak di-commit).
