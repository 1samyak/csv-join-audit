# CSV Join Audit

Before joining two large CSVs, check how many rows the join would create. The tool calculates exact equality-join cardinality from key frequencies rather than materializing the joined table.

The included fictional orders and events datasets have only 43 and 33 rows, but one customer/region pair occurs 40 times in one table and 30 in the other. That pair alone accounts for 1,200 matched rows.

![Bundled synthetic example: 43 and 33 input rows, 1,201 inner-join rows.](example-preview.svg)

[View the example report source](example_report.html) — download and open locally to interact with or view the complete report.

## Try the fan-out example

Python 3.10 or newer; standard library only. No packages to install.

```sh
git clone https://github.com/1samyak/csv-join-audit.git
cd csv-join-audit
python join_audit.py example_orders.csv example_events.csv --left-key customer_id --left-key region --right-key client_id --right-key region
```

| Metric | Result |
|---|---:|
| Left / right input rows | 43 / 33 |
| Matched composite keys | 2 |
| Observed relationship | many-to-many |
| Inner | 1,201 |
| Left / right | 1,203 / 1,203 |
| Full outer | 1,205 |
| Largest anonymous group | 40 × 30 = 1,200 |
| Extra rows above that group's larger side | 1,160 |

## Use as a pipeline guard

```sh
python join_audit.py example_orders.csv example_events.csv --left-key customer_id --left-key region --right-key client_id --right-key region --expect many-to-one --join inner --max-rows 100 --require-matches --html audit.html
```

That command intentionally exits 1: the right lookup violates uniqueness and the inner result exceeds the cap. The JSON and offline HTML reports are still produced. Open the [included report](example_report.html) to see the visual format.

| Argument | Purpose |
|---|---|
| --left-key / --right-key | Repeat in matching order for composite keys; names may differ. |
| --expect one-to-one | Both sides need unique nonblank keys. |
| --expect one-to-many | Left keys must be unique. |
| --expect many-to-one | Right keys must be unique. |
| --expect many-to-many | No uniqueness restriction. |
| --join inner / left / right / full | Choose the estimate used for the row cap. All four counts are still reported. |
| --max-rows N | Fail when the selected estimate exceeds N. |
| --require-matches | Fail when there are no matching keys. |
| --preview-limit N | Number of anonymous multiplication groups (default 5, zero disables). |
| --html PATH / --title TEXT | Create an offline aggregate-count report; the title is escaped. |

Expectations are upper bounds on uniqueness across the entire input, including unmatched nonblank keys. A one-to-one result can satisfy a many-to-one requirement. The observed relationship considers only matched keys. A no-match result passes unless explicitly prohibited.

Exit 0 = configured guards pass (or none configured); 1 = guard failure; 2 = invalid arguments, unreadable or malformed input.

## Use from Python

```python
from join_audit import key_counts, audit, evaluate, render_html

left, left_missing = key_counts("example_orders.csv", ["customer_id", "region"])
right, right_missing = key_counts("example_events.csv", ["client_id", "region"])
report = audit(left, right, left_missing, right_missing, preview_limit=3)
report["checks"] = evaluate(report, expectation="many-to-one", join="inner", max_rows=100)
print(report["inner_rows"], report["checks"]["passed"])  # 1201 False

with open("audit.html", "w", encoding="utf-8") as file:
    file.write(render_html(report))
```

The original single-column API remains supported: key_counts(path, "id") returns string keys and missing-row counts.

## Matching and privacy

For matched nonblank key frequencies L and R, each group creates L × R joined rows. Inner joins sum those products; outer joins additionally retain the relevant unmatched input rows. Keys are case-sensitive trimmed strings with no numeric coercion. A composite with any blank component never matches, even another blank.

The report only shows aggregate counts. Its anonymous multiplication table ranks groups, reporting L, R, the estimate and both-side fan-out = L × R - max(L, R). That is different from expansion relative to the smaller side. No filenames, key/row values, scripts or external fonts/images are embedded. Counts can themselves be sensitive; review before sharing, and write HTML somewhere other than either input CSV.

These rules may differ from SQL or pandas null behavior. The tool does not model non-equality joins, filters applied after joining or changes to the files after scanning. Memory grows with distinct keys rather than the materialized output; counts use arbitrary-precision integers.

Python 3.10+ and no external dependencies.

```sh
python -m unittest -v
```

MIT licensed.
