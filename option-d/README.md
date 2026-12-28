# Option D: Data Governance & Privacy Intelligence

**Status: belum dikerjakan.**

Enterprise fiktif perlu tahu di mana data pribadi/sensitifnya berada.
Klasifikasi adalah klaim dengan tingkat keyakinan, bukan pernyataan bahwa sumber "compliant".

## Minimum

- [ ] Registrasi sumber data
- [ ] Discovery metadata + profiling
- [ ] Klasifikasi PII dengan confidence (nama kolom + pola nilai + konteks)
- [ ] Klasifikasi sensitivitas (public / internal / confidential / restricted)
- [ ] Evaluasi policy dasar
- [ ] Findings persisten tanpa nilai sensitif mentah
- [ ] UI review + remediasi
- [ ] Audit trail keputusan review
- [ ] Test: false positive 16 digit, metadata hilang, kolom ambigu, tidak ada kebocoran nilai
- [ ] Bukti eksekusi

## Jebakan

Free-text ambigu; 16 digit belum tentu NIK; metadata hilang tidak boleh crash; kolom bernama
tidak informatif tetap harus terdeteksi dari isi; nilai sensitif bocor ke log.

## Cara menjalankan, keputusan desain, keterbatasan

Diisi saat opsi ini dikerjakan.
