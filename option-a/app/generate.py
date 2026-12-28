"""Generator data sintetis deterministik untuk Option A (Fraud & Risk).

Semua identitas, perangkat, transaksi, dan hasil review adalah 100% fiktif.
"""
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 42
START_DT = datetime(2026, 10, 1, 0, 0, 0)
DAYS = 60  # periode utama: 2026-10-01 s.d. 2026-11-30
DEFAULT_AS_OF = "2026-11-30T23:59:59Z"


def _fmt_ts(dt: datetime, rng: random.Random) -> str:
    """Hasilkan minimal 2 format timestamp secara sengaja."""
    if rng.random() < 0.55:
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return dt.strftime("%d/%m/%Y %H:%M")


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_dataset(out_dir: Path, seed: int = SEED) -> dict[str, int]:
    """Bangkitkan dataset sintetis cacat terkendali ke out_dir."""
    rng = random.Random(seed)
    out_dir = Path(out_dir)

    n_customers = 240
    customers = []
    customer_ids = [f"CUST-{i:04d}" for i in range(1, n_customers + 1)]

    # Profil risiko tersembunyi hanya untuk membentuk pola perilaku sintetis,
    # TIDAK disimpan di CSV dan TIDAK menjadi ground truth.
    suspicious_set = set(customer_ids[0:18])
    family_groups = [customer_ids[18 + g * 3 : 21 + g * 3] for g in range(8)]  # 24 pelanggan

    for idx, cid in enumerate(customer_ids, start=1):
        created = START_DT - timedelta(days=rng.randint(10, 360), hours=rng.randint(0, 23))
        segment = rng.choice(["regular", "regular", "regular", "merchant", "new"])
        # legacy_blocked sengaja berisik: bukan ground truth!
        if cid in suspicious_set:
            legacy_blocked = 1 if rng.random() < 0.35 else 0
        else:
            legacy_blocked = 1 if rng.random() < 0.08 else 0
        customers.append(
            {
                "customer_id": cid,
                "created_at": _fmt_ts(created, rng),
                "segment": segment,
                "legacy_blocked": legacy_blocked,
            }
        )

    devices = []
    cust_device: dict[str, str] = {}
    dev_counter = 1

    # 3 device farm mencurigakan (masing-masing dipakai 6 akun dari suspicious_set)
    susp_list = sorted(suspicious_set)
    for g in range(3):
        did = f"DEV-{dev_counter:04d}"
        dev_counter += 1
        devices.append({"device_id": did, "device_type": "android", "note": "shared_pool"})
        for cid in susp_list[g * 6 : (g + 1) * 6]:
            cust_device[cid] = did

    # 8 device keluarga sah (masing-masing dipakai 3 anggota keluarga, normal di ID)
    for group in family_groups:
        did = f"DEV-{dev_counter:04d}"
        dev_counter += 1
        devices.append({"device_id": did, "device_type": rng.choice(["android", "ios"]), "note": "household"})
        for cid in group:
            cust_device[cid] = did

    # Sisanya 1 device per pelanggan
    for cid in customer_ids:
        if cid not in cust_device:
            did = f"DEV-{dev_counter:04d}"
            dev_counter += 1
            devices.append(
                {
                    "device_id": did,
                    "device_type": rng.choice(["android", "ios", "web"]),
                    "note": "personal",
                }
            )
            cust_device[cid] = did

    logins = []
    txs = []
    evt_i = 1
    tx_i = 1

    for cid in customer_ids:
        did = cust_device[cid]
        is_susp = cid in suspicious_set

        # Aktivitas historis normal (hari 0..52)
        for _ in range(rng.randint(4, 8)):
            dt = START_DT + timedelta(days=rng.randint(0, 52), hours=rng.randint(6, 22), minutes=rng.randint(0, 59))
            logins.append(
                {
                    "event_id": f"EVT-{evt_i:05d}",
                    "customer_id": cid,
                    "device_id": did,
                    "ts": _fmt_ts(dt, rng),
                    "ip_country": "ID",
                    "status": "fail" if rng.random() < 0.05 else "ok",
                }
            )
            evt_i += 1

        base_amt = rng.randint(50_000, 350_000)
        for _ in range(rng.randint(5, 10)):
            dt = START_DT + timedelta(days=rng.randint(0, 52), hours=rng.randint(7, 22), minutes=rng.randint(0, 59))
            txs.append(
                {
                    "tx_id": f"TX-{tx_i:05d}",
                    "customer_id": cid,
                    "device_id": did,
                    "ts": _fmt_ts(dt, rng),
                    "amount_idr": int(base_amt * rng.uniform(0.6, 1.5)),
                    "channel": rng.choice(["transfer", "qris", "topup"]),
                    "status": "ok" if rng.random() < 0.94 else "declined",
                }
            )
            tx_i += 1

        # Pola minggu terakhir (hari 53..59, masih sebelum as-of 2026-11-30T23:59:59Z)
        if is_susp:
            for _ in range(rng.randint(3, 5)):
                dt = START_DT + timedelta(days=rng.randint(55, 59), hours=rng.randint(0, 22), minutes=rng.randint(0, 59))
                logins.append(
                    {
                        "event_id": f"EVT-{evt_i:05d}",
                        "customer_id": cid,
                        "device_id": did,
                        "ts": _fmt_ts(dt, rng),
                        "ip_country": rng.choice(["SG", "MY", "XX", "ID"]),
                        "status": "fail" if rng.random() < 0.65 else "ok",
                    }
                )
                evt_i += 1
            for _ in range(rng.randint(5, 7)):
                dt = START_DT + timedelta(days=60, hours=rng.randint(1, 22), minutes=rng.randint(0, 59))
                txs.append(
                    {
                        "tx_id": f"TX-{tx_i:05d}",
                        "customer_id": cid,
                        "device_id": did,
                        "ts": _fmt_ts(dt, rng),
                        "amount_idr": int(base_amt * rng.uniform(4.5, 8.0)),
                        "channel": rng.choice(["cashout", "transfer"]),
                        "status": "ok",
                    }
                )
                tx_i += 1
        else:
            # Pelanggan normal dan keluarga sah: aktivitas wajar
            dt = START_DT + timedelta(days=rng.randint(53, 59), hours=rng.randint(8, 21), minutes=rng.randint(0, 59))
            logins.append(
                {
                    "event_id": f"EVT-{evt_i:05d}",
                    "customer_id": cid,
                    "device_id": did,
                    "ts": _fmt_ts(dt, rng),
                    "ip_country": "ID",
                    "status": "ok",
                }
            )
            evt_i += 1
            txs.append(
                {
                    "tx_id": f"TX-{tx_i:05d}",
                    "customer_id": cid,
                    "device_id": did,
                    "ts": _fmt_ts(dt, rng),
                    "amount_idr": int(base_amt * rng.uniform(0.7, 1.4)),
                    "channel": rng.choice(["qris", "topup", "transfer"]),
                    "status": "ok",
                }
            )
            tx_i += 1

    # Tambahkan event SESUDAH as-of (Desember 2026) untuk menguji temporal leakage
    for cid in customer_ids[50:60]:
        did = cust_device[cid]
        dt = datetime(2026, 12, 2, 10, 0, 0)
        for _ in range(6):
            txs.append(
                {
                    "tx_id": f"TX-{tx_i:05d}",
                    "customer_id": cid,
                    "device_id": did,
                    "ts": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "amount_idr": 9_500_000,
                    "channel": "cashout",
                    "status": "ok",
                }
            )
            tx_i += 1
            dt += timedelta(minutes=15)

    # Cacat terkendali: format identifier tidak konsisten (masih valid setelah normalisasi)
    customers[4]["customer_id"] = " cust-0005 "
    customers[5]["customer_id"] = "CUST_0006"
    txs[10]["customer_id"] = " cust-0005 "

    # Duplikat sengaja
    customers.append(dict(customers[0]))
    customers.append(dict(customers[1]))
    logins.extend([dict(logins[0]), dict(logins[5]), dict(logins[10])])
    txs.extend([dict(txs[0]), dict(txs[3]), dict(txs[8])])

    # Record invalid untuk dikarantina
    customers.append({"customer_id": "", "created_at": "2026-10-01T00:00:00Z", "segment": "regular", "legacy_blocked": 0})
    customers.append({"customer_id": "BAD-ID", "created_at": "bukan-tanggal", "segment": "regular", "legacy_blocked": 0})
    logins.append({"event_id": "EVT-99901", "customer_id": "", "device_id": "DEV-0001", "ts": "2026-11-10T10:00:00Z", "ip_country": "ID", "status": "ok"})
    logins.append({"event_id": "EVT-99902", "customer_id": "CUST-0001", "device_id": "DEV-0001", "ts": "tanggal-rusak", "ip_country": "ID", "status": "ok"})
    txs.append({"tx_id": "TX-99901", "customer_id": "CUST-9999", "device_id": "DEV-0001", "ts": "2026-11-15T10:00:00Z", "amount_idr": 100000, "channel": "qris", "status": "ok"})
    txs.append({"tx_id": "TX-99902", "customer_id": "CUST-0001", "device_id": "", "ts": "2026-11-15T10:00:00Z", "amount_idr": 100000, "channel": "qris", "status": "ok"})
    txs.append({"tx_id": "TX-99903", "customer_id": "CUST-0001", "device_id": "DEV-0001", "ts": "2026-11-15T10:00:00Z", "amount_idr": -50000, "channel": "qris", "status": "ok"})

    # Reviewed outcomes kecil (36 kasus), bertanggal SESUDAH periode data
    outcomes = []
    sample_review = susp_list[:12] + family_groups[0] + family_groups[1] + customer_ids[60:78]
    for i, cid in enumerate(sample_review):
        rdate = datetime(2026, 12, 3, 9, 0, 0) + timedelta(hours=i * 6)
        if cid in suspicious_set:
            outcome = rng.choice(["confirmed_fraud", "confirmed_fraud", "inconclusive"])
        else:
            outcome = rng.choice(["confirmed_legitimate", "confirmed_legitimate", "inconclusive"])
        outcomes.append(
            {
                "customer_id": cid,
                "reviewed_at": rdate.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "outcome": outcome,
                "note": "review manual pasca-periode (bukan data latih)",
            }
        )

    _write_csv(out_dir / "customers.csv", ["customer_id", "created_at", "segment", "legacy_blocked"], customers)
    _write_csv(out_dir / "devices.csv", ["device_id", "device_type", "note"], devices)
    _write_csv(out_dir / "logins.csv", ["event_id", "customer_id", "device_id", "ts", "ip_country", "status"], logins)
    _write_csv(
        out_dir / "transactions.csv",
        ["tx_id", "customer_id", "device_id", "ts", "amount_idr", "channel", "status"],
        txs,
    )
    _write_csv(out_dir / "reviewed_outcomes.csv", ["customer_id", "reviewed_at", "outcome", "note"], outcomes)

    return {
        "customers": len(customers),
        "devices": len(devices),
        "logins": len(logins),
        "transactions": len(txs),
        "reviewed_outcomes": len(outcomes),
    }
