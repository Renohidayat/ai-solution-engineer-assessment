"""Logging yang menyamarkan data sensitif sebelum ditulis.

Ini jaring pengaman, bukan jaminan: regex tidak mengenali nama orang, alamat,
atau format yang tidak terduga. Aturan utamanya tetap: jangan masukkan nilai
sensitif ke pesan log. Kalau ragu, pola di sini sengaja menyamarkan berlebihan
(mis. nominal tanpa pemisah dengan 10 digit atau lebih ikut tersamar).
"""
import logging
import re

# Urutan penting: pola yang lebih spesifik dijalankan lebih dulu.
_PATTERNS = [
    # password=..., OPENAI_API_KEY=..., Authorization: Bearer ...
    (
        re.compile(
            r"""(?i)([\w-]*(?:api[_-]?key|token|password|passwd|secret|authorization)[\w-]*)"""
            r"""["']?\s*[=:]\s*["']?(?:Bearer\s+)?[^\s"',}]+"""
        ),
        r"\1=[REDACTED]",
    ),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[EMAIL]"),
    # nomor HP Indonesia: 08xx, 628xx, +62 8xx, boleh pakai spasi atau strip
    (re.compile(r"(?<![\w-])(?:\+?62[ -]?8|08)(?:[ -]?\d){7,11}(?!\d)"), "[PHONE]"),
    # 16 digit berkelompok: 0000 0000 0000 0000
    (re.compile(r"(?<!\d)\d{4}(?:[ -]\d{4}){3}(?!\d)"), "[NUMBER]"),
    # deretan 10 digit atau lebih: NIK, kartu, rekening
    (re.compile(r"\d{10,}"), "[NUMBER]"),
]


def mask(value) -> str:
    """Kembalikan teks dengan pola sensitif sudah diganti."""
    text = str(value)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class SafeFormatter(logging.Formatter):
    """Menyamarkan hasil akhir, jadi argumen log dan traceback ikut tercakup."""

    def format(self, record):
        return mask(super().format(record))


def get_logger(name: str, stream=None) -> logging.Logger:
    """Logger dengan masking. stream=None berarti stderr."""
    logger = logging.getLogger(name)
    if not logger.handlers:  # supaya baris log tidak tercetak dobel
        handler = logging.StreamHandler(stream)
        handler.setFormatter(SafeFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False  # jangan diteruskan ke handler lain yang tidak menyamarkan
    return logger
