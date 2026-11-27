# mcp-data-reconcile

[![mcp-data-reconcile MCP server](https://glama.ai/mcp/servers/newken2010/mcp-data-reconcile/badges/score.svg)](https://glama.ai/mcp/servers/newken2010/mcp-data-reconcile)

Local CSV/TSV/XLSX reconciliation as an MCP toolset. Two messy files in
(bank export vs ledger, system A vs system B, order vs invoice) — a tied-out
report out: matched / left-only / right-only / amount-mismatch buckets,
per-side totals, capped sample rows, and the rerunnable SQL.

**Your files are opened read-only and never modified** — all work happens on
DuckDB views over the originals. Nothing is uploaded anywhere; the whole
pipeline runs locally.

## Tools

- `profile_file(path)` — per-column profile: inferred type (amount / date /
  id-like / text), nulls, distinct count, duplicate count, parse rates,
  sample values.
- `reconcile(left_path, right_path, key_map, amount_cols, date_cols,
  tolerance)` — the reconciliation itself.

`key_map` / `amount_cols` / `date_cols` accept column mappings
(`{left_column: right_column}`) because real exports rarely share column
names. `amount_cols` and `date_cols` also accept plain lists when the names
match on both sides.

## What "reconciled" means here

- Keys, amounts and dates are normalized before comparison: `"1,234.50"`,
  `" $1234.5 "` and `"(1234.50)"` all parse; `05/01/2026`, `2026-01-05` and
  `Jan 5, 2026` all normalize to ISO dates; keys are trimmed and
  case-folded.
- Pairing is **one-to-one within each key group** (rows ranked by file
  order). A key appearing 2× on the left and 1× on the right yields 1 pair
  plus 1 left-only row — never a silent cross-product.
- Rows whose key parts fail to normalize are counted as `unparseableKeys`,
  not dropped and not force-matched.
- `tolerance` is an absolute amount tolerance (default `0` = exact).

## Run

```
python main.py        # stdio MCP server
pytest tests/ -q      # offline tests (fixture files, no network)
```

## Example

Bank export vs ledger, keys `ref→reference`, amounts `amount→value`:

```json
{
  "counts": {"leftRows": 6, "rightRows": 6, "matchedPairs": 5,
             "fullyMatched": 4, "amountMismatch": 1,
             "leftOnly": 1, "rightOnly": 1, "unparseableKeys": 0},
  "totals": {"leftSum": 3644.51, "rightSum": 3584.01, "netDifference": 60.5},
  "samples": {"amountMismatch": [{"left_row": 5, "right_row": 5,
                                  "key": "INV-1004",
                                  "l_amt_0": -99.0, "r_amt_0": -89.0}], ...}
}
```

Every count is computed from the files you supplied; empty buckets are
reported as empty, never padded.

## License

MIT.