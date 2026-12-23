"""Audit CSV join multiplicities without materializing the joined rows."""
from collections import Counter
import argparse
import csv
import json


def key_counts(path, key):
    counts = Counter()
    missing = 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        if key not in header or len(header) != len(set(header)):
            raise ValueError("missing key column or duplicate headers")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"ragged row {reader.line_num}")
            value = row[key].strip()
            if value:
                counts[value] += 1
            else:
                missing += 1
    return counts, missing


def audit(left, right, missing_left=0, missing_right=0):
    matched = left.keys() & right.keys()
    left_many = any(left[key] > 1 for key in matched)
    right_many = any(right[key] > 1 for key in matched)
    kind = ("many" if left_many else "one") + "-to-" + ("many" if right_many else "one") if matched else "no-match"
    inner = sum(left[key] * right[key] for key in matched)
    left_unmatched = missing_left + sum(left[key] for key in left.keys() - right.keys())
    right_unmatched = missing_right + sum(right[key] for key in right.keys() - left.keys())
    return {"relation": kind, "matched_keys": len(matched),
            "inner_rows": inner, "left_join_rows": inner + left_unmatched,
            "left_unmatched_rows": left_unmatched, "right_unmatched_rows": right_unmatched,
            "left_duplicate_keys": sum(n > 1 for n in left.values()),
            "right_duplicate_keys": sum(n > 1 for n in right.values())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("left")
    p.add_argument("right")
    p.add_argument("--left-key", required=True)
    p.add_argument("--right-key", required=True)
    args = p.parse_args()
    try:
        a, blank_a = key_counts(args.left, args.left_key)
        b, blank_b = key_counts(args.right, args.right_key)
        print(json.dumps(audit(a, b, blank_a, blank_b), indent=2))
    except (OSError, ValueError, csv.Error) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
