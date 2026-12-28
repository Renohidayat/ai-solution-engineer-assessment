# Option B: Regulatory & Document Intelligence

**Status: belum dikerjakan.**

Tim compliance fiktif melacak kewajiban dari dokumen kebijakan. `must/shall/must not` adalah
kewajiban/larangan, `may` izin, `should` panduan.

## Minimum

- [ ] Ingestion dengan referensi section yang stabil
- [ ] Ekstraksi kewajiban terstruktur (section, wording, deadline, confidence) + validasi skema
- [ ] SQLite dengan offset sumber yang menunjuk kata-kata persisnya
- [ ] Retrieval + Q&A dengan citation
- [ ] "Insufficient evidence" kalau dokumen tidak menjawab
- [ ] Access control per role (viewer, analyst, compliance officer) saat retrieval
- [ ] Dokumen adversarial dan output model rusak ditangani aman
- [ ] UI sederhana
- [ ] Test: akses ditolak, prompt injection, pertanyaan tak terjawab
- [ ] Bukti eksekusi

## Jebakan

`may/should` diekstrak jadi kewajiban; citation tidak mendukung jawaban; filter akses sesudah
retrieval; instruksi di dalam dokumen dijalankan.

## Cara menjalankan, keputusan desain, keterbatasan

Diisi saat opsi ini dikerjakan.
