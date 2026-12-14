"""Reconcile store batches against bank deposits. All calculations use CAD cents."""

from decimal import Decimal
from datetime import date
import csv, io, json, hashlib, re
from pathlib import Path
from collections import defaultdict

NAME = "Settlement Desk"
SAMPLE = json.loads(Path(__file__).with_name("sample.json").read_text())


def money(s):
    s = str(s).strip().replace("CAD", "").replace("$", "").strip()
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    if not re.fullmatch(r"-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?", s):
        raise ValueError("Invalid CAD amount")
    return int(Decimal(s.replace(",", "")) * 100)


def source(raw, fields):
    if not raw.strip():
        raise ValueError("Empty file")
    reader = csv.DictReader(
        io.StringIO(raw.lstrip("\ufeff")),
        delimiter=";" if ";" in raw.splitlines()[0] else ",",
    )
    if not set(fields) <= set(reader.fieldnames or []):
        raise ValueError("Required columns: " + ", ".join(fields))
    for x in reader:
        yield reader.line_num, {k: str(x.get(k) or "").strip() for k in fields}


def reconcile(d):
    sales = {}
    deposits = {}
    rows = []
    seen = {}
    references = {}
    transfers = defaultdict(list)
    totals = defaultdict(lambda: [0, 0, 0])
    duplicate = 0

    def record(i, subject, finding, evidence, issue=True, **extra):
        rows.append(
            dict(
                id=i,
                subject=subject,
                finding=finding,
                evidence=evidence,
                issue=issue,
                **extra,
            )
        )

    for table, fields in [
        ("orders", ["store", "order", "batch", "date", "gross", "refund", "fee"]),
        ("bank", ["deposit", "store", "batch", "date", "amount"]),
    ]:
        for n, x in source(d[table], fields):
            try:
                if not all(x.values()):
                    raise ValueError("Missing field")
                when = date.fromisoformat(x["date"])
                key = (x["store"], x["batch"])
                uid = (
                    table
                    + ":"
                    + json.dumps([x["store"], x.get("order", x.get("deposit"))])
                )
                if uid in seen:
                    duplicate += 1
                    record(
                        table + ":duplicate:" + str(n),
                        uid,
                        "Duplicate excluded"
                        if seen[uid] == x
                        else "Conflicting duplicate excluded",
                        f"{table} line {n}",
                        seen[uid] != x,
                    )
                    continue
                if table == "orders":
                    gross, refund, fee = [
                        money(x[f]) for f in ("gross", "refund", "fee")
                    ]
                    if min(gross, refund, fee) < 0 or refund > gross:
                        raise ValueError("Invalid sale or refund")
                    net = gross - refund - fee
                    sales[key] = sales.get(key, 0) + net
                    references[key] = max(when, references.get(key, when))
                else:
                    net = money(x["amount"])
                    deposits[key] = deposits.get(key, 0) + net
                transfers[key].append(dict(file=table, line=n, net=net, **x))
                seen[uid] = x
            except ValueError as err:
                record(
                    table + ":invalid:" + str(n),
                    table + " line " + str(n),
                    "Rejected row",
                    str(err),
                )
    for key in sorted(sales.keys() | deposits.keys()):
        name, batch = key
        expected = sales.get(key, 0)
        received = deposits.get(key, 0)
        delta = received - expected
        bank = [x for x in transfers[key] if x["file"] == "bank"]
        delay = (
            (max(date.fromisoformat(e["date"]) for e in bank) - references[key]).days
            if bank and key in references
            else None
        )
        status = (
            "Unmatched deposit"
            if key not in sales
            else "Missing payout"
            if not bank
            else "Short payout"
            if delta < 0
            else "Excess payout"
            if delta > 0
            else "Early payout"
            if delay < 0
            else "Delayed"
            if delay > int(d.get("settlement_days", 3))
            else "Matched"
        )
        t = totals[name]
        t[0] += expected
        t[1] += received
        t[2] += abs(delta)
        record(
            json.dumps(key),
            name + " / " + batch,
            status,
            f"Expected CAD {expected / 100:,.2f} · received {received / 100:,.2f} · difference {delta / 100:,.2f}",
            status != "Matched",
            ledger=transfers[key],
            variance=delta,
            delay=delay,
        )
    if not rows:
        raise ValueError("No source records")
    return {
        "metrics": {
            "Locations": len(totals),
            "Exceptions": sum(r["issue"] for r in rows),
            "Absolute variance": "C$%.2f" % (sum(x[2] for x in totals.values()) / 100),
            "Duplicates": duplicate,
        },
        "rows": rows,
        "stores": dict(totals),
    }


def process(data, out):
    r = reconcile(data)
    for key in ["orders", "bank"]:
        (out / (key + ".sha256")).write_text(
            hashlib.sha256(data[key].encode()).hexdigest()
        )
    with (out / "locations.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["location", "expected_cents", "received_cents", "absolute_variance_cents"]
        )
        for store, amounts in r["stores"].items():
            w.writerow(
                [
                    "'" + store
                    if store.lstrip().startswith(("=", "-", "+", "@"))
                    else store,
                    *amounts,
                ]
            )
    (out / "evidence.json").write_text(json.dumps(r, indent=2))
    return r


def inspect_data(orders: str, bank: str, settlement_days: int = 3) -> dict:
    """Reconcile POS order and bank CSV text by location and batch, retaining split payments."""
    return reconcile(locals())
