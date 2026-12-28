# Option C: Agentic Workforce Automation

**Status: selesai (minimum vertical slice).**

Tim operasi fiktif menerima request pembayaran invoice, akses sistem, cuti, dan peralatan.
Aksi konsekuensial tidak boleh terjadi dua kali dan tidak boleh tanpa approval manusia berwenang.

## Minimum

- [x] Intake + validasi
- [x] Klasifikasi + ekstraksi terstruktur (deterministik, fallback `NEEDS_REVIEW` untuk input ambigu/malformed)
- [x] Routing sesuai approval policy tertulis (`data/policy.json`)
- [x] 4 integrasi tool mock berbasis `tool_ledger` (`erp_payment`, `access_mgmt`, `hr_leave`, `procurement`)
- [x] State workflow persisten di SQLite + audit trail lengkap
- [x] Exception handling: tool gagal (`fail_before_commit` / `timeout_after_commit`), input malformed, approval tanpa wewenang
- [x] Human approval sebelum setiap aksi konsekuensial + cek wewenang & larangan self-approval
- [x] Idempotent: submit duplikat dan retry sesudah timeout tidak mengulang aksi
- [x] UI monitoring + audit trail
- [x] Test normal dan negatif untuk semua jebakan
- [x] Bukti eksekusi di [`evidence/`](evidence/)

## Cara menjalankan

```bash
python option-c/cli.py generate
python option-c/cli.py seed
python option-c/cli.py status
python -m uvicorn app.main:app --app-dir option-c
```

Test:

```bash
python -m pytest option-c/tests -v
```

## Keputusan desain

- **Klasifikasi deterministik, bukan LLM otonom**: "agent" tidak diberi wewenang mengeksekusi aksi atau mengubah policy; seluruh alur memakai state machine di SQLite (`NEEDS_REVIEW`, `PENDING_APPROVAL`, `APPROVED`, `FAILED_RETRYABLE`, `COMPLETED`, `REJECTED`).
- **Idempotency dua lapis**: `requests.idempotency_key` (`UNIQUE`) mencegah submit duplikat, sementara `tool_ledger.idempotency_key` (`PRIMARY KEY`) memastikan retry sesudah `timeout_after_commit` tidak pernah menjalankan aksi kedua.
- **Anti bypass**: frasa seperti "direktur bilang skip approval" ditandai `bypass_attempt = 1`, dicatat di `audit_trail`, dan tetap membutuhkan approval role yang sah.
- **Parser nominal eksplisit**: `parse_amount_idr` mengenali pemisah ribuan/desimal Indonesia (`IDR 12.500.000`, `IDR 2.500.000,00`) maupun internasional (`Rp 4,750,000`, `IDR 8,500,000.00`).

## Keterbatasan

- Klasifikasi berbasis kata kunci; kalimat di luar pola otomatis jatuh ke `NEEDS_REVIEW` untuk triase manusia.
- Actor/approver dipilih dari dropdown/parameter tanpa autentikasi SSO nyata.
- Tool eksternal disimulasikan lewat tabel SQLite `tool_ledger` di DB yang sama.

## Bukti eksekusi

- [`evidence/01_generate.json`](evidence/01_generate.json) — data sintetis (karyawan, policy, 20 request)
- [`evidence/02_seed.json`](evidence/02_seed.json) — 19 request dibuat, 1 duplikat (`REQ-001`) diabaikan
- [`evidence/03_timeout_retry.json`](evidence/03_timeout_retry.json) — urutan approve → unauthorized ditolak → timeout sesudah commit → retry deduplicated dari ledger (jumlah baris `tool_ledger` tetap 1)
- [`evidence/04_pytest.txt`](evidence/04_pytest.txt) — hasil pytest
