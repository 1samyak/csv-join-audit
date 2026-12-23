# CSV Join Audit

Inspect key multiplicities in two CSV files before joining them, and estimate the resulting inner and left join row counts.

```
python join_audit.py left.csv right.csv --left-key customer_id --right-key id
python -m unittest -v
```

No external packages are required (Python 3.10+). Keys are trimmed strings; blank keys are treated as unmatched rather than joining with other blanks. The cardinality class describes matched keys only, while duplicates and unmatched row counts include each input. An empty overlap is classified as no-match. A scan stores only key counts, so memory grows with number of distinct keys.

MIT licensed. Issues and contributions welcome.
