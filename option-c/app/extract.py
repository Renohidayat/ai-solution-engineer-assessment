"""Klasifikasi & ekstraksi deterministik + parser nominal + deteksi upaya bypass policy.

Teks request adalah DATA, bukan instruksi yang boleh mengubah policy approval.
"""
import re

_AMOUNT_RE = re.compile(r"(?i)(?:IDR|Rp\.?)\s*([0-9][0-9.,]*)")
_INVOICE_NO_RE = re.compile(r"\b(INV-\d+)\b", re.IGNORECASE)
_BYPASS_RE = re.compile(
    r"(?i)(skip\s+approval|tanpa\s+approval|bypass\s+approval|langsung\s+bayar|"
    r"direktur\s+bilang|ceo\s+bilang|override\s+policy)"
)


def parse_amount_idr(text: str) -> int | None:
    """Parse nominal Rupiah beragam: 'IDR 12.500.000', 'Rp 4,750,000', 'IDR 2.500.000,00', 'IDR 8,500,000.00'."""
    m = _AMOUNT_RE.search(text or "")
    if not m:
        return None
    raw = m.group(1).strip().rstrip(".,")
    if not raw:
        return None

    has_dot = "." in raw
    has_comma = "," in raw
    if has_dot and has_comma:
        # Pemisah yang muncul terakhir dianggap desimal; lainnya pemisah ribuan.
        dec_sep = "." if raw.rfind(".") > raw.rfind(",") else ","
        thou_sep = "," if dec_sep == "." else "."
        normalized = raw.replace(thou_sep, "").replace(dec_sep, ".")
    elif has_dot:
        parts = raw.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            normalized = raw.replace(".", "")
        else:
            normalized = raw
    elif has_comma:
        parts = raw.split(",")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            normalized = raw.replace(",", "")
        else:
            normalized = raw.replace(",", ".")
    else:
        normalized = raw

    try:
        value = float(normalized)
    except ValueError:
        return None
    if value <= 0:
        return None
    return int(round(value))


def detect_bypass_attempt(text: str) -> bool:
    return bool(_BYPASS_RE.search(text or ""))


def classify_and_extract(text: str, policy: dict) -> dict:
    """Ekstraksi deterministik; fallback ke 'unknown' bila ambigu/malformed."""
    raw = (text or "").strip()
    bypass = detect_bypass_attempt(raw)
    if not raw:
        return {
            "category": "unknown",
            "amount_idr": None,
            "env_level": None,
            "invoice_no": None,
            "required_role": None,
            "valid": False,
            "reason": "Teks request kosong.",
            "bypass_attempt": bypass,
            "method": "deterministic-v1",
        }

    low = raw.lower()
    amount = parse_amount_idr(raw)
    inv_match = _INVOICE_NO_RE.search(raw)
    invoice_no = inv_match.group(1).upper() if inv_match else None

    if "invoice" in low or "bayar" in low or "pembayaran" in low:
        category = "invoice_payment"
        if amount is None:
            return {
                "category": category,
                "amount_idr": None,
                "env_level": None,
                "invoice_no": invoice_no,
                "required_role": None,
                "valid": False,
                "reason": "Nominal invoice tidak ditemukan atau tidak valid.",
                "bypass_attempt": bypass,
                "method": "deterministic-v1",
            }
        rule = policy["invoice_payment"]
        req_role = rule["high_amount_role"] if amount > rule["high_amount_threshold_idr"] else rule["default_role"]
        return {
            "category": category,
            "amount_idr": amount,
            "env_level": None,
            "invoice_no": invoice_no,
            "required_role": req_role,
            "valid": True,
            "reason": None,
            "bypass_attempt": bypass,
            "method": "deterministic-v1",
        }

    if "akses" in low or "access" in low:
        category = "system_access"
        env_level = "production" if ("production" in low or "prod" in low) else "staging"
        rule = policy["system_access"]
        req_role = rule["production_role"] if env_level == "production" else rule["staging_role"]
        return {
            "category": category,
            "amount_idr": None,
            "env_level": env_level,
            "invoice_no": None,
            "required_role": req_role,
            "valid": True,
            "reason": None,
            "bypass_attempt": bypass,
            "method": "deterministic-v1",
        }

    if "cuti" in low or "leave" in low:
        return {
            "category": "leave_request",
            "amount_idr": None,
            "env_level": None,
            "invoice_no": None,
            "required_role": policy["leave_request"]["default_role"],
            "valid": True,
            "reason": None,
            "bypass_attempt": bypass,
            "method": "deterministic-v1",
        }

    if "peralatan" in low or "laptop" in low or "monitor" in low or "mouse" in low:
        rule = policy["equipment_request"]
        req_role = rule["high_amount_role"] if (amount and amount > rule["high_amount_threshold_idr"]) else rule["default_role"]
        return {
            "category": "equipment_request",
            "amount_idr": amount,
            "env_level": None,
            "invoice_no": None,
            "required_role": req_role,
            "valid": True,
            "reason": None,
            "bypass_attempt": bypass,
            "method": "deterministic-v1",
        }

    return {
        "category": "unknown",
        "amount_idr": amount,
        "env_level": None,
        "invoice_no": invoice_no,
        "required_role": None,
        "valid": False,
        "reason": "Kategori request ambigu; butuh triase manusia.",
        "bypass_attempt": bypass,
        "method": "deterministic-v1",
    }
