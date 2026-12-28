"""Semua nilai di bawah ini karangan."""
import io

import pytest

from shared.logsafe import get_logger, mask


@pytest.mark.parametrize(
    "raw, secret",
    [
        ("email budi.santoso@contoh.co.id gagal", "budi.santoso"),
        ("hubungi 081234567890", "81234567890"),
        ("hubungi +62 812-3456-7890", "3456"),
        ("NIK 0000010101900001 ditolak", "0000010101900001"),
        ("kartu 4111 1111 1111 1111", "1111"),
        ("password=rahasia123", "rahasia123"),
        ("OPENAI_API_KEY=sk-palsu123", "sk-palsu123"),
        ("Authorization: Bearer abc.def.ghi", "abc.def.ghi"),
        ("{'token': 'xyz789'}", "xyz789"),
    ],
)
def test_nilai_sensitif_disamarkan(raw, secret):
    assert secret not in mask(raw)


@pytest.mark.parametrize(
    "text",
    [
        "as-of 2026-12-28 08:00:00",
        "CUST-0001 skor 87",
        "nominal IDR 12.500.000",
    ],
)
def test_data_operasional_tetap_terbaca(text):
    assert mask(text) == text


def test_keterbatasan_nama_orang_tidak_terdeteksi():
    assert mask("pelanggan Budi Santoso") == "pelanggan Budi Santoso"


def test_argumen_log_dan_traceback_ikut_disamarkan():
    stream = io.StringIO()
    log = get_logger("test.traceback", stream)
    log.info("request dari %s", "andi@contoh.id")
    try:
        raise ValueError("email tidak valid: siti@contoh.id")
    except ValueError:
        log.exception("proses gagal")
    output = stream.getvalue()
    assert "andi@contoh.id" not in output
    assert "siti@contoh.id" not in output
    assert "ValueError" in output  # tetap berguna untuk debugging


def test_logger_dipanggil_dua_kali_tidak_mencetak_dobel():
    stream = io.StringIO()
    get_logger("test.dobel", stream)
    get_logger("test.dobel", stream).info("sekali")
    assert stream.getvalue().count("sekali") == 1
