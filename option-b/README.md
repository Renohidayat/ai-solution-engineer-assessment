# Option B: Regulatory & Document Intelligence

**Status: selesai (minimum vertical slice).**

Tim compliance fiktif melacak kewajiban dari dokumen kebijakan. `must/shall/must not` adalah
kewajiban/larangan, `may` izin, `should` panduan (izin dan panduan bukan kewajiban).

## Minimum

- [x] Ingestion dengan referensi section yang stabil (`DOC-ID:clause`)
- [x] Ekstraksi kewajiban terstruktur (section, wording, deadline, confidence) + validasi skema
- [x] SQLite dengan offset sumber (`char_start:char_end`) yang menunjuk kata-kata persisnya
- [x] Retrieval BM25 + Q&A dengan citation (tanpa vector DB)
- [x] `"insufficient_evidence"` kalau dokumen tidak menjawab
- [x] Access control per role (`viewer`, `analyst`, `compliance_officer`) di SQL **sebelum** retrieval
- [x] Dokumen adversarial (prompt injection) dan output model rusak ditangani aman
- [x] UI sederhana (browse kewajiban, teks sumber, tanya per role)
- [x] Test: akses ditolak, prompt injection, pertanyaan tak terjawab, fallback LLM rusak
- [x] Bukti eksekusi di [`evidence/`](evidence/)

## Cara menjalankan

```bash
python option-b/cli.py generate
python option-b/cli.py ingest
python option-b/cli.py obligations --role viewer
python option-b/cli.py ask --role viewer --q "ESCROW-VAULT-77 audit key rotation"
python option-b/cli.py section --role viewer --ref POL-RES-01:1.1
python -m uvicorn app.main:app --app-dir option-b
```

Test:

```bash
python -m pytest option-b/tests -v
```

## Keputusan desain

- **Separator `doc_id:clause` bukan `#`**: karakter `#` dianggap fragment URL oleh browser dan HTTP client sehingga link detail & endpoint `/api/sections/...` bisa terpotong.
- **Access control di SQL**: query `WHERE access_level IN (?, ...)` dijalankan sebelum BM25, sebelum pembuatan citation, dan sebelum LLM/user melihat teks apa pun.
- **Zero-vector-DB BM25 stdlib**: ringan, deterministik, cukup untuk korpus kebijakan kecil; setiap citation memverifikasi `raw_text[char_start:char_end] == quote`.
- **Prompt injection sebagai DATA**: pola instruksi mencurigakan dideteksi (`injection_flagged = 1`), tidak dieksekusi, tidak mengubah role, dan tidak dimasukkan ke kalimat jawaban.
- **Fallback output LLM**: `parse_llm_or_fallback` dan `ask_question(..., llm_raw_output=...)` memvalidasi JSON/skema/citation dan jatuh kembali ke regex/ekstraktif deterministik saat output rusak.

## Keterbatasan

- Role disimulasikan lewat parameter `role` (belum ada autentikasi/SSO nyata).
- Regex modal/deadline belum menangani kalimat majemuk lintas baris atau seluruh sinonim hukum bahasa Indonesia/Inggris.
- Deteksi prompt injection berbasis regex hanyalah jaring pengaman; batas keamanan utama adalah teks dokumen tidak pernah diumpankan sebagai instruksi sistem maupun dipakai untuk mengubah hak akses.

## Bukti eksekusi

- [`evidence/01_generate.json`](evidence/01_generate.json) — 5 dokumen sintetis
- [`evidence/02_ingest.json`](evidence/02_ingest.json) — ringkasan ingestion dan jumlah section yang ditandai injection
- [`evidence/03_obligations_viewer.json`](evidence/03_obligations_viewer.json) — kewajiban khusus `public` untuk `viewer`
- [`evidence/04_ask_viewer_restricted.json`](evidence/04_ask_viewer_restricted.json) — `viewer` menanyakan isi `restricted` → `insufficient_evidence` tanpa bocor
- [`evidence/05_section_access_denied.json`](evidence/05_section_access_denied.json) — akses langsung section `restricted` ditolak (exit 2 / HTTP 403)
- [`evidence/06_prompt_injection.json`](evidence/06_prompt_injection.json) — prompt injection dinetralkan dengan peringatan
- [`evidence/07_ask_officer_answered.json`](evidence/07_ask_officer_answered.json) — `compliance_officer` berhasil mendapat jawaban + citation eksak
- [`evidence/08_insufficient_evidence.json`](evidence/08_insufficient_evidence.json) — pertanyaan di luar korpus → `insufficient_evidence`
- [`evidence/09_pytest.txt`](evidence/09_pytest.txt) — hasil pytest
