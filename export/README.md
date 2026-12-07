# ASSOC basket export

Standard basket/pair file (assoc-basket v1) plus converters. See SCHEMA.md for the format, S3 layout and access.

Run from the repo root.

```bash
pip install pyarrow pytest            # duckdb optional for queries, boto3 only for publish_s3.py
# 1. Build the canonical file from the ontology store
python3 export/from_ontology.py --data data --mics export/mics.csv --hedges export/hedges.json \
    --as-of 2026-12-07 --out out/baskets-2026-12-07.parquet --csv
# 2. Convert per app (each only writes files)
python3 export/converters/to_das.py         out/baskets-2026-12-07.parquet out/das
python3 export/converters/to_ibkr.py        out/baskets-2026-12-07.parquet out/ibkr
python3 export/converters/to_tradingview.py out/baskets-2026-12-07.parquet out/tradingview
python3 export/converters/to_tradekit.py    out/baskets-2026-12-07.parquet out/tradekit
# 3. Optional: publish to S3 (not run yet; --dry-run prints keys only)
python3 export/publish_s3.py out/baskets-2026-12-07.parquet --bucket BUCKET --dry-run
# Tests (from the repo root)
python3 -m pytest -q tests/test_basket_export.py
```

Files: `basketfile.py` schema, IO and validation · `from_ontology.py` builder · `converters/` one per app · `mics.csv` listing venues (Massive reference tickers, 2026-12-07) · `hedges.json` hedge legs hand-mapped from the two baskets' free-text hedge_leg · `aws/` example policies · `sample/` built from this repo's `data/` on 2026-12-07 (META and GOOGL upstream-supplier baskets) with every converter's output.
