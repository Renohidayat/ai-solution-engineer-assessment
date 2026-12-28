"""Fitur point-in-time, skor rule-based, dan pembanding unsupervised.

Skor adalah PRIORITAS REVIEW MANUSIA, bukan bukti fraud.
`legacy_blocked` dan `reviewed_outcomes` tidak pernah dibaca saat menghitung skor.
"""
import math
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

from shared.db import connect

from .db import normalize_id, parse_ts

METHOD_VERSION = "rule-v1"
ALT_METHOD_VERSION = "robust-zscore-v1"
FEATURE_NAMES = (
    "tx_velocity_24h",
    "amount_spike_ratio",
    "failed_login_ratio_7d",
    "shared_device_excess",
    "foreign_or_large_cashout_7d",
)
# ponytail: batas toleransi keluarga 2 akun lain (total <= 3 akun domestik);
# jika data produksi punya rumah tangga lebih besar, ganti dengan atribut verifikasi KK/alamat.
FAMILY_DEVICE_TOLERANCE = 2


class CustomerNotFoundError(LookupError):
    """Pelanggan tidak ditemukan; tidak boleh diam-diam diberi skor 0."""


class InvalidInputError(ValueError):
    """Input as_of atau metode tidak valid."""


def _require_as_of(as_of: str) -> tuple[str, datetime]:
    canonical = parse_ts(as_of)
    if not canonical:
        raise InvalidInputError(f"Format as_of tidak valid: {as_of}")
    dt = datetime.strptime(canonical, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return canonical, dt


def compute_features_all(db_path: Path, as_of: str) -> tuple[str, dict[str, dict]]:
    """Hitung 5 fitur point-in-time untuk semua pelanggan (hanya data ts < as_of)."""
    as_of_iso, as_of_dt = _require_as_of(as_of)
    w24 = (as_of_dt - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    w7d = (as_of_dt - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")

    with connect(db_path) as conn:
        cust_rows = conn.execute(
            "SELECT customer_id, created_at, segment, legacy_blocked FROM customers ORDER BY customer_id"
        ).fetchall()
        tx_rows = conn.execute(
            "SELECT tx_id, customer_id, device_id, ts, amount_idr, channel, status FROM transactions WHERE ts < ?",
            (as_of_iso,),
        ).fetchall()
        login_rows = conn.execute(
            "SELECT event_id, customer_id, device_id, ts, ip_country, status FROM logins WHERE ts < ?",
            (as_of_iso,),
        ).fetchall()

    # Kelompokkan per pelanggan & per device (hanya event < as_of)
    tx_by_cust: dict[str, list] = {r["customer_id"]: [] for r in cust_rows}
    login_by_cust: dict[str, list] = {r["customer_id"]: [] for r in cust_rows}
    dev_users: dict[str, set[str]] = {}
    dev_foreign: dict[str, int] = {}
    dev_fails: dict[str, int] = {}

    for t in tx_rows:
        tx_by_cust[t["customer_id"]].append(t)
        dev_users.setdefault(t["device_id"], set()).add(t["customer_id"])
    for lg in login_rows:
        login_by_cust[lg["customer_id"]].append(lg)
        dev_users.setdefault(lg["device_id"], set()).add(lg["customer_id"])
        if lg["ip_country"] != "ID":
            dev_foreign[lg["device_id"]] = dev_foreign.get(lg["device_id"], 0) + 1
        if lg["status"] == "fail":
            dev_fails[lg["device_id"]] = dev_fails.get(lg["device_id"], 0) + 1

    # Median historis global untuk fallback pelanggan tanpa riwayat >= 7 hari
    hist_amts = [t["amount_idr"] for t in tx_rows if t["ts"] < w7d]
    cohort_median = float(statistics.median(hist_amts)) if hist_amts else 200_000.0

    results: dict[str, dict] = {}
    for row in cust_rows:
        cid = row["customer_id"]
        ctxs = tx_by_cust[cid]
        clgs = login_by_cust[cid]

        # Fitur 1: transaksi dalam 24 jam terakhir sebelum as_of
        tx_24h = [t for t in ctxs if t["ts"] >= w24]
        tx_velocity_24h = len(tx_24h)

        # Fitur 2: lonjakan nominal 7 hari terakhir dibanding rata-rata historis pelanggan (< w7d)
        tx_7d = [t for t in ctxs if t["ts"] >= w7d]
        tx_hist = [t for t in ctxs if t["ts"] < w7d]
        baseline = statistics.mean(t["amount_idr"] for t in tx_hist) if tx_hist else cohort_median
        max_7d = max((t["amount_idr"] for t in tx_7d), default=0)
        amount_spike_ratio = round(max_7d / max(baseline, 1.0), 2)

        # Fitur 3: proporsi login gagal dalam 7 hari terakhir
        lg_7d = [lg for lg in clgs if lg["ts"] >= w7d]
        fails_7d = sum(1 for lg in lg_7d if lg["status"] == "fail")
        failed_login_ratio_7d = round(fails_7d / len(lg_7d), 2) if lg_7d else 0.0

        # Fitur 4: device bersama di luar toleransi keluarga
        my_devs = {lg["device_id"] for lg in clgs} | {t["device_id"] for t in ctxs}
        shared_excess = 0
        family_tolerated = False
        max_other = 0
        for did in my_devs:
            others = len(dev_users.get(did, set()) - {cid})
            max_other = max(max_other, others)
            is_risky_device = dev_foreign.get(did, 0) > 0 or dev_fails.get(did, 0) >= 3
            if others > 0 and others <= FAMILY_DEVICE_TOLERANCE and not is_risky_device:
                family_tolerated = True
            elif others > FAMILY_DEVICE_TOLERANCE or (others > 0 and is_risky_device):
                shared_excess = max(shared_excess, max(0, others - (0 if is_risky_device else FAMILY_DEVICE_TOLERANCE)))

        # Fitur 5: kombinasi login asing atau cashout besar dalam 7 hari terakhir
        foreign_7d = sum(1 for lg in lg_7d if lg["ip_country"] != "ID")
        large_cashout_7d = sum(1 for t in tx_7d if t["channel"] == "cashout" and t["amount_idr"] >= 1_000_000)
        foreign_or_large_cashout_7d = foreign_7d + large_cashout_7d

        features = {
            "tx_velocity_24h": tx_velocity_24h,
            "amount_spike_ratio": amount_spike_ratio,
            "failed_login_ratio_7d": failed_login_ratio_7d,
            "shared_device_excess": shared_excess,
            "foreign_or_large_cashout_7d": foreign_or_large_cashout_7d,
        }
        evidence = {
            "recent_txs": [
                {"tx_id": t["tx_id"], "ts": t["ts"], "amount_idr": t["amount_idr"], "channel": t["channel"], "device_id": t["device_id"]}
                for t in sorted(tx_7d, key=lambda x: x["ts"], reverse=True)[:10]
            ],
            "recent_logins": [
                {"event_id": lg["event_id"], "ts": lg["ts"], "ip_country": lg["ip_country"], "status": lg["status"], "device_id": lg["device_id"]}
                for lg in sorted(lg_7d, key=lambda x: x["ts"], reverse=True)[:10]
            ],
            "max_other_accounts_on_device": max_other,
            "family_tolerated": family_tolerated,
            "fails_7d": fails_7d,
        }
        results[cid] = {
            "customer_id": cid,
            "segment": row["segment"],
            "legacy_blocked": int(row["legacy_blocked"]),
            "features": features,
            "evidence": evidence,
        }
    return as_of_iso, results


def _apply_rule(item: dict) -> dict:
    f = item["features"]
    ev = item["evidence"]
    score = 0
    reasons: list[str] = []

    if f["tx_velocity_24h"] >= 5:
        score += 25
        reasons.append("HIGH_TX_VELOCITY_24H")
    elif f["tx_velocity_24h"] >= 3:
        score += 12
        reasons.append("ELEVATED_TX_VELOCITY_24H")

    if f["amount_spike_ratio"] >= 4.0:
        score += 25
        reasons.append("AMOUNT_SPIKE_HIGH")
    elif f["amount_spike_ratio"] >= 2.5:
        score += 12
        reasons.append("AMOUNT_SPIKE_MED")

    if f["failed_login_ratio_7d"] >= 0.5 and ev["fails_7d"] >= 2:
        score += 20
        reasons.append("REPEATED_LOGIN_FAIL")
    elif f["failed_login_ratio_7d"] >= 0.25 and ev["fails_7d"] >= 1:
        score += 10
        reasons.append("SOME_LOGIN_FAIL")

    if f["shared_device_excess"] >= 3:
        score += 20
        reasons.append("SUSPICIOUS_SHARED_DEVICE")
    elif f["shared_device_excess"] >= 1:
        score += 10
        reasons.append("MODERATE_SHARED_DEVICE")
    elif ev["family_tolerated"]:
        reasons.append("FAMILY_SHARED_TOLERATED")

    if f["foreign_or_large_cashout_7d"] >= 1:
        score += 10
        reasons.append("FOREIGN_OR_LARGE_CASHOUT")

    if not reasons:
        reasons.append("NO_TRIGGERED_RULE")

    return {
        "rule_score": min(100, score),
        "reason_codes": reasons,
        "method_version": METHOD_VERSION,
    }


def _apply_alt_robust_zscore(all_items: dict[str, dict]) -> dict[str, int]:
    """Skor anomali unsupervised (robust z-score sisi kanan) dari 5 fitur yang sama."""
    if not all_items:
        return {}
    cids = sorted(all_items)
    stats: dict[str, tuple[float, float]] = {}
    for name in FEATURE_NAMES:
        vals = [math.log1p(max(0.0, float(all_items[c]["features"][name]))) for c in cids]
        med = statistics.median(vals)
        devs = sorted(abs(v - med) for v in vals)
        mad = statistics.median(devs)
        # fallback ke std jika MAD nol (mayoritas data bernilai sama, mis. 0)
        scale = (1.4826 * mad) if mad > 0 else (statistics.pstdev(vals) or 1.0)
        stats[name] = (med, scale)

    scores: dict[str, int] = {}
    for cid in cids:
        sq = 0.0
        for name in FEATURE_NAMES:
            med, scale = stats[name]
            v = math.log1p(max(0.0, float(all_items[cid]["features"][name])))
            z = max(0.0, (v - med) / scale)
            sq += min(z, 6.0) ** 2
        norm = math.sqrt(sq)
        scores[cid] = int(round(100 * (1.0 - math.exp(-norm / 3.0))))
    return scores


def _spearman_rho(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0

    def _ranks(vals: list[float]) -> list[float]:
        indexed = sorted(enumerate(vals), key=lambda p: p[1])
        ranks = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
                j += 1
            avg_rank = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                ranks[indexed[k][0]] = avg_rank
            i = j + 1
        return ranks

    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return round(num / den, 3) if den > 0 else 0.0


def score_queue(db_path: Path, as_of: str, method: str = "rule", limit: int | None = None) -> dict:
    """Hasilkan antrean review terurut beserta perbandingan metode."""
    if method not in ("rule", "alt"):
        raise InvalidInputError(f"Metode tidak dikenal: {method} (pilih 'rule' atau 'alt')")

    as_of_iso, items = compute_features_all(db_path, as_of)
    alt_scores = _apply_alt_robust_zscore(items)

    rows = []
    for cid, item in items.items():
        r = _apply_rule(item)
        rows.append(
            {
                "customer_id": cid,
                "segment": item["segment"],
                "score": r["rule_score"] if method == "rule" else alt_scores[cid],
                "rule_score": r["rule_score"],
                "alt_score": alt_scores[cid],
                "reason_codes": r["reason_codes"],
                "method_version": METHOD_VERSION if method == "rule" else ALT_METHOD_VERSION,
                "legacy_blocked": item["legacy_blocked"],
                "features": item["features"],
                "family_tolerated": item["evidence"]["family_tolerated"],
            }
        )

    rows.sort(key=lambda x: (-x["score"], -x["rule_score"], x["customer_id"]))
    comparison = _compare(rows)
    return {
        "as_of": as_of_iso,
        "method": method,
        "method_version": METHOD_VERSION if method == "rule" else ALT_METHOD_VERSION,
        "disclaimer": "Skor adalah prioritas review manusia, bukan bukti fraud. legacy_blocked bukan ground truth.",
        "total_customers": len(rows),
        "comparison": comparison,
        "queue": rows[:limit] if limit else rows,
    }


def _compare(rows: list[dict]) -> dict:
    top_k = min(20, len(rows))
    top_rule = {r["customer_id"] for r in sorted(rows, key=lambda x: (-x["rule_score"], x["customer_id"]))[:top_k]}
    top_alt = {r["customer_id"] for r in sorted(rows, key=lambda x: (-x["alt_score"], x["customer_id"]))[:top_k]}
    overlap = len(top_rule & top_alt)
    union = len(top_rule | top_alt) or 1
    rho = _spearman_rho([r["rule_score"] for r in rows], [r["alt_score"] for r in rows])
    disagreements = sorted(
        (
            {
                "customer_id": r["customer_id"],
                "rule_score": r["rule_score"],
                "alt_score": r["alt_score"],
                "diff": r["alt_score"] - r["rule_score"],
            }
            for r in rows
        ),
        key=lambda x: -abs(x["diff"]),
    )[:5]
    return {
        "rule_method": METHOD_VERSION,
        "alt_method": ALT_METHOD_VERSION,
        "top_k": top_k,
        "top_k_overlap": overlap,
        "top_k_jaccard": round(overlap / union, 3),
        "spearman_rho": rho,
        "largest_disagreements": disagreements,
        "note": "Ini perbandingan urutan prioritas antar dua metode tanpa klaim akurasi.",
    }


def score_customer(db_path: Path, customer_id: str, as_of: str) -> dict:
    """Detail skor dan bukti point-in-time untuk satu pelanggan."""
    cid = normalize_id(customer_id, "CUST")
    if not cid:
        raise CustomerNotFoundError(f"Format atau ID pelanggan tidak dikenal: {customer_id}")

    as_of_iso, items = compute_features_all(db_path, as_of)
    if cid not in items:
        raise CustomerNotFoundError(f"Pelanggan tidak ditemukan: {cid}")

    alt_scores = _apply_alt_robust_zscore(items)
    item = items[cid]
    r = _apply_rule(item)

    with connect(db_path) as conn:
        outcomes = [
            dict(row)
            for row in conn.execute(
                "SELECT reviewed_at, outcome, note FROM reviewed_outcomes WHERE customer_id = ? ORDER BY reviewed_at DESC",
                (cid,),
            )
        ]

    return {
        "as_of": as_of_iso,
        "customer_id": cid,
        "segment": item["segment"],
        "rule_score": r["rule_score"],
        "alt_score": alt_scores[cid],
        "method_version": METHOD_VERSION,
        "alt_method_version": ALT_METHOD_VERSION,
        "reason_codes": r["reason_codes"],
        "features": item["features"],
        "evidence": item["evidence"],
        "legacy_blocked_context": item["legacy_blocked"],
        "post_period_outcomes_context": outcomes,
        "disclaimer": "Skor adalah prioritas review manusia, bukan bukti fraud. legacy_blocked dan reviewed_outcomes tidak dipakai dalam perhitungan skor.",
    }


def get_quarantine_summary(db_path: Path) -> dict:
    with connect(db_path) as conn:
        by_reason = [
            dict(r)
            for r in conn.execute(
                "SELECT source_file, reason, COUNT(*) AS count FROM quarantine GROUP BY source_file, reason ORDER BY source_file, reason"
            )
        ]
        total = conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
    return {"total": total, "by_reason": by_reason}
