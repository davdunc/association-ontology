# assoc-basket v1: standard basket and pair file

Draft 2026-12-07. One file format for ASSOC baskets and pairs, read natively by any Parquet reader and converted for every other app. Builds on spec v0.2 §9 and §11 and the v0.3 draft §14 (pairs); those files are not changed here.

## Shape
- **Long format, one row per leg.** Basket fields repeat on every leg, so one file is self-contained and the CSV fallback has exactly the same columns, in the same order, as the Parquet file.
- **Parquet** (zstd) is canonical. **CSV** is UTF-8, ISO dates, UTC timestamps ending in `Z`, `true`/`false`, empty = null, list columns joined with `|`.
- **Versioned and immutable.** `basket_version` counts the ontology's basket rows for that `basket_id`; a change is a new version, never a rewrite. Readers take the highest version.
- **No sizing or execution fields, on purpose:** no quantity, notional, price, stop, route, order type or TIF. Those belong to the trading system that reads the file. A test asserts these columns never appear.

## Columns
| Column | Type | Rule |
|---|---|---|
| schema_version | string | `1.0` |
| basket_id | string | ontology id (`b_…`) |
| basket_version | int32 | ≥1 |
| as_of | date | trading day the file is for |
| generated_at | timestamp UTC | |
| source_run_id | string | ontology run that last wrote the basket |
| anchor_id, anchor_symbol | string | null for pairs |
| basket_type | string | upstream_suppliers, capital_providers, downstream_customers, ecosystem_ownership, pair_hedged |
| status | string | baskets: idea, research, validated, retired · pairs: candidate, eligible, suspended, retired · `example` for illustrative files (converters skip unless `--include-examples`) |
| weighting | string | equal, exposure_weighted, inverse_volatility |
| thesis, catalyst, invalidation | string | from the ontology |
| pair_id | string | `p_…`, pairs only |
| leg_no | int16 | unique within a basket version |
| role | string | member, hedge, pair_y (dependent leg), pair_x, benchmark |
| optional | bool | e.g. the "optional short META" hedge |
| symbol | string | bare upper-case ticker, no exchange prefix |
| entity_id | string | `tkr:…` when the leg is an ontology entity |
| mic | string | listing venue, ISO 10383: XNAS, XNYS, ARCX, BATS, XASE |
| sec_type | string | STK, ETF |
| currency | string | USD |
| side | string | long, short, either (pairs: direction comes from z at entry) |
| weight | float | fraction of its side, 0–1; long members sum to 1 when set |
| hedge_ratio | float | β per unit of pair_y on the pair_x leg; null on hedges until the trading system sets it |
| hop, path_score | int8, float | from the basket's members (§8) |
| edge_ids, rel_types | list<string> | active Tier A/B edges linking member and anchor |
| best_tier | string | A–D; members must be A or B (speculative paths never reach a tradable file) |
| dependent_party, exposure_pct | string, float | from the edges, null when undisclosed |
| test_result … thresholds_version | | latest `pair_tests` row (§14.5): test_result, test_run_id, window_start, window_end, n_obs, alpha, beta, eg_pvalue, johansen_pass, half_life, zscore, thresholds_version; null outside pairs |

Validation (`basketfile.validate`) also checks 3–8 members per basket, exactly one pair_y and one pair_x per pair, an `eligible` pair has β, and basket fields agree across legs.

## Converters (files only)
| App | What it imports (source checked 2026-12-07) | Converter output |
|---|---|---|
| Parquet-native tools | Parquet directly (DuckDB, pyarrow, pandas) | none needed |
| DAS Trader Pro | Market Viewer → right-click tab → Load a text file. DAS's user manual and knowledge base describe the Basket window as manual entry only, no file import. | `to_das.py`: `Basket-<anchor>-<type>-<date>-v<N>.txt`, one ticker per line |
| IBKR TWS | IBKR guide "Import Tickers from a File": comma-delimited, caps, `DES,SYMBOL,STK,SMART,,,,` | `to_ibkr.py`: `IBKR-….csv` watchlist |
| TradingView | Help page "How to import or export watchlist": .txt, `EXCHANGE:SYMBOL`, comma separated | `to_tradingview.py`: `TV-….txt`; MIC → prefix XNAS→NASDAQ, XNYS→NYSE, ARCX→AMEX, BATS→CBOE (checked with TradingView symbol search) |
| TradeKit | `config/watchlists.yaml` as `{name: [tickers]}` | `to_tradekit.py`: a fragment to merge, list name `assoc_<anchor>_<type>` |

Every converter takes `--roles` (default member,hedge,pair_y,pair_x; benchmark is opt-in) and `--include-optional`.

### IBKR BasketTrader mapping (spec only, not built)
IBKR's "Manually Create a Basket File" needs `Action,Quantity,Symbol,SecType,Exchange,Currency,TimeInForce,OrderType[,LmtPrice]`, no blank cells. From this file: Symbol←symbol, SecType←STK, Exchange←SMART, Currency←currency, Action←side (long→BUY, short→SELL; `either` cannot map). Quantity, OrderType, TimeInForce and LmtPrice have no source here, by design. A BasketTrader converter would have to take them from sizing output, so it waits on that decision.

## S3 in the trading AWS account
```
s3://${BUCKET}/assoc-basket/v1/parquet/YYYY-MM-DD/<basket_type>/<basket_id>-v<N>.parquet
s3://${BUCKET}/assoc-basket/v1/csv/YYYY-MM-DD/<basket_type>/<basket_id>-v<N>.csv
```
- Date first, so "today's baskets" is one prefix. Plain folders, not `as_of=…`: the columns already live in the file and pyarrow rejects Hive partitions that repeat a column with another type (tested).
- Read today's set: `SELECT * FROM read_parquet('s3://BUCKET/assoc-basket/v1/parquet/2026-12-07/*/*.parquet')`, keeping the highest `basket_version` per `basket_id`.
- Bucket settings: Block Public Access on (all four), Object Ownership bucket-owner-enforced, versioning on, default encryption SSE-KMS with a customer-managed key and S3 Bucket Key.
- `aws/bucket-policy.json`: TLS only; puts must use the basket key; puts must send `If-None-Match` (no overwrites; S3 "Enforce conditional writes"); deletes only by an admin role; read grant for one external role.
- In-account readers (instance roles, Lambdas): attach `aws/reader-policy.json`. Same account means the identity policy alone grants access, so the bucket policy needs no in-account allow.
- People through SSO: an IAM Identity Center permission set with `aws/sso-permission-set-inline-policy.json`, assigned to the trading account.
- Another AWS account: its role gets `aws/external-account-reader-policy.json`, and that role's ARN goes in the bucket policy and in `aws/kms-key-policy.json`. Both sides must allow cross-account.
- Writer: `aws/writer-policy.json`; `publish_s3.py` sends `IfNoneMatch="*"`. `aws s3 cp` does not send that header, so it will be denied by design.
- Placeholders: `${BUCKET}`, `${ACCOUNT_ID}`, `${REGION}`, `${KMS_KEY_ARN}`, `${ADMIN_ROLE_ARN}`, `${EXTERNAL_ROLE_ARN}`. Nothing here has been created in AWS.
