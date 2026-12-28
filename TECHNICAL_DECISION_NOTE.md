# Technical Decision Note

**M. Reno Hidayat** — Take-Home Assessment: AI Solution Engineer
Tanggal: 28 Desember 2026 | Repo: `Renohidayat/ai-solution-engineer-assessment`

---

## 1. Ringkasan & Arsitektur

Repo ini berisi empat vertical slice mandiri (Option A–D) dalam satu repository. Prinsip utamanya adalah **empat slice end-to-end yang sederhana, bisa dijalankan, bisa diuji, dan mudah dijelaskan saat live defense** — bukan satu platform besar yang rapuh.

```text
generator sintetis (seed tetap)
        |
        v
  option-x/data/ --> validasi + ingestion --> SQLite (shared/db.py) --> logika opsi --> FastAPI + HTML
                              |                                              |
                              v                                              v
                     karantina / audit                              option-x/evidence/
```

Struktur:
- `shared/`: hanya dua helper lintas-opsi — `db.py` (koneksi SQLite dengan `commit`/`rollback`/`close` dan `PRAGMA foreign_keys = ON`) dan `logsafe.py` (masking regex untuk email, HP ID, 16 digit, secret/token).
- `option-a/` s.d. `option-d/`: masing-masing memiliki `app/`, `tests/`, `data/`, `evidence/`, `cli.py`, `conftest.py`, dan `README.md`. Tidak saling meng-import.
- `run_tests.py`: menjalankan `pytest` dalam proses terpisah per folder karena setiap opsi memakai nama package `app`.

---

## 2. Keputusan Lintas-Opsi

| Keputusan | Pilihan | Alasan | Alternatif yang ditinggalkan |
|---|---|---|---|
| Bahasa & runtime | Python 3.12 | Satu bahasa untuk generator, pipeline, scoring, API, dan test | Multi-service / Node + Python |
| Web & UI | FastAPI tipis + Jinja2 HTML server-rendered | Tanpa build frontend, cukup untuk demo dan inspeksi tabel/bukti | React/Vite/SPA |
| Penyimpanan | SQLite lokal (via `shared/db.py`) | Nol setup server eksternal, transaksi ACID, mudah di-reset | PostgreSQL, Redis, vector DB |
| ML / Retrieval | Stdlib Python (`math`, `statistics`, `re`, BM25 manual) | Deterministik, ringan, nol dependency berat, transparan baris demi baris | `pandas`, `scikit-learn`, embedding DB |
| LLM | Opsional dengan fallback deterministik | Semua opsi harus jalan 100% tanpa API key berbayar dan aman terhadap output rusak | Ketergantungan API berbayar |
| Data | 100% sintetis, seed tetap (`seed=42`) | Dapat direproduksi, tanpa data asli/sensitif | Dataset publik nyata |
| Gaya kode | Minimalis (`ponytail` mode `full`) | Sedikit abstraksi, mudah dibaca, di-debug, dan diubah saat live defense | Framework/abstraksi dini |

---

## 3. Keputusan Desain, Trade-Off, dan Klaim per Opsi

### Option A — Fraud & Risk Intelligence (`option-a/`)
**Tujuan:** mengurutkan antrean review manusia (±20 kasus/hari) pada waktu `as_of`.

- **Ingestion & karantina (`app/db.py`)**: menormalisasi ID (`" cust-0005 "`, `"CUST_0006"` → `"CUST-0005"`, `"CUST-0006"`), mem-parse minimal 2 format timestamp (`ISO` dan `DD/MM/YYYY HH:MM`), dan menyimpan baris cacat (ID kosong/invalid, timestamp rusak, nominal ≤ 0, FK tidak dikenal, duplikat CSV) ke tabel `quarantine` dengan alasan. Re-ingest menggunakan `INSERT OR IGNORE` dan mengisi ulang `quarantine` sehingga tidak terjadi double counting.
- **Anti temporal leakage (`app/scoring.py`)**: semua query transaksi/login menggunakan `WHERE ts < ?` (`as_of_iso`). Baseline rata-rata historis `amount_spike_ratio` hanya mengambil event `< as_of - 7 hari`. Kolom `legacy_blocked` dan tabel `reviewed_outcomes` tidak pernah dibaca saat menghitung fitur maupun skor.
- **5 fitur point-in-time & bobot `rule-v1` (0–100)**: `tx_velocity_24h` (+25/+12), `amount_spike_ratio` (+25/+12), `failed_login_ratio_7d` (+20/+10, butuh min 1–2 fail), `shared_device_excess` (+20/+10), `foreign_or_large_cashout_7d` (+10).
- **Jebakan device keluarga**: jika akun lain di device sama ≤ `FAMILY_DEVICE_TOLERANCE` (2, artinya total ≤ 3 akun domestik) tanpa IP asing atau ≥ 3 login gagal, `shared_device_excess = 0` dan sistem memberi tag `FAMILY_SHARED_TOLERATED` (+0 poin).
- **Pembanding tanpa klaim akurasi**: `robust-zscore-v1` memakai log-transform + median/MAD (fallback ke `pstdev`) pada sisi kanan (`max(0, z)`) dari 5 fitur yang sama, dibandingkan lewat overlap top-20 (`18/20`), Jaccard (`0.818`), dan Spearman ρ (`0.489`).
- **Pelanggan tidak dikenal**: melempar `CustomerNotFoundError` (HTTP `404`, CLI exit `2`), tidak pernah mengembalikan skor `0` diam-diam.
- **Klaim vs non-klaim** ([`option-a/evidence/CLAIMS.md`](option-a/evidence/CLAIMS.md)): skor hanya prioritas review manusia, **bukan bukti fraud**; akurasi/precision/recall **tidak diklaim** karena `legacy_blocked` bukan ground truth dan `reviewed_outcomes.csv` hanya 36 sampel pasca-periode.

### Option B — Regulatory & Document Intelligence (`option-b/`)
**Tujuan:** melacak kewajiban/larangan kebijakan dan menjawab pertanyaan berbasis citation yang terverifikasi.

- **Referensi section stabil `doc_id:clause` (`app/db.py`)**: dipilih `:` bukan `#` karena karakter `#` diperlakukan sebagai URL fragment oleh browser dan HTTP client sehingga link UI dan endpoint `/api/sections/...` sempat terpotong (404) pada pengujian awal.
- **Ekstraksi terstruktur dengan regex**: `must not`/`shall not` → `prohibition` (0.95), `must`/`shall` → `obligation` (0.90). `may` (izin) dan `should` (panduan) sengaja tidak dimasukkan ke tabel `obligations` dan ditolak oleh `validate_obligation_record`. Parser deadline menangani `no later than YYYY-MM-DD`, `by DD Month YYYY`, `within N days/hours`, `every N days/months`, dan `dalam N hari kerja`.
- **Verifikasi offset sumber**: setiap kewajiban dan citation menyimpan `char_start:char_end` dan diverifikasi `raw_text[char_start:char_end] == wording`.
- **Access control sebelum retrieval (`app/qa.py`)**: role (`viewer`, `analyst`, `compliance_officer`) diterjemahkan ke `WHERE access_level IN (...)` di SQL **sebelum** BM25, sebelum pembuatan citation, dan sebelum data mencapai model/user. Pencarian `viewer` terhadap istilah `restricted` mengembalikan `insufficient_evidence` (menghindari oracle leak); akses langsung `/api/sections/POL-RES-01:1.1?role=viewer` mengembalikan HTTP `403`.
- **Prompt injection & fallback LLM rusak**: pola instruksi mencurigakan ditandai `injection_flagged = 1`, dilewati saat ekstraksi dan pemilihan kalimat jawaban, serta disertai `injection_warning`. Teks dokumen tidak pernah dijalankan atau mengubah `role`. Output LLM yang rusak/mengarang citation (`parse_llm_or_fallback`, `ask_question(..., llm_raw_output=...)`) otomatis jatuh kembali ke ekstraksi regex / jawaban ekstraktif.

### Option C — Agentic Workforce Automation (`option-c/`)
**Tujuan:** memproses request operasional tanpa aksi ganda dan tanpa melewati approval manusia.

- **Batas "agent" vs deterministik**: `app/extract.py` hanya mengusulkan klasifikasi dan ekstraksi (`category`, `amount_idr`, `env_level`, `invoice_no`, `bypass_attempt`). Request kosong atau ambigu otomatis jatuh ke `NEEDS_REVIEW`. Seluruh routing policy, cek wewenang, transisi state, dan eksekusi tool di `app/workflow.py` bersifat deterministik.
- **Parser nominal (`parse_amount_idr`)**: jika `.` dan `,` sama-sama muncul, pemisah paling kanan dianggap desimal; jika hanya satu jenis dan diikuti tepat 3 digit di akhir atau muncul > 1 kali, dianggap pemisah ribuan (`IDR 12.500.000`, `Rp 4,750,000`, `IDR 2.500.000,00`, `IDR 8,500,000.00` semuanya terbaca akurat).
- **Anti bypass policy**: frasa `"direktur bilang skip approval"` / `"tanpa approval"` menandai `bypass_attempt = 1` dan dicatat sebagai `BYPASS_ATTEMPT_IGNORED` di `audit_trail`, tetapi `required_role` tetap diambil dari `data/policy.json`.
- **Approval manusia eksplisit**: status harus `PENDING_APPROVAL`, approver wajib memiliki `role == required_role`, dan self-approval dilarang (`403`, dicatat `APPROVAL_DENIED`).
- **State machine & idempotency dua lapis**:
  1. `requests.idempotency_key` (`UNIQUE`) mengabaikan submit duplikat (`REQ-001`).
  2. `tool_ledger.idempotency_key` (`PRIMARY KEY`) melindungi eksekusi eksternal (`erp_payment`, `access_mgmt`, `hr_leave`, `procurement`). Pada `timeout_after_commit`, baris ledger sudah ter-commit walau caller menerima `TimeoutError` (`FAILED_RETRYABLE`). Saat retry, `_run_mock_tool` membaca ledger terlebih dahulu dan mengembalikan `external_ref` yang sama (`deduplicated = True`) sehingga tidak pernah terjadi aksi ganda.

### Option D — Data Governance & Privacy Intelligence (`option-d/`)
**Tujuan:** menemukan kemungkinan data sensitif di berbagai sumber tanpa menyimpan nilai mentah.

- **Formula confidence 3 sinyal (`app/scanner.py`)**: `clamp(name_w + val_w + ctx_w, 0, 1)` dengan `name_w` (0–0.25), `val_w` (0–0.55; untuk kolom free-text `0.45 + 0.10 * ratio` agar 1+ kebocoran di log tetap tertangkap), dan `ctx_w` (0–0.20 atau penalti konteks `-0.30`/`-0.35`). Klaim diterbitkan jika `match_count > 0` dan `confidence >= 0.40`.
- **Pembeda 16 digit NIK vs nomor order**: `is_plausible_nik` memvalidasi kode provinsi Indonesia (`11`–`96`), tanggal `DDMMYY` (termasuk `+40` perempuan), dan nomor urut `!= 0000`. Nomor order `990000000000xxxx` gagal validasi dan terkena penalti domain `orders`, sehingga diklasifikasikan `order_id_16d` (`internal`), bukan `nik` (`restricted`).
- **Kolom tak informatif & quasi-identifier**: `col_x` (`name_w = 0.0`) dan free-text (`notes`, `col_memo`, `payload_blob`) tetap terdeteksi dari pola isi. Kehadiran bersama `birth_date` + `home_city` pada sumber yang sama menghasilkan klaim `quasi_identifier_combo` (`confidential`, `0.70`).
- **Tanpa nilai mentah**: tabel `findings` hanya menyimpan statistik agregat (`match_count`, `row_count`, `null_rate`, `distinct_count`) dan pola statis (`_mask_shape`). Diverifikasi oleh test terhadap DB, API JSON, HTML, dan `caplog` (0 kebocoran).
- **Policy & review persisten**: metadata `owner`/`description = None` tidak menyebabkan crash dan memicu `POL-MISSING-METADATA` bila ada klaim sensitif. Re-scan mempertahankan status `FALSE_POSITIVE` dan `assigned_action` (bukti: 12 → 10 pelanggaran setelah `SRC-ORDERS.col_memo` `email` ditandai `FALSE_POSITIVE`).
- **Disclaimer**: seluruh hasil adalah **klaim klasifikasi**, bukan pernyataan bahwa sumber `"compliant"`.

---

## 4. Keterbatasan & Jalur ke Produksi

- **Autentikasi & otorisasi**: role pada Option B dan approver pada Option C masih disimulasikan lewat parameter/dropdown. Produksi memerlukan SSO/OIDC, RBAC berbasis identitas terverifikasi, dan tanda tangan audit non-repudiation.
- **Database & konkurensi**: SQLite memadai untuk demo satu proses, namun produksi membutuhkan PostgreSQL dengan row-level lock / transactional outbox untuk concurrency dan multi-writer.
- **Kalibrasi & evaluasi**: pada Option A, model statistik/ML terkalibrasi baru layak diklaim performanya setelah tersedia label historis yang memadai, bebas bias seleksi, dan bertanggal konsisten (point-in-time).
- **Deteksi berbasis aturan/regex**: regex modal/deadline (Option B), keyword routing (Option C), validasi NIK lengkap kode BPS/kabisat & nama orang tanpa petunjuk kolom (Option D), serta masking `shared/logsafe.py` masih terbatas. Untuk produksi diperlukan NLP/classifier tervalidasi di balik guardrail skema dan human review.
- **Operasional**: tambahkan rate limiting, secrets manager, structured logging terpusat, dan monitoring SLA.

---

## 5. Pengujian & Verifikasi

- Seluruh suite lulus lewat `python run_tests.py`: **51/51 test** (`shared` 19, `option-a` 7, `option-b` 6, `option-c` 14, `option-d` 5).
- Verifikasi clone bersih + venv baru (Python 3.12.10, Windows): `pip install -r requirements.txt` sukses, `run_tests.py` 51/51 lulus, dan keempat aplikasi `uvicorn` mengembalikan HTTP `200` pada `GET /`.
- Bukti eksekusi autentik tersimpan langsung dari output CLI/pytest di masing-masing folder `option-{a,b,c,d}/evidence/`.
