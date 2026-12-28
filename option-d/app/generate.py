"""Generator sumber data enterprise sintetis untuk Option D (Data Governance & Privacy).

Seluruh nama, email, nomor HP, NIK, dan nomor order adalah 100% fiktif.
"""
import csv
import json
import random
from pathlib import Path

SEED = 42

REGISTRY = [
    {
        "source_id": "SRC-CRM",
        "name": "CRM Customers",
        "domain": "crm",
        "file": "crm_customers.csv",
        "access_scope": "sales_team",
        "owner": "tim-crm@contoh.internal",
        "description": "Daftar pelanggan untuk tindak lanjut penjualan.",
    },
    {
        "source_id": "SRC-HR",
        "name": "HR Employees",
        "domain": "hr",
        "file": "hr_employees.csv",
        "access_scope": "all_staff",  # sengaja terlalu terbuka -> pelanggaran policy!
        "owner": None,  # metadata hilang
        "description": "Data kepegawaian internal.",
    },
    {
        "source_id": "SRC-ORDERS",
        "name": "Orders Ledger",
        "domain": "orders",
        "file": "orders.csv",
        "access_scope": "ops_team",
        "owner": "tim-ops@contoh.internal",
        "description": None,  # metadata hilang
    },
    {
        "source_id": "SRC-LOGS",
        "name": "Application Logs",
        "domain": "logs",
        "file": "app_logs.csv",
        "access_scope": "all_staff",  # sengaja terlalu terbuka -> pelanggaran bila ada PII!
        "owner": None,
        "description": None,
    },
]

_FIRST = ["Budi", "Siti", "Andi", "Dewi", "Raka", "Tika", "Joko", "Nina", "Hadi", "Lina"]
_LAST = ["Santoso", "Wulandari", "Pratama", "Lestari", "Wijaya", "Putri", "Kurniawan", "Saputra"]
_CITIES = ["Jakarta", "Bandung", "Surabaya", "Yogyakarta", "Medan"]


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def generate_dataset(out_dir: Path, seed: int = SEED) -> dict[str, int]:
    rng = random.Random(seed)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "registry.json").write_text(json.dumps(REGISTRY, indent=2) + "\n", encoding="utf-8")

    # 1. CRM: col_x tidak informatif tapi berisi email; notes free-text kadang berisi email
    crm_rows = []
    for i in range(1, 26):
        fn, ln = rng.choice(_FIRST), rng.choice(_LAST)
        email = f"{fn.lower()}.{ln.lower()}{i}@contoh.id"
        phone = f"0812{rng.randint(10000000, 99999999)}"
        note = f"Follow up ke {email}" if i % 5 == 0 else "Prospek reguler kuartal ini"
        crm_rows.append(
            {
                "cust_id": f"CUST-{i:04d}",
                "full_name": f"{fn} {ln}",
                "col_x": email,
                "contact_num": phone,
                "notes": note,
            }
        )
    _write_csv(out_dir / "crm_customers.csv", ["cust_id", "full_name", "col_x", "contact_num", "notes"], crm_rows)

    # 2. HR: NIK sintetis valid struktur (provinsi 31/32/33 + DDMMYY + urut 0001..0020)
    # ditambah pasangan quasi-identifier (birth_date + home_city)
    hr_rows = []
    provs = ["31", "32", "33", "35"]
    for i in range(1, 21):
        fn, ln = rng.choice(_FIRST), rng.choice(_LAST)
        prov = rng.choice(provs)
        dd = rng.randint(1, 28)
        mm = rng.randint(1, 12)
        yy = rng.randint(85, 99)
        nik_synth = f"{prov}7101{dd:02d}{mm:02d}{yy:02d}{i:04d}"
        hr_rows.append(
            {
                "emp_id": f"EMP-{i:03d}",
                "employee_name": f"{fn} {ln}",
                "national_id": nik_synth,
                "birth_date": f"19{yy:02d}-{mm:02d}-{dd:02d}",
                "home_city": rng.choice(_CITIES),
            }
        )
    _write_csv(
        out_dir / "hr_employees.csv",
        ["emp_id", "employee_name", "national_id", "birth_date", "home_city"],
        hr_rows,
    )

    # 3. Orders: nomor order 16 digit (bukan NIK! awalan 99 + tanggal tidak valid)
    order_rows = []
    for i in range(1, 31):
        order_no = f"990000000000{i:04d}"
        memo = f"Konfirmasi dikirim ke ops.user{i}@contoh.id" if i in (4, 15) else f"Ref order {order_no}"
        order_rows.append(
            {
                "order_number": order_no,
                "product_sku": f"SKU-{rng.randint(100, 199)}",
                "amount_idr": rng.randint(50_000, 500_000),
                "col_memo": memo,
            }
        )
    _write_csv(out_dir / "orders.csv", ["order_number", "product_sku", "amount_idr", "col_memo"], order_rows)

    # 4. App Logs: free-text payload_blob membocorkan email & telepon di sebagian baris
    log_rows = []
    for i in range(1, 26):
        if i in (3, 9, 17):
            blob = f"user_email=pelanggan{i}@contoh.id phone=08139999{i:04d} status=timeout"
        elif i == 12:
            blob = "order_ref=9900000000000042 retry=1"
        else:
            blob = f"req_ok latency_ms={rng.randint(20, 200)}"
        log_rows.append(
            {
                "ts": f"2026-12-01T08:{i:02d}:00Z",
                "level": "ERROR" if i in (3, 9, 17) else "INFO",
                "endpoint": "/checkout" if i % 2 == 0 else "/login",
                "payload_blob": blob,
            }
        )
    _write_csv(out_dir / "app_logs.csv", ["ts", "level", "endpoint", "payload_blob"], log_rows)

    return {
        "sources": len(REGISTRY),
        "crm_rows": len(crm_rows),
        "hr_rows": len(hr_rows),
        "order_rows": len(order_rows),
        "log_rows": len(log_rows),
    }
