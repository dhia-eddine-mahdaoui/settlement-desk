"""Adapt a named merchant export without modifying the original file."""

import csv, json, argparse, sys


def adapt(src, dst, mapping):
    reader = csv.DictReader(
        src, dialect=csv.Sniffer().sniff(src.read(4096), delimiters=",;\t")
    )
    src.seek(0)
    missing = set(mapping.values()) - set(reader.fieldnames)
    if missing:
        raise ValueError("Missing export columns " + str(missing))
    out = csv.DictWriter(dst, fieldnames=list(mapping))
    out.writeheader()
    for row in reader:
        if None in row:
            raise ValueError("Extra column at " + str(reader.line_num))
        out.writerow({field: row[value] for field, value in mapping.items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path")
    p.add_argument(
        "mapping", help="JSON object mapping standard column to vendor column"
    )
    a = p.parse_args()
    with open(a.path, encoding="utf-8-sig", newline="") as src:
        adapt(src, sys.stdout, json.loads(a.mapping))
