# Option C: Agentic Workforce Automation

**Status: belum dikerjakan.**

Tim operasi fiktif menerima request pembayaran invoice, akses sistem, cuti, dan peralatan.
Aksi konsekuensial tidak boleh terjadi dua kali atau tanpa approval.

## Minimum

- [ ] Intake + validasi
- [ ] Klasifikasi + ekstraksi terstruktur (deterministik, fallback jelas)
- [ ] Routing sesuai approval policy
- [ ] Minimal 1 integrasi tool mock yang benar-benar melakukan aksi
- [ ] State workflow di SQLite
- [ ] Exception handling: tool gagal, input malformed, approval tanpa wewenang
- [ ] Human approval sebelum setiap aksi konsekuensial + cek wewenang
- [ ] Idempotent: submit duplikat dan retry tidak mengulang aksi
- [ ] UI monitoring + audit trail
- [ ] Test normal dan negatif untuk semua jebakan
- [ ] Bukti eksekusi

## Jebakan

Tool gagal di tengah jalan; approver tidak berwenang; submit duplikat; request menyuruh skip
approval; nominal salah parse (`IDR 12.500.000` vs `Rp 4,750,000`).

## Cara menjalankan, keputusan desain, keterbatasan

Diisi saat opsi ini dikerjakan.
