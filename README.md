# CSV Join Audit

**Catch accidental data explosions before they happen.**

CSV Join Audit estimates the exact row count of an equality join without creating the joined table. It's a small, zero-dependency preflight for analysts, data engineers and ML practitioners who need to stop a silent many-to-many join from inflating a dataset, a dashboard or a training corpus.

```
        43 orders                   33 events
             │                           │
             └──────── JOIN ─────────────┘
                          │
                    1,201 rows  !
```

A single shared customer-region pair appears 40 times in orders and 30 times in events. Matching them produces **1,200 rows for that pair alone**. One other pair adds a row. The input is tiny; the output is not. This tool makes the risk visible before executing the join.

## Quick start

Python 3.10+; no third-party packages, services or network access.

```sh
python join_audit.py example_orders.csv example_events.csv --left-key customer_id --left-key region --right-key client_id --right-key region
```

Both example files are fictional and contain no personal or proprietary data. Their report is:

| Metric | Result |
|---|---:|
| Input rows (left / right) | 43 / 33 |
| Observed relationship | many-to-many |
| Matched composite keys | 2 |
| Inner join | **1,201** |
| Left join | 1,203 |
| Right join | 1,203 |
| Full outer join | 1,205 |
| Largest anonymous pair | 40 × 30 = 1,200 |
| Extra rows above larger side of that pair | 1,160 |

## Stop data-pipeline regressions

Fail a CI job if the right-side lookup has duplicates, or if the selected join would exceed your row budget.

```sh
python join_audit.py example_orders.csv example_events.csv --left-key customer_id --left-key region --right-key client_id --right-key region --expect many-to-one --join inner --max-rows 100 --require-matches --html audit.html
```

This example intentionally exits **1**: it violates the right-side uniqueness rule and the maximum allowed rows. You still receive the JSON report and an offline HTML report.

| Option | Meaning |
|---|---|
| `--left-key` / `--right-key` | Repeat in matching order for composite keys. Column names may differ between files. |
| `--expect one-to-one` | Both inputs must have unique nonblank keys. |
| `--expect one-to-many` | Left keys must be unique; right duplicates allowed. |
| `--expect many-to-one` | Right keys must be unique; left duplicates allowed. |
| `--expect many-to-many` | No uniqueness restriction; combine with a row cap. |
| `--join inner\|left\|right\|full` | Select which estimate the maximum-row check uses; all four estimates are always returned. |
| `--max-rows N` | Fail if the selected estimate is strictly greater than N. |
| `--require-matches` | Fail if no keys match. |
| `--preview-limit N` | Limit anonymous multiplication groups (default 5, zero disables). |
| `--html PATH` | Write an offline visual report containing only aggregate counts. |
| `--title TEXT` | Set the escaped report title. |

Expectations are **upper bounds** based on uniqueness across each entire input, not just matched keys. A one-to-one result may satisfy a many-to-one expectation. The observed relationship, by contrast, describes only matched keys. No-match can be legitimate and therefore only fails when explicitly requested.

**Exit codes:** 0 – checks pass or no failing checks were configured; 1 – a configured guard fails; 2 – invalid or unreadable input, malformed CSV or invalid arguments.

## Privacy-safe HTML report

Open the included [example report file](example_report.html), or save your own report with `--html`.

- A responsive summary shows inputs, output estimates, missing and unmatched rows.
- The fan-out table ranks groups by estimated output size, exposing their left/right counts and both-side fan-out, without keys or raw values.
- Both-side fan-out for a pair = product minus the larger side's row count. This differs from a one-to-many or many-to-one increase relative to the smaller input.
- Reports contain no dataset filenames, row values, embedded scripts, remote images or external fonts. The optional supplied title is escaped.

Report counts themselves may still be sensitive; review the report before sharing it. Keep the report output outside source CSVs.

## Python API

```python
from join_audit import key_counts, audit, evaluate, render_html

left, left_missing = key_counts("example_orders.csv", ["customer_id", "region"])
right, right_missing = key_counts("example_events.csv", ["client_id", "region"])
report = audit(left, right, left_missing, right_missing, preview_limit=3)

checks = evaluate(report, expectation="many-to-one", join="inner", max_rows=100)
report["checks"] = checks
print(report["inner_rows"], checks["passed"])  # 1201 False

with open("audit.html", "w", encoding="utf-8") as f:
    f.write(render_html(report))
```

The original single-column API remains supported: `key_counts(path, "id")` returns string keys and missing-row counts.

## What the estimates mean

For a nonblank matched key with frequencies L and R, the output contains L × R matched rows. Inner joins sum those products. Left/right/full joins also retain the appropriate unmatched input rows. Blank key components are deliberately treated as unmatched, including on both sides. Keys are case-sensitive, trimmed strings; there is no numeric coercion.

This matches an equality join **under those explicit rules**, not every SQL or DataFrame engine's null or whitespace behavior. The tool does not reproduce non-equality joins, filtering after joins, or evolving input data. In particular, pandas can match null keys unlike this tool.

The scan stores distinct-key counters and matched keys rather than records or output rows: memory grows with distinct keys, not the potentially enormous joined output. It uses Python arbitrary-precision integer counts for exact multiplication.

## Run tests

```sh
python -m unittest -v
```

Tests cover fan-out, composite keys, unmatched and blank rows, exact row counts, CI guards, HTML escaping, and input overwrite prevention. Contributions are welcome. Useful extensions include Parquet support, normalized typed keys and join-chain estimation, but we intentionally keep the initial CSV tool dependency-free.

MIT licensed.
