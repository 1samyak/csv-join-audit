"""Estimate CSV join size and catch accidental fan-out before materializing rows."""
from collections import Counter
import argparse
import csv
from heapq import nlargest
from html import escape
import json
from pathlib import Path


RELATIONS = ("one-to-one", "one-to-many", "many-to-one", "many-to-many")
JOIN_ROWS = {"inner": "inner_rows", "left": "left_join_rows",
             "right": "right_join_rows", "full": "full_outer_join_rows"}


def key_counts(path, key):
    """Return (nonblank key frequencies, missing-key rows).

    A single string retains the original string-key API. A sequence represents
    composite keys in the same order; single-column sequences use string keys.
    """
    keys = [key] if isinstance(key, str) else list(key)
    if not keys or any(not isinstance(k, str) or not k.strip() for k in keys) or len(set(keys)) != len(keys):
        raise ValueError("provide one or more distinct, nonblank key columns")
    counts = Counter()
    missing = 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        header = reader.fieldnames or []
        if not set(keys) <= set(header) or len(header) != len(set(header)):
            raise ValueError("missing key column or duplicate headers")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"ragged row {reader.line_num}")
            values = tuple(row[k].strip() for k in keys)
            if all(values):
                counts[values[0] if len(keys) == 1 else values] += 1
            else:
                missing += 1
    return counts, missing


def audit(left, right, missing_left=0, missing_right=0, *, preview_limit=5):
    """Summarize matched-key cardinality and exact estimated join sizes.

    Blank-key rows are unmatchable. The preview contains only multiplicities,
    never original key values. Input counters must have positive integer counts.
    """
    if not isinstance(preview_limit, int) or isinstance(preview_limit, bool) or preview_limit < 0:
        raise ValueError("preview_limit must be a nonnegative integer")
    for n in (missing_left, missing_right):
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise ValueError("missing row counts must be nonnegative integers")
    for counts in (left, right):
        if any(not isinstance(n, int) or isinstance(n, bool) or n <= 0 for n in counts.values()):
            raise ValueError("key frequencies must be positive integers")
    matched = left.keys() & right.keys()
    left_many = any(left[key] > 1 for key in matched)
    right_many = any(right[key] > 1 for key in matched)
    relation = ("many" if left_many else "one") + "-to-" + ("many" if right_many else "one") if matched else "no-match"
    inner = sum(left[key] * right[key] for key in matched)
    left_unmatched = missing_left + sum(left[key] for key in left.keys() - right.keys())
    right_unmatched = missing_right + sum(right[key] for key in right.keys() - left.keys())
    left_rows = sum(left.values()) + missing_left
    right_rows = sum(right.values()) + missing_right
    pairs = ((left[key] * right[key], left[key], right[key]) for key in matched
             if left[key] * right[key] > 1)
    hottest = nlargest(preview_limit, pairs)
    preview = [{"rank": rank, "left_count": a, "right_count": b, "estimated_rows": total,
                "extra_rows_above_larger_side": total - max(a, b)}
               for rank, (total, a, b) in enumerate(hottest, 1)]
    return {"relation": relation, "matched_keys": len(matched),
            "left_input_rows": left_rows, "right_input_rows": right_rows,
            "left_unique_keys": len(left), "right_unique_keys": len(right),
            "inner_rows": inner, "left_join_rows": inner + left_unmatched,
            "right_join_rows": inner + right_unmatched,
            "full_outer_join_rows": inner + left_unmatched + right_unmatched,
            "left_unmatched_rows": left_unmatched, "right_unmatched_rows": right_unmatched,
            "left_missing_key_rows": missing_left, "right_missing_key_rows": missing_right,
            "left_duplicate_keys": sum(n > 1 for n in left.values()),
            "right_duplicate_keys": sum(n > 1 for n in right.values()),
            "multiplying_keys": sum(left[key] * right[key] > 1 for key in matched),
            "extra_rows_above_larger_side": sum(left[key] * right[key] - max(left[key], right[key]) for key in matched),
            "multiplication_preview": preview}


def evaluate(report, *, expectation=None, max_rows=None, join="inner", require_matches=False):
    """Run explicit CI guards on an audit result.

    Cardinality expectations are upper bounds on input uniqueness, including
    unmatched nonblank keys, so a one-to-one join may satisfy one-to-many.
    """
    if join not in JOIN_ROWS:
        raise ValueError("unknown join type")
    if expectation is not None and expectation not in RELATIONS:
        raise ValueError("unknown cardinality expectation")
    if max_rows is not None and (not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 0):
        raise ValueError("max_rows must be a nonnegative integer")
    failures = []
    if expectation in ("one-to-one", "one-to-many") and report["left_duplicate_keys"]:
        failures.append("left side violates required key uniqueness")
    if expectation in ("one-to-one", "many-to-one") and report["right_duplicate_keys"]:
        failures.append("right side violates required key uniqueness")
    rows = report[JOIN_ROWS[join]]
    if max_rows is not None and rows > max_rows:
        failures.append(f"{join} join estimate {rows} exceeds row cap {max_rows}")
    if require_matches and report["matched_keys"] == 0:
        failures.append("no matched keys")
    return {"passed": not failures, "expectation": expectation, "join": join,
            "estimated_rows": rows, "max_rows": max_rows,
            "require_matches": require_matches, "failures": failures}


def render_html(report, title="CSV Join Audit"):
    """Render a dependency-free, offline report without source paths or values."""
    def esc(value):
        return escape(str(value), quote=True)

    def fmt(n):
        return f"{n:,}"

    def card(label, number, note):
        return ('<article class="card"><p class="label">' + esc(label) + '</p><strong>'
                + esc(fmt(number)) + '</strong><p class="muted">' + esc(note) + '</p></article>')

    checks = report.get("checks")
    status = ("PASS" if checks["passed"] else "FAIL") if checks else "AUDIT"
    check_class = "fail" if checks and not checks["passed"] else "pass"
    check_text = ("Configured checks passed." if checks["passed"] else "; ".join(checks["failures"])) if checks else "No CI gates provided."
    rows = []
    maximum = max(1, *(report[name] for name in JOIN_ROWS.values()))
    for label, name in (("Inner", "inner_rows"), ("Left", "left_join_rows"),
                        ("Right", "right_join_rows"), ("Full outer", "full_outer_join_rows")):
        n = report[name]
        width = n / maximum * 100
        rows.append(f'<div class="bar-row"><span>{esc(label)}</span><div class="track"><div class="bar" style="width:{width:.2f}%"></div></div><b>{esc(fmt(n))}</b></div>')
    table = []
    for row in report["multiplication_preview"]:
        table.append("<tr>" + "".join(f"<td>{esc(fmt(row[name]))}</td>" for name in
                                      ("rank", "left_count", "right_count", "estimated_rows", "extra_rows_above_larger_side")) + "</tr>")
    if not table:
        table.append('<tr><td colspan="5">No multiplying keys in this preview.</td></tr>')
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<style>
:root{{color-scheme:light;--ink:#152238;--muted:#526279;--border:#d9e3ed;--brand:#087f8c;--soft:#eef6f5}}
*{{box-sizing:border-box}} body{{margin:0;background:#f5f8fc;color:var(--ink);font:16px/1.55 system-ui,sans-serif}}
main{{max-width:1080px;margin:0 auto;padding:42px 20px 60px}} header{{border-bottom:1px solid var(--border);padding-bottom:24px}}
h1{{font-size:clamp(2rem,5vw,3.1rem);line-height:1.13;margin:.7rem 0}} h2{{font-size:1.38rem;margin:0 0 16px}}
p{{margin:.4rem 0}} .eyebrow,.label{{text-transform:uppercase;letter-spacing:.09em;font-size:.76rem;font-weight:700;color:var(--muted)}}
.badge{{display:inline-block;border-radius:999px;padding:4px 12px;font-weight:700}} .pass{{color:#12613b;background:#e0f4e9}} .fail{{color:#a52622;background:#ffebe9}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin:20px 0}}
.card,.panel{{background:white;border:1px solid var(--border);border-radius:14px;padding:20px;box-shadow:0 2px 4px #15223808}} .card strong{{font-size:2.2rem;line-height:1.1}}
.panel{{margin:16px 0}} .muted{{color:var(--muted)}} .bar-row{{display:grid;grid-template-columns:88px 1fr minmax(60px,auto);gap:12px;align-items:center;margin:13px 0}}
.track{{height:16px;background:#e4eef2;border-radius:10px;overflow:hidden}} .bar{{height:100%;background:var(--brand);border-radius:10px}}
.table-wrap{{overflow-x:auto}} table{{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums}}
th,td{{border-bottom:1px solid var(--border);padding:11px 9px}} th{{background:#eef4f9}} .notes{{font-size:.9rem}}
@media(max-width:460px){{.bar-row{{grid-template-columns:65px 1fr auto;gap:6px}} .panel{{padding:13px}}}}
@media print{{body{{background:white}} .panel,.card{{box-shadow:none}}}}
</style></head><body><main>
<header><p class="eyebrow">Offline · Pre-join diagnostic</p><h1>{esc(title)}</h1>
<p class="muted">Estimate cardinality before a join unexpectedly expands your data.</p><p><span class="badge {check_class}">{esc(status)}</span> &nbsp; {esc(check_text)}</p></header>
<section class="grid" aria-label="Key metrics">
{card("Left input", report["left_input_rows"], "Rows before joining")}
{card("Right input", report["right_input_rows"], "Rows before joining")}
{card("Inner estimate", report["inner_rows"], "Exact row count under stated key rules")}
{card("Multiplying keys", report["multiplying_keys"], "Matching keys that produce multiple rows")}
</section>
<section class="panel"><h2>Estimated output rows</h2>{''.join(rows)}
<p class="muted">Observed matched-key relationship: <b>{esc(report["relation"])}</b></p></section>
<section class="panel"><h2>Where the fan-out happens</h2><p class="muted">Anonymous groups sorted by estimated join rows. Key values are never included.</p>
<div class="table-wrap"><table><thead><tr><th>#</th><th>Left</th><th>Right</th><th>Join rows</th><th>Both-side fan-out</th></tr></thead>
<tbody>{''.join(table)}</tbody></table></div>
<p class="notes muted">Both-side fan-out = join rows − the larger side’s row count. One-to-many keys can multiply rows without both-side fan-out.</p></section>
<section class="grid" aria-label="Data quality">
{card("Left unmatched", report["left_unmatched_rows"], f'{fmt(report["left_missing_key_rows"])} missing keys; {fmt(report["left_duplicate_keys"])} duplicate nonblank keys')}
{card("Right unmatched", report["right_unmatched_rows"], f'{fmt(report["right_missing_key_rows"])} missing keys; {fmt(report["right_duplicate_keys"])} duplicate nonblank keys')}
</section>
<p class="notes muted">Assumptions: case-sensitive, trimmed string keys; blank components never match. This is a snapshot of the supplied CSVs, not a guarantee about data changing after the scan. No external resources, scripts or row values are embedded.</p>
</main></body></html>"""


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be nonnegative")
    return number


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("left")
    p.add_argument("right")
    p.add_argument("--left-key", required=True, action="append", help="repeat for composite keys")
    p.add_argument("--right-key", required=True, action="append", help="repeat for composite keys in matching order")
    p.add_argument("--expect", choices=RELATIONS, help="required cardinality upper bound")
    p.add_argument("--join", choices=JOIN_ROWS, default="inner", help="join type for row-cap gate")
    p.add_argument("--max-rows", type=nonnegative, help="fail CI if estimated row count exceeds this")
    p.add_argument("--require-matches", action="store_true", help="fail CI if zero keys match")
    p.add_argument("--preview-limit", type=nonnegative, default=5)
    p.add_argument("--html", metavar="PATH", help="write an offline HTML report")
    p.add_argument("--title", default="CSV Join Audit", help="HTML report title (escaped)")
    args = p.parse_args()
    try:
        if len(args.left_key) != len(args.right_key):
            raise ValueError("left and right key lists must have equal lengths")
        if args.html:
            report_path = Path(args.html).resolve()
            if report_path in {Path(args.left).resolve(), Path(args.right).resolve()}:
                raise ValueError("HTML output must not overwrite an input CSV")
        a, blank_a = key_counts(args.left, args.left_key)
        b, blank_b = key_counts(args.right, args.right_key)
        result = audit(a, b, blank_a, blank_b, preview_limit=args.preview_limit)
        result["checks"] = evaluate(result, expectation=args.expect, max_rows=args.max_rows,
                                    join=args.join, require_matches=args.require_matches)
        if args.html:
            Path(args.html).write_text(render_html(result, args.title), encoding="utf-8")
        print(json.dumps(result, indent=2))
        return int(not result["checks"]["passed"])
    except (OSError, ValueError, csv.Error) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
